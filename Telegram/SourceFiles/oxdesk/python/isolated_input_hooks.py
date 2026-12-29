"""Value-only input hooks available to isolated plugins."""

METHODS = {
    "ChatActivity": frozenset(("onResume", "onPause")),
    "SendMessagesHelper": frozenset(("sendMessage",)),
    "MessagesController": frozenset((
        "processNewMessages", "getSavedTagName", "renameSavedReactionTag",
    )),
    "ChatActivityEnterView": frozenset((
        "onAttachedToWindow", "checkSendButton", "sendMessage",
        "sendMessageInternal", "setEditingMessageObject", "setFieldText",
        "updateFieldHint",
    )),
    "EditTextBoldCursor": frozenset(("setHintText",)),
    "EditTextEmoji": frozenset(("onResume", "openKeyboard", "onDestroy")),
    "PhotoViewerCaptionEnterView": frozenset((
        "onCreate", "setFieldText", "openKeyboard", "onDestroy", "onResume",
    )),
}

TARGETS = {
    **{name: (("ChatActivityEnterView", name),)
       for name in METHODS["ChatActivityEnterView"]},
    "setHintText": (("EditTextBoldCursor", "setHintText"),),
    "chatAttached": (("ChatActivityEnterView", "onAttachedToWindow"),),
    "chatResume": (("ChatActivity", "onResume"),),
    "chatPause": (("ChatActivity", "onPause"),),
    "emojiResume": (("EditTextEmoji", "onResume"),),
    "emojiDestroy": (("EditTextEmoji", "onDestroy"),),
    "captionCreate": (("PhotoViewerCaptionEnterView", "onCreate"),),
    "captionSetFieldText": (("PhotoViewerCaptionEnterView", "setFieldText"),),
    "captionOpenKeyboard": (
        ("PhotoViewerCaptionEnterView", "openKeyboard"),
        ("EditTextEmoji", "openKeyboard"),
    ),
    "captionDestroy": (
        ("PhotoViewerCaptionEnterView", "onDestroy"),
        ("EditTextEmoji", "onDestroy"),
    ),
    "captionResume": (
        ("PhotoViewerCaptionEnterView", "onResume"),
        ("EditTextEmoji", "onResume"),
    ),
}

MESSAGE_CLASSES = frozenset(("SendMessagesHelper", "MessagesController"))
CLASS_MODULES = {
    name: ("org.telegram.messenger" if name in MESSAGE_CLASSES else
           "org.telegram.ui" if name == "ChatActivity" else
           "org.telegram.ui.Components")
    for name in METHODS
}
CLASS_NAMES = {name: module + "." + name for name, module in CLASS_MODULES.items()}
MAX_HOOKS = 32


def valid_hooks(value):
    return (
        isinstance(value, list) and len(value) <= MAX_HOOKS
        and all(isinstance(item, list) and len(item) == 2
                and isinstance(item[0], str) and isinstance(item[1], str)
                and item[0] not in MESSAGE_CLASSES
                and item[1] in METHODS.get(item[0], ())
                for item in value)
    )


class InputMethod:
    def __init__(self, owner, name):
        self.owner = owner
        self.name = name

    def getName(self):
        return self.name

    def getDeclaringClass(self):
        return self.owner

    def setAccessible(self, value):
        pass


class InputClass:
    def __init__(self, name):
        name = next((key for key, value in CLASS_NAMES.items() if value == name), name)
        if name not in METHODS:
            raise LookupError("Input class is unavailable in isolation: " + name)
        self.name = name

    def getInstance(self, account=0):
        if self.name != "MessagesController" or account != 0:
            raise LookupError("Controller is unavailable in isolation")
        from isolated_compat import SavedTagsController
        return SavedTagsController()

    def getClass(self):
        return self

    def getName(self):
        return CLASS_NAMES[self.name]

    def getSimpleName(self):
        return self.name

    def getDeclaredMethods(self):
        return [InputMethod(self, name) for name in sorted(METHODS[self.name])]

    getMethods = getDeclaredMethods

    def getDeclaredMethod(self, name, *types):
        if name not in METHODS[self.name]:
            raise LookupError("Input method is unavailable in isolation: " + str(name))
        return InputMethod(self, name)

    getMethod = getDeclaredMethod


def resolve_method(name):
    owner, _, method = name.rpartition(".")
    matches = [
        InputClass(key).getDeclaredMethod(method)
        for key, names in METHODS.items()
        if method in names and (
            not owner or owner in (key, CLASS_NAMES[key]))
    ]
    if len(matches) != 1:
        raise LookupError("Hook method is missing or ambiguous: " + name)
    return matches[0]


class InputMessage:
    def __init__(self, message_id):
        self.id = message_id

    def getId(self):
        return self.id


class InputView:
    def __init__(self, owner, text, actions, chat, dialog):
        self.owner = owner
        self.text = text
        self.actions = actions
        self.chat = chat
        self.dialog = dialog

    def _action(self, operation, value=""):
        if not self.chat:
            raise PermissionError("Caption controls are read-only in isolation")
        if len(self.actions) >= 4:
            raise ValueError("Too many input actions")
        value = str(value or "")
        if len(value) > 4096:
            raise ValueError("Input action text exceeds limit")
        self.actions.append([operation, value])

    def setText(self, text):
        self._action("set_text", text)
        self.text = str(text or "")

    def setFieldText(self, text, *args):
        self.setText(text)

    def setHintText(self, text, *args):
        self._action("hint", text)

    def setHint(self, text):
        self.setHintText(text)

    def requestFocus(self):
        self._action("focus")
        return True

    def checkSendButton(self, *args):
        self._action("check")

    def getClass(self):
        return self.owner

    def getDialogId(self):
        return self.dialog

    def getCurrentAccount(self):
        return 0

    def getChatActivityEnterView(self):
        if self.owner.name != "ChatActivity":
            raise AttributeError("Not a chat activity")
        return InputView(InputClass("ChatActivityEnterView"), self.text,
                         self.actions, self.chat, self.dialog)

    def getEditField(self):
        return self

    def getEditText(self):
        return self

    def getText(self):
        if self.text is None:
            raise LookupError("Input text is unavailable for this event")
        return self.text


class InputParam:
    def __init__(self, owner, method, args, text, chat, dialog):
        self.method = InputMethod(owner, method)
        self.actions = []
        self.thisObject = InputView(owner, text, self.actions, chat, dialog)
        self.args = args
        self.returnEarly = False
        self._result = None

    def setResult(self, value):
        self._result = value
        self.returnEarly = True

    def getResult(self):
        return self._result

    def getArgs(self):
        return self.args

    def getThisObject(self):
        return self.thisObject


class _JavaInteger(int):
    TYPE = "int"

    def intValue(self):
        return int(self)

    longValue = intValue

    @classmethod
    def valueOf(cls, value):
        return cls(value)


class _JavaLong(_JavaInteger):
    TYPE = "long"


class _JavaFloat(float):
    TYPE = "float"

    def floatValue(self):
        return float(self)

    @classmethod
    def valueOf(cls, value):
        return cls(value)


class _JavaBoolean(int):
    TYPE = "boolean"
    TRUE = True
    FALSE = False

    def booleanValue(self):
        return bool(self)

    @classmethod
    def valueOf(cls, value):
        return cls(str(value).lower() == "true" if isinstance(value, str) else bool(value))


class _JavaClass:
    @staticmethod
    def forName(name):
        return InputClass(str(name))


_language = None


def set_language(code):
    global _language
    _language = str(code or "") or None


_ISO_LANGUAGES = "aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu"


def iso_languages():
    return _ISO_LANGUAGES.split()


class _JavaLocale:
    def __init__(self, language="", country=""):
        self.language, self.country = str(language), str(country)

    @classmethod
    def getDefault(cls):
        if _language:
            return cls(*_language.replace("-", "_").split("_", 1))
        import locale
        parts = (locale.getlocale()[0] or "").split("_", 1)
        return cls(*parts)

    @staticmethod
    def getISOLanguages():
        return iso_languages()

    def getLanguage(self):
        return self.language

    def getCountry(self):
        return self.country

    def toString(self):
        return "_".join(part for part in (self.language, self.country) if part)


class _JavaSystem:
    """The local worker's clocks and object identities."""

    @staticmethod
    def identityHashCode(value):
        return 0 if value is None else id(value) & 0x7FFFFFFF

    @staticmethod
    def currentTimeMillis():
        import time
        return time.time_ns() // 1_000_000

    @staticmethod
    def nanoTime():
        import time
        return time.monotonic_ns()


_MAX_BYTE_ARRAY_BYTES = 16 * 1024 * 1024


class _ByteArrayOutputStream:
    """An in-memory Java-style output stream local to the worker."""

    def __init__(self, size=32):
        if not isinstance(size, int) or size < 0:
            raise ValueError("invalid initial capacity")
        self._data = bytearray()

    def write(self, data, offset=0, length=None):
        if isinstance(data, int):
            if offset != 0 or length is not None:
                raise TypeError("offset and length require a byte array")
            chunk = bytes((data & 0xFF,))
        else:
            if not isinstance(data, (bytes, bytearray, memoryview, list, tuple)):
                raise TypeError("a byte array is required")
            total = len(data)
            if not isinstance(offset, int) or (length is not None and not isinstance(length, int)):
                raise TypeError("offset and length must be integers")
            count = total - offset if length is None else length
            if offset < 0 or count < 0 or offset > total or count > total - offset:
                raise IndexError("byte array range is invalid")
            if count > _MAX_BYTE_ARRAY_BYTES - len(self._data):
                raise ValueError("byte array output exceeds size limit")
            selected = data[offset:offset + count]
            chunk = (bytes(value & 0xFF for value in selected)
                     if isinstance(selected, (list, tuple)) else bytes(selected))
        if len(chunk) > _MAX_BYTE_ARRAY_BYTES - len(self._data):
            raise ValueError("byte array output exceeds size limit")
        self._data.extend(chunk)

    def toByteArray(self):
        return bytes(self._data)

    def size(self):
        return len(self._data)

    def reset(self):
        self._data.clear()

    def toString(self, encoding="utf-8"):
        return self.toByteArray().decode(str(encoding), errors="replace")

    def flush(self):
        pass

    def close(self):
        pass


class _JavaArrayList(list):
    """In-worker representation of the common Java ArrayList operations."""

    def __init__(self, values=()):
        if isinstance(values, int):
            if values < 0:
                raise ValueError("negative capacity")
            values = ()
        super().__init__(values)

    def add(self, *args):
        if len(args) == 1:
            self.append(args[0])
            return True
        if len(args) == 2:
            index, value = args
            if not isinstance(index, int) or index < 0 or index > len(self):
                raise IndexError("index out of range")
            self.insert(index, value)
            return None
        raise TypeError("add expects a value or an index and value")

    def get(self, index):
        if index < 0:
            raise IndexError("index out of range")
        return self[index]

    def set(self, index, value):
        old = self.get(index)
        self[index] = value
        return old

    def size(self):
        return len(self)

    def isEmpty(self):
        return not self

    def contains(self, value):
        return value in self

    def toArray(self):
        return list(self)

    def addAll(self, values):
        values = list(values)
        self.extend(values)
        return bool(values)

    def remove(self, value):
        if isinstance(value, int) and not isinstance(value, bool):
            self.get(value)
            return self.pop(value)
        try:
            super().remove(value)
            return True
        except ValueError:
            return False


class _JavaHashMap(dict):
    """Worker-local map with the commonly used Java map methods."""

    def __init__(self, value=()):
        if isinstance(value, int):
            if value < 0:
                raise ValueError("negative capacity")
            value = ()
        super().__init__(value)

    def put(self, key, value):
        old = self.get(key)
        self[key] = value
        return old

    def putAll(self, values):
        self.update(values)

    def containsKey(self, key):
        return key in self

    def containsValue(self, value):
        return value in self.values()

    def size(self):
        return len(self)

    def isEmpty(self):
        return not self

    def keySet(self):
        return self.keys()

    def remove(self, key):
        return self.pop(key, None)


def _get_field(obj, name):
    if obj is None:
        return None
    try:
        return getattr(obj, name, None)
    except Exception:
        return None


def _set_field(obj, name, value):
    if obj is None:
        return False
    try:
        setattr(obj, name, value)
        return True
    except Exception:
        return False


def _java_array(_kind):
    def create(values):
        return [0] * values if isinstance(values, int) else list(values)
    return create


def modules():
    import types
    result = {}
    for name in ("java", "hook_utils", "org", "org.telegram", "org.telegram.ui",
                 "org.telegram.ui.Components", "org.telegram.messenger"):
        module = types.ModuleType(name)
        module.__path__ = []
        result[name] = module
        parent, _, child = name.rpartition(".")
        if parent:
            setattr(result[parent], child, module)
    from saved_tags import ReactionsLayoutInBubble

    def find_class(name):
        if name == "java.io.ByteArrayOutputStream":
            return _ByteArrayOutputStream
        if name == "java.lang.System":
            return _JavaSystem
        if name == "java.util.ArrayList":
            return _JavaArrayList
        if name == "java.util.HashMap":
            return _JavaHashMap
        if name == "org.telegram.ui.Components.Reactions.ReactionsLayoutInBubble$VisibleReaction":
            return ReactionsLayoutInBubble.VisibleReaction
        if name == "org.telegram.ui.Components.Reactions.ReactionsLayoutInBubble":
            return ReactionsLayoutInBubble
        return InputClass(name)

    result["java"].jclass = find_class
    result["java"].jarray = _java_array
    result["java"].cast = lambda _kind, value: value
    result["java"].jint = result["java"].jlong = result["java"].jbyte = int
    result["java"].jfloat = result["java"].jdouble = float
    result["java"].jboolean = bool
    for name in ("java.lang", "java.util", "java.io"):
        module = types.ModuleType(name)
        result[name] = module
        setattr(result["java"], name.rsplit(".", 1)[-1], module)
    result["java.lang"].Integer = _JavaInteger
    result["java.lang"].Long = _JavaLong
    result["java.lang"].Float = _JavaFloat
    result["java.lang"].Boolean = _JavaBoolean
    result["java.lang"].Class = _JavaClass
    result["java.lang"].System = _JavaSystem
    result["java.io"].ByteArrayOutputStream = _ByteArrayOutputStream
    result["java.util"].Locale = _JavaLocale
    result["java.util"].ArrayList = _JavaArrayList
    result["java.util"].HashMap = _JavaHashMap
    result["hook_utils"].find_class = find_class
    for name in ("get_private_field", "get_static_private_field"):
        setattr(result["hook_utils"], name, _get_field)
    for name in ("set_private_field", "set_static_private_field", "set_field"):
        setattr(result["hook_utils"], name, _set_field)
    for name in METHODS:
        module = CLASS_MODULES[name]
        setattr(result[module], name, InputClass(name))
    module = types.ModuleType("org.telegram.ui.Components.Reactions")
    module.ReactionsLayoutInBubble = ReactionsLayoutInBubble
    result[module.__name__] = module
    result["org.telegram.ui.Components"].Reactions = module
    return result


class InputToken(int):
    def __new__(cls, value, hooks):
        token = super().__new__(cls, value)
        token.hooks = hooks
        return token

    def unhook(self):
        self.hooks.remove(self)


class InputTokenList(list):
    def __init__(self, values, hooks):
        super().__init__(values)
        self.hooks = hooks

    def unhook(self):
        self.hooks.remove(self)


class InputHooks:
    def __init__(self):
        self._entries = []
        self._pending = {}
        self._next_id = 0

    def add(self, method, handler, priority=50):
        if not isinstance(method, InputMethod):
            raise TypeError("Only supported input methods can be hooked in isolation")
        if handler is None or not (
                callable(handler) or callable(getattr(handler, "before_hooked_method", None))
                or callable(getattr(handler, "after_hooked_method", None))
                or callable(getattr(handler, "replace_hooked_method", None))):
            raise TypeError("Input hook requires a callback")
        key = (method.owner.name, method.name)
        if key[1] not in METHODS.get(key[0], ()):
            raise ValueError("Unsupported input hook")
        if len(self._entries) >= MAX_HOOKS:
            raise ValueError("Too many isolated input hooks")
        self._next_id += 1
        self._entries.append((self._next_id, key, handler, int(priority)))
        return InputToken(self._next_id, self)

    def remove(self, token):
        if isinstance(token, (list, tuple)):
            for item in token:
                self.remove(item)
            return
        self._entries = [entry for entry in self._entries if entry[0] != token]

    def advertised(self):
        return [list(key) for key in dict.fromkeys(entry[1] for entry in self._entries)]

    def clear(self):
        """Discard callbacks and unmatched before events when a worker stops."""
        self._entries.clear()
        self._pending.clear()

    def handle(self, data):
        call_id = data.get("call_id")
        if type(call_id) is not int or call_id < 1:
            return {}
        event = data.get("method")
        targets = TARGETS.get(event, ())
        phase = data.get("phase")
        key = (data.get("dialog_id"), event, data.get("call_id"))
        if not targets or phase not in ("before", "after"):
            return {}
        if phase == "before":
            # Never replace the state belonging to an outstanding call.
            if key in self._pending:
                return {}
            entries = sorted(
                (entry for entry in self._entries if entry[1] in targets),
                key=lambda entry: -entry[3],
            )
            if not entries:
                return {}
            text = str(data.get("text") or "")
            method = entries[0][1][1]
            args = ([text] if method == "setFieldText" else
                    [text, False] if method == "setHintText" else
                    [False] if method == "checkSendButton" else
                    [InputMessage(int(text))] if method == "setEditingMessageObject" and text.isdigit()
                    else [])
            owner = InputClass(targets[0][0])
            field_text = data.get("field_text")
            if field_text is not None and not isinstance(field_text, str):
                field_text = None
            param = InputParam(owner, method, args, field_text,
                               not event.startswith("caption"), data.get("dialog_id"))
            called = []
            for entry in entries:
                called.append(entry)
                handler = entry[2]
                replace = getattr(handler, "replace_hooked_method", None)
                before = getattr(handler, "before_hooked_method", None)
                if callable(replace):
                    param.setResult(replace(param))
                elif callable(before):
                    before(param)
                elif callable(handler):
                    handler(param)
                if param.returnEarly:
                    break
            if len(self._pending) >= 64:
                self._pending.pop(next(iter(self._pending)))
            self._pending[key] = (param, called)
            result = {"skip": param.returnEarly, "actions": param.actions[:]}
            param.actions.clear()
            if method in ("setFieldText", "setHintText") and param.args:
                result["text"] = str(param.args[0] or "")
            return result
        pending = self._pending.pop(key, None)
        if not pending:
            return {}
        param, entries = pending
        for _, _, handler, _ in reversed(entries):
            after = getattr(handler, "after_hooked_method", None)
            if callable(after):
                after(param)
        return {"actions": param.actions}
