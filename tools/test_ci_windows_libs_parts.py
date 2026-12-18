import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import ci_windows_libs_parts as parts


class CachePartsTest(unittest.TestCase):
    def test_round_trip(self):
        executable = os.environ.get("OX_7Z") or shutil.which("7z")
        if not executable:
            self.skipTest("7z is unavailable")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, target, final, release = (root / name for name in
                                              ("source", "target", "final", "release"))
            for directory in (source, target, final, release):
                directory.mkdir()
            expected = {}
            for index in range(80):
                name = f"{'Libraries' if index % 2 else 'ThirdParty'}/данные/{index}.txt"
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                expected[name] = bytes([index]) * (index + 1)
                path.write_bytes(expected[name])
            (source / "Libraries" / "ignored.pdb").write_bytes(b"debug")
            (source / "Libraries" / "ignored.pch").write_bytes(bytes(1024 * 1024 + 1))
            (source / "Libraries" / "ignored.ilk").write_bytes(b"incremental")
            old_qt = source / "Libraries" / "win64" / "qt_0.0.0"
            old_qt.mkdir(parents=True)
            (old_qt / "old.lib").write_bytes(b"old")
            available = {}

            def upload(repo, path):
                copied = release / path.name
                shutil.copyfile(path, copied)
                available[path.name] = {
                    "name": path.name,
                    "size": copied.stat().st_size,
                    "digest": "sha256:" + parts.sha256(copied),
                    "updated_at": f"{len(available):03}",
                }

            def download(repo, asset, path, expected_digest=None):
                shutil.copyfile(release / asset["name"], path)
                if expected_digest:
                    self.assertEqual(parts.sha256(path), expected_digest)

            env = {
                "GITHUB_WORKSPACE": str(source),
                "RUNNER_TEMP": str(root),
                "GH_REPO": "test/repo",
                "OX_LIBS_ARCHIVE": parts.PREFIX + "abc122.mt.7z",
                "OX_7Z": executable,
                "CI_CACHE_UPSTREAM": "",
                "CI_CACHE_FALLBACK_REPOS": "",
            }
            with (patch.dict(os.environ, env),
                  patch.object(parts, "assets", return_value=available),
                  patch.object(parts, "upload", side_effect=upload),
                  patch.object(parts, "download", side_effect=download)):
                parts.publish()
                self.assertEqual(len(available), parts.PARTS + 1)
                os.environ["OX_LIBS_ARCHIVE"] = parts.PREFIX + "abc123.mt.7z"
                os.environ["GITHUB_WORKSPACE"] = str(target)
                parts.restore()
                self.assertIn("LIBS_SOURCE=parts-previous",
                              (root / "ox-libs.env.ready").read_text(encoding="utf-8"))
                os.environ["GITHUB_WORKSPACE"] = str(source)
                parts.publish()
                os.environ["GITHUB_WORKSPACE"] = str(final)
                parts.restore()
            self.assertEqual(
                (root / "ox-libs.env.ready").read_text(encoding="utf-8").splitlines(),
                ["LIBS_CACHE_HIT=true", "LIBS_SOURCE=parts"])
            for name, contents in expected.items():
                self.assertEqual((final / name).read_bytes(), contents)
            for name in ("ignored.pdb", "ignored.pch", "ignored.ilk", "win64/qt_0.0.0"):
                self.assertFalse((final / "Libraries" / name).exists())

    def test_invalid_key(self):
        with self.assertRaises(ValueError):
            parts.manifest_name("../other.mt.7z")

    def test_cleanup_requires_valid_partitioned_cache(self):
        archive = parts.PREFIX + "abc123.mt.7z"
        marker = parts.manifest_name(archive)
        previous = parts.manifest_name(parts.PREFIX + "abc122.mt.7z")
        older = parts.manifest_name(parts.PREFIX + "abc121.mt.7z")
        available = {
            marker: {"id": 1},
            previous: {"id": 2, "updated_at": "2026-02"},
            older: {"id": 3, "updated_at": "2026-01"},
            "older-part": {"id": 4},
            "oxDesktop-Cargo-win64-v1.7z": {"id": 5},
        }
        env = {"GH_REPO": "test/repo", "OX_LIBS_ARCHIVE": archive, "LIBS_SOURCE": "parts"}
        with (patch.dict(os.environ, env),
              patch.object(parts, "assets", return_value=available),
              patch.object(parts, "read_manifest", side_effect=ValueError),
              patch.object(parts, "command") as command):
            with self.assertRaises(ValueError):
                parts.cleanup()
            command.assert_not_called()
        with (patch.dict(os.environ, env),
              patch.object(parts, "assets", return_value=available),
              patch.object(parts, "read_manifest", return_value=[{"name": "older-part"}]),
              patch.object(parts, "command") as command):
            parts.cleanup()
            deleted = [call.args[0][-1] for call in command.call_args_list]
            self.assertEqual(deleted, [
                "repos/test/repo/releases/assets/3",
                "repos/test/repo/releases/assets/4",
            ])


if __name__ == "__main__":
    unittest.main()
