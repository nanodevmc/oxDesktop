import os
import sys
<<<<<<< HEAD
=======
import tempfile
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
import types
import unittest
from unittest.mock import patch

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

import isolated_ui
<<<<<<< HEAD
=======
import isolated_files
import isolated_plugin_worker
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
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

<<<<<<< HEAD
=======
    def test_isolated_plugin_cache_is_private_and_writable(self):
        files = isolated_files.module("test", lambda capability, args: None)
        with patch.dict(sys.modules, {"file_utils": files}):
            context = isolated_ui.Context()
            cache = context.getCacheDir().getAbsolutePath()
            self.assertTrue(os.path.isabs(cache))
            self.assertTrue(os.path.isdir(cache))
            self.assertTrue(os.access(cache, os.W_OK))
            self.assertNotEqual(os.path.normcase(os.path.abspath(cache)),
                                os.path.normcase(os.path.abspath(os.path.splitdrive(cache)[0] + os.sep)))

    def test_worker_temp_is_explicit_and_writable(self):
        with tempfile.TemporaryDirectory() as root:
            previous = tempfile.tempdir
            self.addCleanup(setattr, tempfile, "tempdir", previous)
            isolated_plugin_worker._set_worker_temp(root)
            self.assertEqual(tempfile.gettempdir(), os.path.abspath(root))
            with tempfile.NamedTemporaryFile() as probe:
                self.assertTrue(os.path.isfile(probe.name))

>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
    def test_startup_diagnostic_reaches_host(self):
        with patch.object(isolated_ui, "_call") as call, \
                patch("isolated_compat._log"):
            isolated_ui._AndroidLog.w("test", "no application context")
        call.assert_called_once_with("host.log", {
            "message": "OXD_SDK_DIAGNOSTIC:no application context"})


if __name__ == "__main__":
    unittest.main()
