"""Check Python calls into _extera against the compiled native method table."""

import argparse
import ast
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / "Telegram/SourceFiles/oxdesk/python"
NATIVE = ROOT / "Telegram/SourceFiles/extera/extera_plugins.cpp"


def native_exports(path):
    source = path.read_text(encoding="utf-8-sig")
    match = re.search(r"PyMethodDef\s+NativeMethods\s*\[\s*\]\s*=\s*\{(.*?)\n\s*\};",
                      source, re.DOTALL)
    if not match:
        raise ValueError("NativeMethods table not found")
    methods = set(re.findall(r'\{\s*"([A-Za-z_]\w*)"\s*,', match.group(1)))
    constants = set(re.findall(
        r'PyModule_Add\w*Constant\s*\(\s*\w+\s*,\s*"([A-Za-z_]\w*)"', source))
    return methods | constants


def native_references(directory):
    found = {}
    for path in sorted(directory.rglob("*.py")):
        if any(part in ("tests", "__pycache__") for part in path.relative_to(directory).parts):
            continue
        tree = ast.parse(path.read_bytes(), filename=str(path))
        aliases = {"_extera"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                aliases.update(alias.asname or alias.name for alias in node.names
                               if alias.name == "_extera")
            elif isinstance(node, ast.ImportFrom) and node.module == "_extera":
                for alias in node.names:
                    found.setdefault(alias.name, []).append(str(path.relative_to(directory)))
        for node in ast.walk(tree):
            name = None
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in aliases):
                name = node.attr
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "getattr" and len(node.args) == 2
                    and isinstance(node.args[0], ast.Name) and node.args[0].id in aliases
                    and isinstance(node.args[1], ast.Constant)
                    and isinstance(node.args[1].value, str)):
                name = node.args[1].value
            if name and not name.startswith("__"):
                found.setdefault(name, []).append(str(path.relative_to(directory)))
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", type=Path, default=PYTHON)
    parser.add_argument("--native", type=Path, default=NATIVE)
    args = parser.parse_args()
    exports = native_exports(args.native)
    references = native_references(args.python)
    missing = sorted(set(references) - exports)
    for name in missing:
        print(f"_extera.{name} is missing from NativeMethods "
              f"({', '.join(sorted(set(references[name])))})", file=sys.stderr)
    if missing:
        return 1
    print(f"Checked {len(references)} Python native API references "
          f"against {len(exports)} C++ exports")
    return 0


if __name__ == "__main__":
    sys.exit(main())
