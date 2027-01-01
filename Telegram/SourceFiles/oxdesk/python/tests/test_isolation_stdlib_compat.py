"""Worker-compatible standard-library imports are accepted by the classifier."""
import os
import sys
import unittest
import tempfile
import subprocess
<<<<<<< HEAD
=======
import types
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import isolation_classifier


class StandardLibraryCompatibilityTests(unittest.TestCase):
<<<<<<< HEAD
=======
    def test_isolated_base_plugin_toast_uses_ui_capability(self):
        import isolated_compat

        calls = []
        transport = types.SimpleNamespace(
            call=lambda capability, args: calls.append((capability, args)))
        with patch.object(isolated_compat, "_transport", transport):
            isolated_compat.BasePlugin().toast("Плагин загружен")
        self.assertEqual(calls, [("ui.toast", {"text": "Плагин загружен"})])

>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
    def test_worker_byte_array_output_stream_is_bounded(self):
        import isolated_compat

        modules = isolated_compat._make_modules()
        Stream = modules["java.io"].ByteArrayOutputStream
        self.assertIs(modules["java"].jclass("java.io.ByteArrayOutputStream"), Stream)
        stream = Stream()
        stream.write([65, -1, 67], 1, 2)
        stream.write(68)
        self.assertEqual(stream.toByteArray(), b"\xffCD")
        self.assertEqual(stream.size(), 3)
        with self.assertRaises(IndexError):
            stream.write([1], 2, 1)
        self.assertEqual(stream.size(), 3)
        with self.assertRaises(ValueError):
            stream.write(bytearray(16 * 1024 * 1024))
        self.assertEqual(stream.size(), 3)
        stream.reset()
        self.assertEqual(stream.toByteArray(), b"")

    def test_worker_java_runnable_import_and_proxy(self):
        import isolated_compat

        modules = isolated_compat._make_modules()
        java = modules["java"]
        Runnable = modules["java.lang"].Runnable
        self.assertIs(java.jclass("java.lang.Runnable"), Runnable)
        calls = []

        class Job(java.dynamic_proxy(Runnable)):
            def run(self):
                calls.append("done")

        Job().run()
        self.assertEqual(calls, ["done"])
        self.assertTrue(isolation_classifier.check(
            "from java.lang import Runnable\n"
            "from base_plugin import BasePlugin\n"
            "class P(BasePlugin): pass")[0])

    def test_existing_standard_library_modules_are_supported(self):
        source = """
import sys, io, ast, platform, errno, stat, shutil, argparse
from xml.sax.saxutils import escape
from base_plugin import BasePlugin
class Plugin(BasePlugin):
    pass
"""
        self.assertEqual(isolation_classifier.check(source), (True, []))

    def test_classified_shims_are_available_in_worker_modules(self):
        import isolated_compat
        source = """
from org.telegram.messenger import ApplicationLoader
from org.telegram.ui import LaunchActivity
from android.util import Log
from java.lang import String
from base_plugin import BasePlugin
class Plugin(BasePlugin):
    pass
"""
        self.assertEqual(isolation_classifier.check(source), (True, []))
        modules = isolated_compat._make_modules()
        for module, name in (("org.telegram.messenger", "ApplicationLoader"),
                             ("org.telegram.ui", "LaunchActivity"),
                             ("android.util", "Log"), ("java.lang", "String")):
            self.assertTrue(hasattr(modules[module], name), (module, name))

    def test_worker_system_clock_and_classifier(self):
        import isolated_compat
        modules = isolated_compat._make_modules()
        clock = modules["android.os"].SystemClock
        self.assertIs(modules["android"].os.SystemClock, clock)
        self.assertIs(modules["java"].jclass("android.os.SystemClock"), clock)
        self.assertIs(modules["hook_utils"].find_class("android.os.SystemClock"), clock)
        with patch("time.monotonic", side_effect=[42.0, 42.125]):
            self.assertEqual(clock.elapsedRealtime(), 42000)
            self.assertEqual(clock.uptimeMillis(), 42125)
        self.assertTrue(isolation_classifier.check(
            "from android.os import SystemClock\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])
        self.assertFalse(isolation_classifier.check(
            "from android.os import SystemClock as Clock\nClock.sleep(1)\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])
        self.assertTrue(isolation_classifier.check(
            "from android.os import Environment\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])

    def test_locale_controller_uses_worker_language(self):
        import isolated_compat
        import isolated_input_hooks
        modules = isolated_compat._make_modules()
        controller = modules["org.telegram.messenger"].LocaleController
        self.assertIs(modules["java"].jclass("org.telegram.messenger.LocaleController"), controller)
        self.assertIs(modules["hook_utils"].find_class("org.telegram.messenger.LocaleController"), controller)
        try:
            isolated_input_hooks.set_language("pt-BR")
            value = controller.getInstance().getCurrentLocale()
            self.assertEqual(value.getLanguage(), "pt")
            self.assertEqual(value.getCountry(), "BR")
            self.assertEqual(controller.getLanguageOverride(), "pt")
            self.assertEqual(modules["client_utils"].get_locale_controller().getCurrentLocale().getLanguage(), "pt")
        finally:
            isolated_input_hooks.set_language(None)
        supported = ("from org.telegram.messenger import LocaleController as LC\n"
                     "from base_plugin import BasePlugin\n"
                     "class P(BasePlugin): pass\n"
                     "LC.getInstance().getCurrentLocale().getLanguage()\n")
        self.assertTrue(isolation_classifier.check(supported)[0])
        self.assertFalse(isolation_classifier.check(supported + "LC.getString(1)\n")[0])
        self.assertFalse(isolation_classifier.check(supported + "LC.getInstance().unsupported()\n")[0])
        self.assertFalse(isolation_classifier.check(supported + "c = LC.getInstance()\nc.unsupported()\n")[0])
        self.assertFalse(isolation_classifier.check(
            "from client_utils import get_locale_controller as gl\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass\n"
            "gl().unsupported()\n")[0])

    def test_urllib_requests_use_broker_and_respect_network_denial(self):
        import base64
        import isolated_compat
        import isolated_requests
        shim = isolated_compat._make_modules()["urllib.request"]
        seen = []
        payloads = [base64.b64encode(b"hello").decode(), ""]
        def broker(capability, args):
            seen.append((capability, args))
            if capability == "http.open":
                return {"status": 200, "id": 17, "headers": [["Content-Type", "text/plain"]]}
            if capability == "http.read":
                return payloads.pop(0)
            if capability == "http.close":
                return None
            raise AssertionError(capability)
        with patch.object(isolated_requests, "_call", side_effect=broker):
            req = shim.Request("https://example.test/a", headers={"X-Test": "v"})
            with shim.urlopen(req, timeout=1) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.read(), b"hello")
                self.assertEqual(response.getheader("content-type"), "text/plain")
            self.assertEqual(seen[0][0], "http.open")
            self.assertEqual(seen[0][1]["url"], "https://example.test/a")
            self.assertEqual(seen[0][1]["headers"]["x-test"], "v")
            self.assertEqual(seen[0][1]["timeout"], 1.0)
        for bad in (True, 0, 0.09, 15.1, float("nan"), float("inf"), "1", (1, 2)):
            with self.assertRaises(ValueError):
                shim.urlopen("https://example.test/a", timeout=bad)
        with patch.object(isolated_requests, "_call", side_effect=PermissionError("denied")):
            with self.assertRaises(isolated_requests.ConnectionError):
                shim.urlopen("https://example.test/a")
        with self.assertRaises(isolated_requests.InvalidSchema):
            shim.urlopen("file:///etc/passwd")
        with self.assertRaises(ValueError):
            shim.urlopen("https://example.test/a", data=b"payload")
        self.assertTrue(isolation_classifier.check(
            "import urllib.request\nfrom base_plugin import BasePlugin\n"
            "class P(BasePlugin): pass\nurllib.request.urlopen('https://example.test')")[0])
        self.assertFalse(isolation_classifier.check(
            "import urllib.request\nfrom base_plugin import BasePlugin\n"
            "class P(BasePlugin): pass\nurllib.request.urlretrieve('x')")[0])
        self.assertFalse(isolation_classifier.check(
            "from urllib.request import urlretrieve\nfrom base_plugin import BasePlugin\n"
            "class P(BasePlugin): pass")[0])

    def test_urllib_rejects_oversized_response_and_closes_it(self):
        import base64
        import isolated_compat
        import isolated_requests
        shim = isolated_compat._make_modules()["urllib.request"]
        closed = []
        # Each read fits the broker's frame limit while the full body exceeds it.
        chunk = base64.b64encode(b"x" * 24000).decode()
        reads = iter([chunk] * 701)
        def broker(capability, args):
            if capability == "http.open":
                return {"status": 200, "id": "oversized", "headers": []}
            if capability == "http.read":
                return next(reads)
            if capability == "http.close":
                closed.append(args["id"])
                return None
            raise AssertionError(capability)
        with patch.object(isolated_requests, "_call", side_effect=broker):
            with self.assertRaises(isolated_requests.RequestException):
                shim.urlopen("https://example.test/a")
        self.assertEqual(closed, ["oversized"])

    def test_urllib_redirects_strip_credentials_and_close_old_response(self):
        import base64
        import isolated_compat
        import isolated_requests
        shim = isolated_compat._make_modules()["urllib.request"]
        opened, closed = [], []
        reads = iter((base64.b64encode(b"ok").decode(), ""))
        def broker(capability, args):
            if capability == "http.open":
                opened.append(dict(args))
                if len(opened) == 1:
                    return {"status": 302, "id": "first", "headers": [["Location", "https://other.test/x"]]}
                return {"status": 200, "id": "second", "headers": []}
            if capability == "http.read":
                return next(reads)
            if capability == "http.close":
                closed.append(args["id"])
                return None
            raise AssertionError(capability)
        request = shim.Request("https://example.test/a", headers={"Authorization": "secret", "X-Test": "v"})
        with patch.object(isolated_requests, "_call", side_effect=broker):
            with shim.urlopen(request, timeout=2) as response:
                self.assertEqual(response.geturl(), "https://other.test/x")
                self.assertEqual(response.read(), b"ok")
            self.assertTrue(response.closed)
        self.assertIn("first", closed)
        self.assertEqual(opened[0]["headers"]["authorization"], "secret")
        self.assertNotIn("authorization", opened[1]["headers"])
        self.assertEqual(opened[1]["headers"]["x-test"], "v")
        self.assertEqual([item["timeout"] for item in opened], [2.0, 2.0])

    def test_urllib_closes_response_when_read_fails(self):
        import isolated_compat
        import isolated_requests
        shim = isolated_compat._make_modules()["urllib.request"]
        closed = []
        def broker(capability, args):
            if capability == "http.open":
                return {"status": 200, "id": "broken", "headers": []}
            if capability == "http.read":
                raise OSError("read failure")
            if capability == "http.close":
                closed.append(args["id"])
                return None
            raise AssertionError(capability)
        with patch.object(isolated_requests, "_call", side_effect=broker):
            with self.assertRaises(OSError):
                shim.urlopen("https://example.test/a")
        self.assertEqual(closed, ["broken"])

    def test_urllib_import_works_after_worker_load(self):
        plugin = """
from base_plugin import BasePlugin
import urllib.request
class Plugin(BasePlugin):
    def on_plugin_load(self):
        with urllib.request.urlopen('https://example.test/a', timeout=2) as result:
            assert result.read() == b'hello'
            assert result.status == 200
"""
        script = """
import base64, sys
sys.path.insert(0, sys.argv[1])
import isolated_compat
class Transport:
    def __init__(self): self.opened = []
    def call(self, operation, data):
        if operation == 'http.open':
            self.opened.append(data)
            return {'id': 42, 'status': 200, 'headers': []}
        if operation == 'http.read':
            return base64.b64encode(b'hello').decode() if not hasattr(self, 'read') else ''
        if operation == 'http.close': return None
        raise AssertionError(operation)
transport = Transport()
orig = transport.call
def call(operation, data):
    if operation == 'http.read':
        if hasattr(transport, 'read'): return ''
        transport.read = True
        return base64.b64encode(b'hello').decode()
    return orig(operation, data)
transport.call = call
isolated_compat.load(sys.argv[2], 'test', transport)
assert transport.opened[0]['timeout'] == 2.0
isolated_compat.unload()
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.py"
            path.write_text(plugin, encoding="utf-8")
            result = subprocess.run([sys.executable, "-I", "-c", script, str(Path(__file__).parent.parent), str(path)],
                                    capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_java_system_identity_is_local_to_worker(self):
        import isolated_compat
        modules = isolated_compat._make_modules()
        system = modules["java.lang"].System
        self.assertIs(modules["java"].jclass("java.lang.System"), system)
        self.assertIs(modules["hook_utils"].find_class("java.lang.System"), system)
        value = object()
        self.assertEqual(system.identityHashCode(None), 0)
        self.assertEqual(system.identityHashCode(value), system.identityHashCode(value))
        self.assertEqual(system.identityHashCode(value), id(value) & 0x7fffffff)
        with patch("time.time_ns", return_value=1234567890), \
                patch("time.monotonic_ns", return_value=9999):
            self.assertEqual(system.currentTimeMillis(), 1234)
            self.assertEqual(system.nanoTime(), 9999)
        prefix = ("from java.lang import System as S\n"
                  "from base_plugin import BasePlugin\nclass P(BasePlugin): pass\n")
        self.assertTrue(isolation_classifier.check(prefix + "S.identityHashCode(None)")[0])
        self.assertFalse(isolation_classifier.check(prefix + "S.exit(0)")[0])
        self.assertFalse(isolation_classifier.check(prefix + "S.getProperty('user.home')")[0])

    def test_array_list_worker_shim(self):
        import isolated_compat
        modules = isolated_compat._make_modules()
        ArrayList = modules["java.util"].ArrayList
        self.assertIs(modules["java"].jclass("java.util.ArrayList"), ArrayList)
        values = ArrayList(4)
        self.assertTrue(values.isEmpty())
        self.assertTrue(values.add("first"))
        values.add(0, "zero")
        self.assertEqual(values.set(1, "one"), "first")
        self.assertEqual(values.toArray(), ["zero", "one"])
        self.assertEqual(values.remove(0), "zero")
        self.assertTrue(values.remove("one"))
        self.assertFalse(values.remove("missing"))
        with self.assertRaises(IndexError):
            values.get(-1)
        self.assertTrue(isolation_classifier.check(
            "from java.util import ArrayList\nfrom base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])

    def test_private_field_helpers_use_worker_local_objects(self):
        import isolated_compat
        hooks = isolated_compat._make_modules()["hook_utils"]
        class Sample:
            field = 1
        obj = Sample()
        self.assertEqual(hooks.get_private_field(obj, "field"), 1)
        self.assertTrue(hooks.set_private_field(obj, "field", 2))
        self.assertEqual(hooks.get_private_field(obj, "field"), 2)
        self.assertEqual(Sample.field, 1)
        self.assertTrue(hooks.set_static_private_field(Sample, "field", 3))
        self.assertEqual(hooks.get_static_private_field(Sample, "field"), 3)
        self.assertFalse(hooks.set_private_field(None, "field", 1))
        self.assertIsNone(hooks.get_private_field(None, "field"))
        self.assertTrue(isolation_classifier.check(
            "from hook_utils import get_private_field, set_private_field\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])

    def test_user_config_exposes_only_active_account(self):
        import isolated_compat
        calls = []
        def account_call(capability, args):
            calls.append((capability, args))
            return {"account": 0, "user_id": 17}
        with patch.object(isolated_compat, "_call", side_effect=account_call):
            modules = isolated_compat._make_modules()
            config_class = modules["org.telegram.messenger"].UserConfig
            self.assertEqual(config_class.selectedAccount, 0)
            self.assertEqual(config_class.getInstance(0).getClientUserId(), 17)
            self.assertEqual(modules["client_utils"].get_selected_account(), 0)
            with self.assertRaises(PermissionError):
                config_class.getInstance(1)
            with self.assertRaises(PermissionError):
                config_class.getInstance(True)
        self.assertTrue(all(call == ("client.account", {}) for call in calls))
        self.assertTrue(isolation_classifier.check(
            "from org.telegram.messenger import UserConfig\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])

    def test_safe_call_matches_sdk_failure_handling(self):
        import isolated_compat
        safe_call = isolated_compat._make_modules()["android_utils"].safe_call
        self.assertEqual(safe_call(lambda a, b=0: a + b, 2, b=3), 5)
        self.assertIsNone(safe_call(None))
        with patch.object(isolated_compat, "_log") as log:
            self.assertIsNone(safe_call(lambda: 1 / 0))
            log.assert_called_once()

    def test_runnable_matches_android_utils_interface(self):
        import isolated_compat
        android = isolated_compat._make_modules()["android_utils"]
        seen = []
        task = android.R(lambda: seen.append(1))
        task.run()
        android.run_on_ui_thread(task)
        self.assertEqual(seen, [1, 1])
        self.assertIsNone(android.run_on_ui_thread(None))
        with patch.object(isolated_compat, "_log") as log:
            self.assertIsNone(android.run_on_ui_thread(lambda: 1 / 0))
            log.assert_called_once()
        with patch.object(isolated_compat, "_log") as log:
            android.R(lambda: 1 / 0).run()
            log.assert_called_once()

    def test_android_click_listener_invokes_callback(self):
        import isolated_compat
        import isolated_ui
        listener = isolated_compat._make_modules()["android_utils"].OnClickListener
        seen = []
        view = isolated_ui.View()
        view.setOnClickListener(listener(lambda clicked: seen.append(clicked)))
        isolated_ui._invoke(view._click, "onClick", view)
        self.assertEqual(seen, [view])
        with patch.object(isolated_compat, "_log") as log:
            self.assertIsNone(listener(lambda _: 1 / 0).onClick(view))
            log.assert_called_once()
        self.assertTrue(isolation_classifier.check(
            "from android_utils import OnClickListener\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])

    def test_markdown_parser_is_available_to_worker(self):
        import isolated_plugin_worker as worker
        source = """
from markdown_utils import parse_markdown
def on_start(result):
    parsed = parse_markdown("**hello**")
    result.append((parsed.text, len(parsed.entities)))
"""
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "plugin.py"
            entry.write_text(source, encoding="utf-8")
            result = []
            with patch.object(worker, "PLUGIN_ENTRY", str(entry)), patch.object(
                    worker, "PLUGIN_MODULE", "test_isolated_markdown_plugin"):
                try:
                    worker._load_plugin(result)
                finally:
                    sys.modules.pop("test_isolated_markdown_plugin", None)
            self.assertEqual(result, [("hello", 1)])
        self.assertTrue(isolation_classifier.check(
            "from markdown_utils import parse_markdown\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])

    def test_android_utilities_dp_and_unsupported_methods(self):
        import isolated_compat
        import isolated_ui
        cls = isolated_compat._make_modules()["org.telegram.messenger"].AndroidUtilities
        with patch.object(isolated_ui, "_metrics", {"dp": 1.5}):
            self.assertEqual(cls.dp(12), 18)
        prefix = ("from org.telegram.messenger import AndroidUtilities as AU\n"
                  "from base_plugin import BasePlugin\nclass P(BasePlugin): pass\n")
        self.assertTrue(isolation_classifier.check(prefix + "AU.dp(12)")[0])
        ran = []
        cls.runOnUIThread(lambda: ran.append(1))
        self.assertEqual(ran, [1])
        self.assertTrue(isolation_classifier.check(prefix + "AU.runOnUIThread(lambda: None)")[0])
        self.assertTrue(isolation_classifier.check(prefix + "AU.addToClipboard('x')")[0])

    def test_messages_controller_uses_limited_peer_capabilities(self):
        import isolated_compat
        calls = []
        def call(capability, args):
            calls.append((capability, args))
            if capability == "client.account":
                return {"account": 0, "user_id": 17}
            if capability == "users.get":
                return {"id": args["id"], "name": "Alice", "type": "user"}
            if capability == "chats.get":
                return {"id": args["id"], "name": "Group", "type": "chat"}
            raise AssertionError(capability)
        with patch.object(isolated_compat, "_call", side_effect=call):
            modules = isolated_compat._make_modules()
            controller = modules["client_utils"].get_messages_controller()
            self.assertIsInstance(controller, isolated_compat.SavedTagsController)
            cls = modules["org.telegram.messenger"].MessagesController
            self.assertEqual(cls.getClass().getName(), "org.telegram.messenger.MessagesController")
            self.assertEqual(cls.getDeclaredMethod("getSavedTagName").getName(), "getSavedTagName")
            self.assertEqual(controller.getUser(12).name, "Alice")
            chat = controller.getChat(34)
            self.assertEqual(chat.id, 34)
            self.assertEqual(chat.title, "Group")
            with self.assertRaises(PermissionError):
                modules["org.telegram.messenger"].MessagesController.getInstance(1)
            with self.assertRaises(AttributeError):
                controller.openByUserName("x")
        self.assertIn(("users.get", {"id": 12}), calls)
        self.assertIn(("chats.get", {"id": 34}), calls)
        self.assertTrue(isolation_classifier.check(
            "from client_utils import get_messages_controller\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])
        accepted, reasons = isolation_classifier.check(
            "from client_utils import get_messages_controller as factory\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass\n"
            "mc = factory()\nmc.openByUserName('x')")
        self.assertFalse(accepted)
        self.assertIn("MessagesController.openByUserName", reasons)
        accepted, reasons = isolation_classifier.check(
            "from org.telegram.messenger import MessagesController as MC\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass\n"
            "MC.getInstance(0).openByUserName('x')")
        self.assertFalse(accepted)
        self.assertIn("MessagesController.openByUserName", reasons)
        accepted, reasons = isolation_classifier.check(
            "from client_utils import get_messages_controller\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass\n"
            "get_messages_controller().openByUserName('x')")
        self.assertFalse(accepted)
        self.assertIn("MessagesController.openByUserName", reasons)

    def test_hash_map_worker_shim(self):
        import isolated_compat
        modules = isolated_compat._make_modules()
        HashMap = modules["java.util"].HashMap
        self.assertIs(modules["java"].jclass("java.util.HashMap"), HashMap)
        values = HashMap(4)
        self.assertTrue(values.isEmpty())
        self.assertIsNone(values.put("a", 1))
        self.assertEqual(values.put("a", 2), 1)
        values.putAll({"b": 3})
        self.assertTrue(values.containsKey("a"))
        self.assertTrue(values.containsValue(3))
        self.assertEqual(values.size(), 2)
        self.assertEqual(set(values.keySet()), {"a", "b"})
        self.assertEqual(values.remove("b"), 3)
        self.assertIsNone(values.remove("unknown"))
        self.assertTrue(isolation_classifier.check(
            "from java.util import HashMap\nfrom base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])

    def test_memory_archives_and_queue_work_in_worker(self):
        import isolated_plugin_worker as worker
        source = """
import queue, gzip, zipfile, io
def on_start(result):
    q = queue.Queue()
    q.put(gzip.decompress(gzip.compress(b"worker")))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("test.txt", q.get())
    with zipfile.ZipFile(io.BytesIO(buffer.getvalue())) as archive:
        result.append(archive.read("test.txt"))
"""
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "plugin.py"
            entry.write_text(source, encoding="utf-8")
            result = []
            with patch.object(worker, "PLUGIN_ENTRY", str(entry)), patch.object(
                    worker, "PLUGIN_MODULE", "test_isolated_archive_plugin"):
                try:
                    worker._load_plugin(result)
                finally:
                    sys.modules.pop("test_isolated_archive_plugin", None)
        self.assertEqual(result, [b"worker"])
        self.assertTrue(isolation_classifier.check(
            "import queue, gzip, zipfile\n"
            "from base_plugin import BasePlugin\nclass P(BasePlugin): pass")[0])

    def test_worker_loads_and_executes_standard_library_imports(self):
        import isolated_plugin_worker as worker
        source = """
import sys, io, ast, platform, errno, stat, shutil, argparse
from xml.sax.saxutils import escape
def on_start(result):
    result.append((ast.literal_eval("[1, 2]"), escape("a&b"), io.StringIO("ok").read()))
"""
        with tempfile.TemporaryDirectory() as directory:
            entry = Path(directory) / "plugin.py"
            entry.write_text(source, encoding="utf-8")
            result = []
            with patch.object(worker, "PLUGIN_ENTRY", str(entry)), patch.object(
                    worker, "PLUGIN_MODULE", "test_isolated_stdlib_plugin"):
                try:
                    worker._load_plugin(result)
                finally:
                    sys.modules.pop("test_isolated_stdlib_plugin", None)
            self.assertEqual(result, [([1, 2], "a&amp;b", "ok")])


if __name__ == "__main__":
    unittest.main()
