import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

import isolated_compat as compat
import isolated_input_hooks as inputs
import isolated_plugin_worker as worker


class WorkerHookTests(unittest.TestCase):
    def test_request_registration_is_bounded_and_removable(self):
        with patch.dict(compat._request_hooks, {}, clear=True):
            plugin = compat.BasePlugin()
            plugin.add_hook("messages.getHistory", True, 12)
            self.assertEqual(compat.hooks()["requests"],
                             [["messages.getHistory", True, 12]])
            for name in ("", "*", "x" * 129, "messages/get"):
                with self.assertRaises(ValueError):
                    plugin.add_hook(name)
            with self.assertRaises(ValueError):
                plugin.add_hook("valid", priority=1001)
            plugin.remove_hook("messages.getHistory")
            self.assertEqual(compat.hooks()["requests"], [])

    def test_observers_do_not_return_plugin_mutations(self):
        class Plugin(compat.BasePlugin):
            def pre_request_hook(self, name, account, request):
                request["changed"] = True
                return compat.HookResult.cancel()

            def post_request_hook(self, name, account, response, error):
                self.seen = (name, account, response, error)

        plugin = Plugin()
        with patch.object(compat, "_instance", plugin), patch.dict(
                compat._hooks, {"pre_request": True, "post_request": True}):
            self.assertIsNone(compat.handle("pre_request", {
                "name": "messages.getHistory", "account": 0, "request": {}}))
            self.assertIsNone(compat.handle("post_request", {
                "name": "messages.getHistory", "account": 0, "response": {}, "error": None}))
            self.assertEqual(plugin.seen, ("messages.getHistory", 0, {}, None))

    def test_legacy_signature_does_not_retry_callback_errors(self):
        calls = []
        def callback(updates):
            calls.append(updates)
            raise TypeError("plugin failure")
        with self.assertRaisesRegex(TypeError, "plugin failure"):
            compat._invoke_legacy(callback, ("updates", 0, [1]))
        self.assertEqual(calls, [[1]])

    def test_input_call_identity_and_stop(self):
        hooks = inputs.InputHooks()
        hooks.add(inputs.InputClass("ChatActivity").getMethod("onResume"), lambda p: None)
        data = {"dialog_id": 1, "method": "chatResume", "phase": "before", "call_id": 7}
        self.assertIn("skip", hooks.handle(data))
        self.assertEqual(hooks.handle(data), {})
        self.assertEqual(hooks.handle(dict(data, call_id=True)), {})
        hooks.clear()
        self.assertEqual(hooks.handle(dict(data, phase="after")), {})
        self.assertEqual(hooks.advertised(), [])


class StagedPluginTests(unittest.TestCase):
    def test_manifest_loads_relative_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "plugin_tree" / "sub").mkdir(parents=True)
            (root / "plugin_tree" / "sub" / "__init__.py").write_text("", encoding="utf-8")
            (root / "plugin_tree" / "sub" / "helper.py").write_text("value = 42", encoding="utf-8")
            (root / "plugin_tree" / "sub" / "main.py").write_text(
                "from .helper import value\ndef on_start(api): api.append(value)\n", encoding="utf-8")
            (root / "entry.json").write_text(json.dumps({"entry": "sub/main.py", "packages": False}), encoding="utf-8")
            original_path = sys.path[:]
            try:
                with patch.object(worker.sys, "platform", "win32"), patch.object(
                        worker, "PLUGIN_ENTRY", str(root / "plugin.py")), patch.object(
                        worker, "PLUGIN_MODULE", "oxd_isolated_plugin"):
                    worker._prepare_plugin_entry()
                    result = []
                    worker._load_plugin(result)
                    self.assertEqual(result, [42])
            finally:
                sys.path[:] = original_path
                for name in list(sys.modules):
                    if name.startswith("oxd_isolated_tree") or name == "oxd_isolated_plugin":
                        sys.modules.pop(name, None)

    def test_manifest_rejects_traversal_and_duplicate_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for raw in ('{"entry":"../main.py","packages":false}',
                        '{"entry":"main.py","entry":"other.py","packages":false}',
                        '{"entry":"C:/main.py","packages":false}',
                        '{"entry":"main.py","packages":1}'):
                (root / "entry.json").write_text(raw, encoding="utf-8")
                with patch.object(worker.sys, "platform", "win32"), patch.object(
                        worker, "PLUGIN_ENTRY", str(root / "plugin.py")):
                    with self.assertRaises(PermissionError):
                        worker._prepare_plugin_entry()


if __name__ == "__main__":
    unittest.main()
