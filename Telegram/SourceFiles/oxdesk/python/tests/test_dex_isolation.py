from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import isolation_classifier


class DexIsolationTests(unittest.TestCase):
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
