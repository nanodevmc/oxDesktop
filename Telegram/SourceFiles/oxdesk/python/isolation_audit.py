"""Local, static plugin compatibility report. Never imports or runs plugins.

Usage: python isolation_audit.py path/to/plugins-or-zip [...] --output report.json
"""

import argparse
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import zipfile

import isolation_classifier


def _requirements(source):
    try:
        tree = ast.parse(source)
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(target, ast.Name) and target.id == "__requirements__"
                    for target in node.targets):
                return ast.literal_eval(node.value) or []
    except (ValueError, SyntaxError, UnicodeError, RecursionError):
        pass
    return []


def _sources(path):
    if path.is_dir():
        for entry in path.rglob("*"):
            if entry.is_file() and entry.suffix.lower() in (".plugin", ".py"):
                if entry.stat().st_size <= isolation_classifier.MAX_SOURCE:
                    yield entry.read_bytes()
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                if (not entry.is_dir() and entry.filename.lower().endswith((".plugin", ".py"))
                        and not entry.flag_bits & 1
                        and entry.file_size <= isolation_classifier.MAX_SOURCE):
                    with archive.open(entry) as stream:
                        yield stream.read(isolation_classifier.MAX_SOURCE + 1)
    elif path.suffix.lower() in (".plugin", ".py"):
        if path.stat().st_size <= isolation_classifier.MAX_SOURCE:
            yield path.read_bytes()


def audit(paths):
    seen = set()
    reasons = Counter()
    groups = Counter()
    total = compatible = without_class_definitions = 0
    for path in paths:
        for source in _sources(Path(path)):
            if b"BasePlugin" not in source:
                continue
            digest = hashlib.sha256(source).digest()
            if digest in seen:
                continue
            seen.add(digest)
            total += 1
            try:
                tree = ast.parse(source)
                without_class_definitions += not any(
                    isinstance(node, ast.ClassDef) for node in ast.walk(tree))
            except (ValueError, SyntaxError, UnicodeError, RecursionError):
                pass
            ok, failures = isolation_classifier.check(
                source, {"requirements": _requirements(source)})
            compatible += bool(ok)
            reasons.update(set(failures))
            categories = set()
            for reason in failures:
                categories.update(isolation_classifier.describe(
                    [reason], lambda key, **_kwargs: key))
            groups.update(categories)
    return {"unique_plugins": total, "compatible": compatible,
            "incompatible": total - compatible,
            "candidates_without_class_definitions": without_class_definitions,
            "groups": [{"category": group, "plugins": count}
                       for group, count in groups.most_common()],
            "reasons": [{"reason": reason, "plugins": count}
                        for reason, count in reasons.most_common()]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--output", default="isolation_report.json")
    args = parser.parse_args()
    Path(args.output).write_text(json.dumps(audit(args.paths), ensure_ascii=False,
                                            indent=2) + "\n", encoding="utf-8")
