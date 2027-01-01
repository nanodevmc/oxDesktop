<<<<<<< HEAD
import io
import os
import sys
=======
import hashlib
import io
import os
import sys
import tempfile
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import isolation_classifier as classifier
<<<<<<< HEAD
=======
import isolation_launcher
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
import isolated_plugin_bundle as bundle


class SourceSizeTests(unittest.TestCase):
    def test_large_standalone_source_is_checked(self):
        source = (b"from base_plugin import BasePlugin\nclass Plugin(BasePlugin):\n    pass\n"
                  + b"#" + b"x" * (3 * 1024 * 1024))
        self.assertTrue(classifier.check(source)[0])
        self.assertEqual(classifier.check(b"#" * (classifier.MAX_SOURCE + 1)),
                         (False, ["source is too large"]))

    def test_archive_uses_same_source_limit(self):
        with io.BytesIO() as data:
            with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("main.py", b"#" * (3 * 1024 * 1024))
            entry, files = bundle.archive_files(data.getvalue(), {"main": "main.py"})
        self.assertEqual(entry, "main.py")
        self.assertEqual(len(files[entry]), 3 * 1024 * 1024)
        with io.BytesIO() as data:
            with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("main.py", b"#" * (bundle.MAX_SOURCE + 1))
            with self.assertRaisesRegex(ValueError, "source exceeds limit"):
                bundle.archive_files(data.getvalue(), {"main": "main.py"})

<<<<<<< HEAD
=======
    def test_worker_snapshot_must_match_security_preflight_hash(self):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, "plugin.py")
            source = b"from base_plugin import BasePlugin\n"
            with open(path, "wb") as target:
                target.write(source)
            digest = hashlib.sha256(source).hexdigest()
            self.assertEqual(
                isolation_launcher._plugin_snapshot(
                    path, root, None, expected_hash=digest),
                source)
            with self.assertRaisesRegex(
                    isolation_launcher.IsolationUnavailable,
                    "changed after security analysis"):
                isolation_launcher._plugin_snapshot(
                    path, root, None, expected_hash="0" * 64)

>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d

if __name__ == "__main__":
    unittest.main()
