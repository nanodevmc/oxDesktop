import http.client
import os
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
