import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _native_stub import register

register(types.ModuleType("_extera"))
import _compat
import base_plugin
import isolated_compat
import isolation_protocol
import oxd_java
import profile_compat


class ProfileAndAccountTests(unittest.TestCase):
    def test_profile_hooks_reach_rendered_colors(self):
        _compat.install()
        plugin = base_plugin.BasePlugin()
        plugin._extera_attach("test")
        tokens = []
        seen = []

        def bind(param):
            seen.append(param.args[1])
            param.args[0].itemView.setValueTextColor(0xffcc0000)

        def colors(param):
            param.thisObject.setTextColor(0xff00cc00)

        try:
            tokens.append(plugin.hook_all_methods(
                profile_compat.ListAdapter, "onBindViewHolder", after=bind))
            tokens.append(plugin.hook_all_methods(
                profile_compat.TextDetailCell, "updateColors", after=colors))
            import extera_host
            result = extera_host._profile_row_style({"dialog": "123", "position": 3})
            self.assertEqual(seen, [3])
            self.assertEqual(result, {"text": "#ff00cc00", "value": "#ffcc0000"})
        finally:
            for token in tokens:
                token.unhook()

    def test_account_request_is_scoped_and_validated(self):
        raw = isolation_protocol.request(1, "client.account", {})
        response = isolation_protocol.dispatch_capability(
            raw, plugin_id="test", allowed_capabilities=("client.account",),
            log_callback=None, setting_get_callback=None, setting_set_callback=None,
            client_callback=lambda plugin: {"account": 0, "user_id": 123})
        self.assertEqual(isolation_protocol.decode_frame(response)["result"]["user_id"], 123)
        with self.assertRaises(isolation_protocol.ProtocolError):
            isolation_protocol.request(2, "client.account", {"account": 1})
        self.assertNotIn("client.account", isolation_protocol.BASE_CAPABILITIES)

    def test_isolated_sdk_reports_only_available_capabilities(self):
        class Transport:
            def call(self, capability, args):
                self.request = (capability, args)
                return {"account": 0, "user_id": 123}

        transport = Transport()
        with patch.object(isolated_compat, "_transport", transport):
            modules = isolated_compat._make_modules()
            config = modules["client_utils"].get_user_config()
            self.assertEqual(config.getClientUserId(), 123)
            self.assertEqual(transport.request, ("client.account", {}))
            caps = modules["sdk_capabilities"]
            self.assertTrue(caps.supports("messages.send"))
            self.assertFalse(caps.supports("qt.meta"))
            with self.assertRaises(RuntimeError):
                caps.require("qt.meta")


if __name__ == "__main__":
    unittest.main()
