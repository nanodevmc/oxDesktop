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
    def test_failed_response_read_releases_connection(self):
        scope = threading.Event()
        response = unittest.mock.Mock(status=200)
        response.getheaders.return_value = []
        response.read.side_effect = OSError("network failed")
        connection = unittest.mock.Mock()
        connection.getresponse.return_value = response
        with patch.object(host, "_public_address", return_value="93.184.216.34"), \
                patch.object(host.http.client, "HTTPConnection", return_value=connection):
            opened = host.request("read-failure", "http.open", {
                "url": "http://example.org", "method": "GET", "headers": {}}, scope=scope)
            with self.assertRaisesRegex(OSError, "network failed"):
                host.request("read-failure", "http.read", {"id": opened["id"]}, scope=scope)
        connection.close.assert_called_once()
        response.close.assert_called_once()
        self.assertNotIn(("read-failure", scope, opened["id"]), host._connections)

    def test_slow_read_does_not_block_another_plugin(self):
        started = threading.Event()
        proceed = threading.Event()
        second_opened = threading.Event()
        first_scope, second_scope = threading.Event(), threading.Event()
        first_response = unittest.mock.Mock(status=200)
        first_response.getheaders.return_value = []
        second_response = unittest.mock.Mock(status=200)
        second_response.getheaders.return_value = []
        first, second = unittest.mock.Mock(), unittest.mock.Mock()
        first.getresponse.return_value, second.getresponse.return_value = first_response, second_response
        def slow_read(_size):
            started.set()
            if not proceed.wait(5):
                raise TimeoutError("test did not release read")
            return b"data"
        first_response.read.side_effect = slow_read
        args = {"url": "http://example.org", "method": "GET", "headers": {}}
        failures = []
        def open_second():
            try:
                host.request("second", "http.open", args, scope=second_scope)
                second_opened.set()
            except Exception as error:
                failures.append(error)
        with patch.object(host, "_public_address", return_value="93.184.216.34"), \
                patch.object(host.http.client, "HTTPConnection", side_effect=[first, second]):
            opened = host.request("first", "http.open", args, scope=first_scope)
            reader = threading.Thread(target=lambda: host.request(
                "first", "http.read", {"id": opened["id"]}, scope=first_scope))
            reader.start()
            opener = threading.Thread(target=open_second)
            try:
                self.assertTrue(started.wait(5))
                opener.start()
                self.assertTrue(second_opened.wait(2), "unrelated HTTP request was blocked")
            finally:
                proceed.set()
                reader.join(5)
                if opener.ident:
                    opener.join(5)
                host.close_plugin("first", scope=first_scope)
                host.close_plugin("second", scope=second_scope)
        self.assertFalse(reader.is_alive())
        self.assertFalse(opener.is_alive())
        self.assertFalse(failures)

    def test_stopped_plugin_cannot_register_inflight_response(self):
        started = threading.Event()
        proceed = threading.Event()
        scope = threading.Event()
        outcome = []

        class Response:
            status = 200
            closed = False
            def getheaders(self):
                return []
            def close(self):
                self.closed = True

        class Connection:
            def __init__(self):
                self.response = Response()
                self.closed = False
            def request(self, *args, **kwargs):
                pass
            def getresponse(self):
                started.set()
                if not proceed.wait(5):
                    raise TimeoutError("test did not release request")
                return self.response
            def close(self):
                self.closed = True

        connection = Connection()
        def open_request():
            try:
                host.request("inflight-test", "http.open", {
                    "url": "http://example.org", "method": "GET", "headers": {}}, scope=scope)
            except Exception as error:
                outcome.append(error)

        with patch.object(host, "_public_address", return_value="93.184.216.34"), \
                patch.object(host.http.client, "HTTPConnection", return_value=connection):
            thread = threading.Thread(target=open_request)
            thread.start()
            try:
                self.assertTrue(started.wait(5))
                host.close_plugin("inflight-test", scope=scope)
            finally:
                proceed.set()
                thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(outcome), 1)
        self.assertIsInstance(outcome[0], PermissionError)
        self.assertTrue(connection.response.closed)
        self.assertTrue(connection.closed)
        self.assertFalse(any(key[0] == "inflight-test" for key in host._connections))

    def test_closed_scope_cannot_open_or_close_new_worker_connections(self):
        old, new = threading.Event(), threading.Event()
        response = unittest.mock.Mock(status=200)
        response.getheaders.return_value = []
        connection = unittest.mock.Mock()
        connection.getresponse.return_value = response
        args = {"url": "http://example.org", "method": "GET", "headers": {}, "timeout": 2.5}
        with patch.object(host, "_public_address", return_value="93.184.216.34"), \
                patch.object(host.http.client, "HTTPConnection", return_value=connection) as create:
            try:
                opened = host.request("restart-test", "http.open", args, scope=new)
                create.assert_called_once_with("example.org", 80, timeout=2.5)
                host.close_plugin("restart-test", scope=old)
                self.assertIn(("restart-test", new, opened["id"]), host._connections)
                with self.assertRaises(PermissionError):
                    host.request("restart-test", "http.open", args, scope=old)
                self.assertEqual(create.call_count, 1)
                connection.close.assert_not_called()
            finally:
                host.close_plugin("restart-test", scope=new)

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
