"""Java collection operations used by the DexTrace bridge."""


def register_collections(registry):
    from dextrace.vm.android_stubs import VOID, ObjectRef, Value
    from dextrace.vm.signals import _ThrowSignal
    readonly = set()

    def require_mutable(handle):
        if handle in readonly:
            raise _ThrowSignal("Ljava/lang/UnsupportedOperationException;")

    def unmodifiable(args, heap, trace):
        source = args[0]
        data = heap.get_value(source)
        copy = dict(data) if isinstance(data, dict) else list(data)
        handle = heap.allocate(heap.get_class(source), copy)
        readonly.add(handle)
        return ObjectRef(handle)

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
        require_mutable(args[0])
        data = heap.get_value(args[0])
        heap.set_value(args[0], {} if isinstance(data, dict) else [])
        return VOID

    def add(args, heap, trace):
        require_mutable(args[0])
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

    def remove(args, heap, trace):
        require_mutable(args[0])
        data = list(heap.get_value(args[0]))
        for index, value in enumerate(data):
            if key(heap, value) == key(heap, args[1]):
                data.pop(index)
                heap.set_value(args[0], data)
                return Value(1)
        return Value(0)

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
        require_mutable(args[0])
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

    def map_remove(args, heap, trace):
        require_mutable(args[0])
        data = dict(heap.get_value(args[0]))
        old = data.pop(key(heap, args[1]), 0)
        heap.set_value(args[0], data)
        return ObjectRef(old)

    def add_all(args, heap, trace):
        require_mutable(args[0])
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
        registry[owner + "remove(Ljava/lang/Object;)Z"] = remove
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
        registry[owner + "remove(Ljava/lang/Object;)Ljava/lang/Object;"] = map_remove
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
        registry["Ljava/util/Collections;->unmodifiable" + kind + "(" + desc + ")" + desc] = (
            unmodifiable)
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
    import threading
    import time

    def text(heap, handle):
        return heap.get_value(handle) if handle else None

    def string(heap, value):
        return ObjectRef(heap.allocate("Ljava/lang/String;", value))

    def reference_init(args, heap, trace):
        heap.set_value(args[0], args[1])
        return VOID

    def reference_get(args, heap, trace):
        return ObjectRef(heap.get_value(args[0]) or 0)

    def reference_clear(args, heap, trace):
        heap.set_value(args[0], 0)
        return VOID

    for owner in ("Ljava/lang/ref/WeakReference;", "Ljava/lang/ref/Reference;"):
        registry[owner + "->get()Ljava/lang/Object;"] = reference_get
        registry[owner + "->clear()V"] = reference_clear
    registry["Ljava/lang/ref/WeakReference;-><init>(Ljava/lang/Object;)V"] = reference_init
    registry["Ljava/lang/ref/WeakReference;-><init>(Ljava/lang/Object;Ljava/lang/ref/ReferenceQueue;)V"] = reference_init

    def string_charset(args, heap, trace):
        data = bytes(value & 255 for value in heap.get_array(args[1]))
        charset = heap.get_value(args[2]) if args[2] else "UTF-8"
        heap.set_value(args[0], data.decode(charset or "UTF-8", errors="replace"))
        return VOID

    registry["Ljava/lang/String;-><init>([BLjava/nio/charset/Charset;)V"] = string_charset

    def string_bytes(args, heap, trace):
        charset = heap.get_value(args[1]) if len(args) > 1 and args[1] else "UTF-8"
        data = heap.get_value(args[0]).encode(charset or "UTF-8", errors="replace")
        handle = heap.allocate_array("[B", len(data))
        heap.get_array(handle)[:] = [value if value < 128 else value - 256 for value in data]
        return ObjectRef(handle)

    registry["Ljava/lang/String;->getBytes()[B"] = string_bytes
    registry["Ljava/lang/String;->getBytes(Ljava/nio/charset/Charset;)[B"] = string_bytes
    registry["Ljava/lang/Integer;->toHexString(I)Ljava/lang/String;"] = (
        lambda args, heap, trace: string(heap, format(args[0] & 0xFFFFFFFF, "x")))
    registry["Ljava/lang/StringBuilder;-><init>(I)V"] = (
        lambda args, heap, trace: (heap.set_value(args[0], ""), VOID)[1])

    def digest_instance(args, heap, trace):
        import hashlib
        from dextrace.vm.signals import _ThrowSignal

        name = heap.get_value(args[0]).lower().replace("-", "")
        try:
            state = hashlib.new(name)
            if not state.digest_size:
                raise ValueError("variable-length digest is not supported")
        except ValueError as error:
            raise _ThrowSignal("Ljava/security/NoSuchAlgorithmException;") from error
        return ObjectRef(heap.allocate("Ljava/security/MessageDigest;", state))

    def digest_update(args, heap, trace):
        state = heap.get_value(args[0])
        state.update(bytes(value & 255 for value in heap.get_array(args[1])))
        return VOID

    def digest_bytes(args, heap, trace):
        import hashlib

        state = heap.get_value(args[0])
        if len(args) > 1:
            state.update(bytes(value & 255 for value in heap.get_array(args[1])))
        digest = state.digest()
        heap.set_value(args[0], hashlib.new(state.name))
        handle = heap.allocate_array("[B", len(digest))
        heap.get_array(handle)[:] = [value if value < 128 else value - 256 for value in digest]
        return ObjectRef(handle)

    registry["Ljava/security/MessageDigest;->getInstance(Ljava/lang/String;)Ljava/security/MessageDigest;"] = digest_instance
    registry["Ljava/security/MessageDigest;->update([B)V"] = digest_update
    registry["Ljava/security/MessageDigest;->digest()[B"] = digest_bytes
    registry["Ljava/security/MessageDigest;->digest([B)[B"] = digest_bytes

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
    def append_chars(ranged):
        def run(args, heap, trace):
            part = text(heap, args[1]) if args[1] else "null"
            if ranged:
                part = part[args[2]:args[3]]
            current = text(heap, args[0]) or ""
            if len(current) + len(part) > 1024 * 1024:
                raise ValueError("DEX string limit exceeded")
            heap.set_value(args[0], current + part)
            return ObjectRef(args[0])
        return run

    registry["Ljava/lang/StringBuilder;->append(Ljava/lang/CharSequence;)Ljava/lang/StringBuilder;"] = (
        append_chars(False))
    registry["Ljava/lang/StringBuilder;->append(Ljava/lang/CharSequence;II)Ljava/lang/StringBuilder;"] = (
        append_chars(True))
    for params in ("C", "Ljava/lang/CharSequence;", "Ljava/lang/CharSequence;II"):
        signature = "Ljava/lang/StringBuilder;->append(" + params + ")"
        implementation = registry.get(signature + "Ljava/lang/StringBuilder;")
        if implementation is not None:
            registry[signature + "Ljava/lang/Appendable;"] = implementation

    def main_looper(args, heap, trace):
        return ObjectRef(heap.allocate("Landroid/os/Looper;"))

    def handler_init(args, heap, trace):
        heap.set_value(args[0], args[1] if len(args) > 1 else 0)
        return VOID

    pending = {}
    pending_lock = threading.RLock()

    def post(args, heap, trace):
        handler, handle = args[0], args[1]
        if not handle:
            raise ValueError("Null runnable")
        desc = heap.get_class(handle)
        sig = desc + "->run()V"
        if sig not in module.methods:
            raise ValueError("DEX runnable has no run method")
        from dex_bridge import DexObject
        obj = DexObject(module, handle)
        plugin = None
        if not module.isolated:
            from extera_host import current_plugin_id
            plugin = current_plugin_id()
        delay = 0
        if len(args) > 2:
            delay = args[2] & 0xFFFFFFFF
            if len(args) > 3:
                delay |= (args[3] & 0xFFFFFFFF) << 32
                if delay & (1 << 63):
                    delay -= 1 << 64
            delay = max(0, delay)
        token = object()
        with pending_lock:
            pending.setdefault(handler, {}).setdefault(handle, {})[token] = None

        def run():
            with pending_lock:
                callbacks = pending.get(handler)
                tokens = callbacks.get(handle) if callbacks is not None else None
                if tokens is None or token not in tokens:
                    return
                tokens.pop(token, None)
                if not tokens:
                    callbacks.pop(handle, None)
                    if not callbacks:
                        pending.pop(handler, None)
            if plugin is not None:
                from extera_host import _plugin_context
                with _plugin_context(plugin):
                    module.invoke(sig, obj, ())
            else:
                module.invoke(sig, obj, ())

        if module.isolated:
            try:
                scheduled = module.schedule_callback(run, delay)
            except ValueError:
                with pending_lock:
                    callbacks = pending.get(handler)
                    tokens = callbacks.get(handle) if callbacks is not None else None
                    if tokens is not None:
                        tokens.pop(token, None)
                        if not tokens:
                            callbacks.pop(handle, None)
                            if not callbacks:
                                pending.pop(handler, None)
                return Value(0)
            with pending_lock:
                callbacks = pending.get(handler)
                tokens = callbacks.get(handle) if callbacks is not None else None
                if scheduled is None:
                    if tokens is not None:
                        tokens.pop(token, None)
                        if not tokens:
                            callbacks.pop(handle, None)
                            if not callbacks:
                                pending.pop(handler, None)
                    return Value(0)
            # A zero-delay timer may finish before schedule_callback returns.
            with pending_lock:
                callbacks = pending.get(handler)
                tokens = callbacks.get(handle) if callbacks is not None else None
                if tokens is not None and token in tokens:
                    tokens[token] = scheduled
                    keep = True
                else:
                    keep = False
            if keep:
                return Value(1)
            else:
                module.cancel_callback(scheduled)
        else:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(run, delay)
        return Value(1)

    def remove_callbacks(args, heap, trace):
        handler, handle = args[0], args[1]
        with pending_lock:
            callbacks = pending.get(handler)
            tokens = callbacks.pop(handle, {}) if callbacks is not None else {}
            if callbacks is not None and not callbacks:
                pending.pop(handler, None)
        if module.isolated:
            for scheduled in tokens.values():
                if scheduled is not None:
                    module.cancel_callback(scheduled)
        return VOID

    def execute(args, heap, trace):
        from dex_bridge import DexObject

        handle = args[1]
        if not handle:
            raise ValueError("Null runnable")
        owner = heap.get_class(handle)
        seen = set()
        while owner and owner not in seen and owner + "->run()V" not in module.methods:
            seen.add(owner)
            owner = module._vm._hierarchy._superclass.get(owner)
        sig = (owner or "") + "->run()V"
        if sig not in module.methods:
            raise ValueError("DEX runnable has no run method")
        plugin = None
        if not module.isolated:
            from extera_host import current_plugin_id
            plugin = current_plugin_id()
        obj = DexObject(module, handle)

        def run():
            if plugin is not None:
                from extera_host import _plugin_context
                with _plugin_context(plugin):
                    module.invoke(sig, obj, ())
            else:
                module.invoke(sig, obj, ())

        if module.isolated:
            try:
                module.schedule_callback(run, 0)
            except ValueError:
                return VOID
            return VOID
        else:
            import threading
            from extera_host import log
            def host_run():
                try:
                    run()
                except Exception as error:
                    log(f"DEX background task failed: {error!r}")
            threading.Thread(target=host_run, name="oxDesktop DEX task", daemon=True).start()
        return VOID

    def run_runnable(args, heap, trace):
        from dex_bridge import DexObject, _External

        handle = args[0]
        value = heap.get_value(handle)
        if isinstance(value, _External):
            callback = getattr(value.value, "run", value.value)
            callback()
        else:
            owner = heap.get_class(handle)
            sig = owner + "->run()V"
            if sig not in module.methods:
                raise ValueError("DEX runnable has no run method")
            module.invoke(sig, DexObject(module, handle), ())
        return VOID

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
    registry["Landroid/os/Handler;->removeCallbacks(Ljava/lang/Runnable;)V"] = remove_callbacks
    registry["Ljava/util/concurrent/Executor;->execute(Ljava/lang/Runnable;)V"] = execute
    registry["Ljava/lang/Runnable;->run()V"] = run_runnable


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


def register_json(registry):
    import json
    import struct
    from dextrace.vm.android_stubs import VOID, ObjectRef, Value, Wide
    from dextrace.vm.signals import _ThrowSignal

    def wrap(heap, value):
        if isinstance(value, dict):
            desc = "Lorg/json/JSONObject;"
        elif isinstance(value, list):
            desc = "Lorg/json/JSONArray;"
        elif isinstance(value, bool):
            desc = "Ljava/lang/Boolean;"
        elif isinstance(value, int):
            desc = "Ljava/lang/Long;"
        elif isinstance(value, float):
            desc = "Ljava/lang/Double;"
        elif isinstance(value, str):
            desc = "Ljava/lang/String;"
        else:
            return ObjectRef(0)
        return ObjectRef(heap.allocate(desc, value))

    def init(args, heap, trace):
        try:
            value = json.loads(heap.get_value(args[1])) if len(args) > 1 else {}
            if not isinstance(value, dict):
                raise ValueError()
        except (ValueError, TypeError) as error:
            raise _ThrowSignal("Lorg/json/JSONException;") from error
        heap.set_value(args[0], value)
        return VOID

    def get(kind, fallback=False):
        def run(args, heap, trace):
            data = heap.get_value(args[0])
            key = args[1] if isinstance(data, list) else heap.get_value(args[1])
            value = (data[key] if 0 <= key < len(data) else None) if isinstance(data, list) else data.get(key)
            default = args[2] if fallback and len(args) > 2 else 0
            if kind == "object":
                return wrap(heap, value) if isinstance(value, dict) else ObjectRef(0)
            if kind == "array":
                return wrap(heap, value) if isinstance(value, list) else ObjectRef(0)
            if kind == "string":
                return wrap(heap, str(value).lower() if isinstance(value, bool) else str(value)) if value is not None else ObjectRef(default)
            if kind == "bool":
                return Value(int(value if isinstance(value, bool) else default))
            if kind == "int":
                return Value(value if isinstance(value, int) else default)
            if kind == "long":
                default |= args[3] << 32 if len(args) > 3 else 0
                return Wide(value if isinstance(value, int) else default)
            if kind == "double":
                bits = (default | (args[3] << 32)) if len(args) > 3 else 0
                number = value if isinstance(value, (int, float)) else struct.unpack("<d", struct.pack("<Q", bits))[0]
                return Wide(struct.unpack("<Q", struct.pack("<d", float(number)))[0])
        return run

    def put(kind):
        def run(args, heap, trace):
            data = heap.get_value(args[0])
            key = heap.get_value(args[1])
            value = args[2]
            if kind == "object":
                value = heap.get_value(value) if value else None
            elif kind == "long":
                value |= args[3] << 32
            data[key] = value
            return ObjectRef(args[0])
        return run

    def keys(args, heap, trace):
        handles = [wrap(heap, key).handle for key in heap.get_value(args[0])]
        return ObjectRef(heap.allocate("Ljava/util/Iterator;", (handles, 0)))

    owner = "Lorg/json/JSONObject;->"
    registry[owner + "<init>()V"] = init
    registry[owner + "<init>(Ljava/lang/String;)V"] = init
    registry[owner + "has(Ljava/lang/String;)Z"] = lambda a, h, t: Value(int(h.get_value(a[1]) in h.get_value(a[0])))
    registry[owner + "keys()Ljava/util/Iterator;"] = keys
    registry[owner + "toString()Ljava/lang/String;"] = lambda a, h, t: wrap(h, json.dumps(h.get_value(a[0]), ensure_ascii=False))
    for name, result, kind in (("optJSONObject", "Lorg/json/JSONObject;", "object"),
                               ("optJSONArray", "Lorg/json/JSONArray;", "array")):
        registry[owner + name + "(Ljava/lang/String;)" + result] = get(kind)
    for name, param, result, kind in (("optString", "Ljava/lang/String;", "Ljava/lang/String;", "string"),
                                      ("optBoolean", "Z", "Z", "bool"),
                                      ("optInt", "I", "I", "int"),
                                      ("optLong", "J", "J", "long")):
        registry[owner + name + "(Ljava/lang/String;" + param + ")" + result] = get(kind, True)
    for param, kind in (("I", "int"), ("J", "long"), ("Ljava/lang/Object;", "object")):
        registry[owner + "put(Ljava/lang/String;" + param + ")Lorg/json/JSONObject;"] = put(kind)
    owner = "Lorg/json/JSONArray;->"
    registry[owner + "length()I"] = lambda a, h, t: Value(len(h.get_value(a[0])))
    registry[owner + "optJSONObject(I)Lorg/json/JSONObject;"] = get("object")
    registry[owner + "optDouble(ID)D"] = get("double", True)
    registry[owner + "optString(ILjava/lang/String;)Ljava/lang/String;"] = get("string", True)


def register_network(registry, module):
    from dextrace.vm.android_stubs import VOID, ObjectRef, Value
    from dextrace.vm.signals import _ThrowSignal
    from io import BytesIO
    from urllib.parse import urlsplit
    from urllib.request import Request, urlopen

    def initialize(args, heap, trace):
        url = heap.get_value(args[1])
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise _ThrowSignal("Ljava/net/MalformedURLException;")
        heap.set_value(args[0], {"url": url, "headers": {}, "timeout": 10, "cache": True})
        return VOID

    def connection(args, heap, trace):
        return ObjectRef(args[0])

    def timeout(args, heap, trace):
        heap.get_value(args[0])["timeout"] = max(1, min(30, args[1] / 1000))
        return VOID

    def header(args, heap, trace):
        heap.get_value(args[0])["headers"][heap.get_value(args[1])] = heap.get_value(args[2])
        return VOID

    def cache(args, heap, trace):
        heap.get_value(args[0])["cache"] = bool(args[1])
        return VOID

    def stream(args, heap, trace):
        state = heap.get_value(args[0])
        try:
            with module._lock.suspended():
                if module.isolated:
                    from isolated_requests import Session

                    with Session().request("GET", state["url"], headers=state["headers"],
                                           timeout=state["timeout"], stream=True) as response:
                        response.raise_for_status()
                        chunks = []
                        size = 0
                        for chunk in response.iter_content():
                            size += len(chunk)
                            if size > 8 * 1024 * 1024:
                                raise ValueError("DEX network response exceeds limit")
                            chunks.append(chunk)
                        data = b"".join(chunks)
                else:
                    request = Request(state["url"], headers=state["headers"])
                    with urlopen(request, timeout=state["timeout"]) as response:
                        data = response.read(8 * 1024 * 1024 + 1)
            if len(data) > 8 * 1024 * 1024:
                raise ValueError("DEX network response exceeds limit")
        except (OSError, ValueError) as error:
            raise _ThrowSignal("Ljava/io/IOException;") from error
        return ObjectRef(heap.allocate("Ljava/io/InputStream;", BytesIO(data)))

    def read(args, heap, trace):
        source = heap.get_value(args[0])
        target = heap.get_array(args[1])
        offset, length = (args[2], args[3]) if len(args) > 2 else (0, len(target))
        if offset < 0 or length < 0 or offset + length > len(target):
            raise _ThrowSignal("Ljava/lang/IndexOutOfBoundsException;")
        data = source.read(length)
        target[offset:offset + len(data)] = [b if b < 128 else b - 256 for b in data]
        return Value(len(data) if data or not length else -1)

    registry["Ljava/net/URL;-><init>(Ljava/lang/String;)V"] = initialize
    registry["Ljava/net/URL;->openConnection()Ljava/net/URLConnection;"] = connection
    owner = "Ljava/net/URLConnection;->"
    registry[owner + "setConnectTimeout(I)V"] = timeout
    registry[owner + "setReadTimeout(I)V"] = timeout
    registry[owner + "setRequestProperty(Ljava/lang/String;Ljava/lang/String;)V"] = header
    registry[owner + "setUseCaches(Z)V"] = cache
    registry[owner + "getInputStream()Ljava/io/InputStream;"] = stream
    for owner in ("Ljava/io/InputStream;->", "Ljava/io/FileInputStream;->"):
        registry[owner + "read([B)I"] = read
        registry[owner + "read([BII)I"] = read
        registry[owner + "close()V"] = lambda args, heap, trace: (heap.get_value(args[0]).close(), VOID)[1]


def register_files(registry, module):
    from dextrace.vm.android_stubs import VOID, ObjectRef, Value, Wide
    from dextrace.vm.signals import _ThrowSignal
    from io import BytesIO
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

    def bytes_init(args, heap, trace):
        heap.set_value(args[0], BytesIO())
        return VOID

    def byte_array(args, heap, trace):
        data = heap.get_value(args[0]).getvalue()
        handle = heap.allocate_array("[B", len(data))
        heap.get_array(handle)[:] = [b if b < 128 else b - 256 for b in data]
        return ObjectRef(handle)

    def binary_write(args, heap, trace):
        stream = heap.get_value(args[0])
        data = heap.get_array(args[1])
        offset, length = (args[2], args[3]) if len(args) > 2 else (0, len(data))
        if offset < 0 or length < 0 or offset + length > len(data):
            raise _ThrowSignal("Ljava/lang/IndexOutOfBoundsException;")
        if stream.tell() + length > limit * 8:
            raise _ThrowSignal("Ljava/io/IOException;")
        stream.write(bytes(b & 255 for b in data[offset:offset + length]))
        return VOID

    def binary_open(write):
        def run(args, heap, trace):
            try:
                path = checked(path_arg(heap, args[1]))
                stream = path.open("wb" if write else "rb")
            except OSError as error:
                raise _ThrowSignal("Ljava/io/FileNotFoundException;") from error
            heap.set_value(args[0], stream)
            return VOID
        return run

    def file_length(args, heap, trace):
        try:
            return Wide(checked(path_arg(heap, args[0])).stat().st_size)
        except OSError:
            return Wide(0)

    def list_files(args, heap, trace):
        path = checked(path_arg(heap, args[0]))
        try:
            children = list(path.iterdir())[:10000]
        except OSError:
            return ObjectRef(0)
        handle = heap.allocate_array("[Ljava/io/File;", len(children))
        heap.get_array(handle)[:] = [
            heap.allocate("Ljava/io/File;", str(child)) for child in children]
        return ObjectRef(handle)

    def rename_file(args, heap, trace):
        source = checked(path_arg(heap, args[0]))
        target = checked(path_arg(heap, args[1]))
        try:
            source.replace(target)
            return Value(1)
        except OSError:
            return Value(0)

    def delete_file(args, heap, trace):
        path = checked(path_arg(heap, args[0]))
        try:
            path.rmdir() if path.is_dir() else path.unlink()
            return Value(1)
        except OSError:
            return Value(0)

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
    registry[owner + "length()J"] = file_length
    registry[owner + "listFiles()[Ljava/io/File;"] = list_files
    registry[owner + "renameTo(Ljava/io/File;)Z"] = rename_file
    registry[owner + "delete()Z"] = delete_file
    owner = "Ljava/io/ByteArrayOutputStream;->"
    registry[owner + "<init>()V"] = bytes_init
    registry[owner + "<init>(I)V"] = bytes_init
    registry[owner + "toByteArray()[B"] = byte_array
    registry[owner + "write([BII)V"] = binary_write
    for cls, write in (("FileInputStream", False), ("FileOutputStream", True)):
        owner = "Ljava/io/" + cls + ";->"
        for param in ("Ljava/lang/String;", "Ljava/io/File;"):
            registry[owner + "<init>(" + param + ")V"] = binary_open(write)
        registry[owner + "close()V"] = close
        if write:
            registry[owner + "write([B)V"] = binary_write
            registry[owner + "flush()V"] = flush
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
