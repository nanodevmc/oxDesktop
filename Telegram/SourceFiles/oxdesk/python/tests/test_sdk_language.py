import os
import sys
import types
import unittest

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

from _native_stub import register
native = register(types.ModuleType("_extera"))
native.log = lambda message: None

import extera_host
import isolated_input_hooks
import isolated_plugin_worker
import isolation_launcher
import isolation_protocol
import oxd_i18n
import oxd_java


class SdkLanguageTests(unittest.TestCase):
    def tearDown(self):
        oxd_java.set_language("en")
        isolated_input_hooks.set_language(None)

    def test_worker_message_follows_client_language(self):
        for detail in (
                "plugin worker did not become ready",
                "plugin worker did not become ready after 60.0 seconds (process still running)"):
            error = "Isolated plugin worker failed: " + detail
            oxd_java.set_language("ru-RU")
            russian = extera_host._localized_worker_error(error)
            self.assertEqual(russian, oxd_i18n.tr("ox_py_worker_timeout", "ru"))
            oxd_java.set_language("en")
            self.assertNotEqual(russian, extera_host._localized_worker_error(error))

    def test_stored_message_follows_language_changes(self):
        oxd_java.set_language("en")
        message = extera_host._text("ox_py_worker_still_stopping")
        oxd_java.set_language("ru")
        self.assertEqual(extera_host._localized_worker_error(message),
                         oxd_i18n.tr("ox_py_worker_still_stopping", "ru"))

    def test_worker_receives_selected_language(self):
        oxd_java.set_language("ru")
        frame = isolation_protocol.decode_frame(
            isolation_launcher._init_frame("test", [], "compat"))
        self.assertEqual(frame["language"], "ru")
        isolated_plugin_worker._validate_init(frame)
        isolated_input_hooks.set_language(frame["language"])
        self.assertEqual(isolated_input_hooks._JavaLocale.getDefault().getLanguage(), "ru")
        frame["language"] = "../invalid"
        with self.assertRaises(isolation_protocol.ProtocolError):
            isolated_plugin_worker._validate_init(frame)

    def test_every_language_has_worker_messages(self):
        for code in oxd_i18n.languages():
            for key in ("ox_py_worker_timeout", "ox_py_worker_failed",
                        "ox_py_worker_cleanup_failed"):
                self.assertIn(key, oxd_i18n._TABLES[code])


if __name__ == "__main__":
    unittest.main()
