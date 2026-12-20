import unittest
from unittest.mock import patch

from base_plugin import BasePlugin, IntentHookType
from extera_utils import lifecycle
import file_utils
import intents
from file_utils import FilesController
from intents import IntentsManager


class LifecycleCompatibilityTests(unittest.TestCase):
    def tearDown(self):
        lifecycle.stop("compat-test")
        file_utils._unregister_all_for_plugin("compat-test")
        intents._unhandle_all_for_plugin("compat-test")

    def test_cleanup_and_cancellation(self):
        plugin = BasePlugin()
        plugin._extera_attach("compat-test")
        events = []
        plugin.register_cleanup(lambda: events.append("first"))
        cancelled = plugin.register_cleanup(lambda: events.append("cancelled"))
        cancelled.cancel()
        cancelled.cancel()
        self.assertEqual(events, ["cancelled"])
        plugin._extera_cleanup_resources()
        self.assertTrue(plugin.stop_event.is_set())
        self.assertEqual(events, ["cancelled", "first"])
        plugin._extera_cleanup_resources()
        self.assertEqual(events, ["cancelled", "first"])

    def test_file_and_intent_registration(self):
        plugin = BasePlugin()
        plugin._extera_attach("compat-test")
        with patch("file_utils._resolve_caller_plugin_id", return_value="compat-test"), \
                patch("intents._current_plugin_id", return_value="compat-test"):
            secret = plugin.add_file_hook(FilesController.FileInfo("demo", lambda **kw: True))
            plugin.remove_file_hook("demo", secret)
            calls = []
            info = IntentsManager.HandlerInfo(lambda **kw: calls.append(kw) or True,
                                              scheme="tg", blacklist_flags=[2])
            handle = plugin.add_intent_hook(info, IntentHookType.BEFORE)
            self.assertFalse(IntentsManager.dispatch(True, {"scheme": "tg", "flags": 2}))
            self.assertTrue(IntentsManager.dispatch(True, {"scheme": "tg", "flags": 1}))
            self.assertEqual(len(calls), 1)
            plugin.remove_intent_hook(handle)
        plugin._extera_cleanup_resources()

    def test_scope_context_is_restored(self):
        with lifecycle.plugin_context("compat-test") as scope:
            self.assertIs(lifecycle.capture_scope(), scope)
            callback = lifecycle.bind(lambda: lifecycle.capture_scope())
        self.assertIs(callback(), scope)
        lifecycle.stop("compat-test")
        self.assertIsNone(callback())


if __name__ == "__main__":
    unittest.main()
