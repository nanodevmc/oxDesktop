import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

from _native_stub import register

native = types.ModuleType("_extera")
native.log = lambda message: None
native.plugins_changed = lambda: None
register(native)

import extera_host as host


class PluginRefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(host, "PLUGINS_DIR", self.temp.name).start()
        patch.object(host, "SETTINGS_DIR", self.temp.name).start()
        patch.object(host, "_records", {}).start()
        patch.object(host, "_safe_mode", False).start()
        patch.object(host, "_install_plugin_importer").start()
        self.activate = patch.object(host, "_activate").start()
<<<<<<< HEAD
=======
        self.enqueue = patch.object(host, "_enqueue_activation").start()
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
        self.deactivate = patch.object(host, "_deactivate", return_value=False).start()

    def write_plugin(self, version):
        path = os.path.join(self.temp.name, "sample.plugin")
        with open(path, "w", encoding="utf-8") as file:
            file.write('__id__ = "sample"\n__version__ = "' + version + '"\n')
        return path

    def test_new_changed_and_removed(self):
        path = self.write_plugin("1.0")
        self.assertEqual(host._refresh({})["errors"], 0)
        self.assertFalse(host.is_enabled("sample"))
        first = host._records["sample"]
        host._set_enabled_state("sample", True)
        stat = os.stat(path)
        self.write_plugin("1.1")
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        host._refresh({})
        self.assertEqual(host._records["sample"].meta["version"], "1.1")
        self.assertIsNot(host._records["sample"], first)
<<<<<<< HEAD
        self.activate.assert_called_once_with(host._records["sample"])
=======
        self.enqueue.assert_called_once_with(host._records["sample"])
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
        self.deactivate.reset_mock()
        host._refresh({})
        self.deactivate.assert_not_called()
        os.remove(path)
        host._refresh({})
        self.assertNotIn("sample", host._records)

    def test_invalid_update_keeps_previous_record(self):
        path = self.write_plugin("1.0")
        host._refresh({})
        first = host._records["sample"]
        with open(path, "w", encoding="utf-8") as file:
            file.write("not valid metadata")
        self.assertEqual(host._refresh({})["errors"], 1)
        self.assertIs(host._records["sample"], first)
        self.deactivate.assert_not_called()

    def test_stopping_worker_is_not_replaced(self):
        self.write_plugin("1.0")
        host._refresh({})
        first = host._records["sample"]
        self.write_plugin("1.1")
        self.deactivate.return_value = True
        self.assertEqual(host._refresh({})["errors"], 1)
        self.assertIs(host._records["sample"], first)

    def test_manual_refresh_reloads_only_enabled_plugins(self):
        self.write_plugin("1.0")
        host._refresh({})
        record = host._records["sample"]
        host._refresh({"reload_enabled": True})
        self.deactivate.assert_not_called()
        host._set_enabled_state("sample", True)
        host._refresh({"reload_enabled": True})
        self.deactivate.assert_called_once_with(record)
<<<<<<< HEAD
        self.activate.assert_called_once_with(record)
=======
        self.enqueue.assert_called_once_with(record)
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d

    def test_reload_waits_for_stopping_worker(self):
        self.write_plugin("1.0")
        host._refresh({})
        host._set_enabled_state("sample", True)
        self.deactivate.return_value = True
        host._reload({"id": "sample"})
        self.activate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
