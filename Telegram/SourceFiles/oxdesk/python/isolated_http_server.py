"""HTTP server adapter using a loopback-only broker."""

import base64
import http
import http.server
import io
import sys
import threading
import time
import types


_call = None
_LIMIT = 24000


class _Connection:
    def __init__(self, data):
        self.data = data
        self.output = bytearray()

    def makefile(self, mode, buffering=-1):
        if mode != "rb":
            raise ValueError("Unsupported HTTP stream mode")
        return io.BytesIO(self.data)

    def sendall(self, data):
        if len(self.output) + len(data) > _LIMIT:
            raise ValueError("HTTP response exceeds limit")
        self.output.extend(data)


class HTTPServer:
    allow_reuse_address = True
    daemon_threads = False

    def __init__(self, server_address, RequestHandlerClass, bind_and_activate=True):
        self.server_address = server_address
        self.RequestHandlerClass = RequestHandlerClass
        self.server_name, self.server_port = server_address
        self.timeout = None
        self._id = None
        self._stopping = threading.Event()
        self._stopped = threading.Event()
        self._serving = False
        if bind_and_activate:
            self.server_bind()
            self.server_activate()

    def server_bind(self):
        if self._id is not None:
            return
        host, port = self.server_address
        result = _call("server.open", {"host": host, "port": port})
        self._id = result["id"]
        self.server_address = tuple(result["address"])
        self.server_name, self.server_port = self.server_address

    def server_activate(self):
        if self._id is None:
            raise RuntimeError("HTTP server is not bound")

    def _dispatch(self, item):
        connection = _Connection(base64.b64decode(item["data"], validate=True))
        try:
            self.RequestHandlerClass(connection, tuple(item["address"]), self)
        finally:
            _call("server.reply", {
                "id": self._id, "request": item["id"],
                "data": base64.b64encode(connection.output).decode("ascii"),
            })

    def process_request(self, item):
        self._dispatch(item)

    def handle_request(self):
        deadline = None if self.timeout is None else time.monotonic() + self.timeout
        while self._id is not None:
            item = _call("server.poll", {"id": self._id})
            if item is not None:
                self.process_request(item)
                return
            if deadline is not None and time.monotonic() >= deadline:
                return
            time.sleep(0.02)

    def serve_forever(self, poll_interval=0.5):
        self._stopping.clear()
        self._stopped.clear()
        self._serving = True
        try:
            while not self._stopping.is_set() and self._id is not None:
                item = _call("server.poll", {"id": self._id})
                if item is not None:
                    self.process_request(item)
                else:
                    self._stopping.wait(min(max(poll_interval, 0.001), 0.02))
        finally:
            self._serving = False
            self._stopped.set()

    def shutdown(self):
        self._stopping.set()
        if self._serving:
            self._stopped.wait()

    def server_close(self):
        if self._id is not None:
            ident, self._id = self._id, None
            _call("server.close", {"id": ident})

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.server_close()


class ThreadingHTTPServer(HTTPServer):
    daemon_threads = True

    def process_request(self, item):
        threading.Thread(target=self._dispatch, args=(item,), daemon=True).start()


def install(call):
    global _call
    _call = call
    original = http.server
    module = types.ModuleType("http.server")
    vars(module).update(vars(original))
    module.HTTPServer = HTTPServer
    module.ThreadingHTTPServer = ThreadingHTTPServer
    sys.modules["http.server"] = module
    http.server = module
