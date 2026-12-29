import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import isolated_file_host
import isolated_files
import isolation_classifier
import isolation_protocol


class IsolatedFileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        host = types.SimpleNamespace(PLUGINS_DIR=self.temp.name)
        self.patch = patch.dict(sys.modules, {"extera_host": host})
        self.patch.start()
        self.addCleanup(self.patch.stop)

        def call(capability, args):
            frame = isolation_protocol.request(1, capability, args)
            message = isolation_protocol.validate_request(isolation_protocol.decode_frame(frame))
            return isolated_file_host.request("test", message["capability"], message["args"])

        self.files = isolated_files.module("test", call)
        self.path = isolated_files.pathlib_module(call).Path

    @unittest.skipUnless(sys.platform.startswith("linux"), "secure storage currently requires Linux")
    def test_plugin_storage_and_atomic_replace(self):
        root = self.path(self.files.get_plugin_dir())
        target = root / "tags.json"
        temporary = target.with_suffix(".json.tmp")
        self.assertFalse(target.exists())
        temporary.write_text('{"tag": "value"}', encoding="utf-8")
        temporary.replace(target)
        self.assertEqual(target.read_text(encoding="utf-8"), '{"tag": "value"}')
        self.assertEqual(self.files.read_file(target), '{"tag": "value"}')
        self.assertEqual(self.files.list_dir(root), [str(target)])
        self.assertIsNone(self.files.get_plugin_dir("another"))

    @unittest.skipUnless(sys.platform.startswith("linux"), "secure storage currently requires Linux")
    def test_storage_is_scoped(self):
        root = self.files.get_plugin_dir()
        for path in (os.path.join(root, "..", "other", "file"),
                     os.path.join(self.temp.name, "outside")):
            with self.assertRaises(ValueError):
                isolated_file_host.request("test", "files.write", {"path": path, "content": ""})
        with self.assertRaises(ValueError):
            isolated_file_host.request("test", "files.replace", {
                "path": os.path.join(root, "a"), "target": os.path.join(self.temp.name, "other")})

    @unittest.skipUnless(sys.platform.startswith("linux"), "secure storage currently requires Linux")
    def test_large_plugin_file_is_read_in_chunks(self):
        target = Path(self.files.get_plugin_dir()) / "classes.dex"
        data = bytes(range(256)) * 300
        target.write_bytes(data)
        self.assertEqual(self.files.read_file_bytes(target), data)
        self.assertEqual(self.path(target).read_bytes(), data)
        with self.assertRaises(isolation_protocol.ProtocolError):
            isolation_protocol._validate_request_args(
                "files.read", {"path": str(target), "offset": -1})

    def test_file_utils_import_is_compatible(self):
        source = "from file_utils import get_plugin_dir\nclass Plugin(BasePlugin):\n pass\n"
        self.assertTrue(isolation_classifier.check(source)[0])

    @unittest.skipUnless(sys.platform == "win32", "requires Windows handle-relative storage")
    def test_windows_storage_uses_bounded_handle_relative_operations(self):
        root = self.path(self.files.get_plugin_dir())
        target = root / "tags.json"
        temporary = root / "tags.tmp"
        self.assertFalse(target.exists())
        temporary.write_bytes(b"first")
        self.assertEqual(temporary.read_bytes(), b"first")
        temporary.replace(target)
        self.assertEqual(target.read_bytes(), b"first")
        self.assertEqual(self.files.list_dir(root), [str(target)])
        target.unlink()
        self.assertFalse(target.exists())

    @unittest.skipUnless(sys.platform == "win32", "requires Windows handle-relative storage")
    def test_windows_storage_rejects_external_paths_and_links(self):
        root = Path(self.files.get_plugin_dir())
        outside = Path(self.temp.name) / "outside.txt"
        outside.write_bytes(b"secret")
        with self.assertRaises(ValueError):
            isolated_file_host.request("test", "files.write", {
                "path": str(outside), "content": ""})
        with self.assertRaises(ValueError):
            isolated_file_host.request("test", "files.write", {
                "path": str(root / "stream:private"), "content": ""})
        link = root / "linked.txt"
        os.link(outside, link)
        self.assertIsNone(self.files.read_file_bytes(link))
        self.assertFalse(self.files.write_file_bytes(link, b"attack"))
        self.assertEqual(outside.read_bytes(), b"secret")

    @unittest.skipUnless(sys.platform == "win32", "requires Windows handle-relative storage")
    def test_windows_replace_over_existing_short_name(self):
        root = self.path(self.files.get_plugin_dir())
        first, second = root / "a", root / "b"
        first.write_bytes(b"new")
        second.write_bytes(b"old")
        first.replace(second)
        self.assertEqual(second.read_bytes(), b"new")
        self.assertFalse(first.exists())

    @unittest.skipUnless(sys.platform == "win32", "requires Windows handle-relative storage")
    def test_windows_replace_does_not_modify_external_hardlink_target(self):
        root = self.path(self.files.get_plugin_dir())
        outside = Path(self.temp.name) / "outside"
        outside.write_bytes(b"outside")
        destination = Path(str(root / "destination"))
        os.link(outside, destination)
        source = root / "source"
        source.write_bytes(b"inside")
        source.replace(destination)
        self.assertEqual(outside.read_bytes(), b"outside")
        self.assertEqual(destination.read_bytes(), b"inside")

    @unittest.skipUnless(sys.platform == "win32", "requires Windows handle-relative storage")
    def test_windows_directory_link_cannot_redirect_write(self):
        root = Path(self.files.get_plugin_dir())
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        try:
            (root / "link").symlink_to(outside, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"directory links unavailable: {error}")
        with self.assertRaises(PermissionError):
            isolated_file_host.request("test", "files.write", {
                "path": str(root / "link" / "victim"), "content": ""})
        self.assertFalse((outside / "victim").exists())

    @unittest.skipUnless(sys.platform == "win32", "requires Windows handle-relative storage")
    def test_windows_directory_replacement_cannot_redirect_write(self):
        import isolated_file_host_windows as storage

        root = Path(self.files.get_plugin_dir())
        directory = root / "subdir"
        directory.mkdir()
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        victim = outside / "victim"
        victim.write_bytes(b"outside")
        original = storage._open_relative
        changed = False

        def replace_after_open(parent, name, access, *, directory, create=False):
            nonlocal changed
            handle = original(parent, name, access, directory=directory, create=create)
            if name == "subdir" and directory and not create and not changed:
                changed = True
                (root / "subdir").rename(root / "moved")
                try:
                    (root / "subdir").symlink_to(outside, target_is_directory=True)
                except OSError:
                    # The anchored handle remains valid when the source moves.
                    pass
            return handle

        with patch.object(storage, "_open_relative", side_effect=replace_after_open):
            self.assertTrue(self.files.write_file_bytes(directory / "victim", b"owned"))
        self.assertTrue(changed)
        self.assertEqual(victim.read_bytes(), b"outside")
        self.assertEqual((root / "moved" / "victim").read_bytes(), b"owned")

    def test_other_platforms_reject_storage_without_side_effects(self):
        path = os.path.join(self.temp.name, ".data", "test", "file")
        requests = [
            ("files.path", {"kind": "data"}),
            ("files.path", {"kind": "plugins"}),
            ("files.write", {"path": path, "content": ""}),
            ("files.read", {"path": path}),
            ("files.mkdir", {"path": path}),
            ("files.delete", {"path": path}),
            ("files.replace", {"path": path, "target": path + "2"}),
            ("files.exists", {"path": path}),
            ("files.list", {"path": path, "recursive": True, "files": True,
                            "dirs": True, "extensions": []}),
        ]
        with patch.object(isolated_file_host.sys, "platform", "darwin"):
            for capability, args in requests:
                with self.subTest(capability=capability), self.assertRaises(PermissionError):
                    isolated_file_host.request("test", capability, args)
        self.assertEqual(os.listdir(self.temp.name), [])

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires POSIX directory descriptors")
    def test_directory_replacement_cannot_redirect_write(self):
        import isolated_file_host_posix as storage

        root = Path(self.files.get_plugin_dir())
        directory = root / "subdir"
        directory.mkdir()
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        victim = outside / "victim"
        victim.write_bytes(b"outside")
        original = storage._directory
        changed = False

        def replace_after_open(parent, components, create=False):
            nonlocal changed
            fd = original(parent, components, create)
            if list(components) == ["subdir"] and not create and not changed:
                changed = True
                directory.rename(root / "moved")
                directory.symlink_to(outside, target_is_directory=True)
            return fd

        with patch.object(storage, "_directory", side_effect=replace_after_open):
            self.assertTrue(self.files.write_file_bytes(directory / "victim", b"owned"))
        self.assertTrue(changed)
        self.assertEqual(victim.read_bytes(), b"outside")
        self.assertEqual((root / "moved" / "victim").read_bytes(), b"owned")

    @unittest.skipUnless(sys.platform.startswith("linux"), "requires POSIX directory descriptors")
    def test_links_cannot_escape_storage(self):
        root = Path(self.files.get_plugin_dir())
        outside = Path(self.temp.name) / "outside"
        outside.write_bytes(b"secret")
        (root / "link").symlink_to(outside)
        self.assertIsNone(self.files.read_file_bytes(root / "link"))
        self.assertFalse(self.files.write_file_bytes(root / "link", b"attack"))
        self.assertEqual(outside.read_bytes(), b"secret")
        hardlink = root / "hardlink"
        os.link(outside, hardlink)
        self.assertIsNone(self.files.read_file_bytes(hardlink))
        self.assertFalse(self.files.write_file_bytes(hardlink, b"attack"))
        self.assertEqual(outside.read_bytes(), b"secret")


if __name__ == "__main__":
    unittest.main()
