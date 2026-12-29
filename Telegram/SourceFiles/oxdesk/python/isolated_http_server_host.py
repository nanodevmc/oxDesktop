"""Loopback HTTP listeners for isolated plugins."""

import base64
import http.client
import queue
import secrets
import socket
import socketserver
import threading
import weakref


_lock = threading.Lock()
_servers = {}
_closed_scopes = weakref.WeakKeyDictionary()
_LIMIT = 24000
_REQUEST_DEADLINE = 30


_LOOPBACK_NAMES = frozenset(("localhost", "127.0.0.1", "::1"))


class _BoundedHeaderReader:
    """Apply the request limit while the standard HTTP parser reads."""

    def __init__(self, source, limit):
        self.source = source
        self.remaining = limit

    def readline(self, size=-1):
        if self.remaining <= 0:
            raise ValueError("HTTP headers exceed limit")
        limit = self.remaining + 1
        if size >= 0:
            limit = min(limit, size)
        data = self.source.readline(limit)
        self.remaining -= len(data)
        if self.remaining < 0:
            raise ValueError("HTTP headers exceed limit")
        return data


def _loopback_host(value):
    """True if a Host header or Origin names this machine (any port)."""
    value = (value or "").strip().lower()
    if "://" in value:
        value = value.split("://", 1)[1]
    value = value.split("/", 1)[0]
    if value.startswith("["):
        value = value[1:].split("]", 1)[0]
    elif value.count(":") == 1:
        value = value.split(":", 1)[0]
    return value in _LOOPBACK_NAMES


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(10)
        def expire():
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = threading.Timer(_REQUEST_DEADLINE, expire)
        timer.daemon = True
        timer.start()
        try:
            line = self.rfile.readline(_LIMIT + 1)
            if not line or len(line) > _LIMIT:
                return
            headers = http.client.parse_headers(
                _BoundedHeaderReader(self.rfile, _LIMIT - len(line)))
            if headers.get("Transfer-Encoding"):
                return
            # DNS rebinding / cross-site requests from a browser: a page on
            # another origin must not be able to talk to a plugin's listener.
            if headers.get("Host") is not None and not _loopback_host(headers.get("Host")):
                return
            origin = headers.get("Origin")
            if origin is not None and origin != "null" and not _loopback_host(origin):
                return
            if origin == "null":
                return
            size = int(headers.get("Content-Length", "0"))
            raw = line + headers.as_bytes().replace(b"\n", b"\r\n")
            if size < 0 or len(raw) + size > _LIMIT:
                return
            body = self.rfile.read(size)
            if len(body) != size:
                return
            pending = self.server.enqueue(raw + body, self.client_address)
            if pending is None:
                return
            try:
                if pending[0].wait(15) and pending[1]:
                    self.connection.sendall(pending[1])
            finally:
                self.server.finish_request_id(pending[2])
        except (OSError, ValueError, http.client.HTTPException):
            return
        finally:
            timer.cancel()


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address):
        self.pending = {}
        self.requests = queue.Queue(maxsize=16)
        self.pending_lock = threading.Lock()
        self.closed = False
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(address, _Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def enqueue(self, data, address):
        ident = secrets.token_hex(16)
        entry = [threading.Event(), None, ident]
        with self.pending_lock:
            if self.closed or len(self.pending) >= 16:
                return None
            try:
                self.requests.put_nowait((ident, data, address))
            except queue.Full:
                return None
            self.pending[ident] = entry
        return entry

    def finish_request_id(self, ident):
        with self.pending_lock:
            self.pending.pop(ident, None)

    def close_pending(self):
        with self.pending_lock:
            self.closed = True
            for entry in self.pending.values():
                entry[0].set()
            self.pending.clear()


def request(plugin_id, capability, args, scope=None):
    if capability == "server.open":
        if args["host"] not in ("", "localhost", "127.0.0.1"):
            raise PermissionError("Only loopback listeners are supported")
        with _lock:
            if scope is not None and plugin_id in _closed_scopes.get(scope, ()):
                raise PermissionError("Plugin worker has stopped")
            if sum(key[:2] == (plugin_id, scope) for key in _servers) >= 4:
                raise PermissionError("Too many plugin HTTP servers")
            server = _Server(("127.0.0.1", args["port"]))
            ident = secrets.token_hex(16)
            _servers[(plugin_id, scope, ident)] = server
            try:
                threading.Thread(target=server.serve_forever, daemon=True).start()
            except BaseException:
                _servers.pop((plugin_id, scope, ident), None)
                server.server_close()
                raise
        return {"id": ident, "address": list(server.server_address)}
    key = (plugin_id, scope, args["id"])
    with _lock:
        server = _servers.get(key)
        if capability == "server.close":
            server = _servers.pop(key, None)
    if server is None:
        raise PermissionError("Unknown plugin HTTP server")
    if capability == "server.close":
        server.close_pending()
        server.shutdown()
        server.server_close()
        return True
    if capability == "server.poll":
        while True:
            try:
                ident, data, address = server.requests.get_nowait()
            except queue.Empty:
                return None
            with server.pending_lock:
                if ident in server.pending:
                    return {"id": ident, "data": base64.b64encode(data).decode("ascii"),
                            "address": list(address)}
    if capability == "server.reply":
        data = base64.b64decode(args["data"], validate=True)
        if len(data) > _LIMIT:
            raise ValueError("HTTP response exceeds limit")
        with server.pending_lock:
            entry = server.pending.get(args["request"])
            if entry is None:
                return False
            entry[1] = data
            entry[0].set()
        return True
    raise PermissionError("Unknown plugin HTTP server operation")


def close_plugin(plugin_id, scope=None):
    with _lock:
        if scope is not None:
            _closed_scopes.setdefault(scope, set()).add(plugin_id)
        servers = [_servers.pop(key) for key in list(_servers)
                   if key[:2] == (plugin_id, scope)]
    for server in servers:
        server.close_pending()
        server.shutdown()
        server.server_close()
