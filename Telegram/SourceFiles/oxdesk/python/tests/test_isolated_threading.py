import os
import queue
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest.mock import patch

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

import isolated_plugin_worker as worker
import isolation_classifier as classifier
import isolation_protocol as protocol


class IsolatedThreadingTests(unittest.TestCase):
    def test_standard_modules_are_compatible(self):
        source = "from threading import Thread\nfrom pathlib import Path\nclass Plugin(BasePlugin): pass\n"
        self.assertEqual(classifier.check(source), (True, []))

    def test_self_contained_archive_uses_entry_source(self):
        layout = {"main": "main.py", "metainfo": "metainfo.json"}
        meta = {"format": "elyx", "elyx": {"layout": layout}}
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "plugin.eaf")
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("main.py", b"\xef\xbb\xbfclass Plugin(BasePlugin): pass\n")
                archive.writestr("metainfo.json", "{}")
            self.assertEqual(classifier.check_file(path, meta), (True, []))
            with zipfile.ZipFile(path, "a") as archive:
                archive.writestr("helper.py", "pass")
            self.assertEqual(classifier.check_file(path, meta),
                             (False, ["archive contains additional files"]))

    def test_invalid_archive_source_is_reported_as_source(self):
        self.assertEqual(classifier.check(b"\xff", {"format": "elyx"}),
                         (False, ["source encoding is invalid"]))

    def test_reader_routes_events_and_concurrent_requests(self):
        incoming = queue.Queue()
        transport = worker._Transport("test", ["host.log"])

        def send(message):
            incoming.put({"version": protocol.PROTOCOL_VERSION, "kind": "response",
                          "id": message["id"], "ok": True,
                          "result": message["args"]["message"], "error": None})

        with patch.object(worker, "_read_frame", side_effect=incoming.get), \
                patch.object(worker, "_write_frame", side_effect=send):
            transport.start_reader()
            incoming.put({"kind": "event", "name": "update"})
            results = []
            threads = [threading.Thread(target=lambda n=n: results.append(
                transport.call("host.log", {"message": str(n)}))) for n in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(2)
                self.assertFalse(thread.is_alive())
            self.assertCountEqual(results, [str(n) for n in range(8)])
            self.assertEqual(transport.next_message()["kind"], "event")
            incoming.put({"kind": "control", "action": "shutdown"})
            self.assertEqual(transport.next_message()["action"], "shutdown")
            with self.assertRaises(protocol.ProtocolError):
                transport.call("host.log", {"message": "closed"})


if __name__ == "__main__":
    unittest.main()
