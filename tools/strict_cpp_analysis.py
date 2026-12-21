import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
CHECKS = "-*,bugprone-*,clang-analyzer-*,concurrency-*,performance-*,portability-*,cert-*"


def select_commands(entries, root):
    selected = {}
    areas = [root / "Telegram/SourceFiles" / name for name in ("oxdesk", "extera")]
    areas.append(root / "Telegram/lib_ui/ui/oxdesk")
    for entry in entries:
        path = (Path(entry["directory"]) / entry["file"]).resolve()
        if path.suffix.lower() != ".cpp" or not any(
                path.is_relative_to(area.resolve()) for area in areas):
            continue
        command = entry.get("command", " ".join(entry.get("arguments", [])))
        release = "Release" in command or "Release" in entry.get("output", "")
        if path not in selected or release:
            selected[path] = entry
    return selected


def windows_analysis_args():
    if sys.platform != "win32":
        return []
    return [
        "--extra-arg=-Wno-unused-command-line-argument",
        "--extra-arg=-Wno-c++11-narrowing",
        "--extra-arg=-DRANGES_EXPECT_UNREACHABLE_RETURN(RETURN_VALUE)=return RETURN_VALUE",
    ]


def analyze(database, tool):
    entries = json.loads(database.read_text(encoding="utf-8-sig"))
    selected = select_commands(entries, ROOT)
    if not selected:
        raise ValueError("No oxDesktop C++ translation units in compilation database")
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, "compile_commands.json").write_text(
            json.dumps(list(selected.values())), encoding="utf-8")

        def run(path):
            result = subprocess.run([
                tool, "-p", directory, str(path),
                "--checks=" + CHECKS, "--warnings-as-errors=*",
                "--extra-arg=-Wno-unknown-warning-option",
                *windows_analysis_args(),
            ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                errors="replace", check=False)
            return path, result.returncode, result.stdout

        failed = 0
        with ThreadPoolExecutor(max_workers=4) as pool:
            for path, code, output in pool.map(run, selected):
                if output:
                    print(output, end="" if output.endswith("\n") else "\n")
                if code:
                    failed += 1
                    print(f"Analysis failed: {path}")
        print(f"Analyzed {len(selected)} translation units, {failed} failed")
        return int(failed > 0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("--tool", default="clang-tidy")
    args = parser.parse_args()
    try:
        return analyze(args.database, args.tool)
    except (OSError, ValueError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
