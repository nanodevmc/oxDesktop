"""Worker entry point for the restricted plugin API v1.

Only the client-side launcher may start this module, inside a verified OS
policy. This script provides no containment of its own; direct execution is
not a sandbox. The manager may start it only through the OS policy launcher
and explicit versioned broker protocol below.
"""

import importlib.util
import io
import os
import queue
import re
import sys
<<<<<<< HEAD
=======
import tempfile
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
import threading
import traceback

import isolation_protocol as protocol
import isolated_plugin_sdk


MAX_CAPABILITIES = protocol.CAPABILITIES
_IPC_STDOUT = sys.stdout
_IPC_WRITE_LOCK = threading.Lock()
PLUGIN_MODULE = "oxd_isolated_plugin"
PLUGIN_ENTRY = (
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "plugin.py")
    if sys.platform == "win32"
    else "/plugin/main.py"
)


def _prepare_plugin_entry():
    """Resolve the broker-staged entry without allowing paths outside its tree."""
    global PLUGIN_ENTRY, PLUGIN_MODULE
    base = os.path.dirname(os.path.abspath(PLUGIN_ENTRY))
    manifest = (os.path.join(base, "entry.json") if sys.platform == "win32"
                else "/plugin/entry.json")
    PLUGIN_MODULE = "oxd_isolated_plugin"
    if not os.path.lexists(manifest):
        return
    if os.path.islink(manifest):
        raise PermissionError("plugin entry manifest is a link")
    import types
    with open(manifest, "rb") as source:
        raw = source.read(4097)
    if len(raw) > 4096:
        raise PermissionError("plugin entry manifest exceeds limit")
    try:
        data = protocol.decode_frame(raw + b"\n")
    except protocol.ProtocolError as error:
        raise PermissionError("invalid plugin entry manifest") from error
    if (not isinstance(data, dict) or set(data) != {"entry", "packages"}
            or not isinstance(data["entry"], str)
            or not isinstance(data["packages"], bool)):
        raise PermissionError("invalid plugin entry manifest")
    entry = data["entry"]
    parts = entry.split("/")
    if (not entry or len(entry) > 512 or "\\" in entry or ":" in entry
            or any(part in ("", ".", "..") for part in parts)
            or not parts[-1].endswith(".py")):
        raise PermissionError("invalid plugin entry path")
    names = parts[:-1] + [parts[-1][:-3]]
    if any(not name.isidentifier() for name in names):
        raise PermissionError("plugin entry must be an importable Python module")
    root = os.path.join(base, "plugin_tree") if sys.platform == "win32" else "/plugin/tree"
    packages = os.path.join(base, "packages") if sys.platform == "win32" else "/plugin/packages"
    def checked(path):
        absolute = os.path.abspath(path)
        if os.path.normcase(os.path.realpath(absolute)) != os.path.normcase(absolute):
            raise PermissionError("plugin path contains a link")
        return absolute
    root = checked(root)
    path = checked(os.path.join(root, *parts))
    if os.path.commonpath((root, path)) != root or not os.path.isfile(path):
        raise PermissionError("plugin entry is outside the staged tree")
    if data["packages"]:
        packages = checked(packages)
        if not os.path.isdir(packages):
            raise PermissionError("plugin packages directory is missing")
        sys.path.append(packages)
    # A private namespace permits relative imports without importing a host module.
    namespace = types.ModuleType("oxd_isolated_tree")
    namespace.__path__ = [root]
    sys.modules[namespace.__name__] = namespace
    sys.path.append(root)
    PLUGIN_ENTRY = path
    if names[-1] == "__init__":
        names.pop()
    PLUGIN_MODULE = ".".join(["oxd_isolated_tree", *names])


<<<<<<< HEAD
=======
def _configure_worker_temp():
    """Use the staged worker's explicitly writable scratch directory on Windows.

    TEMP can be missing or resolve to a drive root in packaged runtimes.  The
    launcher creates and ACLs ``<staged executable dir>/tmp`` for this worker,
    so use that path directly rather than trusting tempfile's environment
    discovery (which also caches its first result).
    """
    if os.name != "nt":
        return
    root = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "tmp")
    _set_worker_temp(root)


def _set_worker_temp(root):
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise PermissionError("private worker temporary directory is unavailable")
    tempfile.tempdir = root
    # Fail during worker startup with a useful cause if the AppContainer ACL is
    # wrong, instead of letting plugin SDK cache setup attempt to write to C:\\.
    descriptor, probe = tempfile.mkstemp(prefix="oxd-worker-probe-")
    os.close(descriptor)
    os.unlink(probe)


>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
def _read_frame():
    raw = sys.stdin.buffer.readline(protocol.MAX_FRAME_BYTES + 2)
    if not raw:
        raise protocol.ProtocolError("broker closed IPC")
    if len(raw) > protocol.MAX_FRAME_BYTES + 1 or not raw.endswith(b"\n"):
        raise protocol.ProtocolError("oversized or incomplete IPC frame")
    return protocol.decode_frame(raw)


def _write_frame(message):
    _write_encoded(protocol.encode_frame(message))


def _write_encoded(frame):
    with _IPC_WRITE_LOCK:
        _IPC_STDOUT.buffer.write(frame)
        _IPC_STDOUT.buffer.flush()


def _tmpfs_size_bytes(value):
    match = re.fullmatch(r"([0-9]+)([kKmMgG]?)", value)
    if match is None:
        raise PermissionError("worker tmpfs size option is malformed")
    multiplier = {
        "": 1,
        "k": 1024,
        "m": 1024 * 1024,
        "g": 1024 * 1024 * 1024,
    }[match.group(2).lower()]
    return int(match.group(1)) * multiplier


class _PluginLogStream(io.TextIOBase):
    def __init__(self, api):
        self._api = api
        self._pending = ""
        self._lock = threading.Lock()

    def write(self, text):
        with self._lock:
            text = str(text)
            self._pending += text
            while "\n" in self._pending:
                line, self._pending = self._pending.split("\n", 1)
                if line:
                    self._api.log(line)
            if len(self._pending) >= protocol.MAX_LOG_CHARS:
                self._api.log(self._pending[:protocol.MAX_LOG_CHARS])
                self._pending = self._pending[protocol.MAX_LOG_CHARS:]
            return len(text)

    def flush(self):
        with self._lock:
            if self._pending:
                self._api.log(self._pending[:protocol.MAX_LOG_CHARS])
                self._pending = ""


class _Transport:
    def __init__(self, plugin_id, capabilities):
        self.plugin_id = plugin_id
        self.capabilities = frozenset(capabilities)
        self.next_id = 1
        self.lock = threading.Lock()
        self.responses = None
        self.messages = None
        self.closed = False

    def start_reader(self):
        self.responses = queue.Queue()
        self.messages = queue.Queue()

        def read():
            try:
                while True:
                    message = _read_frame()
                    target = (self.responses if message.get("kind") == "response"
                              else self.messages)
                    if message.get("kind") == "control" and message.get("action") == "shutdown":
                        self.closed = True
                        self.responses.put(protocol.ProtocolError("broker is shutting down"))
                        target.put(message)
                        return
                    target.put(message)
            except (OSError, protocol.ProtocolError) as error:
                self.closed = True
                self.responses.put(error)
                self.messages.put(error)

        threading.Thread(target=read, daemon=True).start()

    def next_message(self):
        message = self.messages.get()
        if isinstance(message, Exception):
            raise message
        return message

    def call(self, capability, args):
        if capability not in self.capabilities:
            raise PermissionError("capability is not granted")
        with self.lock:
            if self.closed:
                raise protocol.ProtocolError("broker is closed")
            request_id = self.next_id
            self.next_id += 1
            _write_frame(protocol.validate_request(protocol.decode_frame(
                protocol.request(request_id, capability, args))))
            message = (self.responses.get() if self.responses is not None
                       else _read_frame())
            if isinstance(message, Exception):
                raise message
            response = protocol.validate_response(message, request_id)
            if not response["ok"]:
                raise PermissionError(response["error"])
            return response["result"]


def _verify_os_boundary():
    """Refuse to execute plugin code unless minimum OS confinement is visible."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.IsProcessInJob.argtypes = (
            wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL))
        kernel32.IsProcessInJob.restype = wintypes.BOOL
        kernel32.QueryInformationJobObject.argtypes = (
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD))
        kernel32.QueryInformationJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.CloseHandle.restype = wintypes.BOOL
        advapi32.OpenProcessToken.argtypes = (
            wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = (
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD))
        advapi32.GetTokenInformation.restype = wintypes.BOOL
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)
        ):
            raise PermissionError("worker process token cannot be inspected")
        try:
            value = wintypes.DWORD()
            size = wintypes.DWORD()
            # TokenIsAppContainer = 29. A normal/restricted desktop token is
            # not accepted as a substitute for an AppContainer identity.
            if not advapi32.GetTokenInformation(
                token, 29, ctypes.byref(value), ctypes.sizeof(value), ctypes.byref(size)
            ) or not value.value:
                raise PermissionError("worker is not running in an AppContainer")
            elevated = wintypes.DWORD()
            if not advapi32.GetTokenInformation(
                token, 20, ctypes.byref(elevated), ctypes.sizeof(elevated), ctypes.byref(size)
            ) or elevated.value:
                raise PermissionError("worker token is elevated or cannot be verified")
            restricted = wintypes.BOOL()
            if not advapi32.GetTokenInformation(
                token, 21, ctypes.byref(restricted), ctypes.sizeof(restricted), ctypes.byref(size)
            ) or not restricted.value:
                raise PermissionError("worker token is not restricted")
            # TokenCapabilities = 30; the no-network profile has no optional
            # capabilities. Reject profiles that grant any capability.
            needed = wintypes.DWORD()
            ctypes.set_last_error(0)
            capability_query_ok = advapi32.GetTokenInformation(
                token, 30, None, 0, ctypes.byref(needed))
            query_error = ctypes.get_last_error()
            if (capability_query_ok or query_error != 122
                    or needed.value < ctypes.sizeof(wintypes.DWORD)
                    or needed.value > 64 * 1024):
                raise PermissionError("worker capability list size cannot be verified")
            groups = ctypes.create_string_buffer(needed.value)
            if not advapi32.GetTokenInformation(
                token, 30, groups, needed.value, ctypes.byref(needed)
            ) or needed.value < ctypes.sizeof(wintypes.DWORD):
                raise PermissionError("worker capability list cannot be inspected")
            count = ctypes.cast(groups, ctypes.POINTER(wintypes.DWORD)).contents.value
            if count:
                raise PermissionError("worker AppContainer has optional capabilities")
            in_job = wintypes.BOOL()
            if not kernel32.IsProcessInJob(kernel32.GetCurrentProcess(), None, ctypes.byref(in_job)) or not in_job.value:
                raise PermissionError("worker is not assigned to a Job Object")
            class _BasicJobLimits(ctypes.Structure):
                _fields_ = (
                    ("per_process_time", ctypes.c_longlong),
                    ("per_job_time", ctypes.c_longlong),
                    ("flags", wintypes.DWORD),
                    ("minimum_working_set", ctypes.c_size_t),
                    ("maximum_working_set", ctypes.c_size_t),
                    ("active_process_limit", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t),
                    ("priority_class", wintypes.DWORD),
                    ("scheduling_class", wintypes.DWORD),
                )

            limits = _BasicJobLimits()
            if not kernel32.QueryInformationJobObject(
                None, 2, ctypes.byref(limits), ctypes.sizeof(limits), None
            ):
                raise PermissionError("worker Job Object limits cannot be inspected")
            required_limits = 0x00002000 | 0x00000008 | 0x00000100
            if (limits.flags & required_limits) != required_limits or limits.active_process_limit != 1:
                raise PermissionError("worker Job Object kill/resource limits are missing")
            class _IoCounters(ctypes.Structure):
                _fields_ = tuple((name, ctypes.c_ulonglong) for name in (
                    "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount"))

            class _ExtendedJobLimits(ctypes.Structure):
                _fields_ = (
                    ("BasicLimitInformation", _BasicJobLimits),
                    ("IoInfo", _IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                )

            extended = _ExtendedJobLimits()
            if not kernel32.QueryInformationJobObject(
                None, 9, ctypes.byref(extended), ctypes.sizeof(extended), None
            ):
                raise PermissionError("worker Job Object extended limits cannot be inspected")
            if (not extended.ProcessMemoryLimit
                    or extended.ProcessMemoryLimit > 1024 * 1024 * 1024):
                raise PermissionError("worker Job Object process memory limit is missing or excessive")
        finally:
            kernel32.CloseHandle(token)
        if os.path.realpath(PLUGIN_ENTRY).lower() != PLUGIN_ENTRY.lower():
            raise PermissionError("worker plugin path is not the fixed broker mount")
        return

    if sys.platform.startswith("linux"):
        # The launcher builds a tmpfs root and binds the host network namespace
        # handle read-only at /host-netns. A distinct network namespace plus
        # no interfaces except loopback verifies the worker has no route to
        # host or external networks. The broker still owns the trusted policy.
        root_mount = None
        with open("/proc/self/mountinfo", encoding="ascii") as mounts:
            for line in mounts:
                fields = line.split()
                if len(fields) > 6 and fields[4] == "/":
                    separator = fields.index("-")
                    root_mount = fields[separator + 1]
                    break
        if root_mount != "tmpfs":
            raise PermissionError("worker root is not the isolated tmpfs mount")
        # The broker passes the identities of its own namespaces; plugin
        # code never sees them because they are removed before it runs.
        host_ids = {}
        for item in os.environ.pop("OXD_HOST_NS_IDS", "").split(","):
            parts = item.split(":")
            if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
                raise PermissionError("host namespace identities are malformed")
            host_ids[parts[0]] = (int(parts[1]), int(parts[2]))
        for namespace in ("net", "pid", "mnt", "user"):
            if namespace not in host_ids:
                raise PermissionError("host %s namespace identity is missing" % namespace)
            worker_ns = os.stat("/proc/self/ns/" + namespace)
            if (worker_ns.st_dev, worker_ns.st_ino) == host_ids[namespace]:
                raise PermissionError("worker %s namespace is not isolated" % namespace)
        with open("/proc/net/dev", encoding="ascii") as devices:
            interface_names = [
                line.split(":", 1)[0].strip()
                for line in devices.readlines()[2:]
                if ":" in line
            ]
        if any(name != "lo" for name in interface_names):
            raise PermissionError("worker network namespace exposes an interface")
        mounts = {}
        with open("/proc/self/mountinfo", encoding="ascii") as source:
            for line in source:
                fields = line.split()
                if len(fields) < 10 or "-" not in fields:
                    raise PermissionError("worker mount table is malformed")
                mountpoint = fields[4]
                for encoded, decoded in (("\\040", " "), ("\\011", "\t"), ("\\134", "\\")):
                    mountpoint = mountpoint.replace(encoded, decoded)
                if mountpoint in mounts:
                    raise PermissionError("worker mount table contains a stacked mount")
                separator = fields.index("-")
                super_options = fields[separator + 3].split(",") if len(fields) > separator + 3 else []
                mounts[mountpoint] = (
                    fields[5].split(","), fields[separator + 1], super_options)
        # bubblewrap's --dev binds these standard device nodes and a private
        # devpts. /dev/tty has no controlling terminal under --new-session.
        dev_mounts = {
            "/dev/null", "/dev/zero", "/dev/full", "/dev/random",
            "/dev/urandom", "/dev/tty", "/dev/pts",
        }
        allowed_mounts = dev_mounts | {
            "/", "/proc", "/dev", "/tmp", "/usr", "/lib", "/lib64", "/bin",
            "/runtime", "/runtime/lib", "/runtime/python", "/runtime/python311",
            "/runtime/oxd-plugin-worker", "/plugin/main.py",
            "/plugin", "/plugin/entry.json", "/plugin/tree", "/plugin/packages",
        }
        unapproved = set(mounts) - allowed_mounts
        if unapproved:
            raise PermissionError(
                "worker exposes an unapproved mount: %s"
                % ", ".join(sorted(unapproved)[:16]))
        required_mounts = {
            "/", "/proc", "/dev", "/tmp", "/runtime/oxd-plugin-worker",
            "/runtime/python", "/runtime/python311",
        }
        if "/plugin" in mounts:
            required_mounts.add("/plugin")
        elif "/plugin/entry.json" in mounts:
            required_mounts.update(("/plugin/entry.json", "/plugin/tree"))
        else:
            required_mounts.add("/plugin/main.py")
        if not required_mounts.issubset(mounts):
            raise PermissionError("worker is missing a required isolated mount")
        entry_mount = ("/plugin" if "/plugin" in mounts else
                       "/plugin/entry.json" if "/plugin/entry.json" in mounts else
                       "/plugin/main.py")
        if "ro" not in mounts[entry_mount][0]:
            raise PermissionError("plugin entry point is not mounted read-only")
        if mounts.get("/runtime/oxd-plugin-worker", ([], "", []))[0].count("ro") != 1:
            raise PermissionError("worker executable is not mounted read-only")
        immutable_mounts = allowed_mounts - dev_mounts - {"/proc", "/dev", "/tmp"}
        if any("ro" not in mounts[path][0] for path in immutable_mounts if path in mounts):
            raise PermissionError("worker runtime or namespace mount is writable")
        if mounts.get("/", ([], "", []))[1] != "tmpfs" or mounts.get("/tmp", ([], "", []))[1] != "tmpfs":
            raise PermissionError("worker temporary filesystems are missing")
        if "ro" not in mounts["/"][0]:
            raise PermissionError("worker root filesystem is writable")
        for path, (options, _, _) in mounts.items():
            if "rw" in options and path not in dev_mounts | {"/tmp", "/dev", "/proc"}:
                raise PermissionError("worker has an unapproved writable mount")
        for path, limit in (("/", 256 * 1024 * 1024), ("/tmp", 64 * 1024 * 1024)):
            size_options = [option for option in mounts[path][2] if option.startswith("size=")]
            if (len(size_options) != 1
                    or _tmpfs_size_bytes(size_options[0].split("=", 1)[1]) > limit):
                raise PermissionError("worker temporary filesystem limit is missing")
        return

    raise PermissionError("OS-level plugin isolation is unsupported on this platform")


def _validate_init(message):
    if (not isinstance(message, dict)
            or set(message) - {"mode", "language"} != {
                "version", "kind", "plugin_id", "capabilities"}):
        raise protocol.ProtocolError("invalid worker initialization")
    language = message.get("language")
    if language is not None and (not isinstance(language, str)
                                  or not language.isascii() or not language.isalpha()
                                  or not 1 <= len(language) <= 8):
        raise protocol.ProtocolError("invalid worker language")
    mode = message.get("mode", "v1")
    if mode not in protocol.WORKER_MODES or mode == "v1" and "mode" in message:
        raise protocol.ProtocolError("unsupported worker mode")
    if message["version"] != protocol.PROTOCOL_VERSION or isinstance(message["version"], bool):
        raise protocol.ProtocolError("unsupported worker protocol version")
    if message["kind"] != "init":
        raise protocol.ProtocolError("expected worker initialization")
    plugin_id = message["plugin_id"]
    if not isinstance(plugin_id, str) or not plugin_id or len(plugin_id) > 128:
        raise protocol.ProtocolError("invalid plugin id")
    capabilities = message["capabilities"]
    if not isinstance(capabilities, list) or len(capabilities) > len(MAX_CAPABILITIES):
        raise protocol.ProtocolError("invalid capability grant")
    allowed = (protocol.COMPAT_CAPABILITIES if mode == "compat"
               else protocol.BASE_CAPABILITIES)
    if any(not isinstance(value, str) or value not in allowed for value in capabilities):
        raise protocol.ProtocolError("unsupported capability grant")
    if len(set(capabilities)) != len(capabilities):
        raise protocol.ProtocolError("duplicate capability grant")
    return plugin_id, capabilities, mode


def _validate_control(message):
    if not isinstance(message, dict) or set(message) != {
        "version", "kind", "action"
    }:
        raise protocol.ProtocolError("invalid worker control message")
    if (message["version"] != protocol.PROTOCOL_VERSION
            or isinstance(message["version"], bool)
            or message["kind"] != "control"
            or message["action"] not in ("start", "shutdown")):
        raise protocol.ProtocolError("unsupported worker control message")
    return message["action"]


def _load_plugin(api):
    if not os.path.isfile(PLUGIN_ENTRY) or not PLUGIN_ENTRY.lower().endswith(".py"):
        raise ValueError("isolated API v1 supports a single .py entry point")
    parent, _, _ = PLUGIN_MODULE.rpartition(".")
    if parent:
        importlib.import_module(parent)
    spec = importlib.util.spec_from_file_location(PLUGIN_MODULE, PLUGIN_ENTRY)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load isolated plugin entry point")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    callback = getattr(module, "on_start", None)
    if callback is not None:
        if not callable(callback):
            raise TypeError("on_start must be callable")
        callback(api)


def _read_control_or_event(transport):
    message = transport.next_message()
    if isinstance(message, dict) and message.get("kind") == "control":
        return "control", _validate_control(message)
    return "event", protocol.validate_event(message)


def _run_compat(plugin_id):
    """Host an ordinary BasePlugin until the broker asks to shut down."""
    import json
    import isolated_compat

    transport = isolated_plugin_sdk._transport
    sys.stdout = _PluginLogStream(isolated_plugin_sdk.api)
    sys.stderr = sys.stdout
    try:
        isolated_compat.load(PLUGIN_ENTRY, plugin_id, transport, PLUGIN_MODULE)
    finally:
        sys.stdout.flush()
    hooks = isolated_compat.hooks()
    _write_frame({
        "version": protocol.PROTOCOL_VERSION,
        "kind": "idle",
        "hooks": hooks,
    })
    while True:
        kind, message = _read_control_or_event(transport)
        if kind == "control":
            if message != "shutdown":
                raise protocol.ProtocolError("unexpected worker control message")
            try:
                isolated_compat.unload()
            except Exception:
                isolated_plugin_sdk.api.log(traceback.format_exc(limit=6))
            sys.stdout.flush()
            return
        ok, result = True, None
        try:
            result = isolated_compat.handle(message["name"], message["data"])
            json.dumps(result, allow_nan=False)
        except Exception:
            ok, result = False, None
            isolated_plugin_sdk.api.log(
                "%s event failed:\n%s" % (message["name"], traceback.format_exc(limit=6)))
        sys.stdout.flush()
        current = isolated_compat.hooks()
        if current != hooks:
            hooks = current
            _write_frame({
                "version": protocol.PROTOCOL_VERSION,
                "kind": "idle",
                "hooks": hooks,
            })
        try:
            frame = protocol.event_result(message["id"], ok, result)
        except protocol.ProtocolError:
            frame = protocol.event_result(message["id"], False, None)
        _write_encoded(frame)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv:
        return 64
    try:
        _verify_os_boundary()
<<<<<<< HEAD
=======
        _configure_worker_temp()
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
        init = _read_frame()
        plugin_id, capabilities, mode = _validate_init(init)
        if mode == "compat":
            import isolated_input_hooks
            isolated_input_hooks.set_language(init.get("language"))
        _prepare_plugin_entry()
        transport = _Transport(plugin_id, capabilities)
        isolated_plugin_sdk._install_transport(transport)
        _write_frame({
            "version": protocol.PROTOCOL_VERSION,
            "kind": "ready",
            "plugin_id": plugin_id,
            "capabilities": capabilities,
        })
        if _validate_control(_read_frame()) != "start":
            raise protocol.ProtocolError("expected worker start command")
        if mode == "compat":
            transport.start_reader()
            _run_compat(plugin_id)
            _write_frame({
                "version": protocol.PROTOCOL_VERSION,
                "kind": "exit",
                "ok": True,
            })
            return 0
        saved_stdout, saved_stderr = sys.stdout, sys.stderr
        sys.stdout = _PluginLogStream(isolated_plugin_sdk.api)
        sys.stderr = sys.stdout
        try:
            _load_plugin(isolated_plugin_sdk.api)
        finally:
            sys.stdout.flush()
            sys.stdout, sys.stderr = saved_stdout, saved_stderr
        _write_frame({
            "version": protocol.PROTOCOL_VERSION,
            "kind": "idle",
        })
        if _validate_control(_read_frame()) != "shutdown":
            raise protocol.ProtocolError("expected worker shutdown command")
        _write_frame({
            "version": protocol.PROTOCOL_VERSION,
            "kind": "exit",
            "ok": True,
        })
        return 0
    except BaseException:
        # stderr is outside the IPC stream (the broker discards it in
        # production), so failures before the log transport exists, such as
        # a rejected OS boundary, stay diagnosable.
        try:
            traceback.print_exc(limit=12, file=sys.__stderr__)
        except BaseException:
            pass
        # A trace is sent through the explicit log capability. Never write
        # arbitrary plugin output into the IPC stream.
        try:
            isolated_plugin_sdk.api.log(traceback.format_exc(limit=12))
        except BaseException:
            pass
        try:
            _write_frame({
                "version": protocol.PROTOCOL_VERSION,
                "kind": "exit",
                "ok": False,
            })
        except BaseException:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
