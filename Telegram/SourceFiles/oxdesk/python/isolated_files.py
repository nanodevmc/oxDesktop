import base64
import os
import pathlib
<<<<<<< HEAD
=======
import tempfile
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
import types


def _read_bytes(call, path):
    parts = []
    offset = 0
    while offset <= 8 * 1024 * 1024:
        data = call("files.read", {"path": os.fspath(path), "offset": offset})
        chunk = base64.b64decode(data)
        parts.append(chunk)
        offset += len(chunk)
        if len(chunk) < 30000 and offset <= 8 * 1024 * 1024:
            return b"".join(parts)
    raise ValueError("Plugin file exceeds transfer limit")


def module(plugin_id, call):
    result = types.ModuleType("file_utils")
<<<<<<< HEAD
=======
    cache_root = None
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d

    def invoke(capability, **args):
        try:
            return call(capability, args)
        except Exception:
            return None

    def directory(kind, owner=None):
        if owner is not None and owner != plugin_id:
            return None
        return invoke("files.path", kind=kind)

<<<<<<< HEAD
    result.get_plugins_dir = lambda: directory("plugins")
    result.get_plugin_dir = lambda plugin_id=None: directory("data", plugin_id)
    result.get_plugin_cache_dir = lambda plugin_id=None: directory("cache", plugin_id)
    result.get_cache_dir = lambda: directory("cache")
=======
    def private_cache(owner=None):
        nonlocal cache_root
        if owner is not None and owner != plugin_id:
            return None
        if cache_root is None:
            cache_root = tempfile.mkdtemp(prefix="oxd-plugin-cache-")
        return cache_root

    result.get_plugins_dir = lambda: directory("plugins")
    result.get_plugin_dir = lambda plugin_id=None: directory("data", plugin_id)
    # Isolated workers cannot create directories in the host's plugin tree.
    # Keep cache paths inside the worker's private temporary area; durable
    # plugin data continues to use the brokered file API below.
    result.get_plugin_cache_dir = private_cache
    result.get_cache_dir = private_cache
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
    result.get_files_dir = lambda: directory("files")

    def mkdir(path):
        return path if invoke("files.mkdir", path=os.fspath(path)) else None

    def subfolder(name):
        root = result.get_files_dir()
        return mkdir(os.path.join(root, name)) if root else None

    result.get_images_dir = lambda: subfolder("plugin_images")
    result.get_videos_dir = lambda: subfolder("plugin_videos")
    result.get_audios_dir = lambda: subfolder("plugin_audios")
    result.get_documents_dir = lambda: subfolder("plugin_documents")
    result.ensure_dir_exists = mkdir

    def read_bytes(path):
        try:
            return _read_bytes(call, path)
        except Exception:
            return None

    def write_bytes(path, content):
        data = base64.b64encode(bytes(content)).decode("ascii")
        return bool(invoke("files.write", path=os.fspath(path), content=data))

    def read_text(path):
        data = read_bytes(path)
        if data is None:
            return None
        try:
            return data.decode("utf-8")
        except UnicodeError:
            return None

    def write_text(path, content):
        data = bytes(content) if isinstance(content, (bytes, bytearray)) else str(content).encode("utf-8")
        return write_bytes(path, data)

    def list_dir(path, recursive=False, include_files=True, include_dirs=False, extensions=None):
        return invoke("files.list", path=os.fspath(path), recursive=bool(recursive),
                      files=bool(include_files), dirs=bool(include_dirs),
                      extensions=list(extensions or ())) or []

    result.read_file = read_text
    result.read_file_bytes = read_bytes
    result.write_file = write_text
    result.write_file_bytes = write_bytes
    result.delete_file = lambda path: bool(invoke("files.delete", path=os.fspath(path)))
    result.list_dir = list_dir
    return result


def pathlib_module(call):
    result = types.ModuleType("pathlib")
    result.__dict__.update(vars(pathlib))

    class Path(type(pathlib.Path())):
        def exists(self):
            return bool(call("files.exists", {"path": str(self)}))

        def mkdir(self, mode=0o777, parents=False, exist_ok=False):
            call("files.mkdir", {"path": str(self)})

        def read_bytes(self):
            return _read_bytes(call, self)

        def read_text(self, encoding=None, errors=None):
            return self.read_bytes().decode(encoding or "utf-8", errors or "strict")

        def write_bytes(self, data):
            data = bytes(data)
            call("files.write", {"path": str(self),
                                 "content": base64.b64encode(data).decode("ascii")})
            return len(data)

        def write_text(self, data, encoding=None, errors=None, newline=None):
            self.write_bytes(data.encode(encoding or "utf-8", errors or "strict"))
            return len(data)

        def replace(self, target):
            call("files.replace", {"path": str(self), "target": os.fspath(target)})
            return type(self)(target)

        def unlink(self, missing_ok=False):
            if missing_ok and not self.exists():
                return
            call("files.delete", {"path": str(self)})

        def resolve(self, strict=False):
            return type(self)(os.path.abspath(self))

    result.Path = Path
    return result
