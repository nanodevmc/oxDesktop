from pathlib import Path
import sys
<<<<<<< HEAD
=======
import tempfile
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
import unittest
import base64
from unittest.mock import patch
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import isolation_classifier
import isolated_dex


class DexIsolationTests(unittest.TestCase):
    def test_file_loader_reads_only_through_plugin_broker(self):
        data = b"dex\n" + b"x" * 40000
        calls = []

        def broker(capability, args):
            calls.append((capability, args))
            if args["path"] != "plugin.dex":
                raise PermissionError()
            offset = args["offset"]
            return base64.b64encode(data[offset:offset + 30000]).decode("ascii")

        bridge = types.SimpleNamespace(_MAX_DEX=8 * 1024 * 1024,
                                       DexModule=lambda data, isolated: data)
        isolated_dex.configure(broker)
        self.addCleanup(isolated_dex.configure, None)
        with patch.dict(sys.modules, {"dex_bridge": bridge}):
            loader = isolated_dex.DexClassLoader("plugin.dex")
            self.assertEqual(loader.module, data)
            self.assertEqual([args["offset"] for _, args in calls], [0, 30000])
            self.assertTrue(all(cap == "files.read" for cap, _ in calls))
            with self.assertRaises(PermissionError):
                isolated_dex.DexClassLoader("outside.dex")

<<<<<<< HEAD
=======
    def test_file_loader_reads_dex_from_private_worker_cache(self):
        data = b"dex\n" + b"x" * 40000
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "wallet.dex"
            path.write_bytes(data)
            bridge = types.SimpleNamespace(_MAX_DEX=8 * 1024 * 1024,
                                           DexModule=lambda data, isolated: data)
            isolated_dex.configure(lambda capability, args: (_ for _ in ()).throw(
                PermissionError("not brokered")))
            self.addCleanup(isolated_dex.configure, None)
            with patch.object(isolated_dex.tempfile, "tempdir", root), \
                    patch.dict(sys.modules, {"dex_bridge": bridge}):
                loader = isolated_dex.DexClassLoader(str(path))
            self.assertEqual(loader.module, data)

>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
    def test_dex_loader_uses_worker_runtime(self):
        source = '''
from base_plugin import BasePlugin
from java import jclass as java_class
class Plugin(BasePlugin):
    def load(self):
        return java_class("dalvik.system.InMemoryDexClassLoader")
'''
        compatible, reasons = isolation_classifier.check(source)
        self.assertTrue(compatible, reasons)

    def test_dynamic_class_name_requires_in_process_runtime(self):
        source = '''
from base_plugin import BasePlugin
from java import jclass
class Plugin(BasePlugin):
    def load(self, name):
        return jclass(name)
'''
        self.assertFalse(isolation_classifier.check(source)[0])

    def test_ordinary_java_lookup_remains_compatible(self):
        source = '''
from base_plugin import BasePlugin
from java import jclass
class Plugin(BasePlugin):
    def load(self):
        return jclass("java.lang.String")
'''
        self.assertTrue(isolation_classifier.check(source)[0])


if __name__ == "__main__":
    unittest.main()
