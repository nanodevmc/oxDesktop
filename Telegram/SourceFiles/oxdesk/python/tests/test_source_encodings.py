from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import capability_scan
import isolation_classifier
import metadata_parser


class SourceEncodingTests(unittest.TestCase):
    def test_declared_encoding_is_used_for_files_and_archives(self):
        source = ('# coding: cp1251\n__id__ = "example"\n'
                  '__name__ = "Пример"\nfrom base_plugin import BasePlugin\n'
                  'class Plugin(BasePlugin):\n    pass\n').encode("cp1251")
        self.assertEqual(isolation_classifier.check(source), (True, []))
        with tempfile.TemporaryDirectory() as directory:
            plain = Path(directory) / "example.plugin"
            plain.write_bytes(source)
            archive = Path(directory) / "example.eaf"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("plugin.py", source)
            for path in (plain, archive):
                self.assertIn("Пример", metadata_parser.read_source(str(path)))
                self.assertNotIn(capability_scan.KEY_OBFUSCATION,
                                 capability_scan.scan(str(path)))

    def test_invalid_encoding_is_reported(self):
        source = b"# coding: nonexistent-codec\nclass Plugin: pass\n"
        self.assertFalse(isolation_classifier.check(source)[0])
        self.assertIn(capability_scan.KEY_OBFUSCATION,
                      capability_scan._scan_source_bytes(source))


if __name__ == "__main__":
    unittest.main()
