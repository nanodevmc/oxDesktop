import json
import os
import subprocess
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

native = types.ModuleType("_extera")
native.log = lambda message: None
native.chat_input_events = lambda enabled: None
native.chat_input = lambda *args: None
native.run_on_main = lambda callback, delay: callback()
native.plugins_changed = lambda: None
from _native_stub import register
native = register(native)

import chat_input_compat as chat
import extera_host
import isolated_input_hooks as bridge
import isolation_classifier
import isolation_launcher
import isolation_protocol


class InputBridgeTests(unittest.TestCase):
    def tearDown(self):
        if hasattr(chat._state, "worker_pending"):
            del chat._state.worker_pending

    def test_reflection_and_classifier_restrict_targets(self):
        source = """
from base_plugin import BasePlugin, MethodHook
from java import jclass
from org.telegram.ui import ChatActivity
class Plugin(BasePlugin):
    def on_plugin_load(self):
        self.hook_method(jclass("org.telegram.ui.ChatActivity").getMethod("onResume"), MethodHook())
"""
        self.assertEqual(isolation_classifier.check(source), (True, []))
        self.assertFalse(isolation_classifier.check(source + "\nimport subprocess")[0])
        owner = bridge.InputClass("org.telegram.ui.ChatActivity")
        self.assertEqual(owner.getName(), "org.telegram.ui.ChatActivity")
        self.assertEqual(owner.getMethod("onResume").getDeclaringClass(), owner)
        with self.assertRaises(LookupError):
            owner.getMethod("getAuthKey")
        with self.assertRaises(LookupError):
            bridge.InputClass("java.lang.Runtime")
        self.assertFalse(bridge.valid_hooks([["ChatActivity", "getAuthKey"]]))
        self.assertFalse(bridge.valid_hooks([["ChatActivity", "onResume"]] * 33))

    def test_before_after_actions_and_cancel(self):
        seen = []

        class Hook:
            def before_hooked_method(self, param):
                seen.append(param.thisObject.getDialogId())
                param.args[0] += "!"
                param.thisObject.getEditField().setHintText("hint")
                param.setResult(None)

            def after_hooked_method(self, param):
                seen.append(param.args[0])
                param.thisObject.requestFocus()

        hooks = bridge.InputHooks()
        token = hooks.add(bridge.InputClass("ChatActivityEnterView").getMethod("setFieldText"), Hook())
        data = {"dialog_id": 42, "method": "setFieldText", "phase": "before",
                "text": "hello", "field_text": "old", "call_id": 1}
        self.assertEqual(hooks.handle(data), {
            "skip": True, "text": "hello!", "actions": [["hint", "hint"]]})
        self.assertEqual(hooks.handle(dict(data, phase="after")), {"actions": [["focus", ""]]})
        self.assertEqual(seen, [42, "hello!"])
        token.unhook()
        self.assertEqual(hooks.advertised(), [])
        token = hooks.add(bridge.InputClass("ChatActivity").getMethod("onPause"), Hook())
        bridge.InputTokenList([token], hooks).unhook()
        self.assertEqual(hooks.advertised(), [])

    def test_chat_lifecycle_exposes_only_scoped_input(self):
        class Hook:
            def before_hooked_method(self, param):
                self.dialog = param.thisObject.getDialogId()
                param.thisObject.getChatActivityEnterView().getEditField().setHintText("ready")

        hook = Hook()
        hooks = bridge.InputHooks()
        hooks.add(bridge.InputClass("ChatActivity").getMethod("onResume"), hook)
        result = hooks.handle({"dialog_id": 55, "method": "chatResume",
                               "phase": "before", "call_id": 3})
        self.assertEqual(hook.dialog, 55)
        self.assertEqual(result["actions"], [["hint", "ready"]])
        self.assertEqual(hooks.handle({"dialog_id": 55, "method": "chatResume",
                                       "phase": "after", "call_id": 4}), {})
        hooks.handle({"dialog_id": 55, "method": "chatResume", "phase": "after", "call_id": 3})

    def test_caption_is_read_only(self):
        class Hook:
            def before_hooked_method(self, param):
                with self_test.assertRaises(PermissionError):
                    param.thisObject.setText("changed")

        self_test = self
        hooks = bridge.InputHooks()
        hooks.add(bridge.InputClass("PhotoViewerCaptionEnterView").getMethod("setFieldText"), Hook())
        result = hooks.handle({"dialog_id": 7, "method": "captionSetFieldText",
                               "phase": "before", "text": "caption", "call_id": 2})
        self.assertEqual(result["text"], "caption")
        self.assertEqual(result["actions"], [])

    def test_host_round_trip_and_action_validation(self):
        class Hook:
            def before_hooked_method(self, param):
                param.args[0] = "changed"
                param.thisObject.setHintText("hint")

            def after_hooked_method(self, param):
                param.thisObject.requestFocus()

        hooks = bridge.InputHooks()
        hooks.add(bridge.InputClass("ChatActivityEnterView").getMethod("setFieldText"), Hook())

        class Worker:
            hooks = {}

            def call_event(self, name, data, timeout):
                return True, hooks.handle(data)

        hooks_advertised = hooks.advertised()
        Worker.hooks = {"input": hooks_advertised}
        record = types.SimpleNamespace(worker_mode="compat", worker=Worker(), worker_stop=None)
        with (patch.object(extera_host, "_records", {"test": record}),
              patch.object(chat._extera, "chat_input", create=True) as action):
            result = chat._worker_notify({"dialog_id": 42, "method": "setFieldText",
                                          "phase": "before", "text": "original"})
            self.assertEqual(result, {"skip": False, "text": "changed"} if "skip" in result
                             else {"text": "changed"})
            chat._worker_notify({"dialog_id": 42, "method": "setFieldText", "phase": "after"})
            chat._worker_actions(42, "sendMessage", {"actions": [
                ["send", ""], ["set_text", "x" * 4097], ["focus", ""], ["hint", 123]]})
            self.assertEqual(action.call_args_list, [
                unittest.mock.call(42, "hint", "hint"),
                unittest.mock.call(42, "focus", ""),
                unittest.mock.call(42, "focus", "")])

    def test_worker_advertisement_and_oversized_event(self):
        worker = isolation_launcher.WorkerProcess.__new__(isolation_launcher.WorkerProcess)
        worker._compat = True
        worker.hooks_changed = None
        worker.hooks = {}
        frame = {"version": isolation_protocol.PROTOCOL_VERSION, "kind": "idle",
                 "hooks": {"send": False, "updates": False, "settings": False,
                           "input": [["ChatActivity", "onResume"]]}}
        self.assertTrue(worker._accept_idle(frame))
        frame["hooks"].update(tags=True, tag_names=True)
        self.assertTrue(worker._accept_idle(frame))
        self.assertTrue(worker.hooks["tag_names"])
        frame["hooks"]["tag_names"] = 1
        self.assertFalse(worker._accept_idle(frame))
        frame["hooks"]["tag_names"] = True
        frame["hooks"]["input"] = [["ChatActivity", "getAuthKey"]]
        self.assertFalse(worker._accept_idle(frame))
        worker._compat, worker._closed = True, False
        self.assertIsNone(worker.post_event("input_hook", {"text": "x" * 100000}))

    def test_plugin_import_and_dispatch_in_separate_interpreter(self):
        plugin = """
from base_plugin import BasePlugin, MethodHook
from java import jclass
from org.telegram.ui.Components import ChatActivityEnterView
class Hook(MethodHook):
    def before_hooked_method(self, param):
        param.args[0] += "!"
class Plugin(BasePlugin):
    def on_plugin_load(self):
        cls = jclass("org.telegram.ui.Components.ChatActivityEnterView")
        self.hook_method(cls.getDeclaredMethod("setFieldText"), Hook())
"""
        script = """
import json, sys
sys.path.insert(0, sys.argv[1])
import isolated_compat as compat
compat.load(sys.argv[2], "synthetic", object())
data = {"dialog_id": 1, "method": "setFieldText", "phase": "before",
        "call_id": 1, "text": "hello"}
print(json.dumps([compat.hooks()["input"], compat.handle("input_hook", data)]))
compat.handle("input_hook", dict(data, phase="after"))
compat.unload()
"""
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "synthetic.plugin")
            with open(path, "w", encoding="utf-8") as file:
                file.write(plugin)
            result = subprocess.run([sys.executable, "-c", script, PARENT, path],
                                    capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        advertised, response = json.loads(result.stdout)
        self.assertEqual(advertised, [["ChatActivityEnterView", "setFieldText"]])
        self.assertEqual(response["text"], "hello!")


if __name__ == "__main__":
    unittest.main()
