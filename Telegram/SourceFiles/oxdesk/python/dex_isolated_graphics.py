"""DEX bindings for local graphics values available in the isolated worker."""

import inspect

import isolated_graphics as graphics


_CLASSES = {
    "Color": graphics.Color,
    "RectF": graphics.RectF,
    "Path": graphics.Path,
    "Path$Direction": graphics.Path.Direction,
    "Paint": graphics.Paint,
    "Paint$Style": graphics.Paint.Style,
    "Paint$Align": graphics.Paint.Align,
    "Paint$Cap": graphics.Paint.Cap,
    "Paint$Join": graphics.Paint.Join,
    "PorterDuff": graphics.PorterDuff,
    "PorterDuff$Mode": graphics.PorterDuff.Mode,
    "PorterDuffColorFilter": graphics.PorterDuffColorFilter,
    "Shader": graphics.Shader,
    "Shader$TileMode": graphics.Shader.TileMode,
    "LinearGradient": graphics.LinearGradient,
    "RadialGradient": graphics.RadialGradient,
}
_OWNERS = {"Landroid/graphics/" + name + ";": cls for name, cls in _CLASSES.items()}


def register(registry, module, resolver):
    from dextrace.vm.android_stubs import VOID, ObjectRef, Value, Wide
    from dex_bridge import _External, _signature

    def binding(cls, sig):
        _, name, params, result = _signature(sig)
        method = inspect.getattr_static(cls, name, None)
        if name != "<init>" and (method is None or not callable(getattr(cls, name, None))):
            return None
        static = isinstance(method, (staticmethod, classmethod))

        def invoke(words, heap, trace):
            index = 0 if static else 1
            args = []
            for desc in params:
                word = words[index]
                index += 1
                if desc in ("J", "D"):
                    word |= words[index] << 32
                    index += 1
                args.append(module._from_vm(word, desc))
            if name == "<init>":
                heap.set_value(words[0], _External(cls(*args)))
                return VOID
            target = cls if static else module._from_vm(words[0], "Ljava/lang/Object;")
            value = getattr(target, name)(*args)
            if result == "V":
                return VOID
            value = module._to_vm(value, result)
            return (ObjectRef(value) if result.startswith(("L", "[")) else
                    Wide(value) if result in ("J", "D") else Value(value))

        return invoke

    for index in range(resolver._hdr.method_ids_size):
        sig = resolver.get_method_sig(index)
        owner = sig.split("->", 1)[0]
        if owner in _OWNERS and sig not in registry:
            method = binding(_OWNERS[owner], sig)
            if method:
                registry[sig] = method
    for index in range(resolver._hdr.field_ids_size):
        sig = resolver.get_field_sig(index)
        owner, field = sig.split("->", 1)
        if owner not in _OWNERS:
            continue
        name, desc = field.split(":", 1)
        value = vars(_OWNERS[owner]).get(name)
        if isinstance(value, (int, bool, str)):
            module._vm._static_fields[sig] = module._to_vm(value, desc)
