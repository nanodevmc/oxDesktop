from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch

from strict_cpp_analysis import (
    analyze, analyze_with_retries, check_output, diagnostic_counts, diagnostic_key, load_baseline, normalize_message, run_tool,
    select_commands, windows_analysis_args,
)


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

    def test_existing_findings_are_bounded_and_new_findings_fail(self):
        line = r"C:\work\Telegram\SourceFiles\oxdesk\a.cpp:12:3: error: issue [bugprone-test,-warnings-as-errors]"
        key = diagnostic_key(line)
        baseline = Counter({key: 1})
        known, external, new, compiler_error = check_output(line + "\n" + line, baseline)
        self.assertEqual((known, external, len(new), compiler_error), (1, 0, 1, False))
        self.assertEqual(baseline[key], 0)

    def test_counts_separate_owned_and_external_diagnostics(self):
        lines = [
            r"C:\work\Telegram\SourceFiles\oxdesk\a.cpp:1:2: error: issue [bugprone-test,-warnings-as-errors]",
            r"C:\work\Telegram\lib_base\a.h:1:2: error: issue [bugprone-test,-warnings-as-errors]",
            "file.cpp:1:2: note: allocation happened here",
            "file.cpp:1:2: error: invalid code [clang-diagnostic-error]",
        ]
        self.assertEqual(diagnostic_counts("\n".join(lines)), Counter({
            ("owned", "bugprone-test"): 1,
            ("external", "bugprone-test"): 1,
        }))

    def test_lambda_locations_do_not_change_diagnostic_identity(self):
        self.assertEqual(normalize_message(r"issue (lambda at C:\repo\a.cpp:12:3)"),
                         normalize_message(r"issue (lambda at D:\other\a.cpp:99:2)"))

    def test_compiler_errors_cannot_be_baselined(self):
        line = r"C:\work\Telegram\SourceFiles\oxdesk\a.cpp:1:2: error: invalid code [clang-diagnostic-error]"
        self.assertTrue(check_output(line, Counter())[3])

    def test_leak_baseline_requires_translation_allocation_trace(self):
        line = (
            r"C:\work\Telegram\SourceFiles\oxdesk\a.cpp:1:2: error: "
            r"Potential memory leak [clang-analyzer-cplusplus.NewDeleteLeaks,-warnings-as-errors]"
        )
        key = diagnostic_key(line)
        markers = "Memory is allocated _Func_impl type_erased_generator lang_values.h lang_auto.h"
        self.assertEqual(check_output(line, Counter({key: 1}))[0], 0)
        self.assertEqual(check_output(line + "\n" + markers, Counter({key: 1}))[0], 1)

    def test_external_findings_and_baseline_are_readable(self):
        line = r"C:\work\Telegram\lib_base\a.h:1:2: error: issue [bugprone-test,-warnings-as-errors]"
        self.assertEqual(check_output(line, Counter()), (0, 1, [], False))
        self.assertTrue(load_baseline())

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

    def test_timed_out_files_are_retried_after_parallel_analysis(self):
        calls = []

        def run(path, timeout):
            calls.append((path, timeout))
            timed_out = path == "slow" and timeout == 300
            return path, 124 if timed_out else 0, "", timed_out

        results = list(analyze_with_retries(["fast", "slow"], run))
        self.assertEqual(len(results), 2)
        self.assertEqual(calls[-1], ("slow", 900))
        self.assertTrue(all(not result[3] for result in results))

    def test_tool_timeout_is_reported_as_incomplete(self):
        with patch("strict_cpp_analysis.subprocess.run",
                   side_effect=subprocess.TimeoutExpired("clang-tidy", 2)):
            code, output, timed_out = run_tool(["clang-tidy"], 2)
        self.assertEqual(code, 124)
        self.assertTrue(timed_out)
        self.assertIn("timed out", output)

    def test_report_keeps_traces_and_console_shows_new_findings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = Path(__file__).resolve().parents[1] / "Telegram/SourceFiles/oxdesk/a.cpp"
            database = root / "compile_commands.json"
            database.write_text(json.dumps([{
                "directory": str(source.parent), "file": str(source),
            }]), encoding="utf-8")
            report = root / "reports" / "clang-tidy.txt"
            diagnostic = f"{source}:1:2: error: issue [bugprone-test,-warnings-as-errors]"
            trace = diagnostic + "\n" + f"{source}:2:1: note: allocation happened here"
            console = StringIO()
            with patch("strict_cpp_analysis.run_tool", return_value=(1, trace, False)), \
                    patch("strict_cpp_analysis.load_baseline", return_value=Counter()), \
                    redirect_stdout(console):
                result = analyze(database, "clang-tidy", report)
            self.assertEqual(result, 1)
            self.assertIn(diagnostic, console.getvalue())
            self.assertIn("allocation happened here", report.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
