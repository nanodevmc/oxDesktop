import http.client
import io
import os
import socket
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import isolated_http_server as client
import isolated_http_server_host as host
import isolation_protocol as protocol


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.path.encode() + b":" + body)

    def log_message(self, *args):
        pass


class IsolatedHttpServerTests(unittest.TestCase):
    def test_incomplete_request_has_absolute_deadline(self):
        scope = threading.Event()
        with patch.object(host, "_REQUEST_DEADLINE", 0.1):
            server = host.request("slow-request", "server.open", {
                "host": "127.0.0.1", "port": 0}, scope=scope)
            try:
                with socket.create_connection(tuple(server["address"]), timeout=3) as connection:
                    connection.sendall(b"GET / HTTP/1.1\r\nHost: localhost")
                    self.assertEqual(connection.recv(1), b"")
            finally:
                host.close_plugin("slow-request", scope=scope)

    def test_header_parser_stops_reading_at_limit(self):
        source = io.BytesIO(b"X-Data: " + b"a" * 100000 + b"\r\n\r\n")
        reader = host._BoundedHeaderReader(source, 128)
        with self.assertRaises(ValueError):
            http.client.parse_headers(reader)
        self.assertLessEqual(source.tell(), 129)

    def test_header_limit_applies_across_multiple_lines(self):
        source = io.BytesIO(b"A: 123456\r\nB: 123456\r\n\r\n")
        with self.assertRaises(ValueError):
            http.client.parse_headers(host._BoundedHeaderReader(source, 18))
        headers = http.client.parse_headers(
            host._BoundedHeaderReader(io.BytesIO(b"A: 1\r\n\r\n"), 8))
        self.assertEqual(headers["A"], "1")

    def test_listener_is_released_when_thread_cannot_start(self):
        scope = threading.Event()
        server = unittest.mock.Mock()
        with patch.object(host, "_Server", return_value=server), patch.object(
                host.threading.Thread, "start", side_effect=RuntimeError("no thread")):
            with self.assertRaisesRegex(RuntimeError, "no thread"):
                host.request("failed-start", "server.open", {
                    "host": "127.0.0.1", "port": 0}, scope=scope)
        server.server_close.assert_called_once()
        self.assertFalse(any(key[0] == "failed-start" for key in host._servers))

    def test_worker_scopes_cannot_close_each_others_servers(self):
        old, new = threading.Event(), threading.Event()
        args = {"host": "127.0.0.1", "port": 0}
        server = host.request("restart-test", "server.open", args, scope=new)
        try:
            host.close_plugin("restart-test", scope=old)
            self.assertIn(("restart-test", new, server["id"]), host._servers)
            with self.assertRaises(PermissionError):
                host.request("restart-test", "server.open", args, scope=old)
            with self.assertRaises(PermissionError):
                host.request("restart-test", "server.poll", {"id": server["id"]}, scope=old)
            self.assertIsNone(host.request(
                "restart-test", "server.poll", {"id": server["id"]}, scope=new))
        finally:
            host.close_plugin("restart-test", scope=new)

    def test_classifier_accepts_server_imports(self):
        import isolation_classifier

        compatible, reasons = isolation_classifier.check(
            "from base_plugin import BasePlugin\n"
            "from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer\n"
            "class Plugin(BasePlugin):\n    pass\n")
        self.assertTrue(compatible, reasons)

    def test_loopback_request_and_shutdown(self):
        def call(capability, args):
            return host.request("test", capability, args)

        with patch.object(client, "_call", call):
            with client.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                try:
                    connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                    connection.request("POST", "/test", body=b"hello")
                    response = connection.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.read(), b"/test:hello")
                    connection.close()
                finally:
                    server.shutdown()
                    thread.join(5)
                    self.assertFalse(thread.is_alive())
        host.close_plugin("test")

    def test_rejects_non_loopback_and_other_plugins(self):
        with self.assertRaises(PermissionError):
            host.request("test", "server.open", {"host": "0.0.0.0", "port": 0})
        server = host.request("test", "server.open", {"host": "localhost", "port": 0})
        try:
            with self.assertRaises(PermissionError):
                host.request("other", "server.poll", {"id": server["id"]})
            with self.assertRaises(protocol.ProtocolError):
                protocol._validate_request_args("server.open", {"host": "0.0.0.0", "port": 0})
        finally:
            host.close_plugin("test")


if __name__ == "__main__":
    unittest.main()
