import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from strict_cpp_analysis import analyze, select_commands, windows_analysis_args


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

    def test_windows_compiler_compatibility_arguments(self):
        with patch("strict_cpp_analysis.sys.platform", "win32"):
            args = windows_analysis_args()
        self.assertIn("--extra-arg=-Wno-c++11-narrowing", args)
        self.assertIn("--extra-arg=-DRANGES_EXPECT_UNREACHABLE_RETURN(RETURN_VALUE)=return RETURN_VALUE", args)
        with patch("strict_cpp_analysis.sys.platform", "linux"):
            self.assertEqual(windows_analysis_args(), [])

    def test_empty_database_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory, "compile_commands.json")
            database.write_text(json.dumps([]), encoding="utf-8")
            with self.assertRaises(ValueError):
                analyze(database, "clang-tidy")


if __name__ == "__main__":
    unittest.main()
