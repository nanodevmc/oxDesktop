import os
import socket
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import isolated_http_host as host
import isolated_requests as client
import isolation_protocol as protocol


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/data")
            self.send_header("Set-Cookie", "sample=value; Path=/")
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.headers.get("Cookie", "missing").encode())

    def log_message(self, *args):
        pass


class HttpTests(unittest.TestCase):
    def test_requests_module_get_encodes_query_parameters(self):
        sent = []

        def call(capability, args):
            if capability == "http.close":
                return True
            sent.append(args)
            return {"id": "a" * 32, "status": 200, "headers": []}

        with patch.dict(sys.modules), patch.object(client, "_call", call):
            client.install(call)
            import requests
            response = requests.get("https://example.org/search?q=one",
                                    params={"tag": ["a b", "c"]})
            response.close()
        self.assertEqual(sent[0]["url"],
                         "https://example.org/search?q=one&tag=a+b&tag=c")

    def test_private_addresses_are_denied(self):
        with self.assertRaises(PermissionError):
            host._public_address("127.0.0.1", 80)

    def test_protocol_rejects_malformed_requests(self):
        with self.assertRaises(protocol.ProtocolError):
            protocol._validate_request_args("http.open", {
                "url": "https://example.org", "method": "POST", "headers": {}})
        with self.assertRaises(protocol.ProtocolError):
            protocol._validate_request_args("http.open", {
                "url": "https://example.org", "method": "GET",
                "headers": {"X": "a\r\nb"}})

    def test_redirect_cookies_and_stream(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        connect = socket.create_connection
        try:
            with patch.object(host, "_public_address", return_value="127.0.0.1"), \
                    patch.object(host.socket, "create_connection",
                                 side_effect=lambda _addr, timeout, source_address=None:
                                 connect(("127.0.0.1", server.server_port), timeout,
                                         source_address)), \
                    patch.object(client, "_call", side_effect=lambda cap, args:
                                 host.request("test", cap, args)):
                # The test server uses an ephemeral port.
                with patch.object(host, "urlsplit", side_effect=lambda url:
                                  _test_urlsplit(url, server.server_port)):
                    url = "http://localhost:%d/redirect" % server.server_port
                    response = client.Session().request("GET", url, stream=True)
                    self.assertEqual(b"".join(response.iter_content()), b"sample=value")
        finally:
            host.close_plugin("test")
            server.shutdown()
            server.server_close()
            thread.join()

    def test_redirect_does_not_forward_session_credentials(self):
        sent = []

        def call(capability, args):
            if capability == "http.close":
                return True
            sent.append(args["headers"])
            headers = [["Location", "https://other.example/path"]] if len(sent) == 1 else []
            return {"id": "a" * 32, "status": 302 if headers else 200,
                    "headers": headers}

        session = client.Session()
        session.headers.update({"Authorization": "secret", "Cookie": "secret"})
        with patch.object(client, "_call", side_effect=call):
            response = session.request("GET", "https://first.example/path")
            response.close()
        self.assertIn("authorization", sent[0])
        self.assertNotIn("authorization", sent[1])
        self.assertNotIn("cookie", sent[1])


def _test_urlsplit(url, port):
    from urllib.parse import urlsplit
    result = urlsplit(url)
    if result.port != port:
        raise ValueError("Unexpected test port")
    return result._replace(netloc="localhost:80")


if __name__ == "__main__":
    unittest.main()
