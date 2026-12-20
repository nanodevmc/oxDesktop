import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _native_stub import register

register(type(sys)("_extera"))
import android_shapes
import oxd_gifts
import wallet_compat


class GiftCompatibilityTests(unittest.TestCase):
    def make_list(self):
        return oxd_gifts.StarsController.GiftsList(
            123, SimpleNamespace(gifts=[], count=0, next_offset=None))

    def test_filter_toggle_keeps_a_nonempty_group(self):
        gifts = self.make_list()
        with patch.object(gifts, "invalidate") as invalidate:
            gifts._filters = gifts.INCLUDE_TYPE_UNIQUE_FLAG | gifts.INCLUDE_VISIBILITY_MASK
            gifts.toggleTypeIncludeFlag(gifts.INCLUDE_TYPE_UNIQUE_FLAG)
            self.assertEqual(gifts._filters & gifts.INCLUDE_TYPE_MASK,
                             gifts.INCLUDE_TYPE_MASK & ~gifts.INCLUDE_TYPE_UNIQUE_FLAG)
            invalidate.assert_called_once_with(True)

    def test_crafting_removes_by_gift_id_and_notifies(self):
        gifts = self.make_list()
        gifts.gifts.extend([SimpleNamespace(gift=SimpleNamespace(id=1)),
                            SimpleNamespace(gift=SimpleNamespace(id=2))])
        gifts.totalCount = 2
        with patch.object(gifts, "notifyUpdate") as notify:
            gifts.processCrafting([SimpleNamespace(id=1)], None)
            self.assertEqual(gifts.totalCount, 1)
            self.assertEqual(gifts.gifts[0].gift.id, 2)
            notify.assert_called_once_with()

    def test_cancel_ignores_late_results(self):
        gifts = self.make_list()
        gifts._load_token = object()
        gifts.loading = True
        gifts.cancel()
        self.assertIsNone(gifts._load_token)
        self.assertFalse(gifts.loading)

    def test_list_equality_uses_object_identity(self):
        gifts = self.make_list()
        first = SimpleNamespace(id=1)
        self.assertTrue(gifts.eq([first], [first]))
        self.assertFalse(gifts.eq([first], [SimpleNamespace(id=1)]))
        self.assertTrue(gifts.eq(None, None))

    def test_wallet_component_keeps_display_state_separate_from_card(self):
        card = SimpleNamespace(balance=10, bg_nft_item=None)
        component = wallet_compat.WalletCardComponent()
        component.setProfileCard(0, None, card)
        component.setCardBalance(0, 20)
        component.setBalanceTransition(0.5, 120)
        self.assertEqual(component.balance, 20)
        self.assertEqual(card.balance, 10)
        self.assertEqual(component.balanceTransitionProgress, 0.5)

    def test_wallet_card_renders_number_and_material(self):
        from android_views import Bitmap, Canvas

        component = wallet_compat.WalletCardComponent()
        component.setProfileCard(0, None, SimpleNamespace(
            address="1234567890ABCDEF", balance=10))
        bitmap = Bitmap.createBitmap(336, 205)
        component.cardView.onDraw(Canvas(bitmap))
        self.assertTrue(any(op["op"] == "rrect" for op in bitmap.ops))
        self.assertTrue(any(op["op"] == "text" and "1234" in op["text"]
                            for op in bitmap.ops))
        self.assertEqual(component.cardNumber, "1234 5678 90AB CDEF")

    def test_diamond_tint_follows_style_transition(self):
        style = [-1] * 18
        style[8], style[10], style[14] = 0, 0xff0000, 0x00ff00
        first = wallet_compat.WalletGiftPalette.diamondTint(style)
        style[8] = 1
        second = wallet_compat.WalletGiftPalette.diamondTint(style)
        self.assertEqual(first, (1, 0, 0))
        self.assertEqual(second, (0, 1, 0))

    def test_material_hook_runs_when_card_is_drawn(self):
        import _compat
        import base_plugin
        from android_views import Bitmap, Canvas

        _compat.install()
        plugin = base_plugin.BasePlugin()
        plugin._extera_attach("test")
        seen = []
        hook = plugin.hook_all_methods(
            wallet_compat.WalletCard2DMaterial, "drawSurface",
            after=lambda param: seen.append(param.thisObject))
        try:
            component = wallet_compat.WalletCardComponent()
            component.cardView.onDraw(Canvas(Bitmap.createBitmap(336, 205)))
            self.assertEqual(seen, [component.cardView.material])
        finally:
            hook.unhook()

    def test_wallet_component_hook_receives_profile_balance(self):
        import _compat
        import base_plugin

        _compat.install()
        plugin = base_plugin.BasePlugin()
        plugin._extera_attach("test")
        card = SimpleNamespace(balance=10, bg_nft_item=None)
        full = SimpleNamespace(wallet_card=card)
        seen = []
        hook = plugin.hook_all_methods(
            wallet_compat.WalletCardComponent, "setCardBalance",
            after=lambda param: seen.append(param.thisObject.balance))
        try:
            wallet_compat.update_profile(full)
            self.assertEqual(seen, [10])
        finally:
            hook.unhook()

    def test_shape_draws_with_requested_bounds(self):
        shape = android_shapes.RectShape()
        shape.resize(30, 20)
        calls = []
        canvas = SimpleNamespace(drawRect=lambda *args: calls.append(args))
        paint = object()
        shape.draw(canvas, paint)
        self.assertEqual(calls, [(0, 0, 30, 20, paint)])


if __name__ == "__main__":
    unittest.main()
