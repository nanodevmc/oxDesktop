"""Build the deterministic oxDesktop SDK release assets."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Telegram/SourceFiles/oxdesk/python"
DEXTRACE = ROOT / "Telegram/ThirdParty/DexTrace"
sys.path.insert(0, str(SOURCE))
import sdk_bootstrap as sdk
import check_plugin_native_api as native_api


def source_files():
    files = {}
    for path in sorted(SOURCE.rglob("*")):
        relative = path.relative_to(SOURCE)
        if not path.is_file() or any(
                part in ("tests", "__pycache__") for part in relative.parts):
            continue
        if path.suffix in (".pyc", ".pyo"):
            continue
        name = relative.as_posix()
        if not sdk.valid_file_name(name) or path.is_symlink():
            raise ValueError(f"Unexpected SDK source file: {name}")
        files[name] = path.read_bytes()
    package = DEXTRACE / "src/dextrace"
    if not (package / "__init__.py").is_file():
        raise ValueError("Initialize the DexTrace submodule before packaging")
    for path in sorted(package.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        name = "dextrace/" + path.relative_to(package).as_posix()
        if not sdk.valid_file_name(name) or path.is_symlink():
            raise ValueError(f"Unexpected DexTrace source file: {name}")
        files[name] = path.read_bytes()
    files["dextrace/LICENSE.md"] = (DEXTRACE / "LICENSE").read_bytes()
    version = sdk.source_version((ROOT / "version.txt").read_bytes())
    files["version.txt"] = ("\n" + version + "\n").encode("utf-8")
    return files


def build():
    files = source_files()
    references = native_api.native_references(SOURCE)
    missing = set(references) - native_api.native_exports(native_api.NATIVE)
    if missing:
        raise ValueError("Missing native SDK APIs: " + ", ".join(sorted(missing)))
    version = sdk.source_version(files["version.txt"])
    sdk.version_parts(version)
    if any(len(data) > sdk.MAX_FILE for data in files.values()):
        raise ValueError("SDK file exceeds limit")
    archive = io.BytesIO()
<<<<<<< HEAD
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
=======
    with zipfile.ZipFile(
            archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, data)
    data = archive.getvalue()
    if len(data) > sdk.MAX_ARCHIVE:
        raise ValueError("SDK archive exceeds limit")
    manifest = {
        "schema": 2,
        "version": version,
        "runtime_api": sdk._RUNTIME_API,
        "sha256": hashlib.sha256(data).hexdigest(),
        "files": {name: hashlib.sha256(value).hexdigest() for name, value in files.items()},
        "native_api": sorted(references),
        "capabilities": {
            "qt.meta": 1,
            "telegram.requests": 1,
            "messages.send": 1,
            "messages.history": 1,
            "hooks.events": 1,
        },
    }
    return sdk.validate_manifest(manifest), data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    manifest, archive = build()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / "oxdesktop-sdk.zip").write_bytes(archive)
        (args.output / "oxdesktop-sdk.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(manifest["version"])


if __name__ == "__main__":
    main()
