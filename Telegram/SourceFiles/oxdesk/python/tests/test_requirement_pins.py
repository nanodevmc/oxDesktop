import os
import sys
import tempfile
import unittest

SDK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PinTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, SDK)
        import requirements_installer as r
        self.r = r
        self.old = r._target
        self.dir = tempfile.TemporaryDirectory()
        r._target = os.path.join(self.dir.name, "site")

    def tearDown(self):
        self.r._target = self.old
        self.dir.cleanup()

    def test_first_use_pins_and_same_hash_passes(self):
        self.r._check_pin("a==1:a.whl", "aa" * 32)
        self.r._store_pin("a==1:a.whl", "aa" * 32)
        self.r._check_pin("a==1:a.whl", "aa" * 32)

    def test_changed_hash_is_refused(self):
        self.r._store_pin("a==1:a.whl", "aa" * 32)
        with self.assertRaises(RuntimeError):
            self.r._check_pin("a==1:a.whl", "bb" * 32)

    def test_other_release_is_independent(self):
        self.r._store_pin("a==1:a.whl", "aa" * 32)
        self.r._check_pin("a==2:a.whl", "bb" * 32)


if __name__ == "__main__":
    unittest.main()
