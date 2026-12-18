"""Stamp a packaged client with the checkout revision without rebuilding it."""
import argparse
from datetime import datetime, timezone
import mmap
import re
import subprocess
from pathlib import Path

PREFIX = b"OXDESKTOP_GIT_REVISION_V1["
RECORD = re.compile(re.escape(PREFIX) + rb"([0-9a-f]{12})\|([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z)\]")
SIZE = len(PREFIX) + 12 + 1 + 20 + 1


def revision():
    root = Path(__file__).resolve().parent.parent
    output = subprocess.check_output(
        ["git", "-C", str(root), "show", "-s", "--format=%H%n%ct", "HEAD"],
        text=True,
    ).splitlines()
    if len(output) != 2 or not re.fullmatch(r"[0-9a-f]{40,64}", output[0]) or not output[1].isdigit():
        raise ValueError("Invalid Git revision")
    date = datetime.fromtimestamp(int(output[1]), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return output[0][:12], date


def record(value):
    data = PREFIX + (value[0] + "|" + value[1] + "]").encode("ascii")
    if not RECORD.fullmatch(data) or value[0] == "0" * 12:
        raise ValueError("Invalid revision record")
    return data


def stamp(path, value):
    data = record(value)
    with path.open("r+b") as file, mmap.mmap(file.fileno(), 0) as binary:
        matches = list(RECORD.finditer(binary))
        if len(matches) != 1:
            raise ValueError(f"{path}: expected one revision record, found {len(matches)}")
        binary[matches[0].start():matches[0].end()] = data
        binary.flush()


def append(path, value):
    data = record(value)
    with path.open("r+b") as file:
        size = file.seek(0, 2)
        if size >= SIZE:
            file.seek(-SIZE, 2)
            if RECORD.fullmatch(file.read(SIZE)):
                file.seek(-SIZE, 2)
                file.truncate()
        file.seek(0, 2)
        file.write(data)


def metadata(path, value):
    record(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value[0] + "\n" + value[1] + "\n", encoding="ascii", newline="\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("stamp", "append", "metadata"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    globals()[args.operation](args.path, revision())


if __name__ == "__main__":
    main()
