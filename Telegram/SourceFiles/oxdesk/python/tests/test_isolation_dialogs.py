import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import isolated_tgnet as tg


class NativeDialogs:
    def dialog_ids(self):
        return json.dumps([{"id": "1"}, {"id": "-2"}, {"id": "1"},
                           {"id": "-1000000000003"}, {"id": "bad"}])

    def peer_info(self, peer):
        kind = {1: "user", -2: "chat", -1000000000003: "channel"}[peer]
        return json.dumps({"type": kind, "name": "Name" * 50,
                           "phone": "private", "access_hash": "secret"})


class DialogIsolationTests(unittest.TestCase):
    def test_pagination_and_public_fields_only(self):
        first = tg._dialog_page(NativeDialogs(), 0, 2)
        self.assertEqual(first["next_offset"], 2)
        self.assertEqual([x["id"] for x in first["items"]], [1, -2])
        self.assertEqual(set(first["items"][0]), {"id", "name", "type"})
        self.assertEqual(len(first["items"][0]["name"]), 128)
        second = tg._dialog_page(NativeDialogs(), 2, 2)
        self.assertEqual(second["items"][0]["type"], "channel")
        self.assertIsNone(second["next_offset"])

    def test_invalid_page_rejected_before_broker_call(self):
        call = unittest.mock.Mock()
        compat = types.SimpleNamespace(_call=call)
        with patch.dict(sys.modules, {"isolated_compat": compat}):
            for offset, limit in ((True, 1), (-1, 2), (0, 0), (0, 51), ("0", 1)):
                with self.assertRaises(ValueError):
                    tg.list_dialogs(offset, limit)
            call.assert_not_called()
            tg.list_dialogs(3, 10)
            call.assert_called_once_with("dialogs.list", {"offset": 3, "limit": 10})

    def test_host_schedules_native_read_and_rejects_extra_fields(self):
        native = NativeDialogs()
        native.run_on_main = unittest.mock.Mock(side_effect=lambda fn, delay: fn())
        with patch.dict(sys.modules, {"_extera": native}):
            result = tg.dialogs_request("plugin", {"offset": 0, "limit": 1})
            self.assertEqual(result["items"][0]["type"], "user")
            native.run_on_main.assert_called_once()
            with self.assertRaises(ValueError):
                tg.dialogs_request("plugin", {"offset": 0, "limit": 1, "phone": True})

    def test_host_errors_are_redacted(self):
        native = types.SimpleNamespace(
            run_on_main=lambda fn, delay: fn(),
            dialog_ids=lambda: (_ for _ in ()).throw(RuntimeError("private path")))
        with patch.dict(sys.modules, {"_extera": native}):
            with self.assertRaisesRegex(RuntimeError, "^Dialog list is unavailable$"):
                tg.dialogs_request("plugin", {"offset": 0, "limit": 1})

    def test_public_peer_excludes_private_fields_and_checks_type(self):
        native = NativeDialogs()
        self.assertEqual(set(tg._public_peer(native, "users.get", 1)), {"id", "type", "name"})
        self.assertEqual(tg._public_peer(native, "chats.get", -2)["type"], "chat")
        with self.assertRaises(ValueError):
            tg._public_peer(native, "users.get", -2)

    def test_peer_protocol_rejects_invalid_ids(self):
        import isolation_protocol as protocol
        for value in (True, 0, 2**64, "1"):
            with self.assertRaises(protocol.ProtocolError):
                protocol._validate_request_args("users.get", {"id": value})
        protocol._validate_request_args("chats.get", {"id": -2})


if __name__ == "__main__":
    unittest.main()
