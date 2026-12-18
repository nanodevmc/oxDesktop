import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import metadata_parser
import oxd_elyx
import yaml


class ElyxArchiveTests(unittest.TestCase):
    def make_archive(self, directory, files):
        path = Path(directory) / "sample.eaf"
        with zipfile.ZipFile(path, "w") as archive:
            for name, contents in files.items():
                archive.writestr(name, contents)
        return path

    def test_yaml_manifest_and_locales(self):
        files = {
            "refmap.yml": "metainfo: package/meta.yml\nmain: package/src/main.py\nstrings: package/locales\n",
            "package/meta.yml": 'id: sample_plugin\nname: "{title}"\nversion: "1.2.3"\n',
            "package/src/main.py": "value = 1\n",
            "package/locales/strings_en.yml": "title: Example\n",
            "package/locales/strings_ru.yml": "title: Пример\n",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = self.make_archive(directory, files)
            with patch("oxd_java.language", return_value="en"):
                meta = metadata_parser.read_metadata(path)
            self.assertEqual(meta["id"], "sample_plugin")
            self.assertEqual(meta["name"], "Example")
            self.assertEqual(meta["requirements"], [])
            self.assertEqual(meta["elyx"]["layout"]["main"], "package/src/main.py")
            with zipfile.ZipFile(path) as archive:
                strings = oxd_elyx._strings_from_archive(archive, "package/locales")
            self.assertEqual(strings["ru"]["title"], "Пример")

    def test_default_layout_without_refmap(self):
        for prefix in ("", "package/"):
            with self.subTest(prefix=prefix), tempfile.TemporaryDirectory() as directory:
                files = {
                    prefix + "main.py": "value = 1\n",
                    prefix + "metainfo.json": json.dumps({"id": "sample_plugin", "name": "Example"}),
                }
                meta = metadata_parser.read_metadata(self.make_archive(directory, files))
                self.assertEqual(meta["elyx"]["layout"]["main"], prefix + "main.py")

    def test_yaml_does_not_construct_python_objects(self):
        with self.assertRaises(yaml.constructor.ConstructorError):
            oxd_elyx._parse_structured("meta.yml", "!!python/object:example.Type {}")

    def test_missing_entrypoint_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.make_archive(directory, {"metainfo.yml": "id: sample_plugin\n"})
            with self.assertRaises(metadata_parser.PluginMetadataError):
                metadata_parser.read_metadata(path)


if __name__ == "__main__":
    unittest.main()
