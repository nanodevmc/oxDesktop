import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "tools"))
import package_sdk

sdk = package_sdk.sdk


def newer_bundle(version="1.4.6.7", extra=None):
    files = package_sdk.source_files()
    files["_sdk_version.py"] = (
        f'__version__ = "{version}"\nSDK_RUNTIME_API = 1\n'.encode())
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        if extra:
            archive.writestr(extra, b"unexpected")
    data = stream.getvalue()
    manifest = {
        "schema": 1, "version": version, "runtime_api": 1,
        "sha256": hashlib.sha256(data).hexdigest(),
        "files": {name: hashlib.sha256(value).hexdigest() for name, value in files.items()},
        "native_api": [],
    }
    return manifest, data


class SdkUpdateTests(unittest.TestCase):
    def test_build_is_deterministic(self):
        first = package_sdk.build()
        self.assertEqual(first, package_sdk.build())
        self.assertEqual(first[0]["version"], sdk._BUNDLED_VERSION)
        self.assertIn("tl/api.tl", first[0]["files"])
        self.assertIn("android_api_db.json.gz", first[0]["files"])
        self.assertIn("saved_tag_name", first[0]["native_api"])

    def test_install_and_activate(self):
        manifest, data = newer_bundle()
        old_path = sys.path[:]
        old_version = sdk._active_version
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.assertTrue(sdk.install_bundle(root, manifest, data))
                self.assertFalse(sdk.install_bundle(root, manifest, data))
                self.assertEqual(sdk.activate(root), manifest["version"])
                self.assertEqual(Path(sys.path[0]), root / "versions" / manifest["version"])
        finally:
            sys.path[:] = old_path
            sdk._active_version = old_version

    def test_rejects_bad_checksum_and_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest, data = newer_bundle()
            with self.assertRaises(ValueError):
                sdk.install_bundle(directory, manifest, data + b"x")
            manifest, data = newer_bundle(extra="../outside.py")
            with self.assertRaises(ValueError):
                sdk.install_bundle(directory, manifest, data)
            self.assertFalse((Path(directory) / "active").exists())

    def test_corrupt_install_falls_back_to_bundled(self):
        manifest, data = newer_bundle()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sdk.install_bundle(root, manifest, data)
            (root / "versions" / manifest["version"] / "base_plugin.py").write_text("bad")
            self.assertEqual(sdk.activate(root), sdk._BUNDLED_VERSION)
            self.assertTrue(sdk.install_bundle(root, manifest, data))

    def test_native_exports_and_paths(self):
        manifest, data = newer_bundle()
        manifest["native_api"] = ["missing_native_export"]
        with patch.dict(sys.modules, {"_extera": object()}):
            self.assertFalse(sdk.native_compatible(manifest))
        for name in ("../escape.py", "ui/CON.py", "ui/../file.py", "ui/file.py."):
            self.assertFalse(sdk.valid_file_name(name))

    def test_rejects_incompatible_runtime(self):
        manifest, data = newer_bundle()
        manifest["runtime_api"] += 1
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                sdk.install_bundle(directory, manifest, data)


if __name__ == "__main__":
    unittest.main()
