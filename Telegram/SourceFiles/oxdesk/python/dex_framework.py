"""Android context and Java reflection bindings for the DEX runtime."""


def initialize_fields(module, resolver):
    import android_views
    import oxd_java

    classes = {
        "Landroid/graphics/Paint;": android_views.Paint,
        "Landroid/graphics/Paint$Style;": android_views.Paint.Style,
        "Landroid/graphics/Paint$Align;": android_views.Paint.Align,
        "Landroid/graphics/Bitmap$Config;": android_views.Bitmap.Config,
        "Landroid/graphics/Typeface;": android_views.Typeface,
        "Landroid/graphics/Color;": oxd_java.Color,
        "Landroid/view/View;": android_views.View,
    }
    for index in range(resolver._hdr.field_ids_size):
        sig = resolver.get_field_sig(index)
        owner, field = sig.split("->", 1)
        name, desc = field.split(":", 1)
        if owner == "Ljava/util/Locale;" and name in ("US", "ROOT", "ENGLISH"):
            locale = {"US": "en_US", "ROOT": "", "ENGLISH": "en"}[name]
            module._vm._static_fields[sig] = module._vm._heap.allocate(owner, locale)
            continue
        cls = classes.get(owner)
        value = vars(cls).get(name) if cls else None
        if isinstance(value, (int, bool, str)):
            module._vm._static_fields[sig] = module._to_vm(value, desc)


def register_framework(registry, module, resolver):
    from dextrace.vm.android_stubs import VOID, ObjectRef, Value, Wide
    import android_api
    import android_views
    import inspect
    import oxd_android
    import oxd_java

    graphics = {
        "Landroid/graphics/Paint;": android_views.Paint,
        "Landroid/graphics/Bitmap;": android_views.Bitmap,
        "Landroid/graphics/BitmapFactory;": oxd_android.BitmapFactory,
        "Landroid/graphics/Canvas;": android_views.Canvas,
        "Landroid/graphics/RectF;": android_views.RectF,
        "Landroid/graphics/Path;": android_views.Path,
        "Landroid/graphics/LinearGradient;": android_views.LinearGradient,
        "Landroid/graphics/Typeface;": android_views.Typeface,
        "Landroid/graphics/Color;": oxd_java.Color,
        "Landroid/view/View;": android_views.View,
    }

    def graphics_call(cls, sig):
        _, name, params, result = __import__("dex_bridge")._signature(sig)
        if name == "<init>":
            def initialize(words, heap, trace):
                args = []
                index = 1
                for desc in params:
                    word = words[index]
                    index += 1
                    if desc in ("J", "D"):
                        word |= words[index] << 32
                        index += 1
                    args.append(module._from_vm(word, desc))
                from dex_bridge import _External
                heap.set_value(words[0], _External(cls(*args)))
                return VOID
            return initialize
        method = inspect.getattr_static(cls, name, None)
        if method is None or not callable(getattr(cls, name, None)):
            return None
        static = isinstance(method, (staticmethod, classmethod))

        def invoke(words, heap, trace):
            index = 0 if static else 1
            target = cls if static else module._from_vm(words[0], "Ljava/lang/Object;")
            args = []
            for desc in params:
                word = words[index]
                index += 1
                if desc in ("J", "D"):
                    word |= words[index] << 32
                    index += 1
                args.append(module._from_vm(word, desc))
            value = getattr(target, name)(*args)
            if result == "V":
                return VOID
            converted = module._to_vm(value, result)
            return (ObjectRef(converted) if result.startswith(("L", "[")) else
                    Wide(converted) if result in ("J", "D") else Value(converted))
        return invoke

    def class_for_name(name):
        found = module.load_class(name) or oxd_java.lookup(name)
        if isinstance(found, type):
            return android_api.ClassRef(name, found)
        if found is not None:
            return found
        if android_api.known(name):
            return android_api.ClassRef(name)
        from dextrace.vm.signals import _ThrowSignal
        raise _ThrowSignal("Ljava/lang/ClassNotFoundException;")

    def call(sig):
        owner, name, params, result = __import__("dex_bridge")._signature(sig)
        static = owner == "Ljava/lang/Class;" and name == "forName"

        def run(words, heap, trace):
            values = []
            index = 0 if static else 1
            for desc in params:
                word = words[index]
                index += 1
                if desc in ("J", "D"):
                    word |= words[index] << 32
                    index += 1
                values.append(module._from_vm(word, desc))
            if static:
                value = class_for_name(values[0])
            else:
                target = module._from_vm(words[0], owner)
                if name == "getName" and owner == "Ljava/lang/Class;":
                    value = target.getName()
                elif name == "getClassLoader" and owner == "Ljava/lang/Class;":
                    value = oxd_java.ClassLoader()
                elif name == "invoke" and owner == "Ljava/lang/reflect/Method;":
                    receiver, arguments = values
                    value = target.invoke(receiver, *(arguments or ()))
                else:
                    try:
                        value = getattr(target, name)(*values)
                    except Exception as error:
                        if name in ("getMethod", "getDeclaredMethod", "getConstructor",
                                    "getDeclaredConstructor", "getField", "getDeclaredField"):
                            from dextrace.vm.signals import _ThrowSignal
                            kind = "NoSuchFieldException" if "Field" in name else "NoSuchMethodException"
                            raise _ThrowSignal("Ljava/lang/" + kind + ";") from error
                        raise
            if result == "V":
                return VOID
            converted = module._to_vm(value, result)
            if result.startswith(("L", "[")):
                return ObjectRef(converted)
            return Wide(converted) if result in ("J", "D") else Value(converted)
        return run

    def xposed_call(sig):
        owner, name, params, result = __import__("dex_bridge")._signature(sig)
        if name == "<init>":
            return lambda words, heap, trace: VOID
        if owner == "Lde/robv/android/xposed/XC_MethodHook$MethodHookParam;":
            def parameter(words, heap, trace):
                target = module._from_vm(words[0], owner)
                args = [module._from_vm(word, desc) for word, desc in zip(words[1:], params)]
                value = getattr(target, name)(*args)
                return VOID if result == "V" else ObjectRef(module._to_vm(value, result))
            return parameter
        if owner == "Lde/robv/android/xposed/XC_MethodHook$Unhook;" and name == "unhook":
            def unhook(words, heap, trace):
                module._from_vm(words[0], owner).unhook()
                return VOID
            return unhook
        if name not in ("hookMethod", "hookAllMethods", "hookAllConstructors",
                        "invokeOriginalMethod", "log"):
            return None

        def hook(words, heap, trace):
            import oxd_android
            values = [module._from_vm(word, desc) for word, desc in zip(words, params)]
            token = getattr(oxd_android.XposedBridge, name)(*values)
            if result == "V":
                return VOID
            return ObjectRef(module._to_vm(token, result))
        return hook

    methods = {
        "Landroid/content/Context;": {"getClassLoader", "getFilesDir", "getCodeCacheDir",
                                      "getApplicationContext", "getPackageName"},
        "Ljava/lang/ClassLoader;": {"loadClass", "getParent"},
        "Ljava/lang/Class;": {"forName", "getName", "getSimpleName", "getMethod",
                               "getDeclaredMethod", "getMethods", "getDeclaredMethods",
                               "getDeclaredConstructor", "getConstructor", "getDeclaredField",
                               "getField", "getClassLoader"},
        "Ljava/lang/reflect/Method;": {"getName", "getDeclaringClass", "getParameterTypes",
                                       "getParameterCount", "getReturnType", "setAccessible",
                                       "invoke"},
        "Ljava/lang/reflect/Constructor;": {"newInstance", "setAccessible"},
        "Ljava/lang/reflect/Field;": {"getName", "getDeclaringClass", "getType", "setAccessible",
                                      "get", "set", "getInt", "getLong", "getBoolean",
                                      "setInt", "setLong", "setBoolean"},
        "Ljava/io/File;": {"getAbsolutePath", "getPath"},
    }
    for index in range(resolver._hdr.method_ids_size):
        sig = resolver.get_method_sig(index)
        owner, rest = sig.split("->", 1)
        name = rest.split("(", 1)[0]
        if owner.startswith("Lde/robv/android/xposed/"):
            binding = xposed_call(sig)
            if binding:
                registry[sig] = binding
        if owner in graphics and sig not in registry:
            binding = graphics_call(graphics[owner], sig)
            if binding:
                registry[sig] = binding
        if name in methods.get(owner, ()) and sig not in registry:
            registry[sig] = call(sig)
