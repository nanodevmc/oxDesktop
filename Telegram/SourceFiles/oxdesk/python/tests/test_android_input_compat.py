import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _native_stub import register

native = types.ModuleType("_extera")
native.log = lambda message: None
register(native)

import _compat
import android_views
import oxd_android


class AndroidInputCompatibilityTests(unittest.TestCase):
    def test_length_filter_uses_utf16_units(self):
        length = oxd_android.InputFilter.LengthFilter(3)
        self.assertEqual(length.getMax(), 3)
        self.assertIsNone(length.filter("a", 0, 1, "b", 1, 1))
        self.assertEqual(length.filter("abcd", 0, 4, "x", 1, 1), "ab")
        self.assertEqual(length.filter("\U0001f600", 0, 2, "ab", 2, 2), "")
        edit = android_views.EditText()
        edit.setFilters([length])
        self.assertEqual(edit._data()["max_length"], 3)
        edit.setFilters([])
        self.assertEqual(edit.getFilters(), [])

    def test_send_params_and_chooser(self):
        params = oxd_android.SendMessageParams.of(42, "hello")
        self.assertEqual((params.peer, params.message), (42, "hello"))
        target = _compat._Intent(_compat._Intent.ACTION_OPEN_DOCUMENT)
        chooser = _compat._Intent.createChooser(target, "Select")
        self.assertIs(chooser._target, target)


if __name__ == "__main__":
    unittest.main()
