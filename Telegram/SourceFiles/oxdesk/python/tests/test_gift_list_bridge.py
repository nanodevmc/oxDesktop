import base64
from pathlib import Path
import sys
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _native_stub import register

register(types.ModuleType("_extera"))
import _compat
import base_plugin
import oxd_gifts
import tl_runtime


class GiftListBridgeTests(unittest.TestCase):
    def setUp(self):
        _compat.install()
        self.plugin = base_plugin.BasePlugin()
        self.plugin._extera_attach("test")
        self.tokens = []

    def tearDown(self):
        for token in self.tokens:
            token.unhook()

    def payload(self):
        rpc = tl_runtime.TLRPC
        data = rpc.TL_payments_savedStarGifts(count=0, gifts=[], chats=[], users=[])
        return base64.b64encode(tl_runtime.serialize(data)).decode("ascii")

    def test_list_hook_changes_native_payload(self):
        rpc = tl_runtime.TLRPC
        gift = rpc.TL_savedStarGift(date=10, saved_id=42, flags=(1 << 11),
            gift=rpc.TL_starGift(id=1, sticker=rpc.TL_documentEmpty(id=2),
                                stars=3, convert_stars=4))

        def after(param):
            param.thisObject.gifts.add(0, gift)
            param.thisObject.totalCount += 1

        self.tokens.append(self.plugin.hook_all_methods(
            oxd_gifts.StarsController.GiftsList, "load", after=after))
        result = oxd_gifts.transform(123, self.payload())
        data = tl_runtime.deserialize(base64.b64decode(result))
        self.assertEqual(data.count, 1)
        self.assertEqual(data.gifts[0].saved_id, 42)

    def test_no_hook_preserves_payload(self):
        encoded = self.payload()
        self.assertEqual(oxd_gifts.transform(123, encoded), encoded)

    def test_user_full_hook_reaches_native_payload(self):
        rpc = tl_runtime.TLRPC
        full = rpc.TL_userFull(id=123, settings=rpc.TL_peerSettings(),
            notify_settings=rpc.TL_peerNotifySettings(), common_chats_count=0)
        data = rpc.TL_users_userFull(full_user=full, chats=[], users=[])
        encoded = base64.b64encode(tl_runtime.serialize(data)).decode("ascii")

        def before(param):
            param.args[0].common_chats_count = 7

        import tgnet_bridge
        self.tokens.append(self.plugin.hook_all_methods(
            tgnet_bridge.MessagesController, "processUserInfo", before=before))
        result = oxd_gifts.transform_user(123, encoded, None)
        changed = tl_runtime.deserialize(base64.b64decode(result))
        self.assertEqual(changed.full_user.common_chats_count, 7)

    def test_reflected_list_method_hooks_loaded_data(self):
        import oxd_java

        cls = oxd_java.lookup("org.telegram.ui.Stars.StarsController$GiftsList")
        method = next(m for m in cls.getDeclaredMethods() if m.getName() == "load")
        seen = []
        self.tokens.append(self.plugin.hook_method(
            method, after=lambda p: seen.append(p.thisObject.dialogId)))
        oxd_gifts.transform(123, self.payload())
        self.assertEqual(seen, [123])

    def test_profile_refresh_uses_loaded_full_user(self):
        import tgnet_bridge

        rpc = tl_runtime.TLRPC
        full = rpc.TL_userFull(id=123, settings=rpc.TL_peerSettings(),
            notify_settings=rpc.TL_peerNotifySettings(), common_chats_count=0)
        data = rpc.TL_users_userFull(full_user=full, chats=[], users=[])
        encoded = base64.b64encode(tl_runtime.serialize(data)).decode("ascii")
        seen = []

        def after(param):
            seen.append(param.thisObject.userInfo.id)
            param.thisObject.userInfo.common_chats_count = 9

        self.tokens.append(self.plugin.hook_all_methods(
            tgnet_bridge.ProfileActivity, "updateProfileData", after=after))
        result = oxd_gifts.transform_user(123, encoded, 123)
        changed = tl_runtime.deserialize(base64.b64decode(result))
        self.assertEqual(seen, [123])
        self.assertEqual(changed.full_user.common_chats_count, 9)
        self.assertNotIn(123, tgnet_bridge._full_users)

    def test_native_reorder_calls_hooks_without_sending_rpc(self):
        seen = []
        self.tokens.append(self.plugin.hook_all_methods(
            oxd_gifts.StarsController.GiftsList, "reorderPinned",
            after=lambda p: seen.append(list(p.args))))
        result = oxd_gifts.action({
            "dialog_id": 123, "action": "reorder", "from": 0, "to": 2,
            "gifts": [{"id": "u1", "pinned": True},
                      {"id": "u2", "pinned": True},
                      {"id": "u3", "pinned": True}],
        })
        self.assertEqual(seen, [[0, 2]])
        self.assertEqual(result["order"], ["u2", "u3", "u1"])

    def test_native_toggle_respects_hook_changes(self):
        def prevent(param):
            param.setResult(False)

        self.tokens.append(self.plugin.hook_all_methods(
            oxd_gifts.StarsController.GiftsList, "togglePinned", before=prevent))
        result = oxd_gifts.action({
            "dialog_id": 123, "action": "toggle", "target": "c42", "pinned": True,
            "gifts": [{"id": "u1", "pinned": True}, {"id": "c42", "pinned": False}],
        })
        self.assertEqual(result["order"], ["u1"])

    def test_native_save_respects_hook_changes(self):
        def prevent(param):
            param.setResult(None)

        self.tokens.append(self.plugin.hook_all_methods(
            oxd_gifts.StarsController.GiftsList, "updateGiftsUnsaved", before=prevent))
        result = oxd_gifts.action({
            "dialog_id": 123, "action": "save", "target": "u42", "unsaved": True,
            "gifts": [{"id": "u42", "unsaved": False}],
        })
        self.assertFalse(result["unsaved"])


if __name__ == "__main__":
    unittest.main()
