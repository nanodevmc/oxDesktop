import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _native_stub import register
register(types.ModuleType("_extera"))

import android_views as views
import isolated_ui
import isolated_ui_schema
from android_ui_values import ActivityInfo, EditorInfo
from oxd_java import TextUtils


class PluginInputWidgetsTests(unittest.TestCase):
    def test_edit_properties_and_ellipsis(self):
        edit = views.EditTextBoldCursor() if hasattr(views, "EditTextBoldCursor") else views.EditText()
        edit.setCursorColor(0xFF123456)
        edit.setCursorSize(18)
        edit.setCursorWidth(2)
        edit.setHintTextColor(0xFFABCDEF)
        edit.setImeOptions(EditorInfo.IME_ACTION_SEARCH)
        edit.setInputType(1)
        edit.setEllipsize(TextUtils.TruncateAt.END)
        self.assertEqual(edit._props["cursor_width"], 2)
        self.assertEqual(edit._props["ime_options"], 3)
        self.assertEqual(edit._props["ellipsize"], "END")
        self.assertEqual(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED, -1)

    def test_long_click_dispatch(self):
        view = views.View()
        calls = []
        view.setOnLongClickListener(lambda target: calls.append(target) or True)
        self.assertTrue(views.dispatch_long_click(view._id))
        self.assertEqual(calls, [view])
        view.setOnLongClickListener(None)
        self.assertFalse(views.dispatch_long_click(view._id))

    def test_isolated_properties_are_validated(self):
        edit = isolated_ui.EditText()
        edit.setHintTextColor(0xFF123456)
        edit.setInputType(1)
        edit.setEllipsize(TextUtils.TruncateAt.END)
        for key, value in edit._props.items():
            self.assertTrue(isolated_ui_schema.valid_property(key, value), key)
        self.assertFalse(isolated_ui_schema.valid_property("ellipsize", "invalid"))

    def test_sheet_can_be_reopened_after_dismissal(self):
        sheet = views.BottomSheet(None, False, "provider")
        sheet.setCustomView(views.FrameLayout())
        handle = types.SimpleNamespace(setOnDismissListener=lambda cb: None, dismiss=lambda: None)
        with patch.object(views, "_show_sheet", return_value=handle) as show:
            self.assertIs(sheet.show(), handle)
            self.assertIs(sheet.show(), handle)
            sheet.dismiss()
            self.assertIs(sheet.show(), handle)
            self.assertEqual(show.call_count, 2)
        self.assertEqual(sheet.getResourcesProvider(), "provider")


if __name__ == "__main__":
    unittest.main()
