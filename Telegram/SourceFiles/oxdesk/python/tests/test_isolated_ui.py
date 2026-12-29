import os
import sys
import types
import unittest
from unittest.mock import patch

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

native = types.ModuleType("_extera")
native.log = lambda message: None
from _native_stub import register
native = register(native)

import android_views as views
import isolated_ui as ui
import isolated_ui_host as host
import isolated_ui_schema as schema
import isolation_classifier as classifier
import isolation_protocol as protocol


class UiTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.native = []
        self.session = host.UiSession(lambda name, data: self.events.append((name, data)))
        self.patches = [
            patch.object(views._extera, "views_show_sheet", self.native.append, create=True),
            patch.object(views._extera, "views_update", self.native.append, create=True),
            patch.object(views._extera, "views_dismiss_sheet", self.native.append, create=True),
        ]
        for item in self.patches:
            item.start()
        ui.configure(self.call)

    def tearDown(self):
        self.session.close()
        ui._sheets.clear()
        for item in reversed(self.patches):
            item.stop()

    def call(self, capability, args):
        operation = capability[3:]
        return self.session.request(operation[6:] if operation.startswith("sheet.") else operation, args)

    def test_linear_weight_survives_the_broker(self):
        root = ui.LinearLayout()
        root.setOrientation(ui.LinearLayout.HORIZONTAL)
        child = ui.TextView(text="label")
        root.addView(child, ui.LayoutHelper.createLinear(0, -2, 1.0))
        self.assertTrue(schema.valid_tree(root._tree()))
        dialog = ui.BottomSheet.Builder().setCustomView(root).show()
        native = self.session._sheets[dialog._id]["views"][root._id]
        self.assertEqual(native.getChildAt(0)._parent, native)
        self.assertEqual(native._children[0]["params"].weight, 1.0)
        self.assertFalse(schema._params({"weight": float("inf")}))

    def test_dialog_events_updates_and_cleanup(self):
        clicked = []
        dismissed = []
        root = ui.LinearLayout()
        label = ui.TextView(text="before")
        edit = ui.EditText()

        class Watcher(ui.TextWatcher):
            def afterTextChanged(self, text):
                clicked.append(text)

        edit.addTextChangedListener(Watcher())
        root.addView(label, ui.LayoutParams(-1, -2))
        root.addView(edit)
        label.setOnClickListener(lambda view: clicked.append(view.getText()))
        dialog = ui.BottomSheet.Builder().setCustomView(root).setOnDismissListener(
            lambda sheet: dismissed.append(sheet)).show()
        item = self.session._sheets[dialog._id]
        native_id = item["handle"]._sheet_id
        self.assertTrue(schema.valid_tree(root._tree()))
        views.dispatch_click(item["views"][label._id]._id)
        views.dispatch_text_changed(item["views"][edit._id]._id, "hello")
        for name, event in self.events:
            self.assertEqual(name, "ui_event")
            ui.handle(event)
        self.assertEqual(clicked, ["before", "hello"])
        label.setText("after")
        self.assertEqual(item["views"][label._id].getText(), "after")
        dialog.dismiss()
        self.assertEqual(self.events[-1], ("ui_event", {"sheet": dialog._id, "event": "closed"}))
        ui.handle(self.events[-1][1])
        self.assertEqual(dismissed, [dialog])
        self.assertNotIn(native_id, views._sheets)
        self.assertNotIn(dialog._id, self.session._sheets)

    def test_native_close_and_alert_buttons(self):
        clicks = []
        dialog = (ui.AlertDialog.Builder().setTitle("Title").setMessage("Message")
                  .setItems(["One", "Two"], lambda d, i: clicks.append(i))
                  .setPositiveButton("OK", lambda d, i: clicks.append(i)).show())
        item = self.session._sheets[dialog._id]
        button = dialog.root._children[-1]
        views.dispatch_click(item["views"][button._id]._id)
        ui.handle(self.events.pop()[1])
        self.assertEqual(clicks, [-1])
        ui.handle(self.events.pop()[1])
        self.assertNotIn(dialog._id, ui._sheets)
        other = ui.BottomSheet.Builder().setCustomView(ui.TextView(text="x")).show()
        handle = self.session._sheets[other._id]["handle"]
        views.handle_sheet_closed(handle._sheet_id)
        self.assertEqual(self.events[-1][1]["event"], "closed")
        self.assertNotIn(other._id, self.session._sheets)

    def test_reject_foreign_and_malformed_requests(self):
        root = ui.LinearLayout()
        root.addView(ui.TextView(text="ok"))
        dialog = ui.BottomSheet.Builder().setCustomView(root).show()
        with self.assertRaises(ValueError):
            self.session.request("update", {
                "sheet": dialog._id, "id": 123456, "key": "text", "value": "bad"})
        for change in (
                {"key": "method", "value": "anything"},
                {"key": "text", "value": "x" * 4097},
                {"key": "padding", "value": [0, -1, 0, 0]},
                {"key": "background", "value": {"url": "file:///x"}}):
            args = dict(sheet=dialog._id, id=root._id, **change)
            with self.assertRaises(protocol.ProtocolError):
                protocol.request(1, "ui.sheet.update", args)
        tree = root._tree()
        tree["children"].append(tree["children"][0])
        self.assertFalse(schema.valid_tree(tree))
        tree = ui.ScrollView()._tree()
        self.assertFalse(schema.valid_tree(tree))
        with self.assertRaises(ValueError):
            self.session.request("dismiss", {"sheet": 123456})
        self.assertNotIn("ui.sheet.show", protocol.BASE_CAPABILITIES)

    def test_limits_and_classifier(self):
        dialogs = [ui.BottomSheet.Builder().setCustomView(ui.TextView(text="x")).show()
                   for _ in range(schema.MAX_SHEETS)]
        with self.assertRaises(ValueError):
            ui.BottomSheet.Builder().setCustomView(ui.TextView(text="x")).show()
        self.assertEqual(len(dialogs), schema.MAX_SHEETS)
        source = """
from base_plugin import BasePlugin
from java import dynamic_proxy
from android.view import View
from android.widget import TextView
from org.telegram.ui.Components import BottomSheet
class Click(dynamic_proxy(View.OnClickListener)):
    def onClick(self, view): pass
class Plugin(BasePlugin):
    pass
"""
        self.assertEqual(classifier.check(source), (True, []))
        self.assertFalse(classifier.check(source + "\nimport android.security")[0])
        with self.assertRaises(TypeError):
            ui.dynamic_proxy(str)

    def test_menu_ownership_events_and_theme(self):
        import isolated_compat as compat
        seen = []
        plugin = compat.BasePlugin()
        item = plugin.add_menu_item(compat.MenuItemData(
            compat.MenuItemType.MESSAGE_CONTEXT_MENU, "Inspect", seen.append))
        menus = host.menu_items("MESSAGE_CONTEXT_MENU")
        self.assertEqual(len(menus), 1)
        ident = menus[0]["id"]
        self.assertTrue(host.menu_click(ident, {
            "peer": 42, "message_id": 7, "message_text": "hello", "secret": "hidden"}))
        name, data = self.events.pop()
        self.assertEqual(name, "menu_click")
        ui.menu_click(data)
        self.assertEqual(seen, [{"peer": 42, "dialog_id": 42, "message_id": 7,
                                 "message_text": "hello", "account": 0}])
        other = host.UiSession(lambda *_args: None)
        with self.assertRaises(ValueError):
            other.request("menu.remove", {"menu": data["menu"]})
        plugin.remove_menu_item(item)
        self.assertIsNone(host.menu_click(ident, {}))
        self.assertEqual(host.menu_items("MESSAGE_CONTEXT_MENU"), [])
        with patch.object(views, "theme_color", return_value=0xff112233):
            self.assertEqual(ui.Theme.getColor(ui.Theme.key_windowBackgroundWhite), 0xff112233)
        with self.assertRaises(protocol.ProtocolError):
            protocol.request(1, "ui.theme.color", {"key": "other"})
        raw = protocol.request(1, "ui.theme.color", {"key": "windowFg"})
        with patch.object(views, "theme_color", return_value=0xff112233):
            response = protocol.dispatch_capability(
                raw, plugin_id="test", allowed_capabilities=protocol.COMPAT_CAPABILITIES,
                log_callback=None, setting_get_callback=None, setting_set_callback=None,
                ui_callback=self.session.request)
        self.assertEqual(protocol.decode_frame(response)["result"], 0xff112233)

    def test_message_hooks_and_unhook(self):
        import isolated_compat as compat
        from isolated_input_hooks import InputClass, valid_hooks
        from isolated_message_hooks import MessageHooks
        hooks = MessageHooks()
        seen = []

        class Send:
            def before_hooked_method(self, param):
                self.account = param.thisObject.getCurrentAccount()
                param.args[0].message += "!"

        class Incoming:
            def before_hooked_method(self, param):
                seen.append(param.args[0].get(0).getId())

            def after_hooked_method(self, param):
                seen.append(param.args[1])

        send = hooks.add(InputClass("org.telegram.messenger.SendMessagesHelper")
                         .getMethod("sendMessage"), Send())
        hooks.add(InputClass("MessagesController").getMethod("processNewMessages"), Incoming())
        params = compat.SendMessageParams(42, "hello")
        hooks.send(params, 2)
        self.assertEqual(params.message, "hello!")
        hooks.incoming(compat._message({"id": 7, "dialog_id": 42}), 2)
        self.assertEqual(seen, [7, 42])
        send.unhook()
        self.assertIsNone(hooks.send(params, 2))
        self.assertFalse(valid_hooks([["MessagesController", "processNewMessages"]]))

    def test_session_close_releases_views(self):
        root = ui.LinearLayout()
        root.addView(ui.TextView(text="x"))
        dialog = ui.BottomSheet.Builder().setCustomView(root).show()
        ids = [view._id for view in self.session._sheets[dialog._id]["views"].values()]
        self.session.close()
        self.assertTrue(all(ident not in views._views for ident in ids))
        self.assertEqual(self.events, [])


if __name__ == "__main__":
    unittest.main()
