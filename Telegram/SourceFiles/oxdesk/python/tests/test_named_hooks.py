from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
native = types.ModuleType("_extera")
native.log = lambda *args: None
native.chat_input_events = lambda *args: None
native.saved_tag_name = lambda kind, value: "Original"
native.rename_saved_tag = lambda *args: None
from _native_stub import register
native = register(native)

import _compat
import base_plugin
import isolated_compat


class NamedHookTests(unittest.TestCase):
    def test_unsupported_hook_is_reported_once_per_target(self):
        plugin = base_plugin.BasePlugin()
        self.assertTrue(plugin._oxd_note_hook("Example.first"))
        self.assertFalse(plugin._oxd_note_hook("Example.first"))
        self.assertTrue(plugin._oxd_note_hook("Example.second"))

    def test_isolated_named_hooks_wrap_tag_operations(self):
        plugin = isolated_compat.BasePlugin()
        seen = []
        token = plugin.hook_method(
            "getSavedTagName", after=lambda param: param.setResult("Override"))
        rename = plugin.hook_method(
            "MessagesController.renameSavedReactionTag",
            before=lambda param: seen.append(param.args[:]))

        class Transport:
            def call(self, capability, args):
                seen.append((capability, args))
                return "Original" if capability == "tags.get" else None

        previous = isolated_compat._transport
        isolated_compat._transport = Transport()
        try:
            controller = isolated_compat.SavedTagsController()
            self.assertEqual(controller.getSavedTagName("a"), "Override")
            controller.renameSavedReactionTag("a", "Name")
            self.assertEqual(seen, [
                ("tags.get", {"kind": "emoji", "value": "a"}),
                ["a", "Name"],
                ("tags.rename", {"kind": "emoji", "value": "a", "title": "Name"}),
            ])
        finally:
            token.unhook()
            rename.unhook()
            isolated_compat._transport = previous

    def test_in_process_named_hooks_wrap_shim(self):
        _compat.install()
        plugin = base_plugin.BasePlugin()
        plugin._extera_attach("test")
        import tgnet_bridge

        token = plugin.hook_method(
            "getSavedTagName", after=lambda param: param.setResult("Override"))
        try:
            self.assertEqual(tgnet_bridge.MessagesController.getInstance().getSavedTagName("a"),
                             "Override")
        finally:
            token.unhook()

    def test_missing_and_ambiguous_names_fail(self):
        plugin = isolated_compat.BasePlugin()
        with self.assertRaises(LookupError):
            plugin.hook_method("notARealMethod", before=lambda param: None)
        with self.assertRaises(LookupError):
            plugin.hook_method("onResume", before=lambda param: None)

    def test_native_rename_uses_registered_hook(self):
        _compat.install()
        import extera_host

        plugin = base_plugin.BasePlugin()
        plugin._extera_attach("test")
        seen = []

        def before(param):
            seen.append(str(param.args[0]))
            param.args[1] = "Changed"

        token = plugin.hook_method("renameSavedReactionTag", before=before)
        try:
            with patch.object(native, "rename_saved_tag") as rename:
                self.assertTrue(extera_host._saved_tag_rename(
                    {"kind": "emoji", "value": "a", "title": "Original"}))
                rename.assert_called_once_with("emoji", "a", "Changed")
            self.assertEqual(len(seen), 1)
        finally:
            token.unhook()

    def test_native_saved_tag_name_uses_registered_hook(self):
        _compat.install()
        import extera_host

        plugin = base_plugin.BasePlugin()
        plugin._extera_attach("test")
        token = plugin.hook_method(
            "getSavedTagName", after=lambda param: param.setResult("Override"))
        try:
            self.assertEqual(extera_host._saved_tag_name({
                "kind": "emoji", "value": "a", "title": "Original",
            }), "Override")
        finally:
            token.unhook()

    def test_isolated_saved_tag_name_event(self):
        plugin = isolated_compat.BasePlugin()
        token = plugin.hook_method(
            "getSavedTagName", after=lambda param: param.setResult("Override"))
        try:
            self.assertTrue(isolated_compat.hooks()["tag_names"])
            self.assertEqual(isolated_compat.handle("saved_tag_name", {
                "kind": "custom", "value": "123", "title": "Original",
            }), "Override")
        finally:
            token.unhook()

    def test_isolated_native_rename_event(self):
        plugin = isolated_compat.BasePlugin()
        token = plugin.hook_method(
            "renameSavedReactionTag", before=lambda p: p.args.__setitem__(1, "Changed"))
        try:
            self.assertTrue(isolated_compat.hooks()["tags"])
            self.assertEqual(isolated_compat.handle("saved_tag_rename", {
                "kind": "custom", "value": "123", "title": "Original",
            }), {"kind": "custom", "value": "123", "title": "Changed"})
        finally:
            token.unhook()
        self.assertFalse(isolated_compat.hooks()["tags"])


if __name__ == "__main__":
    unittest.main()
