import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import isolation_protocol as protocol


class HttpTimeoutTests(unittest.TestCase):
    def test_timeout_is_bounded_and_numeric(self):
        args = {"url": "https://example.org", "method": "GET", "headers": {}}
        protocol._validate_request_args("http.open", args)
        for value in (0.1, 1, 15):
            protocol._validate_request_args("http.open", {**args, "timeout": value})
        for value in (True, None, 0, 0.09, 16, float("nan"), float("inf"), "1"):
            with self.subTest(value=value), self.assertRaises(protocol.ProtocolError):
                protocol._validate_request_args("http.open", {**args, "timeout": value})


if __name__ == "__main__":
    unittest.main()
