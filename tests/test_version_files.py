from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class VersionFileTests(unittest.TestCase):
    def test_set_version_preserves_sdk_line(self):
        files = (
            "Telegram/build/set_version.py",
            "Telegram/build/version",
            "Telegram/SourceFiles/core/version.h",
            "Telegram/Resources/winrc/Telegram.rc",
            "Telegram/Resources/winrc/Updater.rc",
            "Telegram/Resources/uwp/AppX/AppxManifest.xml",
            "tools/sync_version.py",
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in files:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            (root / "version.txt").write_bytes(b"7.5.1.1\r\n0.1.8\r\n")
            (root / "changelog.txt").write_text("7.5.2.1 release\n", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-B", str(root / "Telegram/build/set_version.py"), "7.5.2.1"],
                cwd=root, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual((root / "version.txt").read_bytes(), b"7.5.2.1\r\n0.1.8\r\n")
            generated = (root / "Telegram/SourceFiles/version_generated.h").read_text(
                encoding="utf-8")
            self.assertIn('#define APP_VERSION "7.5.2.1"', generated)
            self.assertNotIn("0.1.8", generated)


if __name__ == "__main__":
    unittest.main()
