"""Bounded Java reflection over classes defined by one isolated DEX module.

This intentionally cannot resolve or inspect framework/Telegram classes. Its
handles are worker-local wrappers and reflective invocation re-enters only the
DEX interpreter for a method declared by the same module.
"""

from dataclasses import dataclass
import struct


@dataclass(frozen=True)
class _Method:
    module: object
    signature: str
    access_flags: int


@dataclass(frozen=True)
class _Field:
    module: object
    signature: str
    access_flags: int


def _throw(kind, message):
    from dextrace.vm.signals import _ThrowSignal
    # The current lightweight VM represents an exception by type; Java's
    # message field is not needed to preserve catch/throw semantics here.
    raise _ThrowSignal("Ljava/lang/%s;" % kind)


def _wrapped(heap, descriptor, value):
    from dextrace.vm.android_stubs import ObjectRef
    return ObjectRef(heap.allocate(descriptor, value))


def _external(heap, descriptor, value):
    from dex_bridge import _External
    return _wrapped(heap, descriptor, _External(value))


def _class_desc(heap, handle, module):
    if not handle:
        _throw("NullPointerException", "null Class")
    value = heap.get_value(handle)
    if not isinstance(value, str) or module.load_class(value) is None:
        _throw("ClassNotFoundException", str(value))
    return value


def _class_type(heap, handle, module):
    value = heap.get_value(handle) if handle else None
    primitives = {"V", "Z", "B", "S", "C", "I", "J", "F", "D"}
    if isinstance(value, str) and (
            value in primitives or value.startswith("[") or module.load_class(value)):
        return value
    _throw("ClassNotFoundException", str(value))


def _class_fields(module):
    """Return field signatures and access flags for DEX-defined classes."""
    from dextrace.core.dex_class_iter import iter_class_defs, _read_uleb128

    result = {}
    resolver = module._vm._resolver
    data = module._vm._parser._data
    for definition in iter_class_defs(data):
        owner = resolver.get_type(definition.class_idx)
        if owner not in module._classes or not definition.class_data_off:
            continue
        pos = definition.class_data_off
        static_count, pos = _read_uleb128(data, len(data), pos)
        instance_count, pos = _read_uleb128(data, len(data), pos)
        _, pos = _read_uleb128(data, len(data), pos)  # direct methods
        _, pos = _read_uleb128(data, len(data), pos)  # virtual methods
        if (pos is None or static_count is None or instance_count is None
                or static_count + instance_count > resolver._hdr.field_ids_size):
            raise ValueError("Invalid DEX class field table")
        for is_static, count in ((True, static_count), (False, instance_count)):
            index = 0
            for _ in range(count):
                diff, pos = _read_uleb128(data, len(data), pos)
                flags, pos = _read_uleb128(data, len(data), pos)
                if pos is None:
                    raise ValueError("Invalid DEX field entry")
                index += diff
                signature = resolver.get_field_sig(index)
                if signature.startswith(owner + "->"):
                    result[signature] = (flags, is_static)
    return result


def _class_methods(module):
    from dextrace.core.dex_class_iter import iter_class_defs, iter_class_data_methods

    result = {}
    resolver = module._vm._resolver
    for definition in iter_class_defs(module._vm._parser._data):
        owner = resolver.get_type(definition.class_idx)
        if owner not in module._classes or not definition.class_data_off:
            continue
        for encoded in iter_class_data_methods(module._vm._parser._data, definition.class_data_off):
            signature = resolver.get_method_sig(encoded.method_idx)
            if signature in module.methods:
                result[signature] = encoded.access_flags
    return result


def _class_methods_for(module, owner, name, params):
    found = []
    current = owner
    seen = set()
    while current in module._classes and current not in seen:
        seen.add(current)
        for signature in module.methods:
            if not signature.startswith(current + "->"):
                continue
            parsed_owner, parsed_name, parsed_params, _ = __import__(
                "dex_bridge")._signature(signature)
            if parsed_owner == current and parsed_name == name and parsed_params == params:
                found.append(signature)
        current = module._vm._hierarchy._superclass.get(current)
    return found


def register_reflection(registry, module):
    """Install reflection methods constrained to the current DEX module."""
    from dex_bridge import DexClass, DexObject, _External, _signature
    from dextrace.vm.android_stubs import ObjectRef, Value, Wide, VOID

    fields = _class_fields(module)
    methods = _class_methods(module)

    def class_for_name(args, heap, trace):
        name = heap.get_value(args[0])
        descriptor = "L" + str(name).replace(".", "/") + ";"
        if descriptor not in module._classes:
            _throw("ClassNotFoundException", str(name))
        return ObjectRef(heap.allocate("Ljava/lang/Class;", descriptor))

    def get_superclass(args, heap, trace):
        descriptor = _class_desc(heap, args[0], module)
        parent = module._vm._hierarchy._superclass.get(descriptor)
        if parent not in module._classes:
            return ObjectRef(0)
        return ObjectRef(heap.allocate("Ljava/lang/Class;", parent))

    def class_new_instance(args, heap, trace):
        descriptor = _class_desc(heap, args[0], module)
        try:
            value = DexClass(module, descriptor).newInstance()
        except Exception as error:
            _throw("InstantiationException", str(error))
        return ObjectRef(module._to_vm(value, "Ljava/lang/Object;"))

    def make_field(signature):
        return _Field(module, signature, fields[signature][0])

    def get_declared_field(args, heap, trace):
        descriptor = _class_desc(heap, args[0], module)
        name = heap.get_value(args[1])
        matches = [signature for signature in fields
                   if signature.startswith(descriptor + "->")
                   and signature.split("->", 1)[1].split(":", 1)[0] == name]
        if len(matches) != 1:
            _throw("NoSuchFieldException", str(name))
        return _external(heap, "Ljava/lang/reflect/Field;", make_field(matches[0]))

    def get_declared_fields(args, heap, trace):
        descriptor = _class_desc(heap, args[0], module)
        matches = [sig for sig in fields if sig.startswith(descriptor + "->")]
        handle = heap.allocate_array("[Ljava/lang/reflect/Field;", len(matches))
        values = heap.get_array(handle)
        for i, signature in enumerate(matches):
            values[i] = heap.allocate("Ljava/lang/reflect/Field;", _External(make_field(signature)))
        return ObjectRef(handle)

    def method_lookup(args, heap, trace):
        descriptor = _class_desc(heap, args[0], module)
        name = heap.get_value(args[1])
        handles = heap.get_array(args[2]) if len(args) > 2 and args[2] else []
        params = tuple(_class_type(heap, handle, module) for handle in handles)
        matches = _class_methods_for(module, descriptor, name, params)
        if len(matches) != 1:
            _throw("NoSuchMethodException", str(name))
        signature = matches[0]
        return _external(heap, "Ljava/lang/reflect/Method;",
                         _Method(module, signature, methods.get(signature, 0)))

    def declared_methods(args, heap, trace):
        descriptor = _class_desc(heap, args[0], module)
        matches = [signature for signature in module.methods
                   if signature.startswith(descriptor + "->")]
        handle = heap.allocate_array("[Ljava/lang/reflect/Method;", len(matches))
        target = heap.get_array(handle)
        for i, signature in enumerate(matches):
            target[i] = heap.allocate("Ljava/lang/reflect/Method;", _External(
                _Method(module, signature, methods.get(signature, 0))))
        return ObjectRef(handle)

    def method_name(args, heap, trace):
        item = heap.get_value(args[0])
        if not isinstance(item, _External) or not isinstance(item.value, _Method):
            _throw("IllegalArgumentException", "foreign Method")
        return ObjectRef(heap.allocate(
            "Ljava/lang/String;", _signature(item.value.signature)[1]))

    def method_parameters(args, heap, trace):
        item = heap.get_value(args[0])
        if not isinstance(item, _External) or not isinstance(item.value, _Method):
            _throw("IllegalArgumentException", "foreign Method")
        _, _, params, _ = _signature(item.value.signature)
        handle = heap.allocate_array("[Ljava/lang/Class;", len(params))
        target = heap.get_array(handle)
        for i, descriptor in enumerate(params):
            target[i] = heap.allocate("Ljava/lang/Class;", descriptor)
        return ObjectRef(handle)

    def method_invoke(args, heap, trace):
        item = heap.get_value(args[0])
        if not isinstance(item, _External) or not isinstance(item.value, _Method):
            _throw("IllegalArgumentException", "foreign Method")
        method = item.value
        owner, _, params, result = _signature(method.signature)
        raw_args = heap.get_array(args[2]) if len(args) > 2 and args[2] else []
        if len(raw_args) != len(params):
            _throw("IllegalArgumentException", "wrong reflective argument count")
        values = []
        for value, desc in zip(raw_args, params):
            if desc in ("Z", "B", "S", "C", "I", "J", "F", "D"):
                if not value:
                    _throw("IllegalArgumentException", "null primitive argument")
                boxed = heap.get_value(value)
                if isinstance(boxed, _External):
                    boxed = boxed.value
                values.append(boxed)
            else:
                values.append(module._from_vm(value, desc))
        target = None
        if not (method.access_flags & 0x8):  # ACC_STATIC
            if not args[1]:
                _throw("NullPointerException", "null reflective target")
            target = module._from_vm(args[1], owner)
            if not isinstance(target, DexObject) or target.module is not module:
                _throw("IllegalArgumentException", "reflective target is not DEX-local")
        try:
            value = module.invoke(method.signature, target, values)
            if result == "V":
                return ObjectRef(0)
            wrappers = {"Z": "Boolean", "B": "Byte", "S": "Short", "C": "Character",
                        "I": "Integer", "J": "Long", "F": "Float", "D": "Double"}
            if result in wrappers:
                return ObjectRef(heap.allocate("Ljava/lang/%s;" % wrappers[result], value))
            return ObjectRef(module._to_vm(value, "Ljava/lang/Object;"))
        except Exception as error:
            _throw("InvocationTargetException", str(error))

    def field_value(args):
        item = args[0]
        if not isinstance(item, _External) or not isinstance(item.value, _Field):
            _throw("IllegalArgumentException", "foreign Field")
        field = item.value
        signature = field.signature
        descriptor = signature.split(":", 1)[1]
        flags, is_static = fields[signature]
        target = args[1]
        if is_static:
            if target:
                _throw("IllegalArgumentException", "static DEX field needs null target")
            value = module._vm._static_fields.get(signature, 0)
        else:
            if not target:
                _throw("NullPointerException", "null instance field target")
            obj = module._from_vm(target, signature.split("->", 1)[0])
            if not isinstance(obj, DexObject) or obj.module is not module:
                _throw("IllegalArgumentException", "field target is not DEX-local")
            value = module._vm._heap.get_instance_field(obj.handle, signature, 0)
        return field, descriptor, value

    def field_get(args, heap, trace):
        _, descriptor, value = field_value(args)
        if descriptor.startswith(("L", "[")):
            return ObjectRef(value)
        wrapper = {"Z": "Boolean", "B": "Byte", "S": "Short", "C": "Character",
                   "I": "Integer", "J": "Long", "F": "Float", "D": "Double"}.get(descriptor)
        if wrapper is None:
            _throw("IllegalArgumentException", "unsupported field type")
        if descriptor == "Z":
            value = bool(value)
        elif descriptor == "C":
            value = chr(int(value) & 0xFFFF)
        elif descriptor == "F":
            value = struct.unpack("<f", struct.pack("<I", int(value) & 0xFFFFFFFF))[0]
        elif descriptor == "D":
            value = struct.unpack("<d", struct.pack("<Q", int(value) & 0xFFFFFFFFFFFFFFFF))[0]
        return ObjectRef(heap.allocate("Ljava/lang/%s;" % wrapper, value))

    def field_get_long(args, heap, trace):
        _, descriptor, value = field_value(args)
        if descriptor != "J":
            _throw("IllegalArgumentException", "field is not long")
        return Wide(value)

    def field_get_int(args, heap, trace):
        _, descriptor, value = field_value(args)
        if descriptor not in ("B", "S", "C", "I", "Z"):
            _throw("IllegalArgumentException", "field is not int")
        if descriptor == "Z":
            value = int(bool(value))
        if descriptor == "C":
            value = int(value) & 0xFFFF
        return Value(value)

    def field_get_double(args, heap, trace):
        _, descriptor, value = field_value(args)
        if descriptor != "D":
            _throw("IllegalArgumentException", "field is not double")
        return Wide(value)

    def field_get_float(args, heap, trace):
        _, descriptor, value = field_value(args)
        if descriptor != "F":
            _throw("IllegalArgumentException", "field is not float")
        return Value(value)

    def field_name(args, heap, trace):
        item = heap.get_value(args[0])
        if not isinstance(item, _External) or not isinstance(item.value, _Field):
            _throw("IllegalArgumentException", "foreign Field")
        field = item.value
        return ObjectRef(heap.allocate("Ljava/lang/String;",
                                       field.signature.split("->", 1)[1].split(":", 1)[0]))

    def field_type(args, heap, trace):
        item = heap.get_value(args[0])
        if not isinstance(item, _External) or not isinstance(item.value, _Field):
            _throw("IllegalArgumentException", "foreign Field")
        field = item.value
        descriptor = field.signature.split(":", 1)[1]
        return ObjectRef(heap.allocate("Ljava/lang/Class;", descriptor))

    def field_set(args, heap, trace, expected=None):
        field, descriptor, value = field_value(args)
        if field.access_flags & 0x10:  # ACC_FINAL
            _throw("IllegalAccessException", "final DEX field")
        if expected is not None and descriptor != expected:
            _throw("IllegalArgumentException", "wrong primitive field type")
        incoming = args[2]
        if descriptor.startswith(("L", "[")):
            incoming = module._to_vm(module._from_vm(incoming, "Ljava/lang/Object;"), descriptor)
        else:
            if not incoming:
                _throw("NullPointerException", "null primitive field value")
            boxed = heap.get_value(incoming)
            if isinstance(boxed, _External):
                boxed = boxed.value
            if descriptor == "Z":
                incoming = int(bool(boxed))
            elif descriptor == "C":
                incoming = ord(boxed) if isinstance(boxed, str) else int(boxed) & 0xFFFF
            elif descriptor in ("F", "D"):
                incoming = module._to_vm(float(boxed), descriptor)
            else:
                incoming = int(boxed)
        if fields[field.signature][1]:
            module._vm._static_fields[field.signature] = incoming
        else:
            obj = module._from_vm(args[1], field.signature.split("->", 1)[0])
            module._vm._heap.set_instance_field(obj.handle, field.signature, incoming)
        return VOID

    registry.update({
        "Ljava/lang/Class;->forName(Ljava/lang/String;)Ljava/lang/Class;": class_for_name,
        "Ljava/lang/Class;->getSuperclass()Ljava/lang/Class;": get_superclass,
        "Ljava/lang/Class;->newInstance()Ljava/lang/Object;": class_new_instance,
        "Ljava/lang/Class;->getDeclaredField(Ljava/lang/String;)Ljava/lang/reflect/Field;": get_declared_field,
        "Ljava/lang/Class;->getField(Ljava/lang/String;)Ljava/lang/reflect/Field;": get_declared_field,
        "Ljava/lang/Class;->getDeclaredFields()[Ljava/lang/reflect/Field;": get_declared_fields,
        "Ljava/lang/Class;->getDeclaredMethods()[Ljava/lang/reflect/Method;": declared_methods,
        "Ljava/lang/Class;->getMethods()[Ljava/lang/reflect/Method;": declared_methods,
        "Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;": method_lookup,
        "Ljava/lang/Class;->getDeclaredMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;": method_lookup,
        "Ljava/lang/reflect/Method;->getParameterTypes()[Ljava/lang/Class;": method_parameters,
        "Ljava/lang/reflect/Method;->getName()Ljava/lang/String;": method_name,
        "Ljava/lang/reflect/Method;->setAccessible(Z)V": lambda args, heap, trace: VOID,
        "Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;": method_invoke,
        "Ljava/lang/reflect/Field;->setAccessible(Z)V": lambda args, heap, trace: VOID,
        "Ljava/lang/reflect/Field;->getName()Ljava/lang/String;": field_name,
        "Ljava/lang/reflect/Field;->getType()Ljava/lang/Class;": field_type,
        "Ljava/lang/reflect/Field;->get(Ljava/lang/Object;)Ljava/lang/Object;": field_get,
        "Ljava/lang/reflect/Field;->getLong(Ljava/lang/Object;)J": field_get_long,
        "Ljava/lang/reflect/Field;->getInt(Ljava/lang/Object;)I": field_get_int,
        "Ljava/lang/reflect/Field;->getDouble(Ljava/lang/Object;)D": field_get_double,
        "Ljava/lang/reflect/Field;->getFloat(Ljava/lang/Object;)F": field_get_float,
        "Ljava/lang/reflect/Field;->set(Ljava/lang/Object;Ljava/lang/Object;)V": field_set,
        "Ljava/lang/reflect/Field;->setLong(Ljava/lang/Object;J)V": lambda a, h, t: field_set(a, h, t, "J"),
        "Ljava/lang/reflect/Field;->setInt(Ljava/lang/Object;I)V": lambda a, h, t: field_set(a, h, t, "I"),
    })
