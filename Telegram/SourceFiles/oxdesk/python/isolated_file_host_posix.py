"""Plugin storage operations using anchored POSIX directory descriptors."""

import base64
import contextlib
import os
import stat

_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _directory(parent, components, create=False):
    fd = os.dup(parent)
    try:
        for name in components:
            if not name or name in (".", "..") or "/" in name:
                raise ValueError("Invalid storage path")
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            child = os.open(name, _FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except BaseException:
        os.close(fd)
        raise


def _base_directory(base):
    root = os.open("/", _FLAGS)
    try:
        return _directory(root, [x for x in base.split("/") if x])
    finally:
        os.close(root)


def _components(value, roots):
    if not isinstance(value, str) or not os.path.isabs(value):
        raise ValueError("Plugin storage path must be absolute")
    path = os.path.normpath(value)
    for name, root in roots.items():
        if path == root or path.startswith(root + "/"):
            relative = os.path.relpath(path, root)
            return name, [] if relative == "." else relative.split("/")
    raise ValueError("Path outside plugin storage")


def _list(fd, display, args):
    extensions = {x.lower() if x.startswith(".") else "." + x.lower()
                  for x in args["extensions"]}
    result = []
    pending = [(os.dup(fd), display)]
    visited = 0
    scanned = 0
    try:
        while pending:
            current, prefix = pending.pop()
            visited += 1
            try:
                if visited > 256:
                    raise ValueError("Plugin directory exceeds listing limit")
                with os.scandir(current) as entries:
                    for entry in entries:
                        scanned += 1
                        if scanned > 4096:
                            raise ValueError("Plugin directory exceeds listing limit")
                        if entry.is_symlink():
                            continue
                        name = entry.name
                        path = os.path.join(prefix, name)
                        if entry.is_dir(follow_symlinks=False):
                            if args["dirs"]:
                                result.append(path)
                            if args["recursive"]:
                                child = os.open(name, _FLAGS, dir_fd=current)
                                pending.append((child, path))
                        elif entry.is_file(follow_symlinks=False) and args["files"]:
                            if not extensions or os.path.splitext(name)[1].lower() in extensions:
                                result.append(path)
                        if len(result) > 256 or len(pending) > 256:
                            raise ValueError("Plugin directory exceeds listing limit")
            finally:
                os.close(current)
    finally:
        for child, _ in pending:
            os.close(child)
    return sorted(result)


def request(base, plugin_id, capability, args):
    if not os.path.isabs(base):
        raise ValueError("Plugin storage path must be absolute")
    base = os.path.normpath(base)
    roots = {"data": os.path.join(base, ".data", plugin_id),
             "cache": os.path.join(base, ".cache", plugin_id)}
    with contextlib.ExitStack() as stack:
        basefd = _base_directory(base)
        stack.callback(os.close, basefd)
        if capability == "files.path" and args["kind"] == "plugins":
            return base
        rootfds = {}
        for kind, parts in (("data", (".data", plugin_id)),
                            ("cache", (".cache", plugin_id))):
            rootfds[kind] = _directory(basefd, parts, create=True)
            stack.callback(os.close, rootfds[kind])
        if capability == "files.path":
            kind = args["kind"]
            if kind == "files":
                fd = _directory(rootfds["data"], ["files"], create=True)
                os.close(fd)
                return os.path.join(roots["data"], "files")
            return roots[kind]
        kind, components = _components(args["path"], roots)
        rootfd = rootfds[kind]
        if capability == "files.mkdir":
            fd = _directory(rootfd, components, create=True)
            os.close(fd)
            return True
        if capability == "files.list":
            fd = _directory(rootfd, components)
            try:
                return _list(fd, os.path.normpath(args["path"]), args)
            finally:
                os.close(fd)
        if not components:
            if capability == "files.exists":
                return True
            raise ValueError("A storage root cannot be modified")
        try:
            parent = _directory(rootfd, components[:-1])
        except FileNotFoundError:
            if capability == "files.exists":
                return False
            raise
        stack.callback(os.close, parent)
        leaf = components[-1]
        if capability == "files.exists":
            try:
                info = os.stat(leaf, dir_fd=parent, follow_symlinks=False)
                return not stat.S_ISLNK(info.st_mode)
            except FileNotFoundError:
                return False
        if capability == "files.replace":
            target_kind, target_parts = _components(args["target"], roots)
            if not target_parts:
                raise ValueError("A storage root cannot be modified")
            target = _directory(rootfds[target_kind], target_parts[:-1])
            stack.callback(os.close, target)
            info = os.stat(leaf, dir_fd=parent, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Plugin storage requires a regular, unlinked file")
            os.replace(leaf, target_parts[-1], src_dir_fd=parent, dst_dir_fd=target)
            return True
        if capability == "files.delete":
            os.unlink(leaf, dir_fd=parent)
            return True
        if capability not in ("files.read", "files.write"):
            raise ValueError("Unsupported file operation")
        writing = capability == "files.write"
        flags = (os.O_WRONLY | os.O_CREAT if writing else os.O_RDONLY)
        flags |= os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(leaf, flags, 0o600, dir_fd=parent)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Plugin storage requires a regular, unlinked file")
            if writing:
                data = base64.b64decode(args["content"], validate=True)
                os.ftruncate(fd, 0)
                with os.fdopen(fd, "wb") as handle:
                    fd = -1
                    handle.write(data)
                return True
            with os.fdopen(fd, "rb") as handle:
                fd = -1
                if "offset" in args:
                    handle.seek(args["offset"])
                data = handle.read(30000 if "offset" in args else 30001)
            if "offset" not in args and len(data) > 30000:
                raise ValueError("Plugin file exceeds transfer limit")
            return base64.b64encode(data).decode("ascii")
        finally:
            if fd >= 0:
                os.close(fd)
