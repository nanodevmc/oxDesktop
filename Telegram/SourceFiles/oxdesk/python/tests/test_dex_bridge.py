import hashlib
import base64
import importlib.util
from pathlib import Path
import struct
import sys
import types
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[5]
SDK = ROOT / "Telegram/SourceFiles/oxdesk/python"
DEXTRACE = ROOT / "Telegram/ThirdParty/DexTrace"
sys.path[:0] = [str(SDK), str(DEXTRACE / "src")]
if "_extera" not in sys.modules:
    native = types.ModuleType("_extera")
    native.log = lambda message: None
    sys.modules["_extera"] = native

spec = importlib.util.spec_from_file_location("dex_factory", DEXTRACE / "tests/fixtures/dex_factory.py")
factory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(factory)

import base_plugin
import dex_bridge
import oxd_java
from dextrace.core.dex_code_map import build_sig_to_codeoff_map
from dextrace.core.dex_resolver import DexResolver


def patch_dex_file(data):
    def read(capability, args):
        if capability != "files.read" or data is None:
            raise PermissionError("File unavailable")
        offset = args["offset"]
        return base64.b64encode(data[offset:offset + 30000]).decode("ascii")
    return patch("isolated_dex._file_call", side_effect=read)


def fixture(answer=True):
    raw = factory.build_minimal_test_dex()
    offset = build_sig_to_codeoff_map(raw, DexResolver(raw))["LTest;-><init>()V"]
    data = bytearray(raw)
    if answer:
        data = data.replace(b"\x01V\x00", b"\x01I\x00").replace(b"\x06<init>\x00", b"\x06answer\x00")
        struct.pack_into("<H", data, offset + 2, 0)
        struct.pack_into("<HHH", data, offset + 16, 0x0013, 42, 0x000F)
    else:
        struct.pack_into("<H", data, offset + 16, 0x000E)
    data[12:32] = hashlib.sha1(data[32:]).digest()
    struct.pack_into("<I", data, 8, zlib.adler32(data[12:]) & 0xFFFFFFFF)
    return bytes(data)


class DexBridgeTests(unittest.TestCase):
    def test_bundled_tl_schema_matches_client(self):
        import tl_runtime

        native = ROOT / "Telegram/SourceFiles/mtproto/scheme/api.tl"
        bundled = SDK / "tl/api.tl"
        self.assertEqual(native.read_text(encoding="utf-8"), bundled.read_text(encoding="utf-8"))
        tl_runtime.ensure_loaded()
        self.assertEqual(tl_runtime._combinators_by_id[0x12C774AD].name, "userFull")

    def test_string_builder_appendable_bridge(self):
        for isolated in (False, True):
            with self.subTest(isolated=isolated):
                module = dex_bridge.DexModule(fixture(), isolated=isolated)
                heap, registry = module._vm._heap, module._vm._stub_registry
                builder = heap.allocate("Ljava/lang/StringBuilder;", "")
                append = registry["Ljava/lang/StringBuilder;->append(C)Ljava/lang/Appendable;"]
                self.assertEqual(append([builder, ord("A")], heap, []).handle, builder)
                append([builder, 0x03B1], heap, [])
                self.assertEqual(heap.get_value(builder), "A\u03b1")
    def test_isolated_graphics_and_java_bindings(self):
        from types import SimpleNamespace
        import dex_isolated_graphics

        module = dex_bridge.DexModule(fixture(), isolated=True)
        signatures = [
            "Landroid/graphics/Paint;-><init>()V",
            "Landroid/graphics/Paint;->setColor(I)V",
            "Landroid/graphics/Paint;->getColor()I",
            "Landroid/graphics/Color;->rgb(III)I",
        ]
        resolver = SimpleNamespace(
            _hdr=SimpleNamespace(method_ids_size=len(signatures), field_ids_size=0),
            get_method_sig=signatures.__getitem__)
        registry = module._vm._stub_registry
        dex_isolated_graphics.register(registry, module, resolver)
        heap = module._vm._heap
        paint = heap.allocate("Landroid/graphics/Paint;")
        registry[signatures[0]]([paint], heap, [])
        registry[signatures[1]]([paint, 123], heap, [])
        self.assertEqual(registry[signatures[2]]([paint], heap, []).value, 123)
        self.assertEqual(registry[signatures[3]]([1, 2, 3], heap, []).value, 0xff010203)
        self.assertIn("Ljava/lang/String;->substring(I)Ljava/lang/String;", registry)

    def test_isolated_buffers_and_parent_first_loading(self):
        from isolated_dex import ByteBuffer, InMemoryDexClassLoader

        buffer = ByteBuffer.allocate(4).put([1, -1, 3]).flip()
        self.assertEqual(buffer.remaining(), 3)
        self.assertEqual(buffer.get(), 1)
        self.assertEqual(buffer.get(), -1)
        self.assertEqual(buffer.rewind().get(2), 3)
        parent = InMemoryDexClassLoader(ByteBuffer.wrap(fixture()))
        child = InMemoryDexClassLoader([ByteBuffer.wrap(fixture())], parent)
        self.assertIs(child.loadClass("Test").module, parent.module)

<<<<<<< HEAD
=======
    def test_isolated_loader_falls_back_when_parent_raises_java_class_not_found(self):
        from isolated_dex import ByteBuffer, InMemoryDexClassLoader
        from _compat import ClassNotFoundException

        class JavaStyleParent:
            def loadClass(self, name, resolve=False):
                raise ClassNotFoundException(str(name))

        loader = InMemoryDexClassLoader(ByteBuffer.wrap(fixture()), JavaStyleParent())
        self.assertEqual(loader.loadClass("Test").getMethod("answer").invoke(None), 42)

>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
    def test_isolated_dex_looper_and_handler_stay_worker_local(self):
        module = dex_bridge.DexModule(fixture(), isolated=True)
        heap, registry = module._vm._heap, module._vm._stub_registry
        main = registry["Landroid/os/Looper;->getMainLooper()Landroid/os/Looper;"]([], heap, [])
        handler = heap.allocate("Landroid/os/Handler;")
        registry["Landroid/os/Handler;-><init>(Landroid/os/Looper;)V"](
            [handler, main.handle], heap, [])
        self.assertEqual(heap.get_value(handler), main.handle)
        self.assertIn("Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z", registry)
        self.assertIn("Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z", registry)
        self.assertIn("Landroid/os/Handler;->removeCallbacks(Ljava/lang/Runnable;)V", registry)

    def test_isolated_dex_clocks_use_real_time(self):
        import time
        module = dex_bridge.DexModule(fixture(), isolated=True)
        heap, registry = module._vm._heap, module._vm._stub_registry
        clock = registry["Ljava/lang/System;->currentTimeMillis()J"]
        before = int(time.time() * 1000)
        actual = clock([], heap, []).value
        after = int(time.time() * 1000)
        self.assertLessEqual(before, actual)
        self.assertLessEqual(actual, after)
        uptime = registry["Landroid/os/SystemClock;->uptimeMillis()J"]
        start = uptime([], heap, []).value
        self.assertGreaterEqual(uptime([], heap, []).value, start)

    def test_isolated_java_math_max_preserves_float_semantics(self):
        module = dex_bridge.DexModule(fixture(), isolated=True)
        heap, registry = module._vm._heap, module._vm._stub_registry
        maximum = registry["Ljava/lang/Math;->max(FF)F"]
        def bits(value):
            return struct.unpack("<I", struct.pack("<f", value))[0]
        self.assertEqual(maximum([bits(-2.0), bits(3.0)], heap, []).value, bits(3.0))
        self.assertEqual(maximum([bits(-0.0), bits(0.0)], heap, []).value, bits(0.0))
        self.assertEqual(maximum([bits(0.0), bits(-0.0)], heap, []).value, bits(0.0))
        self.assertEqual(maximum([0x7FC00001, bits(2.0)], heap, []).value, 0x7FC00001)

    def test_isolated_object_class_uses_vm_heap_only(self):
        from dextrace.vm.signals import _ThrowSignal
        module = dex_bridge.DexModule(fixture(), isolated=True)
        heap, registry = module._vm._heap, module._vm._stub_registry
        instance = heap.allocate("Lcom/example/Thing;")
        get_class = registry["Ljava/lang/Object;->getClass()Ljava/lang/Class;"]
        name = registry["Ljava/lang/Class;->getName()Ljava/lang/String;"]
        cls = get_class([instance], heap, []).handle
        self.assertEqual(heap.get_value(name([cls], heap, []).handle), "com.example.Thing")
        array = heap.allocate_array("[Ljava/lang/String;", 0)
        array_cls = get_class([array], heap, []).handle
        self.assertEqual(heap.get_value(name([array_cls], heap, []).handle),
                         "[Ljava.lang.String;")
        with self.assertRaises(_ThrowSignal):
            get_class([0], heap, [])

    def test_isolated_bytebuffer_bulk_operations_and_bounds(self):
        from isolated_dex import ByteBuffer

        buffer = ByteBuffer.allocate(4).put([7, -1, 3, 5], 1, 2).flip()
        target = [0, 0, 0, 0]
        self.assertIs(buffer.get(target, 1, 2), buffer)
        self.assertEqual(target, [0, -1, 3, 0])
        buffer.rewind()
        out = bytearray(2)
        buffer.get(out)
        self.assertEqual(out, bytes([255, 3]))
        buffer.rewind()
        with self.assertRaises(IndexError):
            buffer.get(bytearray(3))
        self.assertEqual(buffer.position(), 0)
        with self.assertRaises(IndexError):
            buffer.put([1, 2], 1, 2)
        self.assertEqual(buffer.position(), 0)

    def test_isolated_jclass_loader_pattern_from_public_plugins(self):
        import isolated_ui

        modules = isolated_ui.modules({
            "java": types.SimpleNamespace(jclass=lambda name: None),
            "hook_utils": types.SimpleNamespace(),
        })
        jclass = modules["java"].jclass
        context = jclass("org.telegram.messenger.ApplicationLoader").applicationContext
        loader = jclass("dalvik.system.InMemoryDexClassLoader")(
            jclass("java.nio.ByteBuffer").wrap(fixture()), context.getClassLoader())
        self.assertTrue(loader.module.isolated)
        methods = {}
        for method in loader.loadClass("Test").getDeclaredMethods():
            method.setAccessible(True)
            methods[str(method.getName())] = method
        self.assertEqual(methods["answer"].invoke(None), 42)

    def test_isolated_java_constants_are_limited_to_known_fields(self):
        from isolated_dex import initialize_standard_fields

        signatures = ["Ljava/util/Locale;->US:Ljava/util/Locale;",
                      "Ljava/nio/charset/StandardCharsets;->UTF_8:Ljava/nio/charset/Charset;",
                      "Ljava/util/Locale;->US:Ljava/lang/Object;",
                      "Landroid/content/Context;->SECRET:Ljava/lang/String;"]
        heap = types.SimpleNamespace(allocate=lambda owner, value: (owner, value))
        vm = types.SimpleNamespace(_heap=heap, _static_fields={})
        resolver = types.SimpleNamespace(
            _hdr=types.SimpleNamespace(field_ids_size=len(signatures)),
            get_field_sig=signatures.__getitem__)
        initialize_standard_fields(vm, resolver)
        self.assertEqual(vm._static_fields, {
            signatures[0]: ("Ljava/util/Locale;", "en_US"),
            signatures[1]: ("Ljava/nio/charset/Charset;", "UTF-8"),
        })

    def test_isolated_dex_archive_runs_and_rejects_duplicate_entries(self):
        import io
        import warnings
        import zipfile
        from unittest.mock import patch
        from isolated_dex import DexClassLoader

        def archive(duplicate=False):
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as package:
                package.writestr("classes.dex", fixture())
                if duplicate:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", UserWarning)
                        package.writestr("classes.dex", fixture())
            return output.getvalue()

        with patch_dex_file(archive()):
            loader = DexClassLoader("plugin/test.apk")
        self.assertTrue(loader.module.isolated)
        self.assertEqual(loader.loadClass("Test").getMethod("answer").invoke(None), 42)
        with patch_dex_file(archive(True)):
            with self.assertRaises(ValueError):
                DexClassLoader("plugin/test.apk")
        with patch_dex_file(None):
            with self.assertRaises(PermissionError):
                DexClassLoader("outside/test.apk")

    def test_isolated_multidex_is_ordered_and_bounded(self):
        import io
        import zipfile
        from unittest.mock import patch
        from isolated_dex import DexClassLoader

        def archive(entries):
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as package:
                for name, value in entries:
                    package.writestr(name, value)
            return output.getvalue()

        seen = []
        def module(data, isolated):
            self.assertTrue(isolated)
            seen.append(bytes(data))
            return types.SimpleNamespace(load_class=lambda name: None)

        payload = archive([("classes10.dex", b"ten"), ("classes2.dex", b"two"),
                           ("classes.dex", b"one"), ("unrelated.dex", b"ignored")])
        with patch_dex_file(payload), \
                patch.object(dex_bridge, "DexModule", side_effect=module):
            DexClassLoader("plugin/test.apk")
        self.assertEqual(seen, [b"one", b"two", b"ten"])
        with patch_dex_file(archive([("classes2.dex", b"x")])):
            with self.assertRaises(ValueError):
                DexClassLoader("plugin/test.apk")
        many = [("classes.dex", b"x")] + [(f"classes{i}.dex", b"x") for i in range(2, 34)]
        with patch_dex_file(archive(many)):
            with self.assertRaises(ValueError):
                DexClassLoader("plugin/test.apk")

    def test_isolated_network_uses_broker(self):
        from unittest.mock import patch
        import isolated_requests

        module = dex_bridge.DexModule(fixture(), isolated=True)
        heap, registry = module._vm._heap, module._vm._stub_registry
        connection = heap.allocate("Ljava/net/URLConnection;", {
            "url": "https://example.org", "headers": {}, "timeout": 1})
        calls = []

        def call(capability, args):
            calls.append(capability)
            if capability == "http.open":
                return {"id": "a" * 32, "status": 200, "headers": []}
            if capability == "http.read":
                return "aGVsbG8=" if calls.count(capability) == 1 else ""
            return True

        with patch.object(isolated_requests, "_call", call), patch(
                "urllib.request.urlopen", side_effect=AssertionError("direct network")):
            result = registry["Ljava/net/URLConnection;->getInputStream()Ljava/io/InputStream;"](
                [connection], heap, [])
        self.assertEqual(heap.get_value(result.handle).read(), b"hello")
        self.assertIn("http.open", calls)

    def test_isolated_dex_has_no_client_registry(self):
        from isolated_dex import ByteBuffer, InMemoryDexClassLoader

        loader = InMemoryDexClassLoader(ByteBuffer.wrap(fixture()))
        self.assertTrue(loader.module.isolated)
        self.assertEqual(loader.loadClass("Test").getMethod("answer").invoke(None), 42)
        self.assertFalse(any("org/telegram/" in signature
                             for signature in loader.module._vm._stub_registry))

    def test_android_subclasses_and_interfaces_are_assignable(self):
        module = dex_bridge.DexModule(fixture())
        hierarchy = module._vm._hierarchy
        self.assertTrue(hierarchy.is_subtype("Landroid/widget/FrameLayout;", "Landroid/view/View;"))
        self.assertTrue(hierarchy.is_subtype("Landroid/app/Activity;", "Landroid/content/Context;"))
        self.assertTrue(hierarchy.is_subtype("Landroid/view/animation/BaseInterpolator;",
                                             "Landroid/animation/TimeInterpolator;"))
        self.assertFalse(hierarchy.is_subtype("Landroid/widget/FrameLayout;", "Ljava/lang/String;"))

    def test_high16_constants_are_shifted_once(self):
        from dextrace.vm.register_file import RegisterFile
        from dextrace.vm.state import VMState
        from dextrace.dalvik.types import DecodedInsn

        module = dex_bridge.DexModule(fixture())
        state = VMState(registers=RegisterFile(4), pc=0)
        instruction = DecodedInsn(0, 0, 0, "const/high16", "21h", 2, ["v0"], param=0x80000)
        module._vm._eval["const/high16"](instruction, state)
        self.assertEqual(state.registers.get(0), 0x80000)
        module._vm._eval["const-wide/high16"](instruction, state)
        self.assertEqual(state.registers.get_wide(0), 0x0008000000000000)

    def test_in_memory_loader_and_execution(self):
        loader = oxd_java.InMemoryDexClassLoader(oxd_java.ByteBuffer.wrap(fixture()))
        cls = loader.loadClass("Test")
        self.assertEqual(cls.getName(), "Test")
        self.assertEqual(cls.getMethod("answer").invoke(None), 42)
        self.assertEqual(cls.getMethod("answer", []).invoke(None, []), 42)
        with self.assertRaises(Exception):
            cls.getMethod("answer", "int")
        with self.assertRaises(ValueError):
            dex_bridge.DexModule(fixture()[:-1])

    def test_constructor(self):
        cls = dex_bridge.DexModule(fixture(False)).load_class("Test")
        self.assertEqual(cls.newInstance().getClass().getName(), "Test")

    def test_network_wait_does_not_block_other_dex_calls(self):
        import threading
        from io import BytesIO
        from unittest.mock import patch

        module = dex_bridge.DexModule(fixture())
        heap, registry = module._vm._heap, module._vm._stub_registry
        connection = heap.allocate("Ljava/net/URLConnection;", {
            "url": "https://example.org", "headers": {}, "timeout": 1})
        started, release, acquired = (threading.Event() for _ in range(3))

        def fetch(*args, **kwargs):
            started.set()
            release.wait(5)
            return BytesIO(b"response")

        def request():
            with module._lock:
                registry["Ljava/net/URLConnection;->getInputStream()Ljava/io/InputStream;"](
                    [connection], heap, [])

        def access():
            with module._lock:
                acquired.set()

        with patch("urllib.request.urlopen", side_effect=fetch):
            import dex_java
            network = {}
            dex_java.register_network(network, module)
            registry.update(network)
            worker = threading.Thread(target=request)
            reader = threading.Thread(target=access)
            worker.start()
            try:
                self.assertTrue(started.wait(2))
                reader.start()
                self.assertTrue(acquired.wait(2))
            finally:
                release.set()
                worker.join(5)
                if reader.ident is not None:
                    reader.join(5)

    def test_hooks_and_unhook(self):
        cls = dex_bridge.DexModule(fixture()).load_class("Test")
        method = cls.getMethod("answer")
        plugin = base_plugin.BasePlugin()
        plugin.id = "test"
        events = []

        def before(param):
            events.append("before")

        def after(param):
            events.append(param.getResult())
            param.setResult(43)

        token = plugin.hook_method(method, before=before, after=after)
        self.assertEqual(method.invoke(None), 43)
        stub = method.module._vm._stub_registry[method.sig]
        self.assertEqual(stub([], method.module._vm._heap, []).value, 43)
        self.assertEqual(events, ["before", 42, "before", 42])
        token.unhook()
        self.assertEqual(method.invoke(None), 42)
        self.assertNotIn(method.sig, method.module._vm._stub_registry)

    def test_file_access_is_scoped_to_the_owner(self):
        import tempfile
        import extera_host
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as temp, patch.object(extera_host, "PLUGINS_DIR", temp):
            root = Path(temp) / ".data" / "test"
            root.mkdir(parents=True)
            with extera_host._plugin_context("test"):
                module = dex_bridge.DexModule(fixture())
                heap, registry = module._vm._heap, module._vm._stub_registry
                writer = heap.allocate("Ljava/io/FileWriter;")
                path = heap.allocate("Ljava/lang/String;", str(root / "data.txt"))
                registry["Ljava/io/FileWriter;-><init>(Ljava/lang/String;)V"]([writer, path], heap, [])
                printer = heap.allocate("Ljava/io/PrintWriter;")
                registry["Ljava/io/PrintWriter;-><init>(Ljava/io/Writer;)V"]([printer, writer], heap, [])
                line = heap.allocate("Ljava/lang/String;", "hello")
                registry["Ljava/io/PrintWriter;->println(Ljava/lang/String;)V"]([printer, line], heap, [])
                registry["Ljava/io/PrintWriter;->close()V"]([printer], heap, [])
                self.assertEqual((root / "data.txt").read_text(), "hello\n")
                outside = heap.allocate("Ljava/lang/String;", str(Path(temp) / "outside.txt"))
                with self.assertRaises(PermissionError):
                    registry["Ljava/io/FileReader;-><init>(Ljava/lang/String;)V"]([writer, outside], heap, [])
                cache = Path(temp) / ".cache" / "test" / "code_cache"
                cache.mkdir(parents=True)
                import dex_java
                self.assertEqual(dex_java.plugin_path(cache, "test"), cache)
            with extera_host._plugin_context("other"):
                with self.assertRaises(PermissionError):
                    registry["Ljava/io/FileReader;-><init>(Ljava/lang/String;)V"]([writer, path], heap, [])

    def test_collection_operations(self):
        module = dex_bridge.DexModule(fixture())
        heap = module._vm._heap
        registry = module._vm._stub_registry
        handle = heap.allocate("Ljava/util/ArrayList;")
        item = heap.allocate("Ljava/lang/String;", "hello")
        registry["Ljava/util/ArrayList;-><init>()V"]([handle], heap, [])
        registry["Ljava/util/List;->add(Ljava/lang/Object;)Z"]([handle, item], heap, [])
        result = registry["Ljava/util/List;->get(I)Ljava/lang/Object;"]([handle, 0], heap, [])
        self.assertEqual(heap.get_value(result.handle), "hello")
        self.assertEqual(registry["Ljava/util/List;->size()I"]([handle], heap, []).value, 1)

    def test_isolated_concurrent_hash_map_remove(self):
        module = dex_bridge.DexModule(fixture(), isolated=True)
        heap, registry = module._vm._heap, module._vm._stub_registry
        owner = "Ljava/util/concurrent/ConcurrentHashMap;->"
        mapping = heap.allocate("Ljava/util/concurrent/ConcurrentHashMap;")
        first = heap.allocate("Ljava/lang/String;", "key")
        equal_key = heap.allocate("Ljava/lang/String;", "key")
        value = heap.allocate("Ljava/lang/String;", "value")
        registry[owner + "<init>()V"]([mapping], heap, [])
        registry[owner + "put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;"](
            [mapping, first, value], heap, [])
        remove = registry[owner + "remove(Ljava/lang/Object;)Ljava/lang/Object;"]
        self.assertEqual(remove([mapping, equal_key], heap, []).handle, value)
        self.assertEqual(remove([mapping, equal_key], heap, []).handle, 0)
        self.assertEqual(registry[owner + "size()I"]([mapping], heap, []).value, 0)

    def test_isolated_message_digest_update_and_reset(self):
        from dextrace.vm.signals import _ThrowSignal
        module = dex_bridge.DexModule(fixture(), isolated=True)
        heap, registry = module._vm._heap, module._vm._stub_registry
        owner = "Ljava/security/MessageDigest;->"
        name = heap.allocate("Ljava/lang/String;", "SHA-256")
        digest = registry[owner + "getInstance(Ljava/lang/String;)Ljava/security/MessageDigest;"](
            [name], heap, []).handle
        payload = heap.allocate_array("[B", 3)
        heap.get_array(payload)[:] = [97, 98, 99]
        update = registry[owner + "update([B)V"]
        finish = registry[owner + "digest()[B"]
        update([digest, payload], heap, [])
        actual = finish([digest], heap, []).handle
        self.assertEqual(bytes(value & 255 for value in heap.get_array(actual)),
                         hashlib.sha256(b"abc").digest())
        empty = finish([digest], heap, []).handle
        self.assertEqual(bytes(value & 255 for value in heap.get_array(empty)),
                         hashlib.sha256(b"").digest())
        update([digest, payload], heap, [])
        combined = registry[owner + "digest([B)[B"]([digest, payload], heap, []).handle
        self.assertEqual(bytes(value & 255 for value in heap.get_array(combined)),
                         hashlib.sha256(b"abcabc").digest())
        shake = heap.allocate("Ljava/lang/String;", "shake_128")
        with self.assertRaises(_ThrowSignal):
            registry[owner + "getInstance(Ljava/lang/String;)Ljava/security/MessageDigest;"](
                [shake], heap, [])

    def test_graphics_bindings_and_float_values(self):
        from types import SimpleNamespace
        from dex_framework import register_framework

        module = dex_bridge.DexModule(fixture())
        signatures = [
            "Landroid/graphics/Paint;-><init>(I)V",
            "Landroid/graphics/Paint;->setTextSize(F)V",
            "Landroid/graphics/Paint;->measureText(Ljava/lang/String;)F",
        ]
        resolver = SimpleNamespace(_hdr=SimpleNamespace(method_ids_size=len(signatures)),
                                   get_method_sig=lambda index: signatures[index])
        registry = {}
        register_framework(registry, module, resolver)
        heap = module._vm._heap
        paint = heap.allocate("Landroid/graphics/Paint;")
        registry[signatures[0]]([paint, 1], heap, [])
        registry[signatures[1]]([paint, module._to_vm(24.5, "F")], heap, [])
        self.assertEqual(heap.get_value(paint).value.text_size, 24.5)
        self.assertEqual(module._from_vm(module._to_vm(-2.5, "F"), "F"), -2.5)

    def test_lru_cache_evicts_least_recently_used(self):
        module = dex_bridge.DexModule(fixture())
        heap, registry = module._vm._heap, module._vm._stub_registry
        cache = heap.allocate("Landroid/util/LruCache;")
        keys = [heap.allocate("Ljava/lang/String;", key) for key in ("a", "b", "c")]
        prefix = "Landroid/util/LruCache;->"
        registry[prefix + "<init>(I)V"]([cache, 2], heap, [])
        put = registry[prefix + "put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;"]
        get = registry[prefix + "get(Ljava/lang/Object;)Ljava/lang/Object;"]
        for key in keys[:2]:
            put([cache, key, key], heap, [])
        get([cache, keys[0]], heap, [])
        put([cache, keys[2], keys[2]], heap, [])
        self.assertEqual(get([cache, keys[1]], heap, []).handle, 0)


if __name__ == "__main__":
    unittest.main()
