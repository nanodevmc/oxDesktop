import os
import sys
import types
import unittest
from unittest.mock import patch

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

import isolated_ui
from isolated_dex import ClassLoader
from dex_bridge import _descriptor


class IsolatedContextTests(unittest.TestCase):
    def test_application_context_and_reflection_types(self):
        modules = isolated_ui.modules({
            "java": types.SimpleNamespace(jclass=lambda name: None),
            "hook_utils": types.SimpleNamespace(),
        })
        lookup = modules["hook_utils"].find_class
        context = lookup("org.telegram.messenger.ApplicationLoader").applicationContext
        self.assertIs(context.getApplicationContext(), context)
        self.assertIsInstance(context.getClassLoader(), ClassLoader)
        self.assertIsNotNone(lookup("org.telegram.ui.LaunchActivity").instance)
        string = lookup("java.lang.Class").forName("java.lang.String")
        self.assertEqual(_descriptor(string), "Ljava/lang/String;")

    def test_context_directories_are_scoped_to_plugin(self):
        files = types.SimpleNamespace(
            get_plugin_dir=lambda: "/plugins/.data/test",
            get_plugin_cache_dir=lambda: "/plugins/.cache/test")
        with patch.dict(sys.modules, {"file_utils": files}):
            context = isolated_ui.Context()
            self.assertEqual(context.getFilesDir().getPath(), "/plugins/.data/test")
            self.assertEqual(context.getCodeCacheDir().getAbsolutePath(), "/plugins/.cache/test")

    def test_startup_diagnostic_reaches_host(self):
        with patch.object(isolated_ui, "_call") as call, \
                patch("isolated_compat._log"):
            isolated_ui._AndroidLog.w("test", "no application context")
        call.assert_called_once_with("host.log", {
            "message": "OXD_SDK_DIAGNOSTIC:no application context"})


if __name__ == "__main__":
    unittest.main()
