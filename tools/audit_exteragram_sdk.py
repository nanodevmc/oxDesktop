"""Compare public Python declarations with the upstream exteraGram SDK."""

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "Telegram/SourceFiles/oxdesk/python"
REPO = "exteraSquad/exteraGram"
PREFIX = "plugins-pysdk/src/"


def fetch(url):
    with urlopen(Request(url, headers={"User-Agent": "oxDesktop-sdk-audit"}), timeout=30) as response:
        return response.read()


def declarations(source):
    tree = ast.parse(source)
    result = set()
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    for node in tree.body:
        if isinstance(node, functions) and not node.name.startswith("_"):
            result.add(node.name)
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            result.add(node.name)
            for member in node.body:
                if isinstance(member, functions) and not member.name.startswith("_"):
                    result.add(node.name + "." + member.name)
    return result


def audit(ref):
    commit = json.loads(fetch(f"https://api.github.com/repos/{REPO}/commits/{ref}"))["sha"]
    tree = json.loads(fetch(f"https://api.github.com/repos/{REPO}/git/trees/{commit}?recursive=1"))
    if tree.get("truncated"):
        raise ValueError("Upstream tree was truncated")
    paths = sorted(entry["path"][len(PREFIX):] for entry in tree["tree"]
                   if entry["path"].startswith(PREFIX) and entry["path"].endswith(".py"))

    def compare(path):
        source = fetch(f"https://raw.githubusercontent.com/{REPO}/{commit}/{PREFIX}{path}")
        upstream = declarations(source)
        local = LOCAL / path
        own = declarations(local.read_bytes()) if local.is_file() else set()
        return path, {"declared": len(upstream), "missing_declarations": sorted(upstream - own)}

    with ThreadPoolExecutor(max_workers=8) as pool:
        return {"commit": commit, "modules": dict(pool.map(compare, paths))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", default="main")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = json.dumps(audit(args.ref), indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(result + "\n", encoding="utf-8")
    else:
        print(result)


if __name__ == "__main__":
    main()
