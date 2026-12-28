"""Tests for bounded isolated plugin bundles and dependency installation."""
import io
import os
import stat
import tempfile
import unittest
import zipfile

import isolated_plugin_bundle as bundle
import isolation_classifier as classifier
import requirements_installer as requirements


def archive(entries):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as out:
        for name, content in entries:
            out.writestr(name, content)
    return data.getvalue()


class BundleTests(unittest.TestCase):
    def test_archive_and_stage(self):
        data = archive([("pkg/main.py", "from .helper import value\nclass P(BasePlugin): pass"),
                        ("pkg/helper.py", "value = 1")])
        entry, files = bundle.archive_files(data, {"main": "pkg/main.py"})
        self.assertEqual(entry, "pkg/main.py")
        with tempfile.TemporaryDirectory() as root:
            bundle.stage(bundle.Bundle(entry, files, {}), root)
            self.assertTrue(os.path.isfile(os.path.join(root, "tree", "pkg", "helper.py")))
        compatible, reasons = classifier.check_archive(data, {"main": entry}, {})
        self.assertTrue(compatible, reasons)

    def test_unsafe_names(self):
        for name in ("../escape.py", "/root.py", "C:/bad.py", "a\\\\b.py",
                     "CON.txt", "a/../b", "a./b"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                bundle.archive_files(archive([("main.py", "pass"), (name, "bad")]),
                                     {"main": "main.py"})

    def test_duplicate_case_and_link(self):
        with self.assertRaises(ValueError):
            bundle.archive_files(archive([("main.py", "pass"), ("MAIN.py", "pass")]),
                                 {"main": "main.py"})
        info = zipfile.ZipInfo("link")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaises(ValueError):
            bundle.archive_files(archive([("main.py", "pass"), (info, "target")]),
                                 {"main": "main.py"})

    def test_native_wheel_rejected_before_extraction(self):
        data = archive([("pkg/native.pyd", "bad")])
        with tempfile.TemporaryDirectory() as root:
            token = requirements._isolated_target.set(root)
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as wheel:
                    with self.assertRaises(RuntimeError):
                        requirements._extract_wheel(wheel, [])
                self.assertEqual(os.listdir(root), [])
            finally:
                requirements._isolated_target.reset(token)

    def test_requirements_allow_only_declared_imports(self):
        source = "import my_package\nclass P(BasePlugin): pass"
        self.assertTrue(classifier.check(source, {"requirements": ["my-package"]})[0])
        self.assertFalse(classifier.check(source, {})[0])


if __name__ == "__main__":
    unittest.main()
