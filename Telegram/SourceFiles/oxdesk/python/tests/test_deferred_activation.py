import os
import sys
<<<<<<< HEAD
=======
import threading
import time
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
import types
import unittest

SDK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class DeferredActivationTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, SDK)
        sys.modules.setdefault("_extera", types.SimpleNamespace(log=lambda m: None))
        import extera_host
        self.host = extera_host
        self.activated = []
        self._orig = (extera_host._activate, extera_host.is_enabled,
<<<<<<< HEAD
                      dict(extera_host._records))
        extera_host._activate = lambda r: self.activated.append(r.id)
        extera_host.is_enabled = lambda plugin_id: plugin_id != "off"
        extera_host._records.clear()
        for name in ("a", "off", "b", "c"):
            extera_host._records[name] = types.SimpleNamespace(
                id=name, instance=None, worker=None, library=False, error=None)
=======
                      extera_host._preflight_activation,
                      dict(extera_host._records))
        extera_host._stop_activation_executor()
        extera_host._activate = lambda r: self.activated.append(r.id)
        extera_host.is_enabled = lambda plugin_id: plugin_id != "off"
        extera_host._preflight_activation = lambda _record: (None, True, [], "digest")
        extera_host._records.clear()
        for name in ("a", "off", "b", "c"):
            extera_host._records[name] = types.SimpleNamespace(
                id=name, instance=None, worker=None, worker_starting=False,
                library=False, error=None)
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
        extera_host._pending_activation[:] = list(extera_host._records)

    def tearDown(self):
        h = self.host
<<<<<<< HEAD
        h._activate, h.is_enabled = self._orig[0], self._orig[1]
        h._records.clear()
        h._records.update(self._orig[2])
        h._pending_activation[:] = []

    def test_one_plugin_per_call_and_disabled_skipped(self):
        remaining = []
        while True:
            left = self.host._activate_next()
            remaining.append(left)
            if not left:
                break
        self.assertEqual(self.activated, ["a", "b", "c"])
        self.assertEqual(remaining, [3, 1, 0])
=======
        h._stop_activation_executor()
        h._activate, h.is_enabled = self._orig[0], self._orig[1]
        h._preflight_activation = self._orig[2]
        h._records.clear()
        h._records.update(self._orig[3])
        h._pending_activation[:] = []

    def _drain(self):
        deadline = time.monotonic() + 3
        while self.host._pending_activation and time.monotonic() < deadline:
            self.host._activate_next()
            time.sleep(0.005)
        self.assertEqual(self.host._pending_activation, [])

    def test_preflights_all_plugins_and_skips_disabled(self):
        started = time.monotonic()
        self.host._activate_next()
        self.assertLess(time.monotonic() - started, 0.2)
        self._drain()
        self.assertCountEqual(self.activated, ["a", "b", "c"])

    def test_preflights_run_concurrently_off_dispatch_thread(self):
        barrier = threading.Barrier(3)

        def preflight(_record):
            barrier.wait(timeout=2)
            return None, True, [], "digest"

        self.host._preflight_activation = preflight
        self.host._activate_next()
        self._drain()
        self.assertCountEqual(self.activated, ["a", "b", "c"])

    def test_worker_starts_are_bounded_and_overlap(self):
        def start(record):
            record.worker_starting = True
            self.activated.append(record.id)

        self.host._activate = start
        deadline = time.monotonic() + 2
        while len(self.activated) < 2 and time.monotonic() < deadline:
            self.host._activate_next()
            time.sleep(0.005)
        self.assertEqual(len(self.activated), 2)
        self.assertEqual(len(self.host._pending_activation), 1)
        self.host._records[self.activated[0]].worker_starting = False
        self._drain()
        self.assertEqual(len(self.activated), 3)
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d

    def test_empty_queue_is_zero(self):
        self.host._pending_activation[:] = []
        self.assertEqual(self.host._activate_next(), 0)
        self.assertEqual(self.activated, [])


if __name__ == "__main__":
    unittest.main()
