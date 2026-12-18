"""Install and activate versioned oxDesktop SDK bundles."""

import ast
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import threading
import urllib.request
import uuid
import zipfile

import _sdk_version


SDK_REQUIRED = frozenset((
    "_sdk_version.py", "_compat.py", "base_plugin.py", "extera_host.py",
    "sdk_bootstrap.py", "tgnet_bridge.py", "saved_tags.py", "tl_runtime.py",
    "android_api_db.json.gz", "tl/api.tl", "ui/__init__.py",
    "langs/oxdesktop_python_en.strings",
))
RELEASE_URL = (
    "https://github.com/nanodevmc/oxDesktop/releases/download/sdk-latest/"
)
MAX_ARCHIVE = 16 * 1024 * 1024
MAX_FILE = 4 * 1024 * 1024
_BUNDLED_VERSION = _sdk_version.__version__
_RUNTIME_API = _sdk_version.SDK_RUNTIME_API
_active_version = _BUNDLED_VERSION
_started = False


def version_parts(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,5}(\.[0-9]{1,5}){3}", value):
        raise ValueError("Invalid SDK version")
    return tuple(map(int, value.split(".")))


def source_version(source):
    try:
        tree = ast.parse(source)
    except (SyntaxError, UnicodeError) as error:
        raise ValueError("Invalid SDK version file") from error
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "__version__"
                and isinstance(node.value, ast.Constant)):
            version_parts(node.value.value)
            return node.value.value
    raise ValueError("SDK version is missing")


def valid_file_name(name):
    if not isinstance(name, str) or not 0 < len(name) <= 180:
        return False
    parts = name.split("/")
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10))
    return (all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", part)
                and part not in ("tests", "__pycache__") and ".." not in part
                and not part.endswith(".") and part.split(".")[0].upper() not in reserved
                for part in parts)
            and name.endswith((".py", ".strings", ".tl", ".json.gz", ".md")))


def validate_manifest(manifest):
    if (not isinstance(manifest, dict)
            or set(manifest) != {
                "schema", "version", "runtime_api", "sha256", "files", "native_api"}
            or type(manifest["schema"]) is not int or manifest["schema"] != 1
            or type(manifest["runtime_api"]) is not int
            or manifest["runtime_api"] != _RUNTIME_API):
        raise ValueError("Incompatible SDK manifest")
    version_parts(manifest["version"])
    hashes = [manifest["sha256"]]
    files = manifest["files"]
    if (not isinstance(files, dict) or not SDK_REQUIRED.issubset(files)
            or len(files) > 256 or any(not valid_file_name(name) for name in files)
            or len({name.casefold() for name in files}) != len(files)):
        raise ValueError("Unexpected SDK files")
    native = manifest["native_api"]
    if (not isinstance(native, list) or len(native) > 512
            or any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]\w*", name, re.ASCII)
                   or name.startswith("__") for name in native)
            or len(set(native)) != len(native)):
        raise ValueError("Invalid native SDK API")
    hashes.extend(files.values())
    if any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
           for value in hashes):
        raise ValueError("Invalid SDK checksum")
    return manifest


def native_compatible(manifest):
    if not manifest["native_api"]:
        return True
    try:
        import _extera
        return all(hasattr(_extera, name) for name in manifest["native_api"])
    except ImportError:
        return False


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _read_file(path, limit):
    if path.is_symlink():
        raise ValueError("Unexpected SDK symlink")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("SDK file exceeds limit")
    return data


def _installed(root):
    version = _read_file(root / "active", 32).decode("ascii").strip()
    if version_parts(version) <= version_parts(_BUNDLED_VERSION):
        return None
    folder = root / "versions" / version
    manifest = _validate_folder(folder, version)
    return folder, version, manifest


def _validate_folder(folder, version):
    if folder.is_symlink() or folder.parent.is_symlink():
        raise ValueError("Unexpected SDK directory")
    manifest = validate_manifest(json.loads(_read_file(folder / "manifest.json", 65536)))
    if manifest["version"] != version:
        raise ValueError("SDK version mismatch")
    for name in manifest["files"]:
        parent = (folder / name).parent
        while parent != folder:
            if parent.is_symlink():
                raise ValueError("Unexpected SDK directory")
            parent = parent.parent
        if _digest(_read_file(folder / name, MAX_FILE)) != manifest["files"][name]:
            raise ValueError("SDK file checksum mismatch")
    if source_version(_read_file(folder / "_sdk_version.py", MAX_FILE)) != version:
        raise ValueError("SDK version mismatch")
    return manifest


def activate(directory):
    global _active_version
    try:
        installed = _installed(Path(directory))
        if installed and native_compatible(installed[2]):
            folder, _active_version, _ = installed
            sys.path.insert(0, str(folder))
            sys.modules.pop("_sdk_version", None)
    except (OSError, ValueError, UnicodeError, TypeError, RecursionError):
        _active_version = _BUNDLED_VERSION
    return _active_version


def active_version():
    return _active_version


def install_bundle(root, manifest, archive):
    root = Path(root)
    manifest = validate_manifest(manifest)
    version = manifest["version"]
    if version_parts(version) <= version_parts(_active_version):
        return False
    if len(archive) > MAX_ARCHIVE or _digest(archive) != manifest["sha256"]:
        raise ValueError("SDK archive checksum mismatch")
    try:
        installed = _installed(root)
    except (OSError, ValueError, UnicodeError, TypeError, RecursionError):
        installed = None
    if installed and version_parts(installed[1]) >= version_parts(version):
        return False
    versions = root / "versions"
    versions.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="stage-", dir=versions))
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            entries = bundle.infolist()
            if (len(entries) != len(manifest["files"])
                    or {e.filename for e in entries} != set(manifest["files"])):
                raise ValueError("Unexpected SDK archive entries")
            for entry in entries:
                mode = entry.external_attr >> 16
                if (entry.is_dir() or stat.S_ISLNK(mode) or entry.flag_bits & 1
                        or entry.file_size > MAX_FILE):
                    raise ValueError("Invalid SDK archive entry")
                with bundle.open(entry) as stream:
                    data = stream.read(MAX_FILE + 1)
                if len(data) != entry.file_size or _digest(data) != manifest["files"][entry.filename]:
                    raise ValueError("SDK file checksum mismatch")
                if entry.filename.endswith(".py"):
                    compile(data, entry.filename, "exec")
                target = stage / entry.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        if source_version((stage / "_sdk_version.py").read_bytes()) != version:
            raise ValueError("SDK version mismatch")
        (stage / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        destination = versions / version
        if destination.exists():
            try:
                _validate_folder(destination, version)
                existing = json.loads(_read_file(destination / "manifest.json", 65536))
                if existing != manifest:
                    raise ValueError("SDK version already exists with different content")
            except (OSError, ValueError, UnicodeError, TypeError, RecursionError):
                os.replace(destination, versions / (version + ".invalid-" + uuid.uuid4().hex))
        if not destination.exists():
            os.replace(stage, destination)
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as pointer:
            pointer.write(version.encode("ascii"))
            pointer_path = Path(pointer.name)
        try:
            os.replace(pointer_path, root / "active")
        finally:
            pointer_path.unlink(missing_ok=True)
        return True
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def _download(name, limit):
    request = urllib.request.Request(
        RELEASE_URL + name, headers={"User-Agent": "oxDesktop-SDK-Updater"})
    with urllib.request.urlopen(request, timeout=20) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("SDK download exceeds limit")
    return data


def update(directory):
    manifest = validate_manifest(json.loads(_download("oxdesktop-sdk.json", 65536)))
    if (version_parts(manifest["version"]) <= version_parts(_active_version)
            or not native_compatible(manifest)):
        return False
    return install_bundle(directory, manifest, _download("oxdesktop-sdk.zip", MAX_ARCHIVE))


def start(directory):
    global _started
    if _started:
        return
    _started = True

    def run():
        while True:
            try:
                update(directory)
            except (OSError, ValueError, TypeError, SyntaxError, zipfile.BadZipFile, RecursionError):
                pass
            threading.Event().wait(24 * 60 * 60)

    threading.Thread(target=run, name="oxDesktop SDK updater", daemon=True).start()
