import os
import sys
import types
import unittest
from unittest.mock import patch

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

from _native_stub import register
register(types.ModuleType("_extera"))

import android_webkit
import extera_host
import isolated_compat
import isolated_ui
import isolation_classifier
import oxd_java


class WebkitTests(unittest.TestCase):
    def test_cookie_scope_and_persistence(self):
        manager = android_webkit.CookieManager("test")
        storage = {}
        def persist(value=None, write=False):
            if write:
                storage["cookies"] = value
            return storage.get("cookies")
        with patch.object(manager, "_storage", side_effect=persist):
            manager.setCookie("https://example.com/a/page", "token=abc; Path=/a; Secure; Max-Age=3600")
            self.assertEqual(manager.getCookie("https://example.com/a/test"), "token=abc")
            self.assertIsNone(manager.getCookie("http://example.com/a/test"))
            self.assertIsNone(manager.getCookie("https://other.example.com/a/test"))
            self.assertIsNone(manager.getCookie("https://example.com/ab"))
            manager.setCookie("https://example.com/", "bad=x; Domain=other.com")
            manager.flush()
        restored = android_webkit.CookieManager("test")
        with patch.object(restored, "_storage", side_effect=persist):
            self.assertEqual(restored.getCookie("https://example.com/a"), "token=abc")
            restored.removeAllCookies()
            self.assertIsNone(restored.getCookie("https://example.com/a"))

    def test_accept_and_callback(self):
        manager = android_webkit.CookieManager()
        results = []
        manager.setAcceptCookie(False)
        manager.setCookie("https://example.com", "x=y", results.append)
        self.assertEqual(results, [False])
        self.assertIsNone(manager.getCookie("https://example.com"))

    def test_compatibility_exports(self):
        source = """
from base_plugin import BasePlugin
from android.webkit import CookieManager
from org.telegram.ui.Components import ScaleStateListAnimator
class Plugin(BasePlugin):
    pass
"""
        self.assertTrue(isolation_classifier.check(source)[0])
        modules = isolated_ui.modules({"java": types.SimpleNamespace(jclass=lambda name: None),
                                       "hook_utils": types.SimpleNamespace()})
        self.assertIs(modules["android.webkit"].CookieManager, android_webkit.CookieManager)
        self.assertIs(modules["java"].jclass("org.telegram.ui.Components.ScaleStateListAnimator"),
                      android_webkit.ScaleStateListAnimator)


class MessageTextTests(unittest.TestCase):
    def test_normal_and_isolated_updates_preserve_text(self):
        for text in ("https://1221.ds.com", "msg: literal\nвторая строка", ""):
            data = {"id": 1, "dialog_id": 123, "sender_id": 123, "text": text}
            update = extera_host._wrap_update("updateNewMessage", data)
            self.assertEqual(update.message.message, text)
            self.assertEqual(oxd_java.message_object(data).messageText, text)
            seen = []
            with patch.object(isolated_compat, "_instance",
                              types.SimpleNamespace(on_update_hook=lambda n, a, u: seen.append(u.message.message))), \
                    patch.dict(isolated_compat._hooks, {"updates": True}), \
                    patch.object(isolated_compat._message_hooks, "incoming"):
                isolated_compat._on_update({"name": "updateNewMessage", "message": data})
            self.assertEqual(seen, [text])


if __name__ == "__main__":
    unittest.main()
