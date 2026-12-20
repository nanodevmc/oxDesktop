from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hook_utils


class ReflectionTests(unittest.TestCase):
    def test_java_class_and_constructor(self):
        self.assertEqual(hook_utils.java_class("int").getName(), "int")
        self.assertIsNone(hook_utils.java_class("no.such.UnknownClass"))
        self.assertIsNotNone(hook_utils.get_constructor("java.lang.String"))

    def test_method_and_field(self):
        method = hook_utils.get_method("java.lang.StringBuilder", "length")
        self.assertIsNotNone(method)
        self.assertEqual(method.getName(), "length")
        field = hook_utils.get_field("android.view.View", "VISIBLE")
        self.assertIsNotNone(field)
        self.assertEqual(field.get(None), 0)


if __name__ == "__main__":
    unittest.main()
