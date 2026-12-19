import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import plugin_api_check


class PluginApiCheckTests(unittest.TestCase):
    def test_imports_aliases_reflection_and_hooks(self):
        source = """
from hook_utils import find_class as lookup
from org.telegram.ui import Example as Screen
Target = lookup("org.telegram.ui.Other")
Screen.available()
Screen.missing()
Target.getDeclaredMethod("unavailable")
plugin.hook_all_methods(Target, "another", callback)
getattr(Screen, "dynamic")
"""
        available = {("org.telegram.ui.Example", "available")}
        result = plugin_api_check.analyze(source, lambda cls, method: (cls, method) in available)
        self.assertEqual(set(result), {
            "org.telegram.ui.Example.missing", "org.telegram.ui.Example.dynamic",
            "org.telegram.ui.Other.unavailable", "org.telegram.ui.Other.another",
        })

    def test_unrelated_python_objects_and_dynamic_names_are_ignored(self):
        source = """
from hook_utils import find_class
obj = find_class(user_input)
obj.anything()
other.method()
"""
        self.assertEqual(plugin_api_check.analyze(source, lambda *_: False), [])

    def test_archive_and_invalid_source_do_not_execute(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "sample.eaf")
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("main.py", "raise RuntimeError('must not execute')")
            self.assertEqual(plugin_api_check.check_file(path, {
                "format": "elyx", "elyx": {"layout": {"main": "main.py"}},
            }), [])
            with open(path, "wb") as source:
                source.write(b"invalid (")
            self.assertEqual(plugin_api_check.check_file(path, {}), [])


if __name__ == "__main__":
    unittest.main()
