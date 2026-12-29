"""Windows plugin storage using verified handle-relative operations."""

import ctypes
from ctypes import wintypes
import base64
import contextlib
import msvcrt
import os
import struct

if os.name != "nt":
    raise ImportError("Windows is required")

_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_nt = ctypes.WinDLL("ntdll")

class _UnicodeString(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT),
                ("Buffer", wintypes.LPWSTR)]

class _ObjectAttributes(ctypes.Structure):
    _fields_ = [("Length", wintypes.ULONG), ("RootDirectory", wintypes.HANDLE),
                ("ObjectName", ctypes.POINTER(_UnicodeString)), ("Attributes", wintypes.ULONG),
                ("SecurityDescriptor", ctypes.c_void_p), ("SecurityQualityOfService", ctypes.c_void_p)]

class _IoStatus(ctypes.Structure):
    _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]

class _FileTime(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.DWORD)]

class _FileInfo(ctypes.Structure):
    _fields_ = [("attributes", wintypes.DWORD), ("creation", _FileTime), ("access", _FileTime),
                ("write", _FileTime), ("volume", wintypes.DWORD), ("size_high", wintypes.DWORD),
                ("size_low", wintypes.DWORD), ("links", wintypes.DWORD),
                ("index_high", wintypes.DWORD), ("index_low", wintypes.DWORD)]

_kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_kernel.CreateFileW.restype = wintypes.HANDLE
_kernel.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.POINTER(_FileInfo)]
_kernel.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
_kernel.GetFinalPathNameByHandleW.restype = wintypes.DWORD
_nt.NtCreateFile.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.ULONG,
                             ctypes.POINTER(_ObjectAttributes), ctypes.POINTER(_IoStatus),
                             ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG, wintypes.ULONG,
                             wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG]
_nt.NtCreateFile.restype = ctypes.c_long
_nt.RtlNtStatusToDosError.argtypes = [ctypes.c_long]
_nt.RtlNtStatusToDosError.restype = wintypes.ULONG
_nt.NtSetInformationFile.argtypes = [wintypes.HANDLE, ctypes.POINTER(_IoStatus),
                                     ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG]
_nt.NtSetInformationFile.restype = ctypes.c_long
_nt.NtQueryDirectoryFile.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.c_void_p,
                                    ctypes.c_void_p, ctypes.POINTER(_IoStatus), ctypes.c_void_p,
                                    wintypes.ULONG, wintypes.ULONG, wintypes.BOOLEAN,
                                    ctypes.c_void_p, wintypes.BOOLEAN]
_nt.NtQueryDirectoryFile.restype = ctypes.c_long

_READ_ATTRIBUTES = 0x80
_DIRECTORY_ACCESS = 0x100000 | 0x80 | 0x01 | 0x02 | 0x04
_SHARE = 1 | 2 | 4
_OPEN_REPARSE = 0x00200000
_SYNCHRONOUS = 0x20
_INVALID_HANDLE = wintypes.HANDLE(-1).value


def _check_handle(handle, directory):
    info = _FileInfo()
    if not _kernel.GetFileInformationByHandle(handle, ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    is_directory = bool(info.attributes & 0x10)
    if info.attributes & 0x400 or (directory is not None and is_directory != directory):
        raise PermissionError("Reparse points and unexpected file types are forbidden")
    if not is_directory and info.links != 1:
        raise PermissionError("Hard-linked plugin files are forbidden")
    return info


def _open_base(path):
    path = os.path.abspath(path)
    handle = _kernel.CreateFileW(path, _DIRECTORY_ACCESS, _SHARE, None, 3,
                                 0x00200000 | 0x02000000, None)
    if handle == _INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        _check_handle(handle, True)
        size = 32768
        buffer = ctypes.create_unicode_buffer(size)
        length = _kernel.GetFinalPathNameByHandleW(handle, buffer, size, 0)
        if not length or length >= size:
            raise PermissionError("Cannot verify plugin storage root")
        final = buffer.value
        if final.startswith("\\\\?\\UNC\\"):
            final = "\\\\" + final[8:]
        elif final.startswith("\\\\?\\"):
            final = final[4:]
        if os.path.normcase(os.path.normpath(final)) != os.path.normcase(os.path.normpath(path)):
            raise PermissionError("Plugin storage root resolves through a link")
        return handle
    except BaseException:
        _kernel.CloseHandle(handle)
        raise


def _open_relative(parent, name, access, *, directory, create=False):
    if (not isinstance(name, str) or not name or name in (".", "..")
            or any(c in name for c in ("/", "\\", ":", "\0"))
            or name.endswith((".", " "))):
        raise ValueError("Invalid storage path component")
    encoded_len = len(name.encode("utf-16-le"))
    if encoded_len > 65532:
        raise ValueError("Storage path component is too long")
    buffer = ctypes.create_unicode_buffer(name, encoded_len // 2 + 1)
    string = _UnicodeString(encoded_len, encoded_len + 2, ctypes.cast(buffer, wintypes.LPWSTR))
    attrs = _ObjectAttributes(ctypes.sizeof(_ObjectAttributes), parent, ctypes.pointer(string),
                              0x40, None, None)
    status_block = _IoStatus()
    handle = wintypes.HANDLE()
    options = _OPEN_REPARSE | _SYNCHRONOUS | (1 if directory and create else 0)
    status = _nt.NtCreateFile(ctypes.byref(handle), access | _READ_ATTRIBUTES | 0x100000,
                              ctypes.byref(attrs), ctypes.byref(status_block), None, 0,
                              _SHARE, 3 if create else 1, options, None, 0)
    if status < 0:
        raise ctypes.WinError(_nt.RtlNtStatusToDosError(status))
    try:
        _check_handle(handle.value, directory)
        return handle.value
    except BaseException:
        _kernel.CloseHandle(handle)
        raise


def _close(handle):
    if not _kernel.CloseHandle(handle):
        raise ctypes.WinError(ctypes.get_last_error())

class _RenameInfo(ctypes.Structure):
    _fields_ = [("replace", wintypes.BOOLEAN), ("root", wintypes.HANDLE),
                ("length", wintypes.ULONG), ("name", wintypes.WCHAR * 1)]


def _status_error(status):
    if status < 0:
        raise ctypes.WinError(_nt.RtlNtStatusToDosError(status))


def _rename(handle, parent, name):
    encoded = name.encode("utf-16-le")
    data = ctypes.create_string_buffer(max(ctypes.sizeof(_RenameInfo),
                                           _RenameInfo.name.offset + len(encoded)))
    info = _RenameInfo.from_buffer(data)
    info.replace, info.root, info.length = 1, parent, len(encoded)
    ctypes.memmove(ctypes.addressof(data) + _RenameInfo.name.offset, encoded, len(encoded))
    status = _IoStatus()
    _status_error(_nt.NtSetInformationFile(handle, ctypes.byref(status), data, len(data), 10))


def _delete(handle):
    value = wintypes.BOOLEAN(1)
    status = _IoStatus()
    _status_error(_nt.NtSetInformationFile(handle, ctypes.byref(status), ctypes.byref(value), 1, 13))


def _parts(value, roots):
    if not isinstance(value, str) or not os.path.isabs(value):
        raise ValueError("Plugin storage path must be absolute")
    path = os.path.normcase(os.path.normpath(value))
    for kind, root in roots.items():
        normalized = os.path.normcase(os.path.normpath(root))
        try:
            if os.path.commonpath((normalized, path)) != normalized:
                continue
        except ValueError:
            continue
        relative = os.path.relpath(path, normalized)
        parts = [] if relative == "." else relative.split(os.sep)
        for part in parts:
            if (not part or part in (".", "..") or ":" in part
                    or part.endswith((".", " "))):
                raise ValueError("Invalid storage path")
        return kind, parts
    raise ValueError("Path outside plugin storage")


def _walk(root, parts, stack, create=False):
    current = root
    for part in parts:
        current = _open_relative(current, part, _DIRECTORY_ACCESS, directory=True, create=create)
        stack.callback(_close, current)
    return current


def _entries(handle):
    buffer = ctypes.create_string_buffer(65536)
    restart = True
    while True:
        status = _IoStatus()
        code = _nt.NtQueryDirectoryFile(handle, None, None, None, ctypes.byref(status),
                                         buffer, len(buffer), 1, False, None, restart)
        restart = False
        if code & 0xFFFFFFFF == 0x80000006:
            return
        _status_error(code)
        available = status.Information
        if available > len(buffer):
            raise ValueError("Invalid directory result")
        offset = 0
        while offset < available:
            if offset + 64 > available:
                raise ValueError("Invalid directory result")
            next_offset, = struct.unpack_from("<I", buffer, offset)
            attributes, length = struct.unpack_from("<II", buffer, offset + 56)
            end = offset + 64 + length
            if length % 2 or end > available:
                raise ValueError("Invalid directory result")
            name = buffer.raw[offset + 64:end].decode("utf-16-le")
            if name not in (".", ".."):
                yield name, attributes
            if not next_offset:
                break
            if next_offset < 64 or offset + next_offset > available:
                raise ValueError("Invalid directory result")
            offset += next_offset


def _list(handle, display, args):
    extensions = {x.lower() if x.startswith(".") else "." + x.lower()
                  for x in args["extensions"]}
    result = []
    scanned = 0
    pending = [(handle, display, False)]
    try:
        while pending:
            current, prefix, owned = pending.pop()
            try:
                for name, attributes in _entries(current):
                    scanned += 1
                    if scanned > 4096:
                        raise ValueError("Plugin directory exceeds listing limit")
                    if attributes & 0x400:
                        continue
                    path = os.path.join(prefix, name)
                    if attributes & 0x10:
                        if args["dirs"]:
                            result.append(path)
                        if args["recursive"]:
                            child = _open_relative(current, name, _DIRECTORY_ACCESS, directory=True)
                            pending.append((child, path, True))
                    elif args["files"] and (not extensions or os.path.splitext(name)[1].lower() in extensions):
                        result.append(path)
                    if len(result) > 256 or len(pending) > 256:
                        raise ValueError("Plugin directory exceeds listing limit")
            finally:
                if owned:
                    _close(current)
    finally:
        for child, _, owned in pending:
            if owned:
                _close(child)
    return sorted(result)


def request(base, plugin_id, capability, args):
    base = os.path.abspath(base)
    roots = {"data": os.path.join(base, ".data", plugin_id),
             "cache": os.path.join(base, ".cache", plugin_id)}
    with contextlib.ExitStack() as stack:
        basefd = _open_base(base)
        stack.callback(_close, basefd)
        if capability == "files.path" and args["kind"] == "plugins":
            return base.replace("\\", "/")
        rootfds = {kind: _walk(basefd, parts, stack, create=True)
                   for kind, parts in (("data", (".data", plugin_id)),
                                       ("cache", (".cache", plugin_id)))}
        if capability == "files.path":
            kind = args["kind"]
            if kind == "files":
                _walk(rootfds["data"], ["files"], stack, create=True)
                return os.path.join(roots["data"], "files").replace("\\", "/")
            return roots[kind].replace("\\", "/")
        kind, components = _parts(args["path"], roots)
        if capability == "files.mkdir":
            _walk(rootfds[kind], components, stack, create=True)
            return True
        if capability == "files.list":
            directory = _walk(rootfds[kind], components, stack)
            return _list(directory, os.path.normpath(args["path"]), args)
        if not components:
            if capability == "files.exists":
                return True
            raise ValueError("A storage root cannot be modified")
        try:
            parent = _walk(rootfds[kind], components[:-1], stack)
            leaf = components[-1]
            writing = capability == "files.write"
            if capability in ("files.read", "files.write"):
                access = 0x40000000 if writing else 0x80000000
            elif capability in ("files.delete", "files.replace"):
                access = 0x10000
            elif capability == "files.exists":
                access = 0
            else:
                raise ValueError("Unsupported file operation")
            handle = _open_relative(parent, leaf, access,
                                    directory=None if capability == "files.exists" else False,
                                    create=writing)
        except FileNotFoundError:
            if capability == "files.exists":
                return False
            raise
        if capability in ("files.read", "files.write"):
            fd = msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_WRONLY if writing else os.O_RDONLY))
            try:
                if writing:
                    data = base64.b64decode(args["content"], validate=True)
                    os.ftruncate(fd, 0)
                    with os.fdopen(fd, "wb") as stream:
                        fd = -1
                        stream.write(data)
                    return True
                with os.fdopen(fd, "rb") as stream:
                    fd = -1
                    if "offset" in args:
                        stream.seek(args["offset"])
                    data = stream.read(30000 if "offset" in args else 30001)
                if "offset" not in args and len(data) > 30000:
                    raise ValueError("Plugin file exceeds transfer limit")
                return base64.b64encode(data).decode("ascii")
            finally:
                if fd >= 0:
                    os.close(fd)
        stack.callback(_close, handle)
        if capability == "files.exists":
            return True
        if capability == "files.delete":
            _delete(handle)
            return True
        if capability == "files.replace":
            target_kind, target_parts = _parts(args["target"], roots)
            if not target_parts:
                raise ValueError("A storage root cannot be modified")
            target = _walk(rootfds[target_kind], target_parts[:-1], stack)
            # Validate the target component with the same rules as NT opens.
            name = target_parts[-1]
            if any(c in name for c in ("/", "\\", ":", "\0")) or name in (".", ".."):
                raise ValueError("Invalid storage path")
            _rename(handle, target, name)
            return True
