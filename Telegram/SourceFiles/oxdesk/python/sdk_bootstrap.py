"""Install and activate versioned oxDesktop SDK bundles."""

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
import sdk_capabilities
import sdk_signature


SDK_REQUIRED = frozenset((
    "_sdk_version.py", "version.txt", "_compat.py", "base_plugin.py", "extera_host.py",
    "sdk_bootstrap.py", "sdk_signature.py", "sdk_capabilities.py", "sdk_bindings.py",
    "tgnet_bridge.py", "saved_tags.py", "tl_runtime.py",
    "android_api_db.json.gz", "tl/api.tl", "ui/__init__.py",
    "langs/oxdesktop_python_en.strings", "yaml/__init__.py", "dex_bridge.py", "dex_java.py",
    "dex_framework.py", "dex_types.py", "dex_isolated_graphics.py",
    "isolated_dex.py", "isolated_graphics.py", "isolated_tgnet.py", "isolated_uri.py",
    "isolated_http_server.py", "isolated_http_server_host.py",
    "dextrace/__init__.py", "dextrace/vm/engine.py", "dextrace/dalvik/data/bytecode.txt",
    "dextrace/LICENSE.md",
))
RELEASE_URL = (
    "https://github.com/nanodevmc/oxDesktop/releases/download/sdk-latest/"
)
MAX_ARCHIVE = 16 * 1024 * 1024
MAX_FILE = 4 * 1024 * 1024
MAX_UNPACKED = 64 * 1024 * 1024
CHECK_INTERVAL = 5 * 60
_BUNDLED_VERSION = _sdk_version.__version__
_RUNTIME_API = _sdk_version.SDK_RUNTIME_API
_active_version = _BUNDLED_VERSION
_started = False
_lock = threading.Lock()
_directory = None
_state = "idle"
_version = ""
_pending = None
_busy = False


def version_parts(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,5}(\.[0-9]{1,5}){2}", value):
        raise ValueError("Invalid SDK version")
    return tuple(map(int, value.split(".")))


def source_version(source):
    try:
        return _sdk_version.parse_version(source)
    except (ValueError, UnicodeError) as error:
        raise ValueError("Invalid SDK version file") from error


def valid_file_name(name):
    if not isinstance(name, str) or not 0 < len(name) <= 180:
        return False
    if re.fullmatch(r"vendor_wheels/(?:beautifulsoup4|soupsieve|typing_extensions)-[0-9.]+-py3-none-any\.whl", name):
        return True
    if name in ("version.txt", "dextrace/dalvik/data/bytecode.txt"):
        return True
    parts = name.split("/")
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10))
    return (all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", part)
                and part not in ("tests", "__pycache__") and ".." not in part
                and not part.endswith(".") and part.split(".")[0].upper() not in reserved
                for part in parts)
            and name.endswith((".py", ".strings", ".tl", ".json.gz", ".md")))


def validate_manifest(manifest, allow_incompatible_runtime=False):
    if (not isinstance(manifest, dict)
            or set(manifest) - {"signature"} != {
                "schema", "version", "runtime_api", "sha256", "files", "native_api", "capabilities"}
            or type(manifest["schema"]) is not int or manifest["schema"] != 2
            or type(manifest["runtime_api"]) is not int
            or manifest["runtime_api"] < 1
            or (not allow_incompatible_runtime and manifest["runtime_api"] != _RUNTIME_API)):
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
    capabilities = manifest["capabilities"]
    if (not isinstance(capabilities, dict) or len(capabilities) > 128
            or any(not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_.]{0,63}", name)
                   or type(version) is not int or not 1 <= version <= 65535
                   for name, version in capabilities.items())):
        raise ValueError("Invalid native SDK capabilities")
    hashes.extend(files.values())
    if any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
           for value in hashes):
        raise ValueError("Invalid SDK checksum")
    return manifest


def native_compatible(manifest):
    if sdk_capabilities.missing(manifest.get("capabilities", {})):
        return False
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


def _read_pointer(root, name):
    try:
        version = _read_file(root / name, 32).decode("ascii").strip()
        version_parts(version)
        return version
    except (OSError, ValueError, UnicodeError):
        return None


def _write_pointer(root, name, version):
    version_parts(version)
    with tempfile.NamedTemporaryFile(dir=root, delete=False) as pointer:
        pointer.write(version.encode("ascii"))
        pointer_path = Path(pointer.name)
    try:
        os.replace(pointer_path, root / name)
    finally:
        pointer_path.unlink(missing_ok=True)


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
    sdk_signature.verify_manifest(manifest)
    if manifest["version"] != version:
        raise ValueError("SDK version mismatch")
    for path in folder.rglob("*"):
        if path.is_symlink() or (path.is_file()
                and path.relative_to(folder).as_posix() not in manifest["files"]
                and path != folder / "manifest.json"):
            raise ValueError("Unexpected SDK file")
    for name in manifest["files"]:
        parent = (folder / name).parent
        while parent != folder:
            if parent.is_symlink():
                raise ValueError("Unexpected SDK directory")
            parent = parent.parent
        if _digest(_read_file(folder / name, MAX_FILE)) != manifest["files"][name]:
            raise ValueError("SDK file checksum mismatch")
    if source_version(_read_file(folder / "version.txt", MAX_FILE)) != version:
        raise ValueError("SDK version mismatch")
    return manifest


def activate(directory):
    global _active_version
    root = Path(directory)
    _active_version = _BUNDLED_VERSION
    try:
        pending = _read_pointer(root, "boot_pending")
        active = _read_pointer(root, "active")
        if pending and pending == active:
            _write_pointer(root, "failed", pending)
            previous = _read_pointer(root, "previous")
            if previous:
                try:
                    manifest = _validate_folder(root / "versions" / previous, previous)
                    if not native_compatible(manifest):
                        previous = None
                except (OSError, ValueError, UnicodeError, TypeError, RecursionError):
                    previous = None
            if previous:
                _write_pointer(root, "active", previous)
            else:
                (root / "active").unlink(missing_ok=True)
            (root / "boot_pending").unlink(missing_ok=True)
        installed = _installed(root)
        if installed and native_compatible(installed[2]):
            folder, _active_version, _ = installed
            _write_pointer(root, "boot_pending", _active_version)
            sys.path.insert(0, str(folder))
            sys.modules.pop("_sdk_version", None)
    except (OSError, ValueError, UnicodeError, TypeError, RecursionError):
        _active_version = _BUNDLED_VERSION
    return _active_version


def mark_healthy(directory):
    root = Path(directory)
    if _read_pointer(root, "boot_pending") == _active_version:
        (root / "boot_pending").unlink(missing_ok=True)


def active_version():
    return _active_version


def install_bundle(root, manifest, archive):
    root = Path(root)
    manifest = validate_manifest(manifest)
    sdk_signature.verify_manifest(manifest)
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
                    or {e.filename for e in entries} != set(manifest["files"])
                    or sum(e.file_size for e in entries) > MAX_UNPACKED):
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
        if source_version((stage / "version.txt").read_bytes()) != version:
            raise ValueError("SDK version mismatch")
        (stage / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        destination = versions / version
        if destination.exists():
            try:
                existing = _validate_folder(destination, version)
            except (OSError, ValueError, UnicodeError, TypeError, RecursionError):
                os.replace(destination, versions / (version + ".invalid-" + uuid.uuid4().hex))
            else:
                if existing != manifest:
                    raise ValueError("SDK version already exists with different content")
        if not destination.exists():
            os.replace(stage, destination)
        if installed:
            _write_pointer(root, "previous", installed[1])
        else:
            (root / "previous").unlink(missing_ok=True)
        _write_pointer(root, "active", version)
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
    sdk_signature.verify_manifest(manifest)
    if (version_parts(manifest["version"]) <= version_parts(_active_version)
            or not native_compatible(manifest)):
        return False
    return install_bundle(directory, manifest, _download(_archive_name(manifest), MAX_ARCHIVE))


def _archive_name(manifest):
    return "oxdesktop-sdk.zip"


def status():
    with _lock:
        return {"current": _active_version, "state": _state, "version": _version}


def _notify():
    try:
        import _extera
        if _extera.sdk_update_ui:
            _extera.sdk_update_changed(json.dumps(status()))
    except (ImportError, AttributeError):
        pass


def _check(directory):
    manifest = validate_manifest(json.loads(_download("oxdesktop-sdk.json", 65536)),
                                 allow_incompatible_runtime=True)
    sdk_signature.verify_manifest(manifest)
    version = manifest["version"]
    if _read_pointer(Path(directory), "failed") == version:
        return "error", version, None
    try:
        installed = _installed(directory)
    except (OSError, ValueError, UnicodeError, TypeError, RecursionError):
        installed = None
    if installed and version_parts(installed[1]) > version_parts(_active_version):
        if version_parts(installed[1]) >= version_parts(version) and native_compatible(installed[2]):
            return "ready", installed[1], None
    if version_parts(version) <= version_parts(_active_version):
        return "latest", version, None
    if manifest["runtime_api"] != _RUNTIME_API or not native_compatible(manifest):
        return "incompatible", version, None
    return "available", version, manifest


def _request(install=False):
    global _busy, _state, _version, _pending
    with _lock:
        if _busy or _directory is None or (install and _pending is None):
            return False
        directory, manifest = _directory, _pending
        _busy = True
        _state = "downloading" if install else "checking"
    _notify()

    def run():
        global _busy, _state, _version, _pending
        try:
            if install:
                archive = _download(_archive_name(manifest), MAX_ARCHIVE)
                install_bundle(directory, manifest, archive)
                state, version, pending = "ready", manifest["version"], None
            else:
                state, version, pending = _check(directory)
        except Exception:
            state, version, pending = "error", "", None
        with _lock:
            _state, _version, _pending, _busy = state, version, pending, False
        _notify()

    threading.Thread(target=run, name="oxDesktop SDK request", daemon=True).start()
    return True


def request_check():
    return _request()


def request_install():
    return _request(install=True)


def start(directory):
    global _started, _directory
    if _started:
        return
    _started = True
    _directory = Path(directory)
    request_check()

    def run():
        interval = threading.Event()
        while not interval.wait(CHECK_INTERVAL):
            request_check()

    threading.Thread(target=run, name="oxDesktop SDK updater", daemon=True).start()
