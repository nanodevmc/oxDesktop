import os
import sys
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
                      dict(extera_host._records))
        extera_host._activate = lambda r: self.activated.append(r.id)
        extera_host.is_enabled = lambda plugin_id: plugin_id != "off"
        extera_host._records.clear()
        for name in ("a", "off", "b", "c"):
            extera_host._records[name] = types.SimpleNamespace(
                id=name, instance=None, worker=None, library=False, error=None)
        extera_host._pending_activation[:] = list(extera_host._records)

    def tearDown(self):
        h = self.host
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

    def test_empty_queue_is_zero(self):
        self.host._pending_activation[:] = []
        self.assertEqual(self.host._activate_next(), 0)
        self.assertEqual(self.activated, [])


if __name__ == "__main__":
    unittest.main()
