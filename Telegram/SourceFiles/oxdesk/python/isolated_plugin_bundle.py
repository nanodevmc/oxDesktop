"""Validated, bounded snapshots for the OS-isolated plugin launcher."""
import io
import json
import os
import re
import stat
import zipfile
from dataclasses import dataclass

MAX_ARCHIVE = 16 * 1024 * 1024
MAX_TREE = 64 * 1024 * 1024
MAX_SOURCE = 4 * 1024 * 1024
MAX_ENTRIES = 4096
MAX_PACKAGES = 128 * 1024 * 1024
_NATIVE = (".so", ".pyd", ".dll", ".dylib", ".exe", ".pth", ".pyc", ".pyo")
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", re.I)


def safe_name(name):
    if (not isinstance(name, str) or not name or len(name) > 512
            or "\\" in name or ":" in name or "\x00" in name):
        raise ValueError("unsafe plugin path")
    parts = name.split("/")
    if any(not p or p in (".", "..") or p[-1] in ". "
           or _RESERVED.match(p) or any(ord(c) < 32 for c in p)
           for p in parts):
        raise ValueError("unsafe plugin path")
    return name


def archive_files(snapshot, layout):
    if not isinstance(snapshot, bytes) or len(snapshot) > MAX_ARCHIVE:
        raise ValueError("plugin archive exceeds limit")
    entry = safe_name((layout or {}).get("main"))
    if not entry.lower().endswith(".py"):
        raise ValueError("plugin entry must be Python source")
    files, names, size = {}, set(), 0
    try:
        with zipfile.ZipFile(io.BytesIO(snapshot)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES:
                raise ValueError("too many plugin archive entries")
            for item in entries:
                raw = item.filename[:-1] if item.is_dir() else item.filename
                name = safe_name(raw)
                folded = name.casefold()
                mode = item.external_attr >> 16
                kind = stat.S_IFMT(mode)
                if (folded in names or item.flag_bits & 1
                        or kind not in (0, stat.S_IFREG, stat.S_IFDIR)):
                    raise ValueError("duplicate, encrypted or non-regular archive entry")
                names.add(folded)
                if item.is_dir():
                    continue
                size += item.file_size
                if size > MAX_TREE or item.file_size < 0:
                    raise ValueError("plugin archive expands beyond limit")
                if name.lower().endswith(_NATIVE):
                    raise ValueError("native or executable plugin files are unsupported")
                if name.lower().endswith(".py") and item.file_size > MAX_SOURCE:
                    raise ValueError("plugin source exceeds limit")
                with archive.open(item) as source:
                    data = source.read(item.file_size + 1)
                if len(data) != item.file_size:
                    raise ValueError("invalid archive entry size")
                files[name] = data
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as error:
        raise ValueError("plugin archive cannot be read") from error
    if entry not in files:
        raise ValueError("plugin entry missing from archive")
    folded_files = {name.casefold() for name in files}
    for name in files:
        parts = name.casefold().split("/")
        if any("/".join(parts[:i]) in folded_files for i in range(1, len(parts))):
            raise ValueError("plugin archive has conflicting paths")
    return entry, files



def _read_package_file(path, root, expected_info, remaining):
    """Read from a verified descriptor, never through a replaced path."""
    if os.name == "nt":
        import isolation_windows_launcher
        data = isolation_windows_launcher.read_plugin_snapshot(
            path, root, remaining, dependency=True, expected_inode=expected_info.st_ino)
    else:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        if not getattr(os, "O_NOFOLLOW", 0):
            raise ValueError("safe dependency opening is unavailable")
        fd = os.open(path, flags)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_size > remaining
                    or (info.st_dev, info.st_ino) != (expected_info.st_dev, expected_info.st_ino)):
                raise ValueError("dependency must be a bounded regular unlinked file")
            resolved = os.path.realpath("/proc/self/fd/%d" % fd)
            if os.path.commonpath((root, resolved)) != root:
                raise ValueError("dependency resolves outside its directory")
            chunks = []
            left = remaining + 1
            while left:
                chunk = os.read(fd, min(left, 1024 * 1024))
                if not chunk:
                    break
                chunks.append(chunk)
                left -= len(chunk)
            data = b"".join(chunks)
        finally:
            os.close(fd)
    if len(data) != expected_info.st_size:
        raise ValueError("dependency changed during staging")
    return data


def package_files(root):
    root = os.path.abspath(root)
    if os.path.realpath(root) != root or not os.path.isdir(root):
        raise ValueError("invalid isolated dependency directory")
    result, total = {}, 0
    for directory, dirs, names in os.walk(root, followlinks=False):
        for name in dirs + names:
            path = os.path.join(directory, name)
            info = os.lstat(path)
            if (stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & 0x400):
                raise ValueError("linked dependency paths are unsupported")
        dirs[:] = [name for name in dirs if name != "__pycache__"]
        for name in names:
            path = os.path.join(directory, name)
            relative = safe_name(os.path.relpath(path, root).replace(os.sep, "/"))
            if relative.lower().endswith((".pyc", ".pyo")):
                continue
            if relative.lower().endswith(_NATIVE):
                raise ValueError("native dependency files are unsupported")
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("dependency must be a regular unlinked file")
            if info.st_size > MAX_PACKAGES - total or len(result) >= 20000:
                raise ValueError("isolated dependencies exceed limit")
            data = _read_package_file(path, root, info, MAX_PACKAGES - total)
            total += len(data)
            result[relative] = data
    return result


@dataclass
class Bundle:
    entry: str
    files: dict
    packages: dict


def stage(bundle, root, windows=False):
    """Write validated names into a newly created private directory."""
    tree = "plugin_tree" if windows else "tree"
    for folder, entries in ((tree, bundle.files), ("packages", bundle.packages)):
        target = os.path.join(root, folder)
        os.mkdir(target)
        for name, data in entries.items():
            safe_name(name)
            path = os.path.join(target, *name.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "xb") as out:
                out.write(data)
    with open(os.path.join(root, "entry.json"), "x", encoding="utf-8") as out:
        json.dump({"entry": bundle.entry, "packages": bool(bundle.packages)}, out)
    with open(os.path.join(root, "plugin.py" if windows else "main.py"), "xb") as out:
        out.write(bundle.files[bundle.entry])
