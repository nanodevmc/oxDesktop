import os
import sys
import types
import unittest

SDK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ConsentTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, SDK)
        sys.modules.setdefault("_extera", types.SimpleNamespace(
            log=lambda m: None, plugins_changed=lambda: None))
        import extera_host
        self.h = extera_host
        self.saved = {k: getattr(extera_host, k, None)
                      for k in ("_oxd_consent_given", "_oxd_request_consent")}
        self.granted = set()
        self.asked = []
        self.rec = types.SimpleNamespace(id="p", error=None)
        extera_host._records["p"] = self.rec
        self.orig_enabled = extera_host.is_enabled
        extera_host.is_enabled = lambda plugin_id: True
        extera_host._oxd_consent_given = (
            lambda pid, kind, token: (pid, kind, token) in self.granted)

        def request(pid, kind, token, detail, on_allow):
            self.asked.append((pid, kind, token, detail))
            self.on_allow = on_allow
            return True
        extera_host._oxd_request_consent = request

    def tearDown(self):
        for k, v in self.saved.items():
            if v is None:
                self.h.__dict__.pop(k, None)
            else:
                setattr(self.h, k, v)
        self.h._records.pop("p", None)
        self.h.is_enabled = self.orig_enabled

    def test_unapproved_asks_and_waits(self):
        ran = []
        self.assertFalse(self.h._consent(self.rec, "deps", "t1", "P", lambda: ran.append(1)))
        self.assertEqual(self.asked, [("p", "deps", "t1", "P")])
        self.assertIsNotNone(self.rec.error)
        self.assertEqual(ran, [])
        self.on_allow()
        self.assertEqual(ran, [1])
        self.assertIsNone(self.rec.error)

    def test_inprocess_consent_is_never_accepted(self):
        self.granted.add(("p", "inproc", "t"))
        ran = []
        self.assertFalse(self.h._consent(self.rec, "inproc", "t", "x", lambda: ran.append(1)))
        self.assertEqual(self.asked, [])
        self.assertEqual(ran, [])

    def test_approved_token_passes_and_changed_token_asks_again(self):
        self.granted.add(("p", "deps", "a"))
        self.assertTrue(self.h._consent(self.rec, "deps", "a", "x", lambda: None))
        self.assertFalse(self.h._consent(self.rec, "deps", "b", "x", lambda: None))

    def test_missing_consent_cannot_approve_execution(self):
        self.h.__dict__.pop("_oxd_consent_given", None)
        self.assertFalse(self.h._consent(self.rec, "deps", "t", "x", lambda: None))


if __name__ == "__main__":
    unittest.main()
