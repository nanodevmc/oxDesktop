import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _native_stub import register

register(types.ModuleType("_extera"))
import isolated_input_hooks
import oxd_java
import tgnet_bridge


class PluginCompatibilityTests(unittest.TestCase):
    def test_java_locale_languages_match_in_both_runtimes(self):
        codes = oxd_java.Locale.getISOLanguages()
        self.assertEqual(codes, isolated_input_hooks._JavaLocale.getISOLanguages())
        self.assertEqual(len(codes), len(set(codes)))
        self.assertTrue({"ru", "en", "de", "zh"}.issubset(codes))
        self.assertTrue(all(len(code) == 2 for code in codes))
        codes.clear()
        self.assertTrue(oxd_java.Locale.getISOLanguages())

    def test_user_or_chat_uses_dialog_sign(self):
        controller = tgnet_bridge.MessagesController.getInstance(0)
        with patch.object(tgnet_bridge, "get_user", return_value="user") as user, \
                patch.object(tgnet_bridge, "get_chat", return_value="chat") as chat:
            self.assertEqual(controller.getUserOrChat(42), "user")
            self.assertEqual(controller.getUserOrChat(-42), "chat")
            self.assertIsNone(controller.getUserOrChat(0))
            user.assert_called_once_with(42)
            chat.assert_called_once_with(-42)

    def test_chat_lookup_accepts_bare_channel_id(self):
        def info(dialog):
            return {"type": "channel", "bare_id": 42, "name": "Channel"} if dialog == -1000000000042 else {}
        with patch.object(tgnet_bridge, "peer_info", side_effect=info):
            chat = tgnet_bridge.MessagesStorage.getInstance(0).getChatSync(42)
            self.assertEqual(chat.id, 42)
            self.assertEqual(chat.title, "Channel")


if __name__ == "__main__":
    unittest.main()
