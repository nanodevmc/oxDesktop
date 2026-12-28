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
import sdk_test_signing as signing

sdk = package_sdk.sdk


def next_version(increment=1):
    major, minor, patch = sdk.version_parts(sdk._BUNDLED_VERSION)
    return f"{major}.{minor}.{patch + increment}"


def newer_bundle(version=None, extra=None):
    version = version or next_version()
    files = package_sdk.source_files()
    files["version.txt"] = f"\n{version}\n".encode()
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        if extra:
            archive.writestr(extra, b"unexpected")
    data = stream.getvalue()
    manifest = {
        "schema": 2, "version": version, "runtime_api": 1,
        "sha256": hashlib.sha256(data).hexdigest(),
        "files": {name: hashlib.sha256(value).hexdigest() for name, value in files.items()},
        "native_api": [], "capabilities": {},
    }
    return signing.sign_manifest(manifest), data


class SdkUpdateTests(unittest.TestCase):
    def setUp(self):
        key = patch.object(sdk.sdk_signature, "PUBLIC_KEY", signing.PUBLIC_BASE64)
        key.start()
        self.addCleanup(key.stop)

    def test_status_notification_carries_snapshot(self):
        import types
        native = types.SimpleNamespace(sdk_update_ui=True, sdk_update_changed=lambda payload: received.append(payload))
        received = []
        with patch.dict(sys.modules, {"_extera": native}), patch.object(
                sdk, "status", return_value={"current": "0.2.2", "state": "available", "version": "0.2.3"}):
            sdk._notify()
        self.assertEqual(json.loads(received[0]), {
            "current": "0.2.2", "state": "available", "version": "0.2.3"})

    def test_release_archive_name_is_stable(self):
        for version in ("0.1.0", "0.2.2", "1.0.0"):
            self.assertEqual(sdk._archive_name({"version": version}), "oxdesktop-sdk.zip")

    def test_check_interval_and_available_version(self):
        version = next_version()
        manifest = signing.sign_manifest({"version": version, "runtime_api": sdk._RUNTIME_API})
        with patch.object(sdk, "_download", return_value=json.dumps(manifest).encode()) as download, \
                patch.object(sdk, "validate_manifest", side_effect=lambda value, **kwargs: value), \
                patch.object(sdk, "_installed", return_value=None), \
                patch.object(sdk, "native_compatible", return_value=True):
            self.assertEqual(sdk._check(Path("unused")), ("available", version, manifest))
        download.assert_called_once_with("oxdesktop-sdk.json", 65536)
        self.assertEqual(sdk.CHECK_INTERVAL, 300)

    def test_check_reports_incompatible_and_installed_versions(self):
        version = next_version()
        manifest = signing.sign_manifest({"version": version, "runtime_api": sdk._RUNTIME_API})
        with patch.object(sdk, "_download", return_value=json.dumps(manifest).encode()), \
                patch.object(sdk, "validate_manifest", side_effect=lambda value, **kwargs: value), \
                patch.object(sdk, "_installed", return_value=None), \
                patch.object(sdk, "native_compatible", return_value=False):
            self.assertEqual(sdk._check(Path("unused")), ("incompatible", version, None))
        with patch.object(sdk, "_download", return_value=json.dumps(manifest).encode()), \
                patch.object(sdk, "validate_manifest", side_effect=lambda value, **kwargs: value), \
                patch.object(sdk, "_installed", return_value=(Path("unused"), version, manifest)), \
                patch.object(sdk, "native_compatible", return_value=True):
            self.assertEqual(sdk._check(Path("unused")), ("ready", version, None))

    def test_new_runtime_is_reported_as_incompatible(self):
        manifest, _ = newer_bundle()
        manifest["runtime_api"] += 1
        signing.sign_manifest(manifest)
        with patch.object(sdk, "_download", return_value=json.dumps(manifest).encode()), \
                patch.object(sdk, "_installed", return_value=None):
            self.assertEqual(sdk._check(Path("unused")),
                             ("incompatible", manifest["version"], None))
        with self.assertRaises(ValueError):
            sdk.validate_manifest(manifest)

    def test_install_requires_a_discovered_update(self):
        with patch.multiple(sdk, _directory=Path("unused"), _busy=False, _pending=None):
            self.assertFalse(sdk.request_install())

    def test_check_then_install_reports_ready(self):
        version = next_version()
        manifest = {"version": version}
        with patch.multiple(sdk, _directory=Path("unused"), _busy=False,
                            _state="idle", _version="", _pending=None), \
                patch.object(sdk, "_notify") as notify, \
                patch.object(sdk, "_check", return_value=("available", version, manifest)), \
                patch.object(sdk, "_download", return_value=b"archive"), \
                patch.object(sdk, "install_bundle") as install, \
                patch.object(sdk.threading, "Thread") as thread:
            thread.return_value.start.side_effect = lambda: thread.call_args.kwargs["target"]()
            self.assertTrue(sdk.request_check())
            self.assertEqual(sdk.status()["state"], "available")
            self.assertEqual(sdk.status()["version"], version)
            self.assertTrue(sdk.request_install())
            self.assertEqual(sdk.status()["state"], "ready")
            install.assert_called_once_with(Path("unused"), manifest, b"archive")
            self.assertEqual(notify.call_count, 4)

    def test_failed_check_can_be_retried(self):
        with patch.multiple(sdk, _directory=Path("unused"), _busy=False,
                            _state="idle", _version="", _pending=None), \
                patch.object(sdk, "_notify"), \
                patch.object(sdk, "_check", side_effect=OSError("offline")), \
                patch.object(sdk.threading, "Thread") as thread:
            thread.return_value.start.side_effect = lambda: thread.call_args.kwargs["target"]()
            self.assertTrue(sdk.request_check())
            self.assertEqual(sdk.status()["state"], "error")
            self.assertTrue(sdk.request_check())
            self.assertFalse(sdk._busy)

    def test_version_uses_second_line(self):
        self.assertEqual(sdk.source_version(b"7.5.1.1\r\n0.1.8\r\n"), "0.1.8")
        for contents in (b"7.5.1.1", b"7.5.1.1\ninvalid\n", b"7.5.1.1\n1.2.3.4\n"):
            with self.assertRaises(ValueError):
                sdk.source_version(contents)

    def test_manifest_must_match_version_file(self):
        manifest, data = newer_bundle()
        manifest["version"] = next_version(2)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                sdk.install_bundle(directory, manifest, data)
            self.assertFalse((Path(directory) / "active").exists())

    def test_sdk_snapshot_ignores_application_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(package_sdk, "ROOT", root):
                (root / "version.txt").write_text("7.5.1.1\n0.1.8\n", encoding="utf-8")
                first = package_sdk.source_files()["version.txt"]
                (root / "version.txt").write_text("7.5.2.1\n0.1.8\n", encoding="utf-8")
                self.assertEqual(first, package_sdk.source_files()["version.txt"])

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

    def test_unlisted_file_invalidates_installed_sdk(self):
        manifest, data = newer_bundle()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sdk.install_bundle(root, manifest, data)
            (root / "versions" / manifest["version"] / "injected.py").write_text("pass")
            self.assertEqual(sdk.activate(root), sdk._BUNDLED_VERSION)

    def test_unhealthy_boot_rolls_back_to_previous_version(self):
        first, first_data = newer_bundle()
        second, second_data = newer_bundle(next_version(2))
        old_path, old_version = sys.path[:], sdk._active_version
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.assertTrue(sdk.install_bundle(root, first, first_data))
                self.assertEqual(sdk.activate(root), first["version"])
                sdk.mark_healthy(root)
                self.assertFalse((root / "boot_pending").exists())
                self.assertTrue(sdk.install_bundle(root, second, second_data))
                self.assertEqual(sdk.activate(root), second["version"])
                self.assertEqual(sdk.activate(root), first["version"])
                self.assertEqual(sdk._read_pointer(root, "failed"), second["version"])
                self.assertEqual(sdk._read_pointer(root, "active"), first["version"])
                sdk.mark_healthy(root)
        finally:
            sys.path[:] = old_path
            sdk._active_version = old_version

    def test_unsigned_and_modified_manifests_are_rejected(self):
        manifest, data = newer_bundle()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for candidate in ({k: v for k, v in manifest.items() if k != "signature"},
                              dict(manifest, capabilities={"qt.meta": 1})):
                with self.assertRaises(ValueError):
                    sdk.install_bundle(root, candidate, data)
            self.assertFalse((root / "active").exists())

    def test_capability_negotiation_prevents_installation(self):
        manifest, _ = newer_bundle()
        manifest["capabilities"] = {"qt.meta": 2}
        signing.sign_manifest(manifest)
        with patch.object(sdk.sdk_capabilities, "available", return_value={"qt.meta": 1}), \
                patch.object(sdk, "_download", return_value=json.dumps(manifest).encode()), \
                patch.object(sdk, "_installed", return_value=None):
            self.assertEqual(sdk._check(Path("unused")), ("incompatible", manifest["version"], None))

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
