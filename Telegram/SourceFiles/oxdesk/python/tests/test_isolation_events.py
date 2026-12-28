import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import isolation_events
import isolation_protocol as protocol


class ObservationTests(unittest.TestCase):
    def test_snapshot_drops_secrets_and_limits_content(self):
        result = isolation_events.snapshot({
            "id": 42, "text": "a" * 3000, "access_hash": 123,
            "nested": {"phone": "private"}, "updates": [{"message": "hello", "token": "secret"}],
        })
        self.assertEqual(result["id"], 42)
        self.assertEqual(len(result["text"]), 1024)
        self.assertNotIn("access_hash", result)
        self.assertEqual(result["updates"], [{"message": "hello"}])
        self.assertIsNone(isolation_events.snapshot(["a" * 1024] * 32))

    def test_observation_event_schema(self):
        data = {"name": "TL_messages_getHistory", "account": 0, "request": {"id": 1}}
        frame = protocol.decode_frame(protocol.event(1, "pre_request", data))
        self.assertEqual(protocol.validate_event(frame)["data"], data)
        for invalid in ({**data, "extra": 1}, {**data, "account": True},
                        {**data, "request": "x" * 13000}):
            with self.assertRaises(protocol.ProtocolError):
                protocol.validate_event({**frame, "data": invalid})

    def test_message_operations_require_exact_bounded_references(self):
        protocol._validate_request_args("messages.get", {"peer": -2, "id": 5})
        protocol._validate_request_args("messages.edit", {"peer": 1, "id": 5, "text": "Hi"})
        for args in ({"peer": 1, "id": True}, {"peer": 0, "id": 1},
                     {"peer": 1, "id": 1, "extra": 0}):
            with self.assertRaises(protocol.ProtocolError):
                protocol._validate_request_args("messages.delete", args)
        with self.assertRaises(protocol.ProtocolError):
            protocol._validate_request_args("messages.edit", {"peer": 1, "id": 2, "text": ""})


if __name__ == "__main__":
    unittest.main()
