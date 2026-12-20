"""Bounded public HTTP connections for isolated plugins."""

import base64
import http.client
import ipaddress
import secrets
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit


_lock = threading.Lock()
_connections = {}
_CHUNK = 24000
_TTL = 90
_MAX_CONNECTIONS = 8
_HEADERS = frozenset((
    "accept", "accept-language", "accept-encoding", "user-agent", "referer",
    "origin", "cookie", "range", "content-type", "authorization",
))


def _close(key):
    entry = _connections.pop(key, None)
    if entry:
        entry[2].close()
        entry[0].close()


def _public_address(host, port):
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    def public(item):
        address = ipaddress.ip_address(item[4][0])
        return address.is_global and not address.is_multicast and not address.is_reserved

    if not addresses or not all(public(item) for item in addresses):
        raise PermissionError("Only public network addresses are permitted")
    return addresses[0][4][0]


def request(plugin_id, capability, args):
    with _lock:
        now = time.monotonic()
        for key, entry in list(_connections.items()):
            if now - entry[1] > _TTL:
                _close(key)
        if capability == "http.close":
            _close((plugin_id, args["id"]))
            return True
        if capability == "http.read":
            key = (plugin_id, args["id"])
            entry = _connections.get(key)
            if not entry:
                return ""
            connection = entry[0]
            try:
                data = entry[2].read(_CHUNK)
            except Exception:
                _close(key)
                raise
            if not data:
                _close(key)
                return ""
            _connections[key] = (connection, now, entry[2])
            return base64.b64encode(data).decode("ascii")
        if capability != "http.open":
            raise PermissionError("Unknown HTTP operation")
        if sum(key[0] == plugin_id for key in _connections) >= _MAX_CONNECTIONS:
            raise PermissionError("Too many open HTTP responses")
    url = urlsplit(args["url"])
    if (url.scheme not in ("http", "https") or not url.hostname
            or url.username or url.password or url.port not in (None, 80, 443)):
        raise PermissionError("Unsupported HTTP URL")
    port = url.port or (443 if url.scheme == "https" else 80)
    address = _public_address(url.hostname, port)
    connection = (http.client.HTTPSConnection(
        url.hostname, port, timeout=15, context=ssl.create_default_context())
        if url.scheme == "https" else
        http.client.HTTPConnection(url.hostname, port, timeout=15))
    connection._create_connection = lambda _addr, timeout, source_address=None: (
        socket.create_connection((address, port), timeout, source_address))
    headers = {key: value for key, value in args["headers"].items()
               if key.lower() in _HEADERS}
    path = (url.path or "/") + (("?" + url.query) if url.query else "")
    try:
        connection.request(args["method"], path, headers=headers)
        response = connection.getresponse()
        response_headers = list(response.getheaders())
        if sum(len(k) + len(v) for k, v in response_headers) > 16000:
            raise ValueError("HTTP headers exceed limit")
        ident = secrets.token_hex(16)
        with _lock:
            if sum(key[0] == plugin_id for key in _connections) >= _MAX_CONNECTIONS:
                response.close()
                raise PermissionError("Too many open HTTP responses")
            _connections[(plugin_id, ident)] = (connection, time.monotonic(), response)
        return {"id": ident, "status": response.status, "headers": response_headers}
    except Exception:
        connection.close()
        raise


def close_plugin(plugin_id):
    with _lock:
        for key in list(_connections):
            if key[0] == plugin_id:
                _close(key)
