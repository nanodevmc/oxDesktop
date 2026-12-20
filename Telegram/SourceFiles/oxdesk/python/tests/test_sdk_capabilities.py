from types import SimpleNamespace
import unittest
from unittest.mock import patch

import sdk_bindings
import sdk_capabilities as caps


class CapabilityTests(unittest.TestCase):
    def test_version_negotiation(self):
        native = {"messages.send": 2, "qt.meta": 1}
        self.assertTrue(caps.supports("messages.send", 1, native))
        self.assertTrue(caps.supports("messages.send", 2, native))
        self.assertFalse(caps.supports("messages.send", 3, native))
        for invalid in (0, -1, True, "1"):
            self.assertFalse(caps.supports("qt.meta", invalid, native))
        self.assertEqual(caps.missing({"qt.meta": 2, "other": 1}, native),
                         {"qt.meta": 2, "other": 1})

    def test_resolves_only_available_native_exports(self):
        send = object()
        native = SimpleNamespace(native_capabilities=lambda: {"messages.send": 1},
                                 send_message=send)
        with patch.dict("sys.modules", {"_extera": native}):
            self.assertIs(sdk_bindings.resolve("messages.send"), send)
            self.assertEqual(sdk_bindings.names(), ("messages.send",))
            with self.assertRaises(RuntimeError):
                sdk_bindings.resolve("qt.meta")
            with self.assertRaises(KeyError):
                sdk_bindings.resolve("unknown")

    def test_missing_native_module(self):
        with patch.dict("sys.modules", {"_extera": None}):
            self.assertEqual(caps.available(), {})


if __name__ == "__main__":
    unittest.main()
