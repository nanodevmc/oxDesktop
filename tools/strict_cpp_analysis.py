import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import time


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


DIAGNOSTIC = re.compile(
    r"^(.+?):\d+:\d+: (?:error|warning): (.*?) \[([^,\]]+)(?:,-warnings-as-errors)?\]$"
)
OWNED_PATH = re.compile(
    r"(?:^|/)(Telegram/(?:SourceFiles/(?:oxdesk|extera)|lib_ui/ui/oxdesk)/.+)$", re.I
)
BASELINE = ROOT / "tools/strict_cpp_baseline.json"
TOOL_TIMEOUT = 300
RETRY_TIMEOUT = 900
ANALYSIS_TIMEOUT = 3600


def normalize_message(message):
    return re.sub(r"\(lambda at .+?:\d+:\d+\)", "(lambda)", message)


def diagnostic_key(line):
    match = DIAGNOSTIC.match(line.strip())
    if not match:
        return None
    path, message, check = match.groups()
    owned = OWNED_PATH.search(path.replace("\\", "/"))
    if not owned:
        return None
    return (owned.group(1).lower(), check, normalize_message(message))


def diagnostic_counts(output):
    counts = Counter()
    for line in output.splitlines():
        match = DIAGNOSTIC.match(line.strip())
        if match and not match.group(3).startswith("clang-diagnostic-"):
            scope = "owned" if diagnostic_key(line) else "external"
            counts[(scope, match.group(3))] += 1
    return counts


def load_baseline():
    entries = json.loads(BASELINE.read_text(encoding="utf-8"))
    result = Counter()
    for item in entries:
        result[(item["path"], item["check"], normalize_message(item["message"]))] += item["count"]
    return result


def is_known_translation_allocation(key, trace):
    if not key or key[1:] != ("clang-analyzer-cplusplus.NewDeleteLeaks", "Potential memory leak"):
        return True
    return all(marker in trace for marker in (
        "Memory is allocated", "_Func_impl", "type_erased_generator",
        "lang_values.h", "lang_auto.h",
    ))


def diagnostic_trace(lines, index):
    end = next(
        (i for i in range(index + 1, len(lines))
         if DIAGNOSTIC.match(lines[i].strip())),
        len(lines),
    )
    return "\n".join(lines[index + 1:end])


def check_output(output, baseline):
    new = []
    known = 0
    external = 0
    compiler_error = False
    lines = output.splitlines()
    for index, line in enumerate(lines):
        match = DIAGNOSTIC.match(line.strip())
        if match and not match.group(3).startswith("clang-diagnostic-"):
            key = diagnostic_key(line)
            if key is None:
                external += 1
            elif baseline[key] > 0 and is_known_translation_allocation(
                key, diagnostic_trace(lines, index),
            ):
                baseline[key] -= 1
                known += 1
            else:
                new.append(line)
        elif re.search(r"(?:^|: )error:", line):
            compiler_error = True
    return known, external, new, compiler_error


def windows_analysis_args():
    if sys.platform != "win32":
        return []
    return [
        "--extra-arg=-Wno-unused-command-line-argument",
        "--extra-arg=-Wno-c++11-narrowing",
        "--extra-arg=-DRANGES_EXPECT_UNREACHABLE_RETURN(RETURN_VALUE)=return RETURN_VALUE",
    ]


def run_tool(command, timeout):
    try:
        result = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", check=False, timeout=timeout)
        return result.returncode, result.stdout, False
    except subprocess.TimeoutExpired:
        return 124, f"Analysis timed out after {timeout:.0f} seconds", True


def analyze_with_retries(paths, run):
    retry = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(run, path, TOOL_TIMEOUT) for path in paths]
        for future in as_completed(futures):
            result = future.result()
            if result[3]:
                retry.append(result[0])
            else:
                yield result
    for path in retry:
        print(f"Retrying analysis for {path}", flush=True)
        yield run(path, RETRY_TIMEOUT)


def analyze(database, tool, report_path=None):
    entries = json.loads(database.read_text(encoding="utf-8-sig"))
    selected = select_commands(entries, ROOT)
    if not selected:
        raise ValueError("No oxDesktop C++ translation units in compilation database")
    if report_path:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text("", encoding="utf-8")
    with tempfile.TemporaryDirectory() as directory:
        Path(directory, "compile_commands.json").write_text(
            json.dumps(list(selected.values())), encoding="utf-8")

        deadline = time.monotonic() + ANALYSIS_TIMEOUT

        def run(path, timeout):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return path, 124, "Analysis time budget exhausted", True
            code, output, timed_out = run_tool([
                tool, "-p", directory, str(path),
                "--checks=" + CHECKS, "--warnings-as-errors=*",
                "--extra-arg=-Wno-unknown-warning-option",
                *windows_analysis_args(),
            ], min(timeout, remaining))
            return path, code, output, timed_out

        failed = 0
        known_total = 0
        counts = Counter()
        baseline = load_baseline()
        for path, code, output, timed_out in analyze_with_retries(selected, run):
            if report_path and output:
                with report_path.open("a", encoding="utf-8") as report:
                    report.write(f"\n=== {path} ===\n{output}\n")
            if timed_out:
                failed += 1
                print(f"Analysis incomplete: {path}: {output}", flush=True)
                continue
            known, external, new, compiler_error = check_output(output, baseline)
            for line in new:
                print(line)
            if compiler_error or (code and not (known or external or new)):
                print(output)
            known_total += known
            counts.update(diagnostic_counts(output))
            if compiler_error or new or (code and not (known or external)):
                failed += 1
                print(f"Analysis failed: {path} ({len(new)} new findings)")
        for (scope, check), count in sorted(counts.items()):
            print(f"Diagnostic count: {scope} {check}: {count}")
        print(f"Analyzed {len(selected)} translation units, {failed} failed, "
              f"{known_total} existing findings reported")
        return int(failed > 0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("--tool", default="clang-tidy")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        return analyze(args.database, args.tool, args.report)
    except (OSError, ValueError, KeyError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
