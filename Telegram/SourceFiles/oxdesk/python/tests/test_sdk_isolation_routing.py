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
fake.chat_input_events = lambda enabled: None
fake.clear_ui_override = lambda plugin, target: None
from _native_stub import register
fake = register(fake)

import extera_host
import hook_utils
import oxd_java


class JavaSdkTests(unittest.TestCase):
    def test_constructor_hooks_match_overloads(self):
        import android_api
        import base_plugin

        class Example(oxd_java.JavaObject):
            def __init__(self, *values):
                self.values = values

        owner = android_api.ClassRef("test.Example", Example)
        plugin = base_plugin.BasePlugin()
        plugin._extera_attach("test")
        seen = []
        hook = plugin.hook_method(android_api.JavaConstructor(owner, ["int"]),
                                  after=lambda param: seen.append(param.thisObject.values))
        all_hooks = plugin.hook_all_constructors(
            owner, after=lambda param: seen.append("all"))
        try:
            Example(1)
            Example(1, 2)
            self.assertEqual(seen, ["all", (1,), "all"])
        finally:
            hook.unhook()
            all_hooks.unhook()

    def test_reflected_method_hook_and_inherited_descriptors(self):
        import android_api
        import base_plugin

        class Parent(oxd_java.JavaObject):
            @classmethod
            def identify(cls, value):
                return cls.__name__, value

            @staticmethod
            def double(value):
                return value * 2

        class Child(Parent):
            pass

        class Derived(Child):
            pass

        plugin = base_plugin.BasePlugin()
        plugin._extera_attach("test")
        owner = android_api.ClassRef("test.Child", Child)
        method = android_api.JavaMethod(owner, ["identify", 9, "Object", ["int"]])
        seen = []
        hook = plugin.hook_method(method, after=lambda param: seen.append(param.args[:]))
        self.assertIsNotNone(hook)
        try:
            self.assertEqual(Derived.identify(3), ("Derived", 3))
            self.assertEqual(seen, [[3]])
        finally:
            hook.unhook()
        self.assertNotIn("identify", Child.__dict__)
        static_hook = plugin.hook_method(
            android_api.JavaMethod(owner, ["double", 9, "int", ["int"]]),
            before=lambda param: param.args.__setitem__(0, 4))
        try:
            self.assertEqual(Child.double(2), 8)
        finally:
            static_hook.unhook()
        self.assertNotIn("double", Child.__dict__)

    def test_hook_exception_can_be_replaced(self):
        class Example(oxd_java.JavaObject):
            def fail(self):
                raise ValueError("failure")

        class Recover:
            def after_hooked_method(self, param):
                self.error = param.getThrowable()
                param.setResult(42)

        handler = Recover()
        hook = oxd_java.hook_shim(Example, "fail", "test", handler)
        try:
            self.assertEqual(Example().fail(), 42)
            self.assertIsInstance(handler.error, ValueError)
        finally:
            oxd_java.unhook_shim(hook_id=hook)

    def test_code_cache_is_a_file(self):
        import _compat
        file = _compat._Context("test").getCodeCacheDir()
        self.assertTrue(os.path.isabs(file.getAbsolutePath()))
        self.assertTrue(os.path.isdir(file.getAbsolutePath()))

    def test_loader_and_reflection(self):
        with self.assertRaises(PermissionError):
            oxd_java.DexClassLoader("unused.dex", None, None, oxd_java.ClassLoader())
        loader = oxd_java.ClassLoader()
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
        with patch.object(extera_host, "_auto_isolation", True), \
                patch.object(extera_host, "_blocked_reason", return_value=None), \
                patch.object(extera_host, "_auto_isolation_compatible", return_value=True), \
                patch.object(extera_host, "_activate_isolated_worker") as worker, \
                patch.object(extera_host, "_instantiate") as instantiate:
            extera_host._activate(record)
        worker.assert_called_once_with(record, mode="compat")
        instantiate.assert_not_called()

    def test_compat_manifest_routes_to_worker(self):
        record = extera_host.Record("test.plugin", {"id": "test", "isolation": "compat"})
        with patch.object(extera_host, "_blocked_reason", return_value=None), \
                patch.object(extera_host, "_auto_isolation_compatible", return_value=True), \
                patch.object(extera_host, "_activate_isolated_worker") as worker, \
                patch.object(extera_host, "_instantiate") as instantiate:
            extera_host._activate(record)
        worker.assert_called_once_with(record, mode="compat")
        instantiate.assert_not_called()

    def test_compat_manifest_cannot_bypass_classification(self):
        record = extera_host.Record("test.plugin", {"id": "test", "isolation": "compat"})
        with patch.object(extera_host, "_blocked_reason", return_value=None), \
                patch.object(extera_host, "_auto_isolation_compatible", return_value=False), \
                patch.object(extera_host, "_activate_isolated_worker") as worker:
            extera_host._activate(record)
        self.assertTrue(record.isolation_blocked)
        self.assertTrue(record.error)
        worker.assert_not_called()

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
