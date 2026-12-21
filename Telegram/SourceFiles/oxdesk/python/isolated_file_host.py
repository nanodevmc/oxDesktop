import base64
import os
import stat


def request(plugin_id, capability, args):
    import extera_host

    if (not plugin_id or plugin_id in (".", "..") or os.path.basename(plugin_id) != plugin_id
            or "/" in plugin_id or "\\" in plugin_id):
        raise ValueError("Invalid plugin id")
    if not extera_host.PLUGINS_DIR:
        raise ValueError("Plugin storage is unavailable")
    base = os.path.realpath(extera_host.PLUGINS_DIR)
    roots = {"data": os.path.join(base, ".data", plugin_id),
             "cache": os.path.join(base, ".cache", plugin_id)}
    roots["files"] = os.path.join(roots["data"], "files")
    for root in roots.values():
        if os.path.normcase(os.path.abspath(root)) != os.path.normcase(os.path.realpath(root)):
            raise ValueError("Invalid plugin directory")
    if capability == "files.path":
        if args["kind"] == "plugins":
            return base.replace("\\", "/")
        path = roots[args["kind"]]
        os.makedirs(path, exist_ok=True)
        return path.replace("\\", "/")
    allowed = [os.path.realpath(root) for root in (roots["data"], roots["cache"])]
    def checked(value):
        path = os.path.realpath(value)
        if not any(os.path.commonpath((root, path)) == root for root in allowed):
            raise ValueError("Path outside plugin storage")
        return path

    path = checked(args["path"])
    if capability == "files.exists":
        return os.path.exists(path)
    if capability == "files.replace":
        os.replace(path, checked(args["target"]))
        return True
    if capability == "files.mkdir":
        os.makedirs(path, exist_ok=True)
        return True
    if capability == "files.read":
        with regular_file(path, False) as handle:
            if "offset" in args:
                handle.seek(args["offset"])
            data = handle.read(30000 if "offset" in args else 30001)
        if "offset" not in args and len(data) > 30000:
            raise ValueError("Plugin file exceeds transfer limit")
        return base64.b64encode(data).decode("ascii")
    if capability == "files.write":
        data = base64.b64decode(args["content"], validate=True)
        with regular_file(path, True) as handle:
            handle.write(data)
        return True
    if capability == "files.delete":
        os.remove(path)
        return True
    if capability == "files.list":
        extensions = {x.lower() if x.startswith(".") else "." + x.lower()
                      for x in args["extensions"]}
        result = []
        for root, dirs, files in os.walk(path, followlinks=False):
            if args["dirs"]:
                result.extend(os.path.join(root, name) for name in dirs)
            if args["files"]:
                result.extend(os.path.join(root, name) for name in files
                              if not extensions or os.path.splitext(name)[1].lower() in extensions)
            if len(result) > 256:
                raise ValueError("Plugin directory exceeds listing limit")
            if not args["recursive"]:
                break
        return sorted(result)
    raise ValueError("Unsupported file operation")


def regular_file(path, writing):
    flags = os.O_RDWR | os.O_CREAT if writing else os.O_RDONLY
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(path, flags, 0o600)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Plugin storage requires a regular, unlinked file")
        if writing:
            os.ftruncate(descriptor, 0)
        return os.fdopen(descriptor, "wb" if writing else "rb")
    except Exception:
        os.close(descriptor)
        raise
