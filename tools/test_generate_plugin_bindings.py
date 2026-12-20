import importlib.util
from pathlib import Path
import tempfile
import unittest

import generate_plugin_bindings as bindings


class BindingGeneratorTests(unittest.TestCase):
    def test_supported_types(self):
        for spelling, expected in (("const QString &", "QString"), ("int", "int"),
                                   ("int &", None), ("QObject *", None),
                                   ("const double &", "double")):
            with self.subTest(spelling=spelling):
                self.assertEqual(bindings.supported_type(spelling), expected)

    @unittest.skipUnless(importlib.util.find_spec("clang"), "libclang is unavailable")
    def test_generates_only_supported_public_methods(self):
        with tempfile.TemporaryDirectory() as directory:
            header = Path(directory) / "fixture.h"
            header.write_text(
                "namespace Example { class Widget { public: int value() const; "
                "void set(int); void unsupported(void*); private: void secret(); }; }",
                encoding="utf-8")
            output = bindings.generate(header, ["Example::Widget"], [])
            self.assertIn("qobject_cast<Example::Widget*>", output)
            self.assertIn("target->value()", output)
            self.assertIn("target->set(a0)", output)
            self.assertNotIn("target->unsupported", output)
            self.assertNotIn("target->secret", output)
            with self.assertRaises(ValueError):
                bindings.generate(header, ["Missing"], [])


if __name__ == "__main__":
    unittest.main()
