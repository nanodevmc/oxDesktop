import json
from pathlib import Path
import tempfile
import unittest

from strict_cpp_analysis import analyze, select_commands


class StrictCppAnalysisTests(unittest.TestCase):
    def test_selects_owned_release_sources_once(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            entries = [
                {"directory": directory, "file": "Telegram/SourceFiles/oxdesk/a.cpp",
                 "command": "clang Debug"},
                {"directory": directory, "file": "Telegram/SourceFiles/oxdesk/a.cpp",
                 "command": "clang Release"},
                {"directory": directory, "file": "Telegram/SourceFiles/extera/b.cpp",
                 "arguments": ["clang", "b.cpp"]},
                {"directory": directory, "file": "Telegram/lib_ui/ui/oxdesk/material.cpp",
                 "command": "clang Release"},
                {"directory": directory, "file": "Telegram/SourceFiles/history/c.cpp",
                 "command": "clang Release"},
            ]
            selected = select_commands(entries, root)
            self.assertEqual(len(selected), 3)
            self.assertEqual(selected[(root / entries[0]["file"]).resolve()]["command"],
                             "clang Release")

    def test_empty_database_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory, "compile_commands.json")
            database.write_text(json.dumps([]), encoding="utf-8")
            with self.assertRaises(ValueError):
                analyze(database, "clang-tidy")


if __name__ == "__main__":
    unittest.main()
