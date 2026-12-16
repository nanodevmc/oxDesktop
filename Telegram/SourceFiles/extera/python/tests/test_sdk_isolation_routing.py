import os
import sys
import types
import unittest
from unittest.mock import patch

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

fake = types.ModuleType("_extera")
fake.log = lambda message: None
fake.plugins_changed = lambda: None
fake.run_on_main = lambda callback, delay: callback()
fake.settings_changed = lambda plugin_id: None
fake.toast = lambda message: None
sys.modules.setdefault("_extera", fake)

import extera_host
import hook_utils
import oxd_java


class JavaSdkTests(unittest.TestCase):
    def test_code_cache_is_a_file(self):
        import _compat
        file = _compat._Context("test").getCodeCacheDir()
        self.assertTrue(os.path.isabs(file.getAbsolutePath()))
        self.assertTrue(os.path.isdir(file.getAbsolutePath()))

    def test_loader_and_reflection(self):
        loader = oxd_java.DexClassLoader("unused.dex", None, None, oxd_java.ClassLoader())
        cls = loader.loadClass("java.io.File")
        file = cls("example")
        method = cls.getMethod("getAbsolutePath")
        self.assertEqual(method.invoke(file), os.path.abspath("example"))
        import _compat
        with self.assertRaises(_compat.ClassNotFoundException):
            loader.loadClass("unknown.dex.Class")

    def test_dalvik_import(self):
        import _compat
        _compat.install()
        from dalvik.system import DexClassLoader
        self.assertIs(DexClassLoader, oxd_java.DexClassLoader)

    def test_reflected_method_can_be_hooked(self):
        class Example(oxd_java.JavaObject):
            _java_name = "test.Example"

            def cmd(self, value):
                return value + 1

        obj = Example()
        method = obj.getClass().getMethod("cmd")
        self.assertEqual(method.invoke(obj, 2), 3)
        hook = hook_utils.HookUtils.hook(
            "test", method, before=lambda param: param.setResult(42))
        self.assertIsNotNone(hook)
        try:
            self.assertEqual(obj.cmd(2), 42)
        finally:
            hook_utils.HookUtils.unhook(hook, "test")
        self.assertEqual(obj.cmd(2), 3)


class IsolationRoutingTests(unittest.TestCase):
    def test_enabled_isolation_never_instantiates_in_process(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        with patch.object(extera_host, "_auto_isolation", True),                 patch.object(extera_host, "_blocked_reason", return_value=None),                 patch.object(extera_host, "_activate_isolated_worker") as worker,                 patch.object(extera_host, "_instantiate") as instantiate:
            extera_host._activate(record)
        worker.assert_called_once_with(record, mode="compat")
        instantiate.assert_not_called()

    def test_switch_restarts_enabled_plugins(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        with patch.object(extera_host, "_auto_isolation", False), \
                patch.object(extera_host, "_safe_mode", False), \
                patch.dict(extera_host._records, {"test": record}, clear=True), \
                patch.object(extera_host, "is_enabled", return_value=True), \
                patch.object(extera_host, "_deactivate") as stop, \
                patch.object(extera_host, "_activate") as start, \
                patch.object(record, "info", return_value={}):
            extera_host._set_auto_isolation({"enabled": True})
        stop.assert_called_once_with(record)
        start.assert_called_once_with(record)

    def test_plugin_import_is_blocked_in_isolation(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        with patch.object(extera_host, "_auto_isolation", True), \
                patch.dict(extera_host._records, {"test": record}, clear=True):
            with self.assertRaises(ImportError):
                extera_host._PluginModuleFinder().find_spec("test")

    def test_unverified_worker_preserves_requested_state(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        with patch.object(extera_host, "_auto_isolation", True),                 patch.object(extera_host, "LINUX_PLUGIN_WORKER_RUNTIME_VERIFIED", False),                 patch.object(extera_host, "WINDOWS_PLUGIN_WORKER_RUNTIME_VERIFIED", False),                 patch.object(extera_host, "_set_enabled_state") as save:
            extera_host._activate_isolated_worker(record, mode="compat")
        self.assertTrue(record.isolation_blocked)
        self.assertTrue(record.error)
        save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
