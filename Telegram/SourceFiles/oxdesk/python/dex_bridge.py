"""Reflection bridge for DEX methods executed by the optional DexTrace runtime."""

import hashlib
import itertools
import re
import struct
import threading
import weakref
import zlib
from contextlib import contextmanager


_PRIMITIVES = {"void": "V", "boolean": "Z", "byte": "B", "short": "S", "char": "C",
               "int": "I", "long": "J", "float": "F", "double": "D"}
_NAMES = {value: key for key, value in _PRIMITIVES.items()}
_TYPES = re.compile(r"\[*(?:[ZBCSIFJD]|L[^;]+;)")
_HOOK_IDS = itertools.count(1)
_MODULES = weakref.WeakSet()
_MAX_DEX = 8 * 1024 * 1024


class _External:
    def __init__(self, value):
        self.value = value


class _ExecutionLock:
    def __init__(self):
        self._lock = threading.RLock()
        self._local = threading.local()

    def __enter__(self):
        self._lock.acquire()
        self._local.depth = getattr(self._local, "depth", 0) + 1
        return self

    def __exit__(self, *exc):
        self._local.depth -= 1
        self._lock.release()

    @contextmanager
    def suspended(self):
        depth = getattr(self._local, "depth", 0)
        for _ in range(depth):
            self._lock.release()
        self._local.depth = 0
        try:
            yield
        finally:
            for _ in range(depth):
                self._lock.acquire()
            self._local.depth = depth


def _descriptor(value):
    if not isinstance(value, str):
        value = getattr(value, "_java_name", None) or value.getName()
    if value in _PRIMITIVES:
        return _PRIMITIVES[value]
    if value.endswith("[]"):
        return "[" + _descriptor(value[:-2])
    if value.startswith(("L", "[")) and (value.endswith(";") or value.startswith("[")):
        return value.replace(".", "/")
    return "L" + value.replace(".", "/") + ";"


def _varargs(values):
    return tuple(values[0]) if len(values) == 1 and isinstance(values[0], (list, tuple)) else values


def _name(desc):
    if desc in _NAMES:
        return _NAMES[desc]
    if desc.startswith("["):
        return _name(desc[1:]) + "[]"
    return desc[1:-1].replace("/", ".")


def _signature(sig):
    owner, rest = sig.split("->", 1)
    name, rest = rest.split("(", 1)
    params, result = rest.split(")", 1)
    return owner, name, tuple(_TYPES.findall(params)), result


def _missing(message):
    from oxd_java import NoSuchMethodException
    return NoSuchMethodException(message)


def _registry(module, resolver):
    from dextrace.vm.android_stubs import REGISTRY, VOID, ObjectRef

    allowed = ("Ljava/lang/String;->", "Ljava/lang/StringBuilder;->", "Ljava/lang/Boolean;->")
    result = {sig: fn for sig, fn in REGISTRY.items() if sig.startswith(allowed)}
    result["Ljava/lang/Object;-><init>()V"] = lambda args, heap, trace: VOID
    result["Ljava/lang/System;->currentTimeMillis()J"] = REGISTRY[
        "Ljava/lang/System;->currentTimeMillis()J"]

    def get_class(args, heap, trace):
        handle = heap.allocate("Ljava/lang/Class;", heap.get_class(args[0]))
        return ObjectRef(handle)

    def class_name(args, heap, trace):
        value = _name(heap.get_value(args[0]))
        return ObjectRef(heap.allocate("Ljava/lang/String;", value))

    result["Ljava/lang/Object;->getClass()Ljava/lang/Class;"] = get_class
    result["Ljava/lang/Class;->getName()Ljava/lang/String;"] = class_name
    from dex_java import register_collections, register_files, register_java, register_json, register_network
    register_collections(result)
    register_java(result, module)
    register_files(result, module)
    register_network(result, module)
    register_json(result)
    from dex_framework import register_framework
    register_framework(result, module, resolver)
    return result


class DexModule:
    def __init__(self, data, *, isolated=False):
        self.isolated = isolated
        data = bytes(data)
        if (len(data) < 112 or len(data) > _MAX_DEX or data[:4] != b"dex\n"
                or data[4:8] not in (b"035\0", b"037\0", b"038\0", b"039\0", b"040\0")
                or struct.unpack_from("<I", data, 32)[0] != len(data)
                or hashlib.sha1(data[32:]).digest() != data[12:32]
                or zlib.adler32(data[12:]) & 0xFFFFFFFF != struct.unpack_from("<I", data, 8)[0]):
            raise ValueError("Invalid or oversized DEX file")
        header = struct.unpack_from("<20I", data, 32)
        if header[1] != 112 or header[2] != 0x12345678:
            raise ValueError("Invalid DEX header")
        for count, offset, width, maximum in (
                (header[6], header[7], 4, 200000), (header[8], header[9], 4, 65536),
                (header[10], header[11], 12, 65536), (header[12], header[13], 8, 65536),
                (header[14], header[15], 8, 65536), (header[16], header[17], 32, 65536)):
            if count > maximum or (count and (offset < 112 or offset + count * width > len(data))):
                raise ValueError("Invalid DEX table bounds")
        from dextrace.core.dex_code_map import build_sig_to_codeoff_map
        from dextrace.core.dex_resolver import DexResolver
        from dextrace.vm.engine import DalvikVM

        resolver = DexResolver(data)
        self.methods = build_sig_to_codeoff_map(data, resolver)
        from dextrace.core.dex_class_iter import iter_class_defs
        self._classes = ({_signature(sig)[0] for sig in self.methods}
                         | {resolver.get_type(item.class_idx)
                            for item in iter_class_defs(data)})
        registry = {}
        self._vm = DalvikVM(data, resolver, self.methods, stub_registry=registry,
                            strict_stubs=True, memory_limit_mb=32)
        import dex_types
        if isolated:
            framework = {}
        else:
            import android_api
            framework = android_api._FRAMEWORK
        dex_types.install(self._vm._hierarchy, data, resolver, framework)
        if isolated:
            from dextrace.vm.android_stubs import REGISTRY, VOID
            from dex_java import register_collections, register_java, register_json, register_network
            allowed = ("Ljava/lang/String;->", "Ljava/lang/StringBuilder;->", "Ljava/lang/Boolean;->")
            registry.update({sig: fn for sig, fn in REGISTRY.items() if sig.startswith(allowed)})
            registry["Ljava/lang/Object;-><init>()V"] = lambda args, heap, trace: VOID
            from dextrace.vm.android_stubs import ObjectRef
            from dextrace.vm.signals import _ThrowSignal

            def object_class(args, heap, trace):
                if not args[0]:
                    raise _ThrowSignal("Ljava/lang/NullPointerException;")
                return ObjectRef(heap.allocate("Ljava/lang/Class;", heap.get_class(args[0])))

            def class_name(args, heap, trace):
                if not args[0]:
                    raise _ThrowSignal("Ljava/lang/NullPointerException;")
                descriptor = heap.get_value(args[0])
                value = (descriptor.replace("/", ".") if descriptor.startswith("[")
                         else _name(descriptor))
                return ObjectRef(heap.allocate("Ljava/lang/String;", value))

            registry["Ljava/lang/Object;->getClass()Ljava/lang/Class;"] = object_class
            registry["Ljava/lang/Class;->getName()Ljava/lang/String;"] = class_name
            register_collections(registry)
            register_json(registry)
            java = {}
            register_java(java, self)
            safe_handler = {
                "Landroid/os/Looper;->getMainLooper()Landroid/os/Looper;",
                "Landroid/os/Handler;-><init>()V",
                "Landroid/os/Handler;-><init>(Landroid/os/Looper;)V",
                "Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z",
                "Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z",
                "Landroid/os/Handler;->removeCallbacks(Ljava/lang/Runnable;)V",
                "Ljava/lang/Runnable;->run()V",
                "Landroid/os/SystemClock;->uptimeMillis()J",
                "Landroid/os/SystemClock;->elapsedRealtime()J",
            }
            registry.update({sig: fn for sig, fn in java.items() if sig in safe_handler or sig.startswith((
                "Ljava/lang/", "Ljava/util/Locale;->", "Ljava/util/concurrent/atomic/",
                "Ljava/security/MessageDigest;->"))})
            import time
            from dextrace.vm.android_stubs import Wide
            registry["Ljava/lang/System;->currentTimeMillis()J"] = (
                lambda args, heap, trace: Wide(int(time.time() * 1000)))
            from dextrace.vm.android_stubs import Value

            def float_max(args, heap, trace):
                import math
                left, right = (struct.unpack("<f", struct.pack("<I", word & 0xFFFFFFFF))[0]
                               for word in args[:2])
                # Java Math.max propagates NaN and prefers positive zero.
                if math.isnan(left):
                    result = args[0]
                elif math.isnan(right):
                    result = args[1]
                elif left == right == 0.0:
                    result = args[0] & args[1]
                else:
                    result = args[0] if left >= right else args[1]
                return Value(result & 0xFFFFFFFF)

            registry["Ljava/lang/Math;->max(FF)F"] = float_max
            register_network(registry, self)
            from dex_reflection import register_reflection
            register_reflection(registry, self)
            import dex_isolated_graphics
            dex_isolated_graphics.register(registry, self, resolver)
            import dex_isolated_preferences
            dex_isolated_preferences.register(registry, self, resolver)
            from isolated_dex import initialize_standard_fields
            initialize_standard_fields(self._vm, resolver)
        else:
            registry.update(_registry(self, resolver))
            from dex_framework import initialize_fields
            initialize_fields(self, resolver)
        self._initialized = set()
        self._install_initialization()
        import sys
        host = None if isolated else sys.modules.get("extera_host")
        self._plugin_id = host.current_plugin_id() if host else None
        self._hooks = {}
        self._lock = _ExecutionLock()
        self._active = threading.local()
        self._schedule_lock = threading.RLock()
        self._scheduled = {}
        self._schedule_serial = itertools.count(1)
        self._schedule_closed = False
        _MODULES.add(self)

    def schedule_callback(self, callback, delay_ms=0):
        """Schedule an isolated DEX callback without exposing host UI objects."""
        if not self.isolated:
            raise PermissionError("DEX callback scheduling is worker-only")
        delay_ms = int(delay_ms)
        if delay_ms < 0 or delay_ms > 86400000:
            raise ValueError("DEX callback delay exceeds the worker limit")
        with self._schedule_lock:
            if self._schedule_closed:
                return None
            if len(self._scheduled) >= 128:
                raise ValueError("DEX callback queue limit exceeded")
            token = next(self._schedule_serial)
            timer = threading.Timer(delay_ms / 1000.0, self._run_scheduled,
                                    args=(token, callback))
            timer.daemon = True
            self._scheduled[token] = timer
            timer.start()
            return token

    def _run_scheduled(self, token, callback):
        with self._schedule_lock:
            if self._schedule_closed or self._scheduled.pop(token, None) is None:
                return
        try:
            callback()
        except Exception as error:
            try:
                compat = __import__("sys").modules.get("isolated_compat")
                if compat is not None:
                    compat._log("isolated DEX callback failed: %s" % error)
            except Exception:
                pass

    def cancel_callback(self, token):
        with self._schedule_lock:
            timer = self._scheduled.pop(token, None)
        if timer is not None:
            timer.cancel()
            return True
        return False

    def cancel_scheduled_callbacks(self):
        with self._schedule_lock:
            self._schedule_closed = True
            timers = tuple(self._scheduled.values())
            self._scheduled.clear()
        for timer in timers:
            timer.cancel()

    def load_class(self, name):
        desc = _descriptor(str(name))
        return DexClass(self, desc) if desc in self._classes else None

    def _initialize(self, owner):
        if owner in self._initialized or owner not in self._classes:
            return
        self._initialized.add(owner)
        sig = owner + "-><clinit>()V"
        if sig in self.methods:
            try:
                self._execute(sig, [])
            except Exception:
                self._initialized.discard(owner)
                raise

    def _install_initialization(self):
        from dataclasses import replace

        for opcode in ("const/high16", "const-wide/high16"):
            original = self._vm._eval[opcode]

            def high16(insn, state, original=original):
                return original(replace(insn, param=int(insn.param) >> 16), state)

            self._vm._eval[opcode] = high16
        invoke = self._vm._do_invoke

        def do_invoke(insn, state, caller_code_off):
            if insn.mnemonic.startswith("invoke-static") and insn.param:
                self._initialize(insn.param.split("->", 1)[0])
            if insn.param and insn.param not in self._vm._stub_registry and insn.param not in self.methods:
                owner, method = insn.param.split("->", 1)
                parents = self._vm._hierarchy._superclass
                seen = set()
                while owner in parents and owner not in seen:
                    seen.add(owner)
                    owner = parents[owner]
                    if not owner:
                        break
                    candidate = owner + "->" + method
                    if candidate in self._vm._stub_registry:
                        insn = replace(insn, param=candidate)
                        break
            return invoke(insn, state, caller_code_off)

        self._vm._do_invoke = do_invoke
        create = self._vm._eval["new-instance"]

        def new_instance(insn, state):
            if insn.param:
                self._initialize(insn.param)
            return create(insn, state)

        self._vm._eval["new-instance"] = new_instance
        for opcode, handler in list(self._vm._eval.items()):
            if opcode.startswith(("iget", "iput")):
                def field_access(insn, state, handler=handler):
                    if insn.param and insn.param.startswith((
                            "Landroid/graphics/RectF;->",
                            "Landroid/graphics/BitmapFactory$Options;->",
                            "Landroid/util/DisplayMetrics;->",
                            "Lde/robv/android/xposed/XC_MethodHook$MethodHookParam;->")):
                        from dextrace.vm.int_ops import reg_index
                        receiver = state.registers.get(reg_index(insn.regs[1]))
                        if receiver:
                            data = self._vm._heap.get_value(receiver)
                            field, desc = insn.param.split("->", 1)[1].split(":", 1)
                            allowed = ("left", "top", "right", "bottom", "args",
                                       "thisObject", "method", "returnEarly", "density",
                                       "scaledDensity", "densityDpi", "widthPixels", "heightPixels",
                                       "inJustDecodeBounds", "inSampleSize", "inPreferredConfig",
                                       "inMutable", "outWidth", "outHeight", "outMimeType")
                            if isinstance(data, _External) and field in allowed:
                                register = reg_index(insn.regs[0])
                                if insn.mnemonic.startswith("iget"):
                                    value = self._to_vm(getattr(data.value, field), desc)
                                    if field == "args":
                                        data.value._dex_args_handle = value
                                    state.registers.set(register, value)
                                else:
                                    setattr(data.value, field, self._from_vm(state.registers.get(register), desc))
                                return
                    return handler(insn, state)

                self._vm._eval[opcode] = field_access
                continue
            if not opcode.startswith(("sget", "sput")):
                continue

            def access(insn, state, handler=handler):
                if insn.param:
                    self._initialize(insn.param.split("->", 1)[0])
                return handler(insn, state)

            self._vm._eval[opcode] = access

    def _to_vm(self, value, desc):
        heap = self._vm._heap
        if value is None and desc.startswith(("L", "[")):
            return 0
        if isinstance(value, DexObject):
            if value.module is not self:
                raise TypeError("DEX object belongs to another class loader")
            return value.handle
        binding = getattr(value, "__dict__", {}).get("_dex_view")
        if binding and desc.startswith("L"):
            module, target, _ = binding
            if module is not self:
                raise TypeError("DEX view belongs to another class loader")
            return target.handle
        if desc in ("Ljava/lang/String;", "Ljava/lang/CharSequence;") and isinstance(value, str):
            return heap.allocate("Ljava/lang/String;", value)
        if desc == "Ljava/lang/Object;" and isinstance(value, (str, bool, int)):
            kind = ("Ljava/lang/String;" if isinstance(value, str) else
                    "Ljava/lang/Boolean;" if isinstance(value, bool) else "Ljava/lang/Integer;")
            return heap.allocate(kind, value)
        if desc == "Ljava/lang/Object;" and isinstance(getattr(type(value), "_java_name", None), str):
            return heap.allocate(_descriptor(type(value)._java_name), _External(value))
        if desc == "Ljava/io/File;" and hasattr(value, "getPath"):
            return heap.allocate(desc, value.getPath())
        if desc == "Ljava/lang/Class;":
            return heap.allocate(desc, _descriptor(value))
        if isinstance(value, (list, tuple, set)) and desc.startswith("L"):
            handle = heap.allocate("Ljava/util/ArrayList;", [])
            heap.set_value(handle, [self._to_vm(item, "Ljava/lang/Object;") for item in value])
            return handle
        if desc.startswith("[") and isinstance(value, (list, tuple)):
            handle = heap.allocate_array(desc, len(value))
            heap.get_array(handle)[:] = [self._to_vm(item, desc[1:]) for item in value]
            return handle
        if desc in _NAMES and desc != "V" and isinstance(value, (int, bool)):
            return int(value)
        if desc in ("F", "D"):
            fmt, integer = ("<f", "<I") if desc == "F" else ("<d", "<Q")
            return struct.unpack(integer, struct.pack(fmt, float(value)))[0]
        if desc.startswith("L"):
            name = getattr(type(value), "_java_name", None)
            if isinstance(name, str):
                actual = _descriptor(name)
                if self._vm._hierarchy.is_subtype(actual, desc):
                    return heap.allocate(actual, _External(value))
            return heap.allocate(desc, _External(value))
        raise TypeError("Unsupported DEX argument for " + desc)

    def _from_vm(self, value, desc):
        if desc == "V":
            return None
        if desc == "Z":
            return bool(value)
        if desc in ("F", "D"):
            fmt, integer, mask = (("<f", "<I", 0xFFFFFFFF) if desc == "F" else
                                  ("<d", "<Q", 0xFFFFFFFFFFFFFFFF))
            return struct.unpack(fmt, struct.pack(integer, value & mask))[0]
        if desc.startswith(("L", "[")):
            if not value:
                return None
            data = self._vm._heap.get_value(value)
            if isinstance(data, _External):
                return data.value
            if isinstance(data, str) and desc in (
                    "Ljava/lang/String;", "Ljava/lang/CharSequence;", "Ljava/lang/Object;"):
                return data
            if desc == "Ljava/lang/Object;" and isinstance(data, (str, int, bool)):
                return data
            if desc.startswith("["):
                return [self._from_vm(item, desc[1:]) for item in data]
            if isinstance(data, list) and desc in (
                    "Ljava/util/List;", "Ljava/util/Collection;", "Ljava/util/Set;"):
                return [self._from_vm(item, "Ljava/lang/Object;") for item in data]
            if desc == "Ljava/lang/String;":
                return self._vm._heap.get_value(value)
            if desc == "Ljava/lang/Class;":
                value = self._vm._heap.get_value(value)
                if self.isolated:
                    return self.load_class(_name(value)) or _IsolatedClass(_name(value))
                from android_api import ClassRef
                return self.load_class(_name(value)) or ClassRef(_name(value))
            return DexObject(self, value)
        return value

    def _execute(self, sig, words):
        from dextrace.vm.register_file import RegisterFile
        from dextrace.vm.state import VMState

        code = self._vm._parser.parse_code_item(self.methods[sig])
        if len(words) != code.ins_size:
            raise TypeError("Incorrect DEX argument count for " + sig)
        registers = RegisterFile(code.registers_size)
        start = code.registers_size - code.ins_size
        for i, word in enumerate(words):
            registers.set(start + i, word)
        return self._vm._execute(self.methods[sig], VMState(registers=registers, pc=0))

    def _words(self, args, params):
        if len(args) != len(params):
            raise TypeError("Incorrect DEX argument count")
        words = []
        for value, desc in zip(args, params):
            word = self._to_vm(value, desc)
            words.append(word & 0xFFFFFFFF if desc in ("J", "D") else word)
            if desc in ("J", "D"):
                words.append((word >> 32) & 0xFFFFFFFF)
        return words

    def invoke(self, sig, target, args):
        owner, name, params, result = _signature(sig)
        with self._lock:
            self._initialize(owner)
            param_types = params
            if target is not None:
                args = (target,) + tuple(args)
                param_types = (owner,) + params
            words = self._words(args, param_types)
            value = self._dispatch(sig, target, list(args[1:] if target is not None else args),
                                   lambda: self._from_vm(self._execute(sig, words), result))
            return value

    def add_hook(self, sig, plugin, handler, priority):
        from dextrace.vm.android_stubs import VOID, Value, Wide, ObjectRef

        with self._lock:
            if sig not in self.methods:
                raise _missing(sig)
            hook_id = "oxd_dex_" + str(next(_HOOK_IDS))
            self._hooks.setdefault(sig, []).append((hook_id, plugin, handler, int(priority)))
            if sig not in self._vm._stub_registry:
                owner, name, params, result = _signature(sig)
                def bridge(words, heap, trace):
                    types = params
                    if len(words) == sum(2 if p in ("J", "D") else 1 for p in params) + 1:
                        types = (owner,) + params
                    values = []
                    index = 0
                    for desc in types:
                        value = words[index]
                        index += 1
                        if desc in ("J", "D"):
                            value |= words[index] << 32
                            index += 1
                        values.append(self._from_vm(value, desc))
                    target = values.pop(0) if len(types) > len(params) else None
                    value = self._dispatch(sig, target, values, lambda: self._from_vm(
                        self._execute(sig, words), result))
                    if result == "V":
                        return VOID
                    converted = self._to_vm(value, result)
                    return (ObjectRef(converted) if result.startswith(("L", "[")) else
                            Wide(converted) if result in ("J", "D") else Value(converted))
                self._vm._stub_registry[sig] = bridge
            return hook_id

    def _dispatch(self, sig, target, args, original):
        hooks = sorted(self._hooks.get(sig, ()), key=lambda entry: -entry[3])
        active = getattr(self._active, "signatures", set())
        if not hooks or sig in active:
            return original()
        import base_plugin
        import extera_host

        self._active.signatures = active | {sig}
        try:
            param = base_plugin.VirtualParam(args, target, DexMethod(self, sig))
            called = []
            for _, plugin, handler, _ in hooks:
                called.append((plugin, handler))
                before = getattr(handler, "before_hooked_method", None)
                replace = getattr(handler, "replace_hooked_method", None)
                with extera_host._plugin_context(plugin):
                    if callable(replace):
                        param.setResult(replace(param))
                    elif callable(before):
                        before(param)
                if param.returnEarly:
                    break
            if not param.returnEarly:
                try:
                    param._result = original()
                except Exception as error:
                    param._throwable = error
            for plugin, handler in reversed(called):
                after = getattr(handler, "after_hooked_method", None)
                if callable(after):
                    with extera_host._plugin_context(plugin):
                        after(param)
            return param.getResultOrThrowable()
        finally:
            self._active.signatures = active

    def remove_hooks(self, hook_id=None, plugin=None):
        with self._lock:
            for sig, entries in list(self._hooks.items()):
                kept = [entry for entry in entries if not (
                    (hook_id and entry[0] == hook_id) or (plugin and entry[1] == plugin))]
                if kept:
                    self._hooks[sig] = kept
                else:
                    del self._hooks[sig]
                    self._vm._stub_registry.pop(sig, None)


class _IsolatedClass:
    def __init__(self, name):
        self.name = name

    def getName(self):
        return self.name

    def getSimpleName(self):
        return self.name.rsplit(".", 1)[-1].rsplit("$", 1)[-1]


class DexClass:
    def __init__(self, module, desc):
        self.module, self.desc = module, desc

    def getName(self):
        return _name(self.desc)

    def getSimpleName(self):
        return self.getName().rsplit(".", 1)[-1].rsplit("$", 1)[-1]

    def getSuperclass(self):
        desc = self.module._vm._hierarchy._superclass.get(self.desc)
        if not desc:
            return None
        if self.module.isolated:
            return self.module.load_class(_name(desc)) or _IsolatedClass(_name(desc))
        from android_api import ClassRef
        return self.module.load_class(_name(desc)) or ClassRef(_name(desc))

    def _method(self, name, types):
        params = tuple(_descriptor(t) for t in _varargs(types))
        matches = [sig for sig in self.module.methods
                   if _signature(sig)[:3] == (self.desc, name, params)]
        if len(matches) != 1:
            if self.module.isolated:
                raise LookupError(self.getName() + "." + name)
            raise _missing(self.getName() + "." + name)
        return DexMethod(self.module, matches[0])

    def getMethod(self, name, *types):
        return self._method(str(name), types)

    getDeclaredMethod = getMethod

    def getDeclaredMethods(self):
        return [DexMethod(self.module, sig) for sig in self.module.methods
                if _signature(sig)[0] == self.desc and not _signature(sig)[1].startswith("<")]

    getMethods = getDeclaredMethods

    def getDeclaredConstructor(self, *types):
        return self._method("<init>", types)

    getConstructor = getDeclaredConstructor

    def newInstance(self, *args):
        return self.getDeclaredConstructor().newInstance(*args)


class DexObject:
    def __init__(self, module, handle):
        self.module, self.handle = module, handle

    def getClass(self):
        return DexClass(self.module, self.module._vm._heap.get_class(self.handle))

    def run(self):
        sig = self.module._vm._heap.get_class(self.handle) + "->run()V"
        return self.module.invoke(sig, self, ())

    def __getattr__(self, name):
        owner = self.module._vm._heap.get_class(self.handle)
        matches = [sig for sig in self.module.methods if sig.startswith(owner + "->" + name + "(")]
        if len(matches) == 1:
            def invoke(*args):
                try:
                    return self.module.invoke(matches[0], self, args)
                finally:
                    for arg in args:
                        handle = getattr(arg, "_dex_args_handle", None)
                        if handle:
                            arg.args[:] = self.module._from_vm(handle, "[Ljava/lang/Object;")
                            del arg._dex_args_handle
            return invoke
        raise AttributeError(name)


class DexMethod:
    def __init__(self, module, sig):
        self.module, self.sig = module, sig

    def getName(self):
        return _signature(self.sig)[1]

    def getDeclaringClass(self):
        return DexClass(self.module, _signature(self.sig)[0])

    def setAccessible(self, value=True):
        return None

    def invoke(self, target=None, *args):
        return self.module.invoke(self.sig, target, _varargs(args))

    def newInstance(self, *args):
        with self.module._lock:
            owner = _signature(self.sig)[0]
            self.module._initialize(owner)
            obj = DexObject(self.module, self.module._vm._heap.allocate(owner))
            self.invoke(obj, *args)
            return obj


def hook_method(method, plugin, handler, priority):
    if not isinstance(method, DexMethod):
        return None
    return method.module.add_hook(method.sig, plugin, handler, priority)


def unhook(hook_id=None, plugin=None):
    for module in list(_MODULES):
        module.remove_hooks(hook_id, plugin)


def close_isolated_modules():
    """Cancel worker-local delayed callbacks during plugin shutdown."""
    for module in list(_MODULES):
        if module.isolated:
            module.cancel_scheduled_callbacks()
