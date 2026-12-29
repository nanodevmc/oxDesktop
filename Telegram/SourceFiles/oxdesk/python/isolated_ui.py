"""Small Android-style UI facade for isolated plugins."""

from isolated_ui_schema import MAX_SHEETS, MAX_TEXT
from android_input_filter import InputFilter
from android_ui_values import EditorInfo, ActivityInfo

_call = None
_next = 0
_sheets = {}
_menus = {}
_metrics = None


class InputType:
    TYPE_NULL = 0
    TYPE_CLASS_TEXT = 1
    TYPE_CLASS_NUMBER = 2
    TYPE_CLASS_PHONE = 3
    TYPE_CLASS_DATETIME = 4
    TYPE_TEXT_VARIATION_NORMAL = 0
    TYPE_TEXT_VARIATION_PASSWORD = 0x80
    TYPE_TEXT_VARIATION_EMAIL_ADDRESS = 0x20
    TYPE_TEXT_FLAG_CAP_SENTENCES = 0x4000
    TYPE_TEXT_FLAG_MULTI_LINE = 0x20000
    TYPE_NUMBER_FLAG_DECIMAL = 0x2000
    TYPE_NUMBER_FLAG_SIGNED = 0x1000


class Intent:
    """An intent value. Creating one never launches an external activity."""
    ACTION_VIEW = "android.intent.action.VIEW"
    ACTION_SEND = "android.intent.action.SEND"
    EXTRA_TEXT = "android.intent.extra.TEXT"
    FLAG_ACTIVITY_NEW_TASK = 0x10000000

    def __init__(self, action=None, data=None):
        self.action, self.data, self.flags = action, data, 0
        self.extras = {}

    def setAction(self, action):
        self.action = action
        return self

    def setData(self, data):
        self.data = data
        return self

    def addFlags(self, flags):
        self.flags |= int(flags)
        return self

    def putExtra(self, key, value):
        self.extras[str(key)] = value
        return self

    def getStringExtra(self, key):
        value = self.extras.get(str(key))
        return value if isinstance(value, str) else None

def dp(value):
    global _metrics
    if _metrics is None:
        _metrics = _call("ui.metrics.get", {})
    return int(round(float(value) * float(_metrics["dp"])))


def configure(call):
    global _call
    _call = call


def _id():
    global _next
    _next += 1
    if _next > 2147483647:
        raise ValueError("UI identifier limit reached")
    return _next


def _invoke(listener, method, *args):
    callback = getattr(listener, method, None)
    if callable(callback):
        return callback(*args)
    if callable(listener):
        return listener(*args)


class Gravity:
    LEFT = 3
    RIGHT = 5
    TOP = 48
    BOTTOM = 80
    CENTER = 17
    CENTER_VERTICAL = 16
    CENTER_HORIZONTAL = 1
    START = 8388611
    END = 8388613
    NO_GRAVITY = 0
    FILL = 119
    FILL_HORIZONTAL = 7
    FILL_VERTICAL = 112


class LayoutParams:
    MATCH_PARENT = -1
    WRAP_CONTENT = -2

    def __init__(self, width=-2, height=-2, gravity=None):
        self.width = width
        self.height = height
        self.weight = gravity if isinstance(gravity, float) else 0.0
        self.gravity = None if isinstance(gravity, float) else gravity
        self.margins = [0, 0, 0, 0]

    def setMargins(self, left, top, right, bottom):
        self.margins = [left, top, right, bottom]
        return self

    def _data(self):
        result = {"w": self.width, "h": self.height, "margins": self.margins}
        if self.weight:
            result["weight"] = self.weight
        if self.gravity is not None:
            result["gravity"] = self.gravity
        return result


class LayoutHelper:
    MATCH_PARENT = -1
    WRAP_CONTENT = -2

    @staticmethod
    def _make(width, height, args):
        args = list(args)
        weight = args.pop(0) if args and isinstance(args[0], float) else 0.0
        gravity = args.pop(0) if len(args) in (1, 5) else None
        size = lambda value: int(value) if value < 0 else dp(value)
        result = LayoutParams(size(width), size(height), gravity)
        result.weight = weight
        if len(args) == 4:
            result.setMargins(*(dp(value) for value in args))
        return result

    @staticmethod
    def createLinear(width=-1, height=-2, *args):
        return LayoutHelper._make(width, height, args)

    createFrame = createLinear
    createRelative = createLinear
    createScroll = createLinear
    createLinearRelatively = createLinear
    createFrameRelatively = createFrame


class Drawable:
    def __init__(self):
        self.alpha = 255
        self.color_filter = None

    def setAlpha(self, alpha):
        self.alpha = max(0, min(255, int(alpha)))

    def setColorFilter(self, color_filter, mode=None):
        self.color_filter = getattr(color_filter, "color", color_filter)

    def clearColorFilter(self):
        self.color_filter = None

    def _data(self):
        return {}


class ColorDrawable(Drawable):
    def __init__(self, color):
        super().__init__()
        self.color = int(color)

    def _data(self):
        color = self.color if self.color_filter is None else int(self.color_filter)
        return {"color": (color & 0xffffff) | (((color >> 24 & 255) * self.alpha // 255) << 24)}


class GradientDrawable(Drawable):
    RECTANGLE = 0

    def __init__(self, *args):
        super().__init__()
        self.color = None
        self.radius = 0

    def setColor(self, color):
        self.color = int(color)
        return self

    def setCornerRadius(self, radius):
        self.radius = int(radius)
        return self

    def setShape(self, shape):
        if shape != self.RECTANGLE:
            raise ValueError("Only rectangular drawables are available")
        return self

    def _data(self):
        result = {"radius": self.radius}
        if self.color is not None:
            result["color"] = self.color
        return result


class RectShape:
    pass


class RoundRectShape(RectShape):
    def __init__(self, outerRadii=None, inset=None, innerRadii=None):
        self.radii = list(outerRadii or ())


class PathShape(RectShape):
    def __init__(self, path, width, height):
        self.path, self.width, self.height = path, width, height


class ShapeDrawable(Drawable):
    def __init__(self, shape=None):
        from isolated_graphics import Paint
        super().__init__()
        self.shape = shape
        self.paint = Paint()

    def getPaint(self):
        return self.paint

    def setShape(self, shape):
        self.shape = shape

    def _data(self):
        result = ColorDrawable(self.paint.getColor())._data()
        if isinstance(self.shape, RoundRectShape) and self.shape.radii:
            result["radius"] = max(0, min(256, int(self.shape.radii[0])))
        return result


class LayerDrawable(Drawable):
    def __init__(self, layers):
        super().__init__()
        self.layers = list(layers)

    def getDrawable(self, index):
        return self.layers[index]

    def getNumberOfLayers(self):
        return len(self.layers)

    def _data(self):
        result = {}
        for layer in self.layers:
            if layer is not None:
                result.update(layer._data())
        return result


class ClipDrawable(Drawable):
    HORIZONTAL = 1
    VERTICAL = 2

    def __init__(self, drawable, gravity, orientation):
        super().__init__()
        self.drawable, self.gravity, self.orientation = drawable, gravity, orientation
        self.level = 0

    def setLevel(self, level):
        self.level = max(0, min(10000, int(level)))
        return True

    def _data(self):
        return self.drawable._data() if self.level else {}


class TextUtils:
    class TruncateAt:
        START = "START"
        MIDDLE = "MIDDLE"
        END = "END"
        MARQUEE = "MARQUEE"

    @staticmethod
    def isEmpty(value):
        return value is None or len(str(value)) == 0


class _Interface:
    pass


class Runnable(_Interface):
    def run(self):
        pass


class Typeface:
    NORMAL = 0
    BOLD = 1
    ITALIC = 2
    BOLD_ITALIC = 3
    DEFAULT = 0
    DEFAULT_BOLD = 1
    MONOSPACE = 2
    SANS_SERIF = 3
    SERIF = 4


class TypedValue:
    COMPLEX_UNIT_PX = 0
    COMPLEX_UNIT_DIP = 1
    COMPLEX_UNIT_SP = 2


class _ContextFile:
    def __init__(self, path):
        if not path:
            raise OSError("Plugin directory is unavailable")
        self.path = path

    def getAbsolutePath(self):
        return self.path

    getPath = getAbsolutePath

    def __str__(self):
        return self.path


class Context:
    _java_name = "android.content.Context"

    def getApplicationContext(self):
        return self

    def getClassLoader(self):
        from isolated_dex import ClassLoader
        return ClassLoader()

    def getFilesDir(self):
        import file_utils
        return _ContextFile(file_utils.get_plugin_dir())

    def getCodeCacheDir(self):
        import file_utils
        return _ContextFile(file_utils.get_plugin_cache_dir())

    getCacheDir = getCodeCacheDir

    def getPackageName(self):
        return "org.oxdesktop.messenger"


class Activity(Context):
    pass


class ApplicationLoader:
    applicationContext = Context()


class LaunchActivity:
    instance = Activity()


class _JavaType:
    def __init__(self, name):
        self._java_name = name

    def getName(self):
        return self._java_name

    def getSimpleName(self):
        return self._java_name.rsplit(".", 1)[-1]


class _JavaClass:
    @staticmethod
    def forName(name):
        return _JavaType(str(name))


class _AndroidLog:
    @staticmethod
    def _write(level, tag, message):
        import isolated_compat
        text = str(message)
        if level == "E" or (level == "W" and any(
                word in text.lower() for word in ("failed to init", "no application context", "startup failed"))):
            _call("host.log", {"message": "OXD_SDK_DIAGNOSTIC:" + text[:1000]})
        isolated_compat._log("%s/%s: %s" % (level, tag, text))
        return 0

    @classmethod
    def w(cls, tag, message):
        return cls._write("W", tag, message)

    @classmethod
    def e(cls, tag, message):
        return cls._write("E", tag, message)

    @classmethod
    def d(cls, tag, message):
        return cls._write("D", tag, message)

    i = d


class Theme:
    key_windowBackgroundWhiteBlackText = "windowFg"
    key_windowBackgroundWhiteGrayText = "windowSubFg"
    key_windowBackgroundWhiteValueText = "windowFg"
    key_windowBackgroundWhiteBlueText = "windowActiveTextFg"
    key_windowBackgroundWhiteBlueText4 = "windowActiveTextFg"
    key_featuredStickers_addButton = "windowActiveTextFg"
    key_chats_actionBackground = "windowActiveTextFg"
    key_windowBackgroundWhite = "windowBg"
    key_actionBarDefault = "windowFg"

    @staticmethod
    def getColor(key):
        from isolated_ui_schema import THEME_COLORS
        if key not in THEME_COLORS:
            raise ValueError("Unsupported theme color")
        return _call("ui.theme.color", {"key": key})


class View:
    VISIBLE = 0
    INVISIBLE = 4
    GONE = 8

    class OnClickListener(_Interface):
        def onClick(self, view):
            pass

    def __init__(self, context=None):
        self._id = _id()
        self._kind = "view"
        self._props = {}
        self._children = []
        self._parent = None
        self._sheet = None
        self._click = None
        self._params = None
        self._tag = None
        self._context = context

    def _set(self, key, value):
        self._props[key] = value
        if self._sheet is not None:
            _call("ui.sheet.update", {
                "sheet": self._sheet._id, "id": self._id,
                "key": key, "value": value})

    def setVisibility(self, value):
        self._set("visibility", int(value))

    def _set_pressed_feedback(self):
        self._set("pressed_feedback", True)

    def setPadding(self, left, top, right, bottom):
        self._set("padding", [int(left), int(top), int(right), int(bottom)])

    def setBackground(self, drawable):
        self._set("background", drawable._data() if drawable is not None else None)

    setBackgroundDrawable = setBackground

    def setBackgroundColor(self, color):
        self.setBackground(ColorDrawable(color))

    def setOnClickListener(self, listener):
        if self._sheet is not None:
            raise ValueError("Set the click listener before showing the view")
        self._click = listener
        self._props["click"] = listener is not None

    def setLayoutParams(self, params):
        if self._sheet is not None:
            raise ValueError("Set layout parameters before showing the view")
        self._params = params

    def getLayoutParams(self):
        return self._params

    def getContext(self):
        return self._context

    def getParent(self):
        return self._parent

    def setTag(self, tag):
        self._tag = tag

    def getTag(self):
        return self._tag

    def getId(self):
        return self._id

    def _tree(self):
        return {"id": self._id, "kind": self._kind, "props": self._props.copy(),
                "children": [
                    {"node": child._tree(),
                     "params": child._params._data() if child._params else {}}
                    for child in self._children]}

    def _bind(self, sheet):
        self._sheet = sheet
        for child in self._children:
            child._bind(sheet)

    def _find(self, ident):
        if self._id == ident:
            return self
        for child in self._children:
            result = child._find(ident)
            if result is not None:
                return result
        return None


class ViewGroup(View):
    LayoutParams = LayoutParams

    def addView(self, child, params=None, index=None):
        if self._sheet is not None or child._sheet is not None:
            raise ValueError("Change the view hierarchy before showing it")
        if child is self or child._parent is not None:
            raise ValueError("View already has a parent")
        if isinstance(params, int):
            index, params = params, None
        if params is not None:
            child._params = params
        child._parent = self
        if index is None:
            self._children.append(child)
        else:
            self._children.insert(index, child)

    def getChildAt(self, index):
        return self._children[index] if 0 <= index < len(self._children) else None

    def getChildCount(self):
        return len(self._children)


class LinearLayout(ViewGroup):
    HORIZONTAL = 0
    VERTICAL = 1
    LayoutParams = LayoutParams

    def __init__(self, context=None):
        super().__init__(context)
        self._kind = "linear"
        self._props["orientation"] = 0

    def setOrientation(self, orientation):
        if self._sheet is not None:
            raise ValueError("Set orientation before showing the view")
        self._props["orientation"] = int(orientation)


class FrameLayout(ViewGroup):
    LayoutParams = LayoutParams

    def __init__(self, context=None):
        super().__init__(context)
        self._kind = "frame"


class ScrollView(ViewGroup):
    LayoutParams = LayoutParams

    def __init__(self, context=None):
        super().__init__(context)
        self._kind = "scroll"


class TextView(View):
    def __init__(self, context=None, text=None):
        super().__init__(context)
        self._kind = "text"
        if text is not None:
            self._props["text"] = str(text)

    def setText(self, text):
        self._set("text", str(text or ""))

    def getText(self):
        return self._props.get("text", "")

    def setEllipsize(self, mode):
        self._set("ellipsize", str(mode) if mode is not None else "")

    def setTextColor(self, color):
        self._set("color", int(color))

    def setTextSize(self, unit_or_size, size=None):
        if size is not None and unit_or_size == TypedValue.COMPLEX_UNIT_PX:
            self.setTextSizePx(size)
        else:
            self._set("size", int(unit_or_size if size is None else size))

    def setTextSizePx(self, size):
        self._set("size_px", int(size))

    def setTypeface(self, typeface, style=None):
        self._set("bold", (typeface if style is None else style) == 1)

    def setGravity(self, gravity):
        self._set("gravity", int(gravity))

    def setSingleLine(self, single=True):
        self._set("single_line", bool(single))


class EditText(TextView):
    def __init__(self, context=None):
        super().__init__(context)
        self._kind = "edit"
        self._watchers = []
        self._filters = []

    def setFilters(self, filters):
        self._filters = list(filters or [])
        self._set("max_length", min(
            (f.getMax() for f in self._filters if isinstance(f, InputFilter.LengthFilter)),
            default=2147483647))

    def getFilters(self):
        return list(self._filters)

    def setHintTextColor(self, color):
        self._set("hint_color", int(color))

    def setInputType(self, value):
        self._set("input_type", int(value))

    def setImeOptions(self, value):
        self._ime_options = int(value)

    def setHint(self, hint):
        self._set("hint", str(hint or ""))

    def addTextChangedListener(self, watcher):
        if self._sheet is not None:
            raise ValueError("Set text listeners before showing the view")
        self._watchers.append(watcher)
        self._props["watch"] = True


class TextWatcher(_Interface):
    def beforeTextChanged(self, text, start, count, after):
        pass

    def onTextChanged(self, text, start, before, count):
        pass

    def afterTextChanged(self, text):
        pass


class DialogInterface:
    BUTTON_POSITIVE = -1
    BUTTON_NEGATIVE = -2
    BUTTON_NEUTRAL = -3

    class OnClickListener(_Interface):
        def onClick(self, dialog, which):
            pass

    class OnDismissListener(_Interface):
        def onDismiss(self, dialog):
            pass


class _Sheet:
    def __init__(self, root, style, dismiss=None):
        self._id = _id()
        self.root = root
        self._dismiss = dismiss
        self._buttons = {}
        self._items = {}
        self._style = style

    def show(self):
        if self._id in _sheets:
            return self
        if len(_sheets) >= MAX_SHEETS:
            raise ValueError("Too many open plugin dialogs")
        _call("ui.sheet.show", {
            "sheet": self._id, "style": self._style, "root": self.root._tree()})
        self.root._bind(self)
        _sheets[self._id] = self
        return self

    def dismiss(self):
        if self._id in _sheets:
            _call("ui.sheet.dismiss", {"sheet": self._id})

    def setOnDismissListener(self, listener):
        self._dismiss = listener
        return self


class BottomSheet:
    def __init__(self, *args):
        self._view = None
        self._sheet = None
        self._provider = args[2] if len(args) > 2 else None

    def getResourcesProvider(self):
        return self._provider

    def fixNavigationBar(self, *args):
        return self

    def setCustomView(self, view):
        self._view = view
        return self

    def show(self):
        if self._view is not None and self._sheet is None:
            self._sheet = _Sheet(self._view, "sheet", self._closed).show()
        return self._sheet

    def _closed(self, *args):
        self._sheet = None

    def dismiss(self):
        if self._sheet is not None:
            self._sheet.dismiss()
            self._sheet = None

    class Builder:
        def __init__(self, context=None, *args):
            self._view = None
            self._dismiss = None

        def setCustomView(self, view):
            self._view = view
            return self

        def setOnDismissListener(self, listener):
            self._dismiss = listener
            return self

        def create(self):
            if self._view is None:
                raise ValueError("A custom view is required")
            return _Sheet(self._view, "sheet", self._dismiss)

        def show(self):
            return self.create().show()


class AlertDialog(DialogInterface):
    class Builder:
        def __init__(self, context=None, *args):
            self._title = ""
            self._message = ""
            self._view = None
            self._items = []
            self._item_listener = None
            self._buttons = {}
            self._dismiss = None

        def setTitle(self, title):
            self._title = str(title or "")
            return self

        def setMessage(self, message):
            self._message = str(message or "")
            return self

        def setView(self, view, *args):
            self._view = view
            return self

        def setItems(self, items, listener=None):
            self._items = list(items or [])
            self._item_listener = listener
            return self

        def setPositiveButton(self, text, listener=None):
            self._buttons[-1] = (text, listener)
            return self

        def setNegativeButton(self, text, listener=None):
            self._buttons[-2] = (text, listener)
            return self

        def setNeutralButton(self, text, listener=None):
            self._buttons[-3] = (text, listener)
            return self

        def setOnDismissListener(self, listener):
            self._dismiss = listener
            return self

        def create(self):
            root = LinearLayout()
            root.setPadding(16, 16, 16, 16)
            dialog = _Sheet(root, "alert", self._dismiss)
            for value, size in ((self._title, 18), (self._message, 14)):
                if value:
                    label = TextView(text=value)
                    label.setTextSize(size)
                    root.addView(label)
            if self._view is not None:
                root.addView(self._view)
            for index, value in enumerate(self._items):
                label = TextView(text=value)
                label.setOnClickListener(
                    lambda view, i=index: _item_click(dialog, self._item_listener, i))
                root.addView(label)
            for which, (text, listener) in self._buttons.items():
                label = TextView(text=text)
                label.setOnClickListener(
                    lambda view, w=which, l=listener: _item_click(dialog, l, w))
                root.addView(label)
            return dialog

        def show(self):
            return self.create().show()


def _item_click(dialog, listener, which):
    try:
        _invoke(listener, "onClick", dialog, which)
    finally:
        dialog.dismiss()


def handle(data):
    sheet = _sheets.get(data.get("sheet"))
    if sheet is None:
        return None
    event = data.get("event")
    if event == "closed":
        _sheets.pop(sheet._id, None)
        sheet.root._bind(None)
        _invoke(sheet._dismiss, "onDismiss", sheet)
        return None
    view = sheet.root._find(data.get("id"))
    if view is None:
        return None
    if event == "click":
        _invoke(view._click, "onClick", view)
    elif event == "text" and isinstance(view, EditText):
        text = str(data.get("text") or "")[:MAX_TEXT]
        old = view._props.get("text", "")
        view._props["text"] = text
        for watcher in view._watchers:
            _invoke(watcher, "beforeTextChanged", old, 0, len(old), len(text))
            _invoke(watcher, "onTextChanged", text, 0, len(old), len(text))
            _invoke(watcher, "afterTextChanged", text)
    return None


def add_menu(data):
    from isolated_ui_schema import MAX_MENUS, MENU_TYPES
    if len(_menus) >= MAX_MENUS:
        raise ValueError("Too many plugin menu items")
    if data.condition is not None:
        raise PermissionError("Conditional menus are unavailable in isolation")
    if data.menu_type not in MENU_TYPES:
        raise ValueError("Unsupported menu type")
    ident = _id()
    public_id = str(data.item_id) if data.item_id else "isolated:" + str(ident)
    if any(entry[0] == public_id for entry in _menus.values()):
        raise ValueError("Duplicate menu item id")
    text = data.text() if callable(data.text) else data.text
    _call("ui.menu.add", {
        "menu": ident, "type": data.menu_type, "text": str(text or ""),
        "subtext": str(data.subtext or ""), "priority": int(data.priority or 0)})
    _menus[ident] = (public_id, data.on_click)
    return public_id


def remove_menu(public_id):
    ident = next((key for key, entry in _menus.items() if entry[0] == public_id), None)
    if ident is not None:
        _call("ui.menu.remove", {"menu": ident})
        del _menus[ident]


def menu_click(data):
    entry = _menus.get(data.get("menu"))
    if entry and callable(entry[1]):
        entry[1](dict(data.get("context") or {}))


def dynamic_proxy(*interfaces):
    if not interfaces or any(not isinstance(i, type) or not issubclass(i, _Interface)
                             for i in interfaces):
        raise TypeError("Only supported UI listener interfaces are available")
    return type("PluginListener", tuple(interfaces), {})


def modules(existing):
    import types
    from android_webkit import CookieManager, ScaleStateListAnimator
    import isolated_graphics
    import isolated_dex
    import isolated_tgnet
    import isolated_compat
    from isolated_uri import Uri
    result = dict(existing)

    def module(name):
        if name not in result:
            obj = types.ModuleType(name)
            obj.__path__ = []
            result[name] = obj
            parent, _, child = name.rpartition(".")
            if parent:
                setattr(module(parent), child, obj)
        return result[name]

    exports = {
        "android.view": (View, ViewGroup, Gravity),
        "android.widget": (TextView, EditText, LinearLayout, FrameLayout, ScrollView),
        "android.graphics.drawable": (Drawable, ColorDrawable, GradientDrawable,
                                      ShapeDrawable, LayerDrawable, ClipDrawable),
        "android.graphics.drawable.shapes": (RectShape, RoundRectShape, PathShape),
        "android.graphics": (Typeface, *isolated_graphics.EXPORTS),
        "android.util": (TypedValue,),
        "android.text": (TextWatcher, InputFilter, TextUtils, InputType),
        "android.content": (DialogInterface, Context, Intent),
        "android.net": (Uri,),
        "dalvik.system": (isolated_dex.DexClassLoader, isolated_dex.InMemoryDexClassLoader,
                          isolated_dex.PathClassLoader),
        "java.nio": (isolated_dex.ByteBuffer,),
        "org.telegram.tgnet": (isolated_tgnet.TLRPC,),
        "org.telegram.messenger": (ApplicationLoader,),
        "org.telegram.ui": (LaunchActivity,),
        "android.content.pm": (ActivityInfo,),
        "android.view.inputmethod": (EditorInfo,),
        "android.app": (AlertDialog, Activity),
        "android.webkit": (CookieManager,),
        "org.telegram.ui.ActionBar": (AlertDialog, Theme, BottomSheet),
        "org.telegram.ui.Components": (BottomSheet, LayoutHelper, ScaleStateListAnimator),
    }
    for name, classes in exports.items():
        target = module(name)
        for cls in classes:
            setattr(target, cls.__name__, cls)
    module("dalvik.system").PathClassLoader = isolated_dex.PathClassLoader
    module("android.util").Log = _AndroidLog
    module("java.lang").Class = _JavaClass
    module("java.lang").String = _JavaType("java.lang.String")
    module("org.telegram.tgnet").ConnectionsManager = isolated_tgnet.ConnectionsManager(
        isolated_compat._call)
    java = result["java"]
    original = java.jclass
    classes = {
        **{"android.graphics." + cls.__name__: cls for cls in isolated_graphics.EXPORTS},
        "android.net.Uri": Uri,
        "android.util.Log": _AndroidLog,
        "dalvik.system.DexClassLoader": isolated_dex.DexClassLoader,
        "dalvik.system.InMemoryDexClassLoader": isolated_dex.InMemoryDexClassLoader,
        "dalvik.system.PathClassLoader": isolated_dex.PathClassLoader,
        "java.nio.ByteBuffer": isolated_dex.ByteBuffer,
        "java.lang.Class": _JavaClass,
        "java.lang.String": _JavaType("java.lang.String"),
        "org.telegram.messenger.ApplicationLoader": ApplicationLoader,
        "org.telegram.ui.LaunchActivity": LaunchActivity,
        "org.telegram.tgnet.TLRPC": isolated_tgnet.TLRPC,
        "org.telegram.tgnet.ConnectionsManager": module("org.telegram.tgnet").ConnectionsManager,
        "java.lang.Runnable": Runnable,
        "android.view.View$OnClickListener": View.OnClickListener,
        "android.content.DialogInterface$OnClickListener": DialogInterface.OnClickListener,
        "android.content.DialogInterface$OnDismissListener": DialogInterface.OnDismissListener,
        "android.view.View": View, "android.view.ViewGroup": ViewGroup,
        "android.widget.TextView": TextView, "android.widget.EditText": EditText,
        "android.widget.LinearLayout": LinearLayout, "android.widget.FrameLayout": FrameLayout,
        "android.widget.ScrollView": ScrollView, "android.text.TextWatcher": TextWatcher,
        "android.text.InputFilter": InputFilter,
        "android.text.InputType": InputType,
        "android.text.TextUtils": TextUtils,
        "android.text.TextUtils$TruncateAt": TextUtils.TruncateAt,
        "android.text.InputFilter$LengthFilter": InputFilter.LengthFilter,
        "android.content.DialogInterface": DialogInterface,
        "android.app.AlertDialog": AlertDialog,
        "android.content.Context": Context, "android.app.Activity": Activity,
        "android.content.Intent": Intent,
        **{"android.graphics.drawable." + cls.__name__: cls for cls in
           (Drawable, ColorDrawable, GradientDrawable, ShapeDrawable, LayerDrawable, ClipDrawable)},
        **{"android.graphics.drawable.shapes." + cls.__name__: cls for cls in
           (RectShape, RoundRectShape, PathShape)},
        "android.content.pm.ActivityInfo": ActivityInfo,
        "android.view.inputmethod.EditorInfo": EditorInfo,
        "android.graphics.Typeface": Typeface, "android.util.TypedValue": TypedValue,
        "android.webkit.CookieManager": CookieManager,
        "org.telegram.ui.Components.ScaleStateListAnimator": ScaleStateListAnimator,
        "org.telegram.ui.ActionBar.Theme": Theme,
        "org.telegram.ui.ActionBar.AlertDialog": AlertDialog,
        "org.telegram.ui.Components.BottomSheet": BottomSheet,
        "org.telegram.ui.ActionBar.BottomSheet": BottomSheet,
        "org.telegram.ui.Components.LayoutHelper": LayoutHelper,
    }

    def lookup(name):
        return classes[name] if name in classes else original(name)

    java.jclass = lookup
    java.dynamic_proxy = dynamic_proxy
    result["hook_utils"].find_class = lookup
    return result
