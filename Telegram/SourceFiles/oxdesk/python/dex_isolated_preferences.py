"""Android SharedPreferences backed by the isolated plugin's settings store."""

import hashlib
import threading

from dextrace.vm.android_stubs import ObjectRef, Value, Wide, VOID


_PREFIX = "__android_preferences__"
_MAX_INDEX_KEYS = 100
_MAX_KEY_BYTES = 96
_LOCKS_GUARD = threading.RLock()
_LOCKS = {}


def _name_token(name):
    return hashlib.sha256(str(name).encode("utf-8", "replace")).hexdigest()[:20]


class SharedPreferencesContext:
    _java_name = "android.content.Context"

    def getSharedPreferences(self, name, mode=0):
        del mode
        return SharedPreferences(name)


class SharedPreferences:
    _java_name = "android.content.SharedPreferences"

    def __init__(self, name):
        self._name = _name_token(name)
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(self._name, threading.RLock())

    def _value_key(self, key):
        return "%s:%s:%s" % (_PREFIX, self._name, _name_token(key))

    def _index_key(self):
        return "%s:%s:index" % (_PREFIX, self._name)

    @staticmethod
    def _call(capability, args):
        import isolated_compat
        return isolated_compat._call(capability, args)

    def _read_index(self):
        value = self._call("settings.get", {"key": self._index_key()})
        if not isinstance(value, list):
            return []
        return [item for item in value
                if isinstance(item, str)
                and 0 < len(item.encode("utf-8")) <= _MAX_KEY_BYTES][:_MAX_INDEX_KEYS]

    def _get(self, key, default=None):
        key = str(key)
        if len(key.encode("utf-8")) > _MAX_KEY_BYTES:
            return default
        return self._call("settings.get", {"key": self._value_key(key)})

    def contains(self, key):
        return self._get(key, None) is not None

    def getString(self, key, default=None):
        value = self._get(key, None)
        return value if isinstance(value, str) else default

    def getLong(self, key, default=0):
        value = self._get(key, None)
        return int(value) if type(value) is int else int(default)

    def getInt(self, key, default=0):
        value = self._get(key, None)
        return int(value) if type(value) is int else int(default)

    def getBoolean(self, key, default=False):
        value = self._get(key, None)
        return value if type(value) is bool else bool(default)

    def getFloat(self, key, default=0.0):
        value = self._get(key, None)
        return float(value) if type(value) in (int, float) else float(default)

    def getStringSet(self, key, default=None):
        value = self._get(key, None)
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return set(value)
        return default

    def getAll(self):
        values = {}
        for key in self._read_index():
            value = self._get(key, None)
            if isinstance(value, (str, bool, int)):
                values[key] = value
        return values

    def edit(self):
        return SharedPreferencesEditor(self)


class SharedPreferencesEditor:
    _java_name = "android.content.SharedPreferences$Editor"

    def __init__(self, preferences):
        self._preferences = preferences
        self._changes = {}
        self._removed = set()
        self._clear = False

    def _put(self, key, value):
        key = str(key)
        if len(key.encode("utf-8")) > _MAX_KEY_BYTES:
            raise ValueError("SharedPreferences key is too long")
        if isinstance(value, str) and len(value.encode("utf-8")) > 15000:
            raise ValueError("SharedPreferences string exceeds plugin settings limit")
        self._changes[key] = value
        self._removed.discard(key)
        return self

    def putString(self, key, value):
        if value is not None and not isinstance(value, str):
            raise TypeError("SharedPreferences string value required")
        return self._put(key, value)

    def putLong(self, key, value):
        return self._put(key, int(value))

    def putInt(self, key, value):
        return self._put(key, int(value))

    def putBoolean(self, key, value):
        return self._put(key, bool(value))

    def putFloat(self, key, value):
        return self._put(key, float(value))

    def putStringSet(self, key, value):
        if value is not None and not all(isinstance(item, str) for item in value):
            raise TypeError("SharedPreferences string set required")
        return self._put(key, sorted(set(value)) if value is not None else None)

    def remove(self, key):
        key = str(key)
        self._changes.pop(key, None)
        self._removed.add(key)
        return self

    def clear(self):
        self._clear = True
        return self

    def _commit(self):
        prefs = self._preferences
        with prefs._lock:
            known = prefs._read_index()
            keys = [] if self._clear else list(known)
            if self._clear:
                for key in known:
                    self._call("settings.set", {
                        "key": prefs._value_key(key), "value": None})
            for key in self._removed:
                self._call("settings.set", {
                    "key": prefs._value_key(key), "value": None})
                keys = [item for item in keys if item != key]
            for key, value in self._changes.items():
                if value is None:
                    self._call("settings.set", {
                        "key": prefs._value_key(key), "value": None})
                    keys = [item for item in keys if item != key]
                    continue
                if key not in keys:
                    if len(keys) >= _MAX_INDEX_KEYS:
                        raise ValueError("SharedPreferences entry limit exceeded")
                    keys.append(key)
                self._call("settings.set", {
                    "key": prefs._value_key(key), "value": value})
            self._call("settings.set", {"key": prefs._index_key(), "value": keys})
        self._changes.clear()
        self._removed.clear()
        self._clear = False
        return True

    def commit(self):
        return self._commit()

    def apply(self):
        self._commit()

    @staticmethod
    def _call(capability, args):
        return SharedPreferences._call(capability, args)


def register(registry, module, resolver):
    """Install only the safe preference methods referenced by this DEX."""
    from dex_bridge import DexObject

    def bind(cls, method, params, result):
        owner = "L" + cls._java_name.replace(".", "/") + ";"
        sig = owner + "->" + method + params + result
        def run(words, heap, trace):
            index = 1
            args = []
            for descriptor in _descriptors(params):
                word = words[index]
                index += 1
                if descriptor in ("J", "D"):
                    word |= words[index] << 32
                    index += 1
                value = module._from_vm(word, descriptor)
                if descriptor == "Ljava/util/Set;" and isinstance(value, DexObject):
                    value = {module._from_vm(item, "Ljava/lang/Object;")
                             for item in heap.get_value(word)}
                args.append(value)
            target = module._from_vm(words[0], "Ljava/lang/Object;")
            value = getattr(target, method)(*args)
            if result == "V":
                return VOID
            if result == "Z":
                return Value(int(bool(value)))
            if result in ("I", "J"):
                return Wide(int(value)) if result == "J" else Value(int(value))
            if isinstance(value, DexObject) and value.module is module:
                return ObjectRef(value.handle)
            if result == "Ljava/util/Set;" and isinstance(value, set):
                members = [module._to_vm(item, "Ljava/lang/String;")
                           for item in sorted(value)]
                return ObjectRef(heap.allocate("Ljava/util/HashSet;", members))
            if result == "Ljava/util/Map;" and isinstance(value, dict):
                members = {}
                for key, item in value.items():
                    key_handle = module._to_vm(str(key), "Ljava/lang/String;")
                    value_handle = module._to_vm(item, "Ljava/lang/Object;")
                    key_value = ("Ljava/lang/String;", str(key))
                    members[key_value] = value_handle
                return ObjectRef(heap.allocate("Ljava/util/HashMap;", members))
            handle = module._to_vm(value, result)
            return ObjectRef(handle)
        registry[sig] = run

    def _descriptors(signature):
        result = []
        i = 0
        while i < len(signature):
            start = i
            while signature[i] == "[":
                i += 1
            if signature[i] == "L":
                i = signature.index(";", i) + 1
            else:
                i += 1
            result.append(signature[start:i])
        return result

    # Context is a synthetic worker-local value, installed in the DEX's
    # ApplicationLoader.applicationContext static field below.
    bind(SharedPreferencesContext, "getSharedPreferences",
         "Ljava/lang/String;I", "Landroid/content/SharedPreferences;")
    for method, params, result in (
            ("getString", "Ljava/lang/String;Ljava/lang/String;", "Ljava/lang/String;"),
            ("getLong", "Ljava/lang/String;J", "J"),
            ("getInt", "Ljava/lang/String;I", "I"),
            ("getBoolean", "Ljava/lang/String;Z", "Z"),
            ("getFloat", "Ljava/lang/String;F", "F"),
            ("getStringSet", "Ljava/lang/String;Ljava/util/Set;", "Ljava/util/Set;"),
            ("getAll", "", "Ljava/util/Map;"),
            ("contains", "Ljava/lang/String;", "Z"),
            ("edit", "", "Landroid/content/SharedPreferences$Editor;")):
        bind(SharedPreferences, method, params, result)
    for method, params, result in (
            ("putString", "Ljava/lang/String;Ljava/lang/String;", "Landroid/content/SharedPreferences$Editor;"),
            ("putLong", "Ljava/lang/String;J", "Landroid/content/SharedPreferences$Editor;"),
            ("putInt", "Ljava/lang/String;I", "Landroid/content/SharedPreferences$Editor;"),
            ("putBoolean", "Ljava/lang/String;Z", "Landroid/content/SharedPreferences$Editor;"),
            ("putFloat", "Ljava/lang/String;F", "Landroid/content/SharedPreferences$Editor;"),
            ("putStringSet", "Ljava/lang/String;Ljava/util/Set;", "Landroid/content/SharedPreferences$Editor;"),
            ("remove", "Ljava/lang/String;", "Landroid/content/SharedPreferences$Editor;"),
            ("clear", "", "Landroid/content/SharedPreferences$Editor;"),
            ("commit", "", "Z"),
            ("apply", "", "V")):
        bind(SharedPreferencesEditor, method, params, result)

    field = "Lorg/telegram/messenger/ApplicationLoader;->applicationContext:Landroid/content/Context;"
    if any(resolver.get_field_sig(i) == field for i in range(resolver._hdr.field_ids_size)):
        module._vm._static_fields[field] = module._to_vm(
            SharedPreferencesContext(), "Landroid/content/Context;")
