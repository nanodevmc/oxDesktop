import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import capability_scan as cs


class ScanCallsTests(unittest.TestCase):
    def native(self, source):
        return cs._scan_source_string(source).get(cs.PERM_NATIVE, [])

    def test_os_system_is_detected(self):
        self.assertIn("os.system", self.native("import os\nos.system('x')"))

    def test_from_os_import_popen_is_detected(self):
        self.assertIn("os.popen", self.native("from os import popen\npopen('x')"))

    def test_import_module_ctypes_is_detected(self):
        found = self.native("import importlib\nimportlib.import_module('ctypes')")
        self.assertIn("ctypes", found)

    def test_dynamic_import_is_flagged(self):
        self.assertIn("dynamic import", self.native("m = 'ct' + 'ypes'\n__import__(m)"))

    def test_harmless_plugin_stays_clean(self):
        self.assertEqual(self.native("import json\nprint(json.dumps({}))"), [])

    def test_generic_transport_request_is_not_message_access(self):
        for source in (
                "manager.sendRequest(request, callback)",
                "manager.send_request(request)",
                "ConnectionsManager.getInstance(account).sendRequest(request)"):
            findings = cs._scan_source_string(source)
            self.assertIn("network", findings, source)
            self.assertNotIn(cs.PERM_MESSAGES_READ, findings, source)
            self.assertNotIn(cs.PERM_MESSAGES_SEND, findings, source)

    def test_concrete_message_operations_keep_message_categories(self):
        read = cs._scan_source_string("messages.getMessages(peer, ids)")
        send = cs._scan_source_string("SendMessagesHelper.sendMessage(params)")
        self.assertIn(cs.PERM_MESSAGES_READ, read)
        self.assertIn(cs.PERM_MESSAGES_SEND, send)


if __name__ == "__main__":
    unittest.main()
