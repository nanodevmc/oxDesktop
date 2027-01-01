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


class PluginEngineCompatibilityTests(unittest.TestCase):
    def test_controller_returns_live_plugin_instances(self):
        import oxd_android

        instance = object()
        records = {
            "profile": types.SimpleNamespace(instance=instance),
            "disabled": types.SimpleNamespace(instance=None),
        }
        with patch.object(oxd_android, "_host", return_value=types.SimpleNamespace(_records=records)):
            controller = oxd_android.PluginsController.getInstance()
            engine = controller.getPluginEngine("profile")
            self.assertIs(engine.getPluginInstances().get("profile"), instance)
            self.assertIsNone(controller.getPluginEngine("disabled"))
            self.assertIsNone(controller.getPluginEngine("missing"))
            self.assertIsNotNone(controller.getPluginEngine())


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
    def test_worker_server_requires_loopback_permission(self):
        import isolated_http_server_host

        args = {"host": "127.0.0.1", "port": 0}
        with patch.object(isolated_http_server_host, "request") as request:
            with patch.object(extera_host, "_oxd_check_net", None, create=True):
                with self.assertRaises(PermissionError):
                    extera_host._worker_http_server("plugin", "server.open", args)
            with patch.object(extera_host, "_oxd_check_net", side_effect=PermissionError, create=True):
                with self.assertRaises(PermissionError):
                    extera_host._worker_http_server("plugin", "server.open", args)
            request.assert_not_called()
            with patch.object(extera_host, "_oxd_check_net", create=True) as check:
                extera_host._worker_http_server("plugin", "server.open", args)
            check.assert_called_once_with("plugin", "localhost", require_consent=True)
            request.assert_called_once_with("plugin", "server.open", args, scope=None)

    def test_worker_http_requires_domain_permission(self):
        import isolated_http_host

        args = {"url": "https://example.org/path"}
        with patch.object(isolated_http_host, "request") as request:
            with patch.object(extera_host, "_oxd_check_net", None, create=True):
                with self.assertRaises(PermissionError):
                    extera_host._worker_http("plugin", "http.open", args)
            with patch.object(extera_host, "_oxd_check_net", side_effect=PermissionError, create=True):
                with self.assertRaises(PermissionError):
                    extera_host._worker_http("plugin", "http.open", args)
            request.assert_not_called()
            with patch.object(extera_host, "_oxd_check_net", create=True) as check:
                extera_host._worker_http("plugin", "http.open", args)
            check.assert_called_once_with("plugin", "example.org")
            request.assert_called_once_with("plugin", "http.open", args, scope=None)

    def test_worker_callbacks_stop_when_worker_is_replaced(self):
        import threading

        stop = threading.Event()
        record = extera_host.Record("test.plugin", {"id": "test"})
        record.worker_stop = stop
        calls = []
        callback = extera_host._guard_worker_callback(record, stop, calls.append)
        with patch.dict(extera_host._records, {"test": record}, clear=True):
            callback("active")
            record.worker_stop = threading.Event()
            with self.assertRaises(PermissionError):
                callback("replaced")
            record.worker_stop = stop
            stop.set()
            with self.assertRaises(PermissionError):
                callback("stopped")
        self.assertEqual(calls, ["active"])

    def test_scan_failure_blocks_even_trusted_plugin(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        with patch("capability_scan.scan", side_effect=OSError("unreadable")), \
                patch.object(extera_host, "is_trusted_file", return_value=True):
            self.assertEqual(extera_host._blocked_reason(record), "SECURITY_SCAN_FAILED")

    def test_in_process_classifier_accepts_only_small_sdk_source(self):
        import isolation_classifier

        clean = """from base_plugin import BasePlugin
class Example(BasePlugin):
    pass
"""
        self.assertTrue(isolation_classifier.simple_in_process(clean))
        self.assertFalse(isolation_classifier.simple_in_process(
            clean + "import os\n"))
        self.assertFalse(isolation_classifier.simple_in_process(
            clean + "open('secrets.txt')\n"))

    def test_compatible_plugin_always_uses_worker(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        with patch.object(
                extera_host,
                "_preflight_activation",
                return_value=(None, True, [], "digest")), \
                patch.object(extera_host, "is_trusted_file", return_value=True), \
                patch.object(extera_host, "_activate_isolated_worker") as worker, \
                patch.object(extera_host, "_instantiate") as instantiate:
            extera_host._set_auto_isolation({"enabled": False})
            extera_host._activate(record)
        worker.assert_called_once_with(
            record, mode="compat", expected_hash="digest")
        instantiate.assert_not_called()

    def test_clean_trusted_simple_plugin_uses_in_process_fast_path(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        record.in_process_eligible = True
        record.in_process_digest = "digest"
        with patch.object(
                extera_host,
                "_preflight_activation",
                return_value=(None, True, [], "digest")), \
                patch.object(extera_host, "is_trusted_file", return_value=True), \
                patch.object(extera_host, "_activate_in_process") as in_process, \
                patch.object(extera_host, "_activate_isolated_worker") as worker:
            extera_host._activate(record)
        in_process.assert_called_once_with(record, "digest")
        worker.assert_not_called()

    def test_forced_auto_isolation_uses_worker_for_simple_plugin(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        record.in_process_eligible = True
        record.in_process_digest = "digest"
        with patch.object(extera_host, "_auto_isolation_enabled", True), \
                patch.object(
                    extera_host,
                    "_preflight_activation",
                    return_value=(None, True, [], "digest")), \
                patch.object(extera_host, "is_trusted_file", return_value=True), \
                patch.object(extera_host, "_activate_in_process") as in_process, \
                patch.object(extera_host, "_activate_isolated_worker") as worker:
            extera_host._activate(record)
        in_process.assert_not_called()
        worker.assert_called_once_with(
            record, mode="compat", expected_hash="digest")

    def test_plugin_metadata_cannot_override_routing(self):
        record = extera_host.Record("test.plugin", {"id": "test", "isolation": "unknown"})
        with patch.object(
                extera_host,
                "_preflight_activation",
                return_value=(None, True, [], "digest")), \
                patch.object(extera_host, "is_trusted_file", return_value=True), \
                patch.object(extera_host, "_activate_isolated_worker") as worker:
            extera_host._activate(record)
        worker.assert_called_once_with(
            record, mode="compat", expected_hash="digest")

    def test_incompatible_plugin_cannot_run_even_with_trust_or_consent(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        with patch.object(
                extera_host,
                "_preflight_activation",
                return_value=(None, False, ["import android"], "digest")), \
                patch.object(extera_host, "is_trusted_file", return_value=True), \
                patch.object(extera_host, "is_forced_file", return_value=True), \
                patch.object(extera_host, "_consent", return_value=True) as consent, \
                patch.object(extera_host, "_activate_isolated_worker") as worker, \
                patch.object(extera_host, "_instantiate") as instantiate:
            extera_host._activate(record)
        worker.assert_not_called()
        consent.assert_not_called()
        instantiate.assert_not_called()
        self.assertTrue(record.isolation_blocked)
        self.assertEqual(record.isolation_reasons, ["import android"])

    def test_plugin_import_is_blocked_when_compatible(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        with patch.object(extera_host, "_auto_isolation_compatible", return_value=True),                 patch.dict(extera_host._records, {"test": record}, clear=True):
            with self.assertRaises(ImportError):
                extera_host._PluginModuleFinder().find_spec("test")

    def test_unverified_worker_preserves_requested_state(self):
        record = extera_host.Record("test.plugin", {"id": "test"})
        with patch.object(extera_host, "LINUX_PLUGIN_WORKER_RUNTIME_VERIFIED", False),                 patch.object(extera_host, "WINDOWS_PLUGIN_WORKER_RUNTIME_VERIFIED", False),                 patch.object(extera_host, "_set_enabled_state") as save:
            extera_host._activate_isolated_worker(record, mode="compat")
        self.assertTrue(record.isolation_blocked)
        self.assertTrue(record.error)
        save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
