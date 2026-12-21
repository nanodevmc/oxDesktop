import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from _native_stub import register
native = register(types.ModuleType("_extera"))
import oxd_java
import client_utils


class LocaleControllerTests(unittest.TestCase):
    def tearDown(self):
        oxd_java._language = None

    def test_static_and_instance_locale_follow_client_language(self):
        oxd_java.set_language("ru")
        controller = oxd_java.LocaleController
        self.assertEqual(controller.getCurrentLocale().getLanguage(), "ru")
        self.assertEqual(controller.getInstance().getCurrentLocale().getLanguage(), "ru")
        self.assertIs(client_utils.get_locale_controller(), controller.getInstance())
        oxd_java.set_language("de")
        self.assertEqual(controller.getCurrentLocale().getLanguage(), "de")


if __name__ == "__main__":
    unittest.main()
