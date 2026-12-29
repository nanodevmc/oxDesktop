"""Bounded public HTTP connections for isolated plugins."""

import base64
import http.client
import ipaddress
import secrets
import socket
import ssl
import threading
import time
import weakref
from urllib.parse import urlsplit


_lock = threading.Lock()
_connections = {}
# Invalidates network operations that were in flight when a plugin stopped.
_generations = {}
_closed_scopes = weakref.WeakKeyDictionary()
_CHUNK = 24000
_TTL = 90
_MAX_CONNECTIONS = 8
_HEADERS = frozenset((
    "accept", "accept-language", "accept-encoding", "user-agent", "referer",
    "origin", "cookie", "range", "content-type", "authorization",
))


def _close(entry):
    if entry:
        for resource in (entry[0], entry[2]):
            try:
                resource.close()
            except Exception:
                pass


def _public_address(host, port):
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    def public(item):
        address = ipaddress.ip_address(item[4][0])
        return address.is_global and not address.is_multicast and not address.is_reserved

    if not addresses or not all(public(item) for item in addresses):
        raise PermissionError("Only public network addresses are permitted")
    return addresses[0][4][0]


def request(plugin_id, capability, args, scope=None):
    with _lock:
        if scope is not None and plugin_id in _closed_scopes.get(scope, ()):
            raise PermissionError("Plugin worker has stopped")
        now = time.monotonic()
        expired = []
        for key, entry in list(_connections.items()):
            if now - entry[1] > _TTL:
                expired.append(_connections.pop(key))
    for old in expired:
        _close(old)
    with _lock:
        if scope is not None and plugin_id in _closed_scopes.get(scope, ()):
            raise PermissionError("Plugin worker has stopped")
        if capability == "http.close":
            closing = _connections.pop((plugin_id, scope, args["id"]), None)
        elif capability == "http.read":
            key = (plugin_id, scope, args["id"])
            entry = _connections.get(key)
        elif capability == "http.open":
            if sum(key[:2] == (plugin_id, scope) for key in _connections) >= _MAX_CONNECTIONS:
                raise PermissionError("Too many open HTTP responses")
            generation = _generations.get((plugin_id, scope), 0)
        else:
            raise PermissionError("Unknown HTTP operation")
    if capability == "http.close":
        _close(closing)
        return True
    if capability == "http.read":
        if not entry:
            return ""
        with entry[3]:
            with _lock:
                current = _connections.get(key)
                if current is None or current[3] is not entry[3]:
                    return ""
                entry = current
            try:
                data = entry[2].read(_CHUNK)
            except Exception:
                with _lock:
                    closing = _connections.pop(key, None) if _connections.get(key) is entry else None
                _close(closing)
                raise
            with _lock:
                if _connections.get(key) is not entry:
                    return ""
                if not data:
                    closing = _connections.pop(key)
                else:
                    _connections[key] = (entry[0], time.monotonic(), entry[2], entry[3])
                    closing = None
            _close(closing)
            return base64.b64encode(data).decode("ascii") if data else ""
    url = urlsplit(args["url"])
    if (url.scheme not in ("http", "https") or not url.hostname
            or url.username or url.password or url.port not in (None, 80, 443)):
        raise PermissionError("Unsupported HTTP URL")
    port = url.port or (443 if url.scheme == "https" else 80)
    address = _public_address(url.hostname, port)
    timeout = args.get("timeout", 15)
    connection = (http.client.HTTPSConnection(
        url.hostname, port, timeout=timeout, context=ssl.create_default_context())
        if url.scheme == "https" else
        http.client.HTTPConnection(url.hostname, port, timeout=timeout))
    connection._create_connection = lambda _addr, timeout, source_address=None: (
        socket.create_connection((address, port), timeout, source_address))
    headers = {key: value for key, value in args["headers"].items()
               if key.lower() in _HEADERS}
    path = (url.path or "/") + (("?" + url.query) if url.query else "")
    response = None
    try:
        connection.request(args["method"], path, headers=headers)
        response = connection.getresponse()
        response_headers = list(response.getheaders())
        if sum(len(k) + len(v) for k, v in response_headers) > 16000:
            raise ValueError("HTTP headers exceed limit")
        ident = secrets.token_hex(16)
        with _lock:
            if (_generations.get((plugin_id, scope), 0) != generation
                    or (scope is not None and plugin_id in _closed_scopes.get(scope, ()))):
                raise PermissionError("Plugin stopped while opening HTTP response")
            if sum(key[:2] == (plugin_id, scope) for key in _connections) >= _MAX_CONNECTIONS:
                raise PermissionError("Too many open HTTP responses")
            _connections[(plugin_id, scope, ident)] = (
                connection, time.monotonic(), response, threading.Lock())
        return {"id": ident, "status": response.status, "headers": response_headers}
    except Exception:
        _close((connection, None, response))
        raise


def close_plugin(plugin_id, scope=None):
    with _lock:
        if scope is None:
            owner = (plugin_id, None)
            _generations[owner] = _generations.get(owner, 0) + 1
        else:
            _closed_scopes.setdefault(scope, set()).add(plugin_id)
        entries = [_connections.pop(key) for key in list(_connections)
                   if key[:2] == (plugin_id, scope)]
    for entry in entries:
        _close(entry)
