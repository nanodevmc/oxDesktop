import tempfile
import unittest
from pathlib import Path

from stamp_git_revision import PREFIX, SIZE, append, metadata, record, stamp


class RevisionTests(unittest.TestCase):
    def test_stamp_and_restamp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "client"
            path.write_bytes(b"head" + PREFIX + b"000000000000|0000-00-00T00:00:00Z]" + b"tail")
            stamp(path, ("123456789abc", "2026-12-18T12:00:00Z"))
            stamp(path, ("abcdef123456", "2026-12-19T12:00:00Z"))
            self.assertEqual(path.read_bytes(), b"head" + record(("abcdef123456", "2026-12-19T12:00:00Z")) + b"tail")

    def test_rejects_missing_or_duplicate_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "client"
            for data in (b"nothing", record(("123456789abc", "2026-12-18T12:00:00Z")) * 2):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    stamp(path, ("123456789abc", "2026-12-18T12:00:00Z"))

    def test_append_and_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "image"
            path.write_bytes(b"image")
            append(path, ("123456789abc", "2026-12-18T12:00:00Z"))
            append(path, ("abcdef123456", "2026-12-19T12:00:00Z"))
            self.assertEqual(path.read_bytes(), b"image" + record(("abcdef123456", "2026-12-19T12:00:00Z")))
            self.assertEqual(len(path.read_bytes()), 5 + SIZE)
            metadata(path, ("abcdef123456", "2026-12-19T12:00:00Z"))
            self.assertEqual(path.read_bytes(), b"abcdef123456\n2026-12-19T12:00:00Z\n")


if __name__ == "__main__":
    unittest.main()
