"""Java collection operations used by the DexTrace bridge."""


def register_collections(registry):
    from dextrace.vm.android_stubs import VOID, ObjectRef, Value

    def key(heap, handle):
        if not handle:
            return None
        desc = heap.get_class(handle)
        value = heap.get_value(handle)
        return (desc, value) if desc in ("Ljava/lang/String;", "Ljava/lang/Integer;",
                                         "Ljava/lang/Long;", "Ljava/lang/Boolean;") else handle

    def initialize(args, heap, trace):
        desc = heap.get_class(args[0])
        heap.set_value(args[0], {} if "Map;" in desc else [])
        return VOID

    def size(args, heap, trace):
        return Value(len(heap.get_value(args[0])))

    def empty(args, heap, trace):
        return Value(int(not heap.get_value(args[0])))

    def clear(args, heap, trace):
        data = heap.get_value(args[0])
        heap.set_value(args[0], {} if isinstance(data, dict) else [])
        return VOID

    def add(args, heap, trace):
        data = heap.get_value(args[0])
        item = args[1]
        if heap.get_class(args[0]) in ("Ljava/util/HashSet;", "Ljava/util/LinkedHashSet;"):
            if any(key(heap, x) == key(heap, item) for x in data):
                return Value(0)
        if len(data) >= 4096:
            raise ValueError("DEX collection limit exceeded")
        heap.set_value(args[0], data + [item])
        return Value(1)

    def get_index(args, heap, trace):
        data = heap.get_value(args[0])
        index = args[1]
        if index < 0 or index >= len(data):
            raise IndexError("Java collection index out of bounds")
        return ObjectRef(data[index])

    def contains(args, heap, trace):
        data = heap.get_value(args[0])
        return Value(int(any(key(heap, x) == key(heap, args[1]) for x in data)))

    def iterator(args, heap, trace):
        return ObjectRef(heap.allocate("Ljava/util/Iterator;", (list(heap.get_value(args[0])), 0)))

    def has_next(args, heap, trace):
        data, index = heap.get_value(args[0])
        return Value(int(index < len(data)))

    def next_item(args, heap, trace):
        data, index = heap.get_value(args[0])
        if index >= len(data):
            raise IndexError("Java iterator exhausted")
        heap.set_value(args[0], (data, index + 1))
        return ObjectRef(data[index])

    def put(args, heap, trace):
        data = dict(heap.get_value(args[0]))
        k = key(heap, args[1])
        old = data.get(k, 0)
        if k not in data and len(data) >= 4096:
            raise ValueError("DEX map limit exceeded")
        data[k] = args[2]
        heap.set_value(args[0], data)
        return ObjectRef(old)

    def map_get(args, heap, trace):
        return ObjectRef(heap.get_value(args[0]).get(key(heap, args[1]), 0))

    def map_contains(args, heap, trace):
        return Value(int(key(heap, args[1]) in heap.get_value(args[0])))

    def add_all(args, heap, trace):
        data = list(heap.get_value(args[0]))
        incoming = list(heap.get_value(args[-1]))
        if len(data) + len(incoming) > 4096:
            raise ValueError("DEX collection limit exceeded")
        index = args[1] if len(args) == 3 else len(data)
        if not 0 <= index <= len(data):
            raise IndexError("Java collection index out of bounds")
        data[index:index] = incoming
        heap.set_value(args[0], data)
        return Value(int(bool(incoming)))

    def map_view(kind):
        def run(args, heap, trace):
            entries = heap.get_value(args[0])
            values = []
            for k, v in entries.items():
                if isinstance(k, tuple):
                    handle = heap.allocate(k[0], k[1])
                else:
                    handle = k or 0
                values.append(v if kind == "values" else handle if kind == "keys" else
                              heap.allocate("Ljava/util/Map$Entry;", (handle, v)))
            return ObjectRef(heap.allocate("Ljava/util/ArrayList;", values))
        return run

    for cls in ("ArrayList", "LinkedList", "ArrayDeque", "HashSet", "LinkedHashSet", "HashMap",
                "LinkedHashMap", "WeakHashMap", "concurrent/ConcurrentHashMap"):
        owner = "Ljava/util/" + cls + ";->"
        registry[owner + "<init>()V"] = initialize
        registry[owner + "<init>(I)V"] = initialize
        registry[owner + "size()I"] = size
        registry[owner + "isEmpty()Z"] = empty
        registry[owner + "clear()V"] = clear
    for cls in ("ArrayList", "LinkedList", "HashSet", "LinkedHashSet", "List", "Set", "Collection"):
        owner = "Ljava/util/" + cls + ";->"
        registry[owner + "add(Ljava/lang/Object;)Z"] = add
        registry[owner + "contains(Ljava/lang/Object;)Z"] = contains
        registry[owner + "iterator()Ljava/util/Iterator;"] = iterator
        registry[owner + "size()I"] = size
        registry[owner + "isEmpty()Z"] = empty
        registry[owner + "clear()V"] = clear
        registry[owner + "addAll(Ljava/util/Collection;)Z"] = add_all
        registry[owner + "iterator()Ljava/util/Iterator;"] = iterator
    for cls in ("ArrayList", "LinkedList", "List"):
        registry["Ljava/util/" + cls + ";->addAll(ILjava/util/Collection;)Z"] = add_all
    def deque_add(first, boolean):
        def run(args, heap, trace):
            data = list(heap.get_value(args[0]))
            if len(data) >= 4096:
                raise ValueError("DEX deque limit exceeded")
            data.insert(0 if first else len(data), args[1])
            heap.set_value(args[0], data)
            return Value(1) if boolean else VOID
        return run

    def deque_get(first, remove):
        def run(args, heap, trace):
            data = list(heap.get_value(args[0]))
            if not data:
                return ObjectRef(0)
            value = data[0 if first else -1]
            if remove:
                data.pop(0 if first else -1)
                heap.set_value(args[0], data)
            return ObjectRef(value)
        return run

    owner = "Ljava/util/ArrayDeque;->"
    for name, first, boolean in (("addFirst", True, False), ("addLast", False, False),
                                 ("offerFirst", True, True), ("offerLast", False, True),
                                 ("add", False, True), ("offer", False, True), ("push", True, False)):
        registry[owner + name + "(Ljava/lang/Object;)" + ("Z" if boolean else "V")] = (
            deque_add(first, boolean))
    for name, first, remove in (("peek", True, False), ("peekFirst", True, False),
                                ("peekLast", False, False), ("poll", True, True),
                                ("pollFirst", True, True), ("pollLast", False, True)):
        registry[owner + name + "()Ljava/lang/Object;"] = deque_get(first, remove)
    for cls in ("ArrayList", "LinkedList", "List"):
        registry["Ljava/util/" + cls + ";->get(I)Ljava/lang/Object;"] = get_index
    for cls in ("HashMap", "LinkedHashMap", "WeakHashMap", "concurrent/ConcurrentHashMap", "Map"):
        owner = "Ljava/util/" + cls + ";->"
        registry[owner + "put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;"] = put
        registry[owner + "get(Ljava/lang/Object;)Ljava/lang/Object;"] = map_get
        registry[owner + "containsKey(Ljava/lang/Object;)Z"] = map_contains
        registry[owner + "size()I"] = size
        registry[owner + "isEmpty()Z"] = empty
        registry[owner + "clear()V"] = clear
        for name, result, kind in (("values", "Collection", "values"),
                                   ("keySet", "Set", "keys"), ("entrySet", "Set", "entries")):
            registry[owner + name + "()Ljava/util/" + result + ";"] = map_view(kind)
    registry["Ljava/util/Map$Entry;->getKey()Ljava/lang/Object;"] = (
        lambda args, heap, trace: ObjectRef(heap.get_value(args[0])[0]))
    registry["Ljava/util/Map$Entry;->getValue()Ljava/lang/Object;"] = (
        lambda args, heap, trace: ObjectRef(heap.get_value(args[0])[1]))
    def empty_collection(kind):
        def create(args, heap, trace):
            value = {} if kind == "HashMap" else ()
            return ObjectRef(heap.allocate("Ljava/util/" + kind + ";", value))
        return create

    for name, result, kind in (("emptyList", "List", "ArrayList"),
                               ("emptySet", "Set", "HashSet"),
                               ("emptyMap", "Map", "HashMap")):
        registry["Ljava/util/Collections;->" + name + "()Ljava/util/" + result + ";"] = (
            empty_collection(kind))
    for kind in ("Map", "List", "Set", "Collection"):
        desc = "Ljava/util/" + kind + ";"
        registry["Ljava/util/Collections;->synchronized" + kind + "(" + desc + ")" + desc] = (
            lambda args, heap, trace: ObjectRef(args[0]))
    registry["Ljava/util/Iterator;->hasNext()Z"] = has_next
    registry["Ljava/util/Iterator;->next()Ljava/lang/Object;"] = next_item
    from collections import OrderedDict

    def lru_init(args, heap, trace):
        if args[1] <= 0:
            raise ValueError("Invalid LruCache capacity")
        heap.set_value(args[0], (args[1], OrderedDict()))
        return VOID

    def lru_get(args, heap, trace):
        _, entries = heap.get_value(args[0])
        k = key(heap, args[1])
        if k not in entries:
            return ObjectRef(0)
        entries.move_to_end(k)
        return ObjectRef(entries[k][1])

    def lru_put(args, heap, trace):
        capacity, entries = heap.get_value(args[0])
        k = key(heap, args[1])
        old = entries.pop(k, (0, 0))[1]
        entries[k] = (args[1], args[2])
        while len(entries) > capacity:
            entries.popitem(last=False)
        return ObjectRef(old)

    def lru_remove(args, heap, trace):
        _, entries = heap.get_value(args[0])
        return ObjectRef(entries.pop(key(heap, args[1]), (0, 0))[1])

    def lru_clear(args, heap, trace):
        heap.get_value(args[0])[1].clear()
        return VOID

    owner = "Landroid/util/LruCache;->"
    registry[owner + "<init>(I)V"] = lru_init
    registry[owner + "get(Ljava/lang/Object;)Ljava/lang/Object;"] = lru_get
    registry[owner + "put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;"] = lru_put
    registry[owner + "remove(Ljava/lang/Object;)Ljava/lang/Object;"] = lru_remove
    registry[owner + "evictAll()V"] = lru_clear
    registry[owner + "size()I"] = lambda args, heap, trace: Value(len(heap.get_value(args[0])[1]))
    import threading

    def local_init(args, heap, trace):
        heap.set_value(args[0], threading.local())
        return VOID

    def local_get(args, heap, trace):
        return ObjectRef(getattr(heap.get_value(args[0]), "value", 0))

    def local_set(args, heap, trace):
        heap.get_value(args[0]).value = args[1]
        return VOID

    def local_remove(args, heap, trace):
        local = heap.get_value(args[0])
        if hasattr(local, "value"):
            del local.value
        return VOID

    owner = "Ljava/lang/ThreadLocal;->"
    registry[owner + "<init>()V"] = local_init
    registry[owner + "get()Ljava/lang/Object;"] = local_get
    registry[owner + "set(Ljava/lang/Object;)V"] = local_set
    registry[owner + "remove()V"] = local_remove
    import secrets

    def random_init(args, heap, trace):
        return VOID

    def random_int(args, heap, trace):
        if args[1] <= 0:
            raise ValueError("Invalid random bound")
        return Value(secrets.randbelow(args[1]))

    registry["Ljava/security/SecureRandom;-><init>()V"] = random_init
    registry["Ljava/security/SecureRandom;->nextInt(I)I"] = random_int
    registry["Ljava/security/SecureRandom;->nextLong()J"] = (
        lambda args, heap, trace: Wide(int.from_bytes(secrets.token_bytes(8), "little", signed=True)))
    for kind, desc, accessor in (("Integer", "I", "intValue"), ("Long", "J", "longValue"),
                                 ("Boolean", "Z", "booleanValue")):
        owner = "Ljava/lang/" + kind + ";->"

        def box(args, heap, trace, owner=owner, desc=desc):
            value = args[0] | (args[1] << 32) if desc == "J" else args[0]
            return ObjectRef(heap.allocate(owner[:-2], value))

        registry[owner + "valueOf(" + desc + ")" + owner[:-2]] = box
        registry[owner + accessor + "()" + desc] = (
            lambda args, heap, trace, wide=desc == "J":
            (Wide if wide else Value)(heap.get_value(args[0])))


def register_java(registry, module):
    from dextrace.vm.android_stubs import VOID, ObjectRef, Value, Wide
    import time

    def text(heap, handle):
        return heap.get_value(handle) if handle else None

    def string(heap, value):
        return ObjectRef(heap.allocate("Ljava/lang/String;", value))

    def length(args, heap, trace):
        return Value(len(text(heap, args[0]).encode("utf-16-le", "surrogatepass")) // 2)

    def string_test(op):
        def run(args, heap, trace):
            value, part = text(heap, args[0]), text(heap, args[1])
            return Value(int(part is not None and op(value, part)))
        return run

    def substring(args, heap, trace):
        raw = text(heap, args[0]).encode("utf-16-le", "surrogatepass")
        start = args[1]
        end = args[2] if len(args) > 2 else len(raw) // 2
        if not 0 <= start <= end <= len(raw) // 2:
            raise IndexError("Java string index out of bounds")
        return string(heap, raw[start * 2:end * 2].decode("utf-16-le", "surrogatepass"))

    def transform(op):
        return lambda args, heap, trace: string(heap, op(text(heap, args[0])))

    owner = "Ljava/lang/String;->"
    registry[owner + "length()I"] = length
    registry[owner + "isEmpty()Z"] = lambda args, heap, trace: Value(int(not text(heap, args[0])))
    for name, op in (("startsWith", str.startswith), ("endsWith", str.endswith),
                     ("contains", lambda value, part: part in value), ("equals", lambda a, b: a == b)):
        param = "Ljava/lang/Object;" if name == "equals" else (
            "Ljava/lang/CharSequence;" if name == "contains" else "Ljava/lang/String;")
        registry[owner + name + "(" + param + ")Z"] = string_test(op)
    registry[owner + "substring(I)Ljava/lang/String;"] = substring
    registry[owner + "substring(II)Ljava/lang/String;"] = substring
    for name, op in (("trim", str.strip), ("toLowerCase", str.lower), ("toUpperCase", str.upper)):
        registry[owner + name + "()Ljava/lang/String;"] = transform(op)
        if name != "trim":
            registry[owner + name + "(Ljava/util/Locale;)Ljava/lang/String;"] = transform(op)

    def default_locale(args, heap, trace):
        import locale
        return ObjectRef(heap.allocate("Ljava/util/Locale;", locale.getlocale()[0] or "en_US"))

    registry["Ljava/util/Locale;->getDefault()Ljava/util/Locale;"] = default_locale
    registry["Ljava/util/Locale;->getLanguage()Ljava/lang/String;"] = (
        lambda args, heap, trace: string(heap, str(heap.get_value(args[0])).split("_")[0].lower()))

    def char_at(args, heap, trace):
        raw = text(heap, args[0]).encode("utf-16-le", "surrogatepass")
        index = args[1]
        if index < 0 or index * 2 + 2 > len(raw):
            raise IndexError("Java string index out of bounds")
        return Value(int.from_bytes(raw[index * 2:index * 2 + 2], "little"))

    registry[owner + "charAt(I)C"] = char_at

    def index_of(last, character):
        def run(args, heap, trace):
            raw = text(heap, args[0]).encode("utf-16-le", "surrogatepass")
            needle = (chr(args[1]).encode("utf-16-le", "surrogatepass") if character
                      else text(heap, args[1]).encode("utf-16-le", "surrogatepass"))
            start = args[2] if len(args) > 2 else (len(raw) // 2 if last else 0)
            indexes = range(min(start, len(raw) // 2), -1, -1) if last else range(
                max(0, start), len(raw) // 2 + 1)
            return Value(next((i for i in indexes if raw.startswith(needle, i * 2)), -1))
        return run

    for name, last in (("indexOf", False), ("lastIndexOf", True)):
        for param, character in (("I", True), ("Ljava/lang/String;", False)):
            for extra in ("", "I"):
                registry[owner + name + "(" + param + extra + ")I"] = index_of(last, character)
    registry[owner + "equalsIgnoreCase(Ljava/lang/String;)Z"] = (
        lambda args, heap, trace: Value(int(text(heap, args[1]) is not None
            and text(heap, args[0]).lower() == text(heap, args[1]).lower())))

    def split(args, heap, trace):
        import re
        pattern = text(heap, args[1])
        limit = args[2] if len(args) > 2 else 0
        parts = re.split(pattern, text(heap, args[0]), maxsplit=max(0, limit - 1)) if limit != 1 else [
            text(heap, args[0])]
        if limit == 0:
            while parts and not parts[-1]:
                parts.pop()
        handle = heap.allocate_array("[Ljava/lang/String;", len(parts))
        heap.get_array(handle)[:] = [string(heap, part).handle for part in parts]
        return ObjectRef(handle)

    registry[owner + "split(Ljava/lang/String;)[Ljava/lang/String;"] = split
    registry[owner + "split(Ljava/lang/String;I)[Ljava/lang/String;"] = split
    for kind in ("Integer", "Long"):
        wide = kind == "Long"

        def parse(args, heap, trace, wide=wide):
            value = int(text(heap, args[0]), args[1] if len(args) > 1 else 10)
            return Wide(value) if wide else Value(value)

        for extra in ("", "I"):
            registry["Ljava/lang/" + kind + ";->parse" + ("Long" if wide else "Int")
                     + "(Ljava/lang/String;" + extra + ")" + ("J" if wide else "I")] = parse
    registry["Ljava/lang/StringBuilder;->length()I"] = length

    def append_builder(kind):
        def run(args, heap, trace):
            if kind == "Z":
                part = "true" if args[1] else "false"
            elif kind == "C":
                part = chr(args[1] & 0xFFFF)
            else:
                value = args[1] | (args[2] << 32) if kind == "J" else args[1]
                part = str(value)
            current = text(heap, args[0]) or ""
            if len(current) + len(part) > 1024 * 1024:
                raise ValueError("DEX string limit exceeded")
            heap.set_value(args[0], current + part)
            return ObjectRef(args[0])
        return run

    for kind in ("Z", "C", "J"):
        registry["Ljava/lang/StringBuilder;->append(" + kind + ")Ljava/lang/StringBuilder;"] = (
            append_builder(kind))

    def main_looper(args, heap, trace):
        return ObjectRef(heap.allocate("Landroid/os/Looper;"))

    def handler_init(args, heap, trace):
        heap.set_value(args[0], args[1] if len(args) > 1 else 0)
        return VOID

    def post(args, heap, trace):
        from android_utils import run_on_ui_thread
        from extera_host import current_plugin_id, _plugin_context

        handle = args[1]
        if not handle:
            raise ValueError("Null runnable")
        desc = heap.get_class(handle)
        sig = desc + "->run()V"
        if sig not in module.methods:
            raise ValueError("DEX runnable has no run method")
        from dex_bridge import DexObject
        obj = DexObject(module, handle)
        plugin = current_plugin_id()
        delay = max(0, args[2]) if len(args) > 2 else 0

        def run():
            if plugin:
                with _plugin_context(plugin):
                    module.invoke(sig, obj, ())
            else:
                module.invoke(sig, obj, ())

        run_on_ui_thread(run, delay)
        return Value(1)

    def atomic_init(args, heap, trace):
        value = args[1] if len(args) > 1 else 0
        if len(args) > 2:
            value |= args[2] << 32
        heap.set_value(args[0], value)
        return VOID

    def atomic_get(wide):
        return lambda args, heap, trace: (Wide if wide else Value)(heap.get_value(args[0]))

    def atomic_set(wide):
        def run(args, heap, trace):
            value = args[1] | (args[2] << 32) if wide else args[1]
            heap.set_value(args[0], value)
            return VOID
        return run

    def atomic_increment(wide, return_old):
        def run(args, heap, trace):
            old = heap.get_value(args[0])
            bits = 64 if wide else 32
            value = (old + 1) & ((1 << bits) - 1)
            heap.set_value(args[0], value)
            return (Wide if wide else Value)(old if return_old else value)
        return run

    for cls, desc in (("AtomicLong", "J"), ("AtomicInteger", "I"), ("AtomicBoolean", "Z")):
        owner = "Ljava/util/concurrent/atomic/" + cls + ";->"
        wide = desc == "J"
        registry[owner + "<init>()V"] = atomic_init
        registry[owner + "<init>(" + desc + ")V"] = atomic_init
        registry[owner + "get()" + desc] = atomic_get(wide)
        registry[owner + "set(" + desc + ")V"] = atomic_set(wide)
        if desc != "Z":
            registry[owner + "incrementAndGet()" + desc] = atomic_increment(wide, False)
            registry[owner + "getAndIncrement()" + desc] = atomic_increment(wide, True)
    for name in ("uptimeMillis", "elapsedRealtime"):
        registry["Landroid/os/SystemClock;->" + name + "()J"] = (
            lambda args, heap, trace: Wide(int(time.monotonic() * 1000)))
    registry["Landroid/os/Looper;->getMainLooper()Landroid/os/Looper;"] = main_looper
    registry["Landroid/os/Handler;-><init>()V"] = handler_init
    registry["Landroid/os/Handler;-><init>(Landroid/os/Looper;)V"] = handler_init
    registry["Landroid/os/Handler;->post(Ljava/lang/Runnable;)Z"] = post
    registry["Landroid/os/Handler;->postDelayed(Ljava/lang/Runnable;J)Z"] = post


def plugin_path(path, plugin):
    import extera_host
    from pathlib import Path
    import re

    if (not plugin or extera_host.current_plugin_id() != plugin
            or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", plugin) or ".." in plugin):
        raise PermissionError("DEX file access requires the owning plugin")
    base = Path(extera_host.PLUGINS_DIR).resolve()
    target = Path(path).resolve()
    for root in (base / ".data" / plugin, base / ".cache" / plugin,
                 base / "ElyxPlugins" / plugin):
        if root.resolve() == root and (target == root or root in target.parents):
            return target
    raise PermissionError("DEX file access is outside the plugin directory")


def register_files(registry, module):
    from dextrace.vm.android_stubs import VOID, ObjectRef, Value
    from dextrace.vm.signals import _ThrowSignal
    from pathlib import Path

    limit = 1024 * 1024

    def checked(path):
        return plugin_path(path, module._plugin_id)

    def value(heap, handle):
        return heap.get_value(handle) if handle else None

    def path_arg(heap, handle):
        path = value(heap, handle)
        if not isinstance(path, str):
            raise TypeError("Expected a Java file or string")
        return path

    def file_init(args, heap, trace):
        path = path_arg(heap, args[1])
        if len(args) > 2:
            path = str(Path(path) / path_arg(heap, args[2]))
        heap.set_value(args[0], path)
        return VOID

    def file_property(op):
        def run(args, heap, trace):
            return Value(int(op(checked(path_arg(heap, args[0])))))
        return run

    def file_string(op):
        def run(args, heap, trace):
            path = op(Path(path_arg(heap, args[0])))
            if path is None:
                return ObjectRef(0)
            return ObjectRef(heap.allocate("Ljava/lang/String;", str(path)))
        return run

    def parent_file(args, heap, trace):
        path = Path(path_arg(heap, args[0]))
        return (ObjectRef(0) if path.parent == path else
                ObjectRef(heap.allocate("Ljava/io/File;", str(path.parent))))

    def mkdirs(path):
        try:
            path.mkdir(parents=True, exist_ok=True)
            return True
        except OSError:
            return False

    def open_stream(write):
        def run(args, heap, trace):
            path = checked(path_arg(heap, args[1]))
            try:
                if write:
                    append = len(args) > 2 and bool(args[2])
                    if append and path.exists() and path.stat().st_size > limit:
                        raise ValueError("DEX file limit exceeded")
                    stream = path.open("a" if append else "w", encoding="utf-8", newline="")
                else:
                    if path.stat().st_size > limit:
                        raise ValueError("DEX file limit exceeded")
                    stream = path.open("r", encoding="utf-8", errors="replace")
            except OSError as error:
                raise _ThrowSignal("Ljava/io/FileNotFoundException;") from error
            heap.set_value(args[0], stream)
            return VOID
        return run

    def wrap_stream(args, heap, trace):
        heap.set_value(args[0], value(heap, args[1]))
        return VOID

    def read_line(args, heap, trace):
        line = value(heap, args[0]).readline(limit + 1)
        if not line:
            return ObjectRef(0)
        if len(line) > limit:
            raise ValueError("DEX line limit exceeded")
        return ObjectRef(heap.allocate("Ljava/lang/String;", line.rstrip("\r\n")))

    def close(args, heap, trace):
        value(heap, args[0]).close()
        return VOID

    def flush(args, heap, trace):
        value(heap, args[0]).flush()
        return VOID

    def print_text(newline):
        def run(args, heap, trace):
            stream = value(heap, args[0])
            text = value(heap, args[1]) if len(args) > 1 else ""
            text = ("null" if text is None else str(text)) + ("\n" if newline else "")
            if stream.tell() + len(text.encode("utf-8")) > limit:
                raise ValueError("DEX file limit exceeded")
            stream.write(text)
            return VOID
        return run

    owner = "Ljava/io/File;->"
    for params in ("Ljava/lang/String;", "Ljava/lang/String;Ljava/lang/String;",
                   "Ljava/io/File;Ljava/lang/String;"):
        registry[owner + "<init>(" + params + ")V"] = file_init
    for name, op in (("exists", Path.exists), ("isFile", Path.is_file),
                     ("isDirectory", Path.is_dir), ("mkdirs", mkdirs)):
        registry[owner + name + "()Z"] = file_property(op)
    registry[owner + "getPath()Ljava/lang/String;"] = file_string(str)
    registry[owner + "getName()Ljava/lang/String;"] = file_string(lambda path: path.name)
    registry[owner + "getAbsolutePath()Ljava/lang/String;"] = file_string(lambda path: path.absolute())
    registry[owner + "getParentFile()Ljava/io/File;"] = parent_file
    for cls, write in (("FileReader", False), ("FileWriter", True)):
        owner = "Ljava/io/" + cls + ";->"
        for param in ("Ljava/lang/String;", "Ljava/io/File;"):
            registry[owner + "<init>(" + param + ")V"] = open_stream(write)
            if write:
                registry[owner + "<init>(" + param + "Z)V"] = open_stream(write)
        registry[owner + "close()V"] = close
    for cls, parent in (("BufferedReader", "Ljava/io/Reader;"),
                        ("PrintWriter", "Ljava/io/Writer;")):
        owner = "Ljava/io/" + cls + ";->"
        registry[owner + "<init>(" + parent + ")V"] = wrap_stream
        registry[owner + "close()V"] = close
    registry["Ljava/io/BufferedReader;->readLine()Ljava/lang/String;"] = read_line
    registry["Ljava/io/PrintWriter;->flush()V"] = flush
    for name, newline in (("print", False), ("println", True)):
        registry["Ljava/io/PrintWriter;->" + name + "(Ljava/lang/String;)V"] = print_text(newline)
    registry["Ljava/io/PrintWriter;->println()V"] = print_text(True)
