"""DEX loading within the isolated worker, without client bindings."""

import io
<<<<<<< HEAD
import re
import zipfile

=======
import os
import re
import stat
import tempfile
import zipfile

from _compat import ClassNotFoundException

>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
_file_call = None


def configure(file_call):
    global _file_call
    _file_call = file_call


def initialize_standard_fields(vm, resolver):
    """Populate the small set of immutable Java constants used in DEX."""
    locales = {"US": "en_US", "ROOT": "", "ENGLISH": "en"}
    charsets = {"UTF_8": "UTF-8", "UTF_16": "UTF-16", "US_ASCII": "US-ASCII",
                "ISO_8859_1": "ISO-8859-1"}
    for index in range(resolver._hdr.field_ids_size):
        signature = resolver.get_field_sig(index)
        owner, field = signature.split("->", 1)
        name, descriptor = field.split(":", 1)
        if owner == "Ljava/util/Locale;" and name in locales and descriptor == owner:
            vm._static_fields[signature] = vm._heap.allocate(owner, locales[name])
        elif (owner == "Ljava/nio/charset/StandardCharsets;" and name in charsets
              and descriptor == "Ljava/nio/charset/Charset;"):
            vm._static_fields[signature] = vm._heap.allocate(descriptor, charsets[name])


class ByteBuffer:
    def __init__(self, data):
        self._data = bytearray(data if isinstance(data, (bytes, bytearray, memoryview))
                               else (value & 255 for value in data))
        self._position = 0
        self._limit = len(self._data)

    @staticmethod
    def wrap(data, offset=0, length=None):
        result = ByteBuffer(data)
        length = len(result._data) - offset if length is None else length
        if offset < 0 or length < 0 or offset + length > len(result._data):
            raise ValueError("Invalid buffer range")
        return result.position(offset).limit(offset + length)

    @staticmethod
    def allocate(capacity):
        return ByteBuffer(bytes(capacity))

    allocateDirect = allocate

    def array(self):
        return self._data

    def capacity(self):
        return len(self._data)

    def remaining(self):
        return self._limit - self._position

    def hasRemaining(self):
        return self.remaining() > 0

    def get(self, index=None, offset=0, length=None):
        if isinstance(index, (bytearray, list, memoryview)):
            target = index
            length = len(target) - offset if length is None else length
            if offset < 0 or length < 0 or offset + length > len(target):
                raise IndexError("Invalid target range")
            if length > self.remaining():
                raise IndexError("Buffer underflow")
            data = self._data[self._position:self._position + length]
            if isinstance(target, list):
                target[offset:offset + length] = [value if value < 128 else value - 256
                                                for value in data]
            else:
                target[offset:offset + length] = data
            self._position += length
            return self
        if offset != 0 or length is not None:
            raise TypeError("Bulk buffer access requires a mutable target")
        position = self._position if index is None else int(index)
        if not 0 <= position < self._limit:
            raise IndexError("Buffer underflow")
        value = self._data[position]
        if index is None:
            self._position += 1
        return value if value < 128 else value - 256

    def put(self, value, offset=0, length=None):
        if isinstance(value, int):
            if offset != 0 or length is not None:
                raise TypeError("A byte value has no range")
            data = bytes((value & 255,))
        else:
            length = len(value) - offset if length is None else length
            if offset < 0 or length < 0 or offset + length > len(value):
                raise IndexError("Invalid source range")
            data = bytes(x & 255 for x in value[offset:offset + length])
        if len(data) > self.remaining():
            raise IndexError("Buffer overflow")
        self._data[self._position:self._position + len(data)] = data
        self._position += len(data)
        return self

    def flip(self):
        self._limit, self._position = self._position, 0
        return self

    def rewind(self):
        self._position = 0
        return self

    def clear(self):
        self._position, self._limit = 0, len(self._data)
        return self

    def position(self, value=None):
        if value is None:
            return self._position
        if not 0 <= int(value) <= self._limit:
            raise ValueError("Invalid buffer position")
        self._position = int(value)
        return self

    def limit(self, value=None):
        if value is None:
            return self._limit
        if not 0 <= int(value) <= len(self._data):
            raise ValueError("Invalid buffer limit")
        self._limit = int(value)
        self._position = min(self._position, self._limit)
        return self


class ClassLoader:
    def __init__(self, parent=None):
        self.parent = parent

    def getParent(self):
        return self.parent

    def loadClass(self, name, resolve=False):
        if self.parent is not None:
            return self.parent.loadClass(name, resolve)
        raise LookupError(str(name))


class InMemoryDexClassLoader(ClassLoader):
    def __init__(self, buffer, parent=None):
        from dex_bridge import DexModule

        super().__init__(parent)
        buffers = buffer if isinstance(buffer, (list, tuple)) else (buffer,)
        if not 0 < len(buffers) <= 32:
            raise ValueError("Invalid DEX buffer count")
        from dex_bridge import _MAX_DEX
        if sum(item.remaining() if isinstance(item, ByteBuffer) else len(item)
               for item in buffers) > _MAX_DEX:
            raise ValueError("Oversized DEX buffer")
        self.modules = []
        for item in buffers:
            data = (item.array()[item.position():item.limit()]
                    if isinstance(item, ByteBuffer) else bytes(item))
            self.modules.append(DexModule(data, isolated=True))
        self.module = self.modules[0]

    def loadClass(self, name, resolve=False):
        if self.parent is not None:
            try:
                return self.parent.loadClass(name, resolve)
<<<<<<< HEAD
            except LookupError:
=======
            except (LookupError, ClassNotFoundException):
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
                pass
        for module in self.modules:
            found = module.load_class(str(name))
            if found is not None:
                return found
        raise LookupError(str(name))


class DexClassLoader(InMemoryDexClassLoader):
    def __init__(self, dexPath, optimizedDirectory=None, librarySearchPath=None, parent=None):
        from dex_bridge import _MAX_DEX
        from isolated_files import _read_bytes

<<<<<<< HEAD
        if _file_call is None:
            raise PermissionError("Plugin file access is unavailable")
        try:
            data = _read_bytes(_file_call, dexPath)
        except Exception as error:
            raise PermissionError("DEX file is outside the plugin's permitted files") from error
        if data is None:
            raise PermissionError("DEX file is outside the plugin's permitted files")
=======
        error = None
        data = None
        if _file_call is not None:
            try:
                data = _read_bytes(_file_call, dexPath)
            except Exception as caught:
                error = caught
        if data is None:
            data = _read_worker_cache_file(dexPath)
            if data is None:
                raise PermissionError("DEX file is outside the plugin's permitted files") from error
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
        if len(data) > _MAX_DEX:
            raise ValueError("Oversized DEX file")
        stream = io.BytesIO(data)
        if zipfile.is_zipfile(stream):
            with zipfile.ZipFile(stream) as archive:
                entries = sorted((entry for entry in archive.infolist()
                                  if re.fullmatch(r"classes(?:[2-9]|[1-9][0-9]+)?\.dex", entry.filename)),
                                 key=lambda entry: (len(entry.filename), entry.filename))
                if (not entries or entries[0].filename != "classes.dex" or len(entries) > 32
                        or len({entry.filename for entry in entries}) != len(entries)
                        or sum(e.file_size for e in entries) > _MAX_DEX
                        or any(e.flag_bits & 1 for e in entries)):
                    raise ValueError("Invalid or oversized DEX archive")
                try:
                    data = [archive.read(entry) for entry in entries]
                except (RuntimeError, zipfile.BadZipFile, NotImplementedError) as error:
                    raise ValueError("Invalid DEX archive") from error
        super().__init__(data, parent)


PathClassLoader = DexClassLoader
<<<<<<< HEAD
=======


def _read_worker_cache_file(path):
    """Read a DEX file written into this worker's private scratch directory.

    Plugin cache files are local to the restricted worker and are intentionally
    not visible to the host file broker. Permit this narrow case while keeping
    all other paths brokered and scoped to the plugin's granted files.
    """
    try:
        root = os.path.abspath(tempfile.gettempdir())
        target = os.path.abspath(os.fspath(path))
        if (os.path.normcase(target) == os.path.normcase(root)
                or os.path.commonpath((root, target)) != root
                or os.path.normcase(os.path.realpath(target)) != os.path.normcase(target)):
            return None
    except (OSError, TypeError, ValueError):
        return None
    try:
        info = os.stat(target, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode):
            return None
        from dex_bridge import _MAX_DEX
        if info.st_size > _MAX_DEX:
            raise ValueError("Oversized DEX file")
        with open(target, "rb") as source:
            data = source.read(_MAX_DEX + 1)
        if len(data) > _MAX_DEX:
            raise ValueError("Oversized DEX file")
        return data
    except OSError:
        return None
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
