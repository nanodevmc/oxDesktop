import os
import sys
import types
import unittest

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

native = types.ModuleType("_extera")
native.log = lambda message: None
native.plugins_changed = lambda: None
native.run_on_main = lambda callback, delay: callback()
native.settings_changed = lambda plugin_id: None
native.toast = lambda message: None
native.clear_ui_override = lambda plugin, target: None
native.chat_input_events = lambda enabled: None
native.views_update = lambda op: None
from _native_stub import register
native = register(native)

import base_plugin
import chat_input_compat as chat
import oxd_java


class ChatInputTests(unittest.TestCase):
    def setUp(self):
        self.hooks = []

    def tearDown(self):
        for hook in reversed(self.hooks):
            oxd_java.unhook_shim(hook_id=hook)
        chat._views.clear()
        chat._captions.clear()
        if hasattr(chat._state, "pending"):
            chat._state.pending.clear()

    def hook(self, cls, method, handler, priority=50):
        hook = oxd_java.hook_shim(cls, method, "test", handler, priority)
        self.assertIsNotNone(hook)
        self.hooks.append(hook)

    def event(self, method, phase, text=""):
        return chat.notify(dict(dialog_id=123, method=method, phase=phase, text=text))

    def test_text_changes_and_after_hooks_are_reversed(self):
        calls = []

        class Hook(base_plugin.MethodHook):
            def __init__(self, name):
                self.name = name

            def before_hooked_method(self, param):
                calls.append("before " + self.name)
                param.args[0] += self.name

            def after_hooked_method(self, param):
                calls.append("after " + self.name)

        self.hook(chat.ChatActivityEnterView, "setFieldText", Hook("A"), 70)
        self.hook(chat.ChatActivityEnterView, "setFieldText", Hook("B"), 50)
        self.assertEqual(self.event("setFieldText", "before", "text"),
                         {"skip": False, "text": "textAB"})
        self.event("setFieldText", "after")
        self.assertEqual(calls, ["before A", "before B", "after B", "after A"])

    def test_cancel_stops_later_hooks(self):
        calls = []

        class Cancel(base_plugin.MethodHook):
            def before_hooked_method(self, param):
                param.setResult(None)

            def after_hooked_method(self, param):
                calls.append("after")

        class Later(base_plugin.MethodHook):
            def before_hooked_method(self, param):
                calls.append("unexpected")

        self.hook(chat.ChatActivityEnterView, "sendMessage", Cancel(), 70)
        self.hook(chat.ChatActivityEnterView, "sendMessage", Later(), 50)
        self.assertTrue(self.event("sendMessage", "before")["skip"])
        self.event("sendMessage", "after")
        self.assertEqual(calls, ["after"])

    def test_caption_lifecycle_and_text(self):
        calls = []

        class Hook(base_plugin.MethodHook):
            def before_hooked_method(self, param):
                calls.append(type(param.thisObject).__name__)
                if param.args:
                    param.args[0] = "changed"

        self.hook(chat.PhotoViewerCaptionEnterView, "onCreate", Hook())
        self.hook(chat.PhotoViewerCaptionEnterView, "setFieldText", Hook())
        self.hook(chat.EditTextEmoji, "onDestroy", Hook())
        self.event("captionCreate", "before")
        self.event("captionCreate", "after")
        self.assertEqual(self.event("captionSetFieldText", "before", "original")["text"],
                         "changed")
        self.event("captionSetFieldText", "after")
        self.event("captionDestroy", "before")
        self.event("captionDestroy", "after")
        self.assertEqual(calls, ["PhotoViewerCaptionEnterView"] * 3)
        self.assertNotIn(123, chat._captions)

    def test_blocked_plugin_is_not_reported_as_enabled(self):
        import extera_host
        from types import SimpleNamespace
        from unittest.mock import patch

        record = SimpleNamespace(id="test")
<<<<<<< HEAD
        with patch.object(extera_host, "_blocked_reason", return_value="UNKNOWN_SOURCE"), \
=======
        with patch.object(
                extera_host,
                "_preflight_activation",
                return_value=("UNKNOWN_SOURCE", False, [], "digest")), \
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
                patch.object(extera_host, "_set_enabled_state") as set_enabled:
            extera_host._activate(record)
        set_enabled.assert_called_once_with("test", False)
        self.assertEqual(record.error, "UNKNOWN_SOURCE")

    def test_hint_hook_targets_the_edit_field(self):
        targets = []

        class Hook(base_plugin.MethodHook):
            def before_hooked_method(self, param):
                targets.append(type(param.thisObject))
                param.args[0] = "new hint"

        self.hook(chat.EditTextBoldCursor, "setHintText", Hook())
        self.assertEqual(self.event("setHintText", "before", "old")["text"], "new hint")
        self.event("setHintText", "after")
        self.assertEqual(targets, [chat.EditTextBoldCursor])


if __name__ == "__main__":
    unittest.main()
