"""Small Android-style UI facade for isolated plugins."""

import types

from isolated_ui_schema import MAX_SHEETS, MAX_TEXT
from android_input_filter import InputFilter
from android_ui_values import EditorInfo, ActivityInfo

_call = None
_next = 0
_sheets = {}
_menus = {}
_metrics = None
_JAVA_SHIMS = {}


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


class ClipData:
    """Text-only ClipData value; clipboard writes still go through the broker."""

    def __init__(self, label="", text=""):
        self.label = str(label or "")
        self.text = str(text or "")

    @classmethod
    def newPlainText(cls, label, text):
        return cls(label, text)

    def getItemCount(self):
        return 1

    def getItemAt(self, index):
        if int(index) != 0:
            raise IndexError(index)
        return types.SimpleNamespace(text=self.text, coerceToText=lambda _context: self.text)


class SpannableString:
    """String-compatible span container for Android text APIs."""

    def __init__(self, value=""):
        self._text = str(value or "")
        self.spans = []

    def setSpan(self, span, start, end, flags=0):
        self.spans.append((span, int(start), int(end), int(flags)))

    def getSpans(self, start, end, span_type):
        return [span for span, left, right, _ in self.spans
                if left < int(end) and right > int(start) and isinstance(span, span_type)]

    def __len__(self):
        return len(self._text)

    def __str__(self):
        return self._text

    def __getitem__(self, key):
        return self._text[key]

    def toString(self):
        return self._text


class Toast:
    LENGTH_SHORT = 0
    LENGTH_LONG = 1

    def __init__(self, text):
        self.text = str(text or "")

    @classmethod
    def makeText(cls, _context, text, _duration=0):
        return cls(text)

    def show(self):
        import isolated_compat
        isolated_compat._toast(self.text)


class WebSettings:
    """Accepted WebView settings for a browser handoff; no embedded engine exists."""

    def __init__(self):
        self.values = {}

    def __getattr__(self, name):
        if name.startswith("set"):
            key = name[3:]
            def set_value(value):
                self.values[key] = value
            return set_value
        raise AttributeError(name)


class WebViewClient:
    def shouldOverrideUrlLoading(self, view, request):
        return False

    def onPageStarted(self, view, url, favicon=None):
        pass

    def onPageFinished(self, view, url):
        pass

    def onReceivedError(self, view, request, error, description=None):
        pass


class WebChromeClient:
    def onProgressChanged(self, view, progress):
        pass

    def onReceivedTitle(self, view, title):
        pass


class Dialog:
    """Dialog facade over the isolated native sheet host."""

    def __init__(self, context=None, *args):
        self._dialog = AlertDialog.Builder(context, *args).create()

    def setContentView(self, view):
        self._dialog.root.addView(view)
        return self

    def setTitle(self, title):
        self._dialog.root.addView(TextView(text=str(title or "")))
        return self

    def setOnDismissListener(self, listener):
        self._dialog.setOnDismissListener(listener)
        return self

    def show(self):
        self._dialog.show()
        return self

    def dismiss(self):
        self._dialog.dismiss()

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


class ValueCallback(_Interface):
    def onReceiveValue(self, value):
        pass

    @classmethod
    def getClass(cls):
        return _JavaType("android.webkit.ValueCallback")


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


class Environment:
    _java_name = "android.os.Environment"
    DIRECTORY_DOWNLOADS = "Download"
    DIRECTORY_DOCUMENTS = "Documents"

    @staticmethod
    def getExternalStorageDirectory():
        import file_utils
        return _ContextFile(file_utils.get_plugin_dir())

    @staticmethod
    def getExternalStoragePublicDirectory(directory):
        import os
        import file_utils
        directory = str(directory)
        if directory not in (Environment.DIRECTORY_DOWNLOADS,
                             Environment.DIRECTORY_DOCUMENTS):
            raise ValueError("Unsupported public directory")
        root = file_utils.get_plugin_dir()
        if not root:
            raise OSError("Plugin data directory is unavailable")
        folder = "Downloads" if directory == Environment.DIRECTORY_DOWNLOADS else "Documents"
        path = file_utils.ensure_dir_exists(os.path.join(root, folder))
        if not path:
            raise OSError("Plugin public directory is unavailable")
        return _ContextFile(path)


class Context:
    _java_name = "android.content.Context"

    def getApplicationContext(self):
        return self

    def startActivity(self, intent, *args):
        if getattr(intent, "action", None) != Intent.ACTION_VIEW:
            raise PermissionError("Only viewing a web or Telegram link is supported")
        target = getattr(intent, "data", None)
        if target is None:
            raise ValueError("Intent has no URL")
        from isolated_compat import _call
        _call("url.open", {"url": str(target)})

    def startActivityForResult(self, intent, request_code=0, *args):
        return self.startActivity(intent, *args)

    def getClassLoader(self):
        from isolated_dex import ClassLoader
        return ClassLoader()

    def getFilesDir(self):
        import file_utils
        return _ContextFile(file_utils.get_plugin_dir())

    def getDatabasePath(self, name):
        import os
        import file_utils
        name = str(name)
        if (not name or name in (".", "..")
                or os.path.basename(name) != name
                or "/" in name or "\\" in name):
            raise ValueError("Invalid plugin database name")
        root = file_utils.get_plugin_dir()
        if not root:
            raise OSError("Plugin data directory is unavailable")
        directory = file_utils.ensure_dir_exists(os.path.join(root, "databases"))
        if not directory:
            raise OSError("Plugin database directory is unavailable")
        return _ContextFile(os.path.join(directory, name))

    def getCodeCacheDir(self):
        import file_utils
        return _ContextFile(file_utils.get_plugin_cache_dir())

    getCacheDir = getCodeCacheDir

    def getDatabasePath(self, name):
        import os
        import file_utils
        name = str(name)
        if (not name or name in (".", "..")
                or os.path.basename(name) != name
                or "/" in name or "\\" in name):
            raise ValueError("Invalid plugin database name")
        root = file_utils.get_plugin_dir()
        if not root:
            raise OSError("Plugin data directory is unavailable")
        directory = file_utils.ensure_dir_exists(os.path.join(root, "databases"))
        if not directory:
            raise OSError("Plugin database directory is unavailable")
        return _ContextFile(os.path.join(directory, name))

    def getPackageName(self):
        return "org.oxdesktop.messenger"


class Activity(Context):
    def getActionBarLayout(self):
        return _PluginActionBarLayout()


class ApplicationLoader:
    applicationContext = Context()


class _ResourceIds:
    ic_download = 0


class Resources:
    raw = _ResourceIds()


R = Resources


class LaunchActivity:
    instance = Activity()


class _JavaType:
    def __init__(self, name):
        self._java_name = name

    def getName(self):
        return self._java_name

    def getSimpleName(self):
        return self._java_name.rsplit(".", 1)[-1]

    def getClass(self):
        return self


class _JavaClass:
    @staticmethod
    def forName(name):
        name = str(name)
        try:
            import android_api
            import oxd_java
            if name.startswith("org.telegram.tgnet.TLRPC$"):
                import tl_runtime
                target = tl_runtime.lookup(name.rsplit("$", 1)[-1])
                if target is not None:
                    return android_api.ClassRef(name, target)
            if name in _JAVA_SHIMS:
                return android_api.ClassRef(name, _JAVA_SHIMS[name])
            found = oxd_java.lookup(name)
            if found is not None:
                return android_api.ClassRef(name, found)
            resolved = android_api.resolve(name)
            if resolved is not None:
                return android_api.ClassRef(resolved)
        except Exception:
            pass
        return _JavaType(name)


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

    class OnTouchListener(_Interface):
        def onTouch(self, view, event):
            return False

    def __init__(self, context=None):
        self._id = _id()
        self._kind = "view"
        self._props = {}
        self._children = []
        self._parent = None
        self._sheet = None
        self._click = None
        self._touch = None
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

    def setAlpha(self, value):
        self._set("alpha", float(value))

    def getAlpha(self):
        return float(self._props.get("alpha", 1.0))

    def setTranslationX(self, value):
        self._set("translation_x", float(value))

    def setTranslationY(self, value):
        self._set("translation_y", float(value))

    setX = setTranslationX
    setY = setTranslationY

    def getTranslationX(self):
        return float(self._props.get("translation_x", 0.0))

    def getTranslationY(self):
        return float(self._props.get("translation_y", 0.0))

    getX = getTranslationX
    getY = getTranslationY

    def setScaleX(self, value):
        self._set("scale_x", float(value))

    def setScaleY(self, value):
        self._set("scale_y", float(value))

    def getScaleX(self):
        return float(self._props.get("scale_x", 1.0))

    def getScaleY(self):
        return float(self._props.get("scale_y", 1.0))

    def setRotation(self, value):
        self._set("rotation", float(value))

    def getRotation(self):
        return float(self._props.get("rotation", 0.0))

    def animate(self):
        return ViewPropertyAnimator(self)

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

    def setOnTouchListener(self, listener):
        self._touch = listener
        self._props["touch"] = listener is not None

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


class WebView(View):
    """External-browser handoff for Android WebView calls in isolated plugins."""

    _java_name = "android.webkit.WebView"

    def __init__(self, context=None):
        super().__init__(context)
        self._kind = "text"
        self._set("text", "Страница открыта во внешнем браузере")
        self._settings = WebSettings()
        self._web_client = None
        self._chrome_client = None
        self._last_url = None
        self._title = "oxDesktop Plugin Browser"
        self._stopped = False

    def getSettings(self):
        return self._settings

    def setWebViewClient(self, client):
        self._web_client = client

    def setWebChromeClient(self, client):
        self._chrome_client = client

    def loadUrl(self, url, headers=None):
        target = str(url or "")
        if target == "about:blank":
            self._last_url = target
            self._stopped = True
            return
        if not target.lower().startswith(("https://", "http://")):
            raise ValueError("Only web URLs can be opened in the external browser")
        from isolated_compat import _call
        _call("webview.open", {"url": target, "title": self._title})
        self._last_url = target
        self._stopped = False
        self._set("text", "Страница открыта во внешнем браузере")

    def setText(self, text):
        self._set("text", str(text or ""))

    def setTitle(self, title):
        self._title = str(title or "oxDesktop Plugin Browser")[:128]

    def stopLoading(self):
        self._stopped = True

    def destroy(self):
        self.stopLoading()

    def removeAllViews(self):
        return None

    def canGoBack(self):
        return False

    def canGoForward(self):
        return False

    def goBack(self):
        return False

    def goForward(self):
        return False

    def reload(self):
        if self._last_url and self._last_url != "about:blank":
            self.loadUrl(self._last_url)

    def evaluateJavascript(self, script, callback=None):
        if callback is not None:
            _invoke(callback, "onReceiveValue", "null")

    def addJavascriptInterface(self, *_args):
        raise PermissionError("JavaScript interfaces are unavailable in external-browser mode")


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


class ViewPropertyAnimator:
    _java_name = "android.view.ViewPropertyAnimator"

    def __init__(self, view):
        self._view = view
        self._targets = {}
        self._duration = 300
        self._delay = 0
        self._interpolator = None
        self._end_action = None
        self._animator = None

    def _target(self, name, value):
        self._targets[name] = float(value)
        return self

    def alpha(self, value): return self._target("alpha", value)
    def translationX(self, value): return self._target("translation_x", value)
    def translationY(self, value): return self._target("translation_y", value)
    def scaleX(self, value): return self._target("scale_x", value)
    def scaleY(self, value): return self._target("scale_y", value)
    def rotation(self, value): return self._target("rotation", value)
    def x(self, value): return self._target("translation_x", value)
    def y(self, value): return self._target("translation_y", value)

    def alphaBy(self, value): return self.alpha(self._view.getAlpha() + float(value))
    def translationXBy(self, value): return self.translationX(self._view.getTranslationX() + float(value))
    def translationYBy(self, value): return self.translationY(self._view.getTranslationY() + float(value))
    def scaleXBy(self, value): return self.scaleX(self._view.getScaleX() + float(value))
    def scaleYBy(self, value): return self.scaleY(self._view.getScaleY() + float(value))
    def rotationBy(self, value): return self.rotation(self._view.getRotation() + float(value))

    def setDuration(self, duration):
        self._duration = max(0, int(duration))
        return self

    def getDuration(self):
        return self._duration

    def setStartDelay(self, delay):
        self._delay = max(0, int(delay))
        return self

    def setInterpolator(self, interpolator):
        self._interpolator = interpolator
        return self

    def withEndAction(self, action):
        self._end_action = action
        return self

    def withStartAction(self, action):
        self._start_action = action
        return self

    def withLayer(self):
        return self

    def start(self):
        import android_animation
        start = {
            "alpha": self._view.getAlpha(),
            "translation_x": self._view.getTranslationX(),
            "translation_y": self._view.getTranslationY(),
            "scale_x": self._view.getScaleX(),
            "scale_y": self._view.getScaleY(),
            "rotation": self._view.getRotation(),
        }
        animator = android_animation.ValueAnimator.ofFloat(0.0, 1.0)
        animator.setDuration(self._duration)
        animator.setStartDelay(self._delay)
        if self._interpolator is not None:
            animator.setInterpolator(self._interpolator)
        animator.addUpdateListener(lambda value: self._apply(value.getAnimatedFraction(), start))
        if self._end_action is not None:
            animator.addListener(types.SimpleNamespace(
                onAnimationEnd=lambda _value: _invoke(self._end_action, "run")))
        if getattr(self, "_start_action", None) is not None:
            animator.addListener(types.SimpleNamespace(
                onAnimationStart=lambda _value: _invoke(self._start_action, "run")))
        self._animator = animator
        animator.start()
        return self

    def _apply(self, fraction, start):
        setters = {
            "alpha": self._view.setAlpha,
            "translation_x": self._view.setTranslationX,
            "translation_y": self._view.setTranslationY,
            "scale_x": self._view.setScaleX,
            "scale_y": self._view.setScaleY,
            "rotation": self._view.setRotation,
        }
        for name, end in self._targets.items():
            begin = start.get(name, end)
            setters[name](begin + (end - begin) * float(fraction))

    def cancel(self):
        if self._animator is not None:
            self._animator.cancel()
        return self

    def isRunning(self):
        return bool(self._animator and self._animator.isRunning())


class MotionEvent:
    _java_name = "android.view.MotionEvent"
    ACTION_DOWN = 0
    ACTION_UP = 1
    ACTION_MOVE = 2
    ACTION_CANCEL = 3
    ACTION_POINTER_DOWN = 5
    ACTION_POINTER_UP = 6

    def __init__(self, action=ACTION_CANCEL, x=0.0, y=0.0, pointer_id=0):
        self._action = int(action)
        self._x, self._y = float(x), float(y)
        self._pointer_id = int(pointer_id)

    def getAction(self):
        return self._action

    getActionMasked = getAction

    def getX(self, pointer_index=0):
        return self._x

    def getY(self, pointer_index=0):
        return self._y

    def getPointerCount(self):
        return 1

    def getPointerId(self, pointer_index):
        return self._pointer_id


class HorizontalScrollView(ViewGroup):
    _java_name = "android.widget.HorizontalScrollView"

    def __init__(self, context=None):
        super().__init__(context)
        self._kind = "hscroll"


class TextureView(View):
    _java_name = "android.view.TextureView"

    def isAvailable(self):
        return False

    def getSurfaceTexture(self):
        return None

    def setOpaque(self, value):
        self._set("opaque", bool(value))


class ImageView(View):
    _java_name = "android.widget.ImageView"

    class ScaleType:
        MATRIX = 0
        FIT_XY = 1
        FIT_START = 2
        FIT_CENTER = 3
        FIT_END = 4
        CENTER = 5
        CENTER_CROP = 6
        CENTER_INSIDE = 7

    def __init__(self, context=None):
        super().__init__(context)
        self._kind = "image"

    def setScaleType(self, value):
        self._set("scale_type", int(value))

    def setImageResource(self, value):
        self._set("resource", value if isinstance(value, str) else int(value))

    def setColorFilter(self, color, *args):
        self._set("tint", int(getattr(color, "color", color)))

    def setImageBitmap(self, bitmap):
        render = getattr(bitmap, "_render", None)
        ident = render() if callable(render) else getattr(bitmap, "_id", None)
        if ident is not None:
            self._set("bitmap", int(ident))


class BackupImageView(ImageView):
    """ImageView-compatible Telegram widget backed by the isolated renderer."""

    _java_name = "org.telegram.ui.Components.BackupImageView"

    class _ImageReceiver:
        def __init__(self, view):
            self.view = view

        def setColorFilter(self, value):
            self.view.setColorFilter(value)

        def setRoundRadius(self, value):
            self.view.setRoundRadius(value)

        def setAspectFit(self, value):
            self.view.setAspectFit(value)

    def getImageReceiver(self):
        return self._ImageReceiver(self)

    def setImage(self, location, *args):
        document = getattr(location, "document", None)
        if document is None and isinstance(location, dict):
            document = location
        value = (document.get("id") if isinstance(document, dict)
                 else getattr(document, "id", None))
        self._document_id = int(value or 0)

    def setImageBitmap(self, bitmap):
        self._set("bitmap", getattr(bitmap, "_id", None))

    def setRoundRadius(self, radius):
        self._set("round_radius", int(radius))

    def setAspectFit(self, value):
        self._set("aspect_fit", bool(value))


class SeekBar(View):
    _java_name = "android.widget.SeekBar"

    class OnSeekBarChangeListener(_Interface):
        def onProgressChanged(self, seek_bar, progress, from_user):
            pass

        def onStartTrackingTouch(self, seek_bar):
            pass

        def onStopTrackingTouch(self, seek_bar):
            pass

    def __init__(self, context=None):
        super().__init__(context)
        self._kind = "seek"
        self._minimum = 0
        self._maximum = 100
        self._progress = 0
        self._listener = None

    def setOnSeekBarChangeListener(self, listener):
        self._listener = listener

    def getProgress(self):
        return self._progress

    def getMax(self):
        return self._maximum

    def getMin(self):
        return self._minimum

    def setMax(self, value):
        self._maximum = max(self._minimum, int(value))
        self.setProgress(self._progress)

    def setMin(self, value):
        self._minimum = min(self._maximum, int(value))
        self.setProgress(self._progress)

    def setProgress(self, value, animate=False):
        value = min(self._maximum, max(self._minimum, int(value)))
        changed = value != self._progress
        self._progress = value
        self._set("minimum", self._minimum)
        self._set("maximum", self._maximum)
        self._set("progress", value)
        if changed and self._listener is not None:
            _invoke(self._listener, "onProgressChanged", self, value, False)


class ProgressBar(View):
    _java_name = "android.widget.ProgressBar"

    def __init__(self, context=None, *args):
        super().__init__(context)
        self._kind = "progress"

    def setIndeterminate(self, value):
        self._set("indeterminate", bool(value))

    def setProgress(self, value):
        self._set("progress", int(value))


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


class AspectRatioFrameLayout(FrameLayout):
    RESIZE_MODE_FIT = 0
    RESIZE_MODE_FIXED_WIDTH = 1
    RESIZE_MODE_FIXED_HEIGHT = 2
    RESIZE_MODE_FILL = 3
    RESIZE_MODE_ZOOM = 4

    def setAspectRatio(self, ratio, rotation=0):
        self._aspect_ratio = float(ratio or 0)
        if int(rotation) % 180:
            self._aspect_ratio = 1.0 / self._aspect_ratio if self._aspect_ratio else 0.0

    def setResizeMode(self, mode):
        self._resize_mode = int(mode)


class SeekBarView(SeekBar):
    class SeekBarViewDelegate(_Interface):
        def onSeekBarDrag(self, stop, progress):
            pass

        def onSeekBarPressed(self, pressed):
            pass

        def getContentDescription(self):
            return None

        def getStepsCount(self):
            return 0

        def needVisuallyDivideSteps(self):
            return False

    def __init__(self, context=None, *args):
        super().__init__(context)
        self._delegate = None
        self._report_changes = False

    def setColors(self, *args):
        self._colors = args

    def setReportChanges(self, value):
        self._report_changes = bool(value)

    def setDelegate(self, delegate):
        self._delegate = delegate

    def setProgress(self, value, animate=False):
        super().setProgress(value, animate)
        if self._delegate is not None and self._report_changes:
            progress = self._progress / float(max(1, self._maximum))
            _invoke(self._delegate, "onSeekBarDrag", False, progress)


class VideoPlayer:
    """Desktop fallback for Telegram's Android VideoPlayer.

    Streams open through oxDesktop's URL handler, which delegates to the OS
    browser/media handler. Android surface controls stay as inert UI; this
    does not claim embedded seek/speed/fullscreen parity.
    """

    STATE_IDLE = 1
    STATE_BUFFERING = 2
    STATE_READY = 3
    STATE_ENDED = 4

    class VideoPlayerDelegate(_Interface):
        def onStateChanged(self, play_when_ready, playback_state):
            pass

        def onError(self, player, error):
            pass

        def onVideoSizeChanged(self, width, height, rotation, ratio):
            pass

        def onRenderedFirstFrame(self):
            pass

    def __init__(self):
        self._delegate = None
        self._url = None
        self._play_when_ready = True
        self._state = self.STATE_IDLE
        self._opened = False

    def setDelegate(self, delegate):
        self._delegate = delegate

    def setTextureView(self, texture):
        self._texture = texture

    def setLooping(self, value):
        self._looping = bool(value)

    def handleAudioFocus(self, value):
        return None

    def setMute(self, value):
        self._muted = bool(value)

    def setPlayWhenReady(self, value):
        self._play_when_ready = bool(value)

    def setPlaybackSpeed(self, value):
        self._speed = float(value)

    def preparePlayer(self, uri, media_type="other"):
        self._url = str(uri)
        self._state = self.STATE_READY
        if self._play_when_ready:
            self._open_external()
        self._notify()

    def _open_external(self):
        if self._opened or not self._url:
            return
        if not self._url.lower().startswith(("https://", "http://")):
            raise ValueError("Only web streams can be opened by the desktop player fallback")
        _call("webview.open", {
            "url": self._url, "title": "oxDesktop Plugin Player"})
        self._opened = True
        import isolated_compat
        isolated_compat._toast("Видео открыто во внешнем проигрывателе")

    def _notify(self):
        _invoke(self._delegate, "onStateChanged", self._play_when_ready, self._state)

    def play(self):
        self._play_when_ready = True
        self._open_external()
        self._notify()

    def pause(self):
        self._play_when_ready = False
        self._notify()

    def isPlaying(self):
        return self._opened and self._play_when_ready

    def getPlaybackState(self):
        return self._state

    def getCurrentPosition(self):
        return 0

    def getDuration(self):
        return 0

    def getBufferedPercentage(self):
        return 0

    def seekTo(self, position):
        return None

    def releasePlayer(self):
        self._state = self.STATE_IDLE
        self._url = None
        self._opened = False


class ScrollView(ViewGroup):
    LayoutParams = LayoutParams

    def __init__(self, context=None):
        super().__init__(context)
        self._kind = "scroll"


class TextView(View):
    class OnEditorActionListener(_Interface):
        def onEditorAction(self, view, action_id, event):
            return False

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


class EditTextBoldCursor(EditText):
    _java_name = "org.telegram.ui.Components.EditTextBoldCursor"

    def setCursorColor(self, color):
        self._cursor_color = int(color)

    def setCursorSize(self, size):
        self._cursor_size = int(size)

    def setCursorWidth(self, width):
        self._cursor_width = int(width)

    def setHintText(self, text, animated=False):
        self.setHint(text)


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


class _FragmentActionBar:
    def __init__(self, fragment):
        self.fragment = fragment
        self.title = ""
        self.visibility = 0

    def setTitle(self, title):
        self.title = str(title or "")
        if self.fragment._title_view is not None:
            self.fragment._title_view.setText(self.title)

    def getTitle(self):
        return self.title

    def setVisibility(self, value):
        self.visibility = int(value)
        if self.fragment._toolbar is not None:
            self.fragment._toolbar.setVisibility(int(value))

    def setSubtitle(self, subtitle):
        self.subtitle = str(subtitle or "")

    def createMenu(self):
        return _FragmentMenu(self.fragment)


class _FragmentMenu:
    def __init__(self, fragment):
        self.fragment = fragment

    def addItem(self, item_id, icon=None, provider=None):
        toolbar = self.fragment._toolbar
        if toolbar is None:
            return None
        button = TextView(LaunchActivity.instance, text="⋯")
        button.setGravity(Gravity.CENTER)
        button.setOnClickListener(lambda _view=None: self.fragment.delegate.onMenuItemClick(
            int(item_id)))
        toolbar.addView(button, LayoutHelper.createLinear(40, -1))
        return button


class UniversalFragmentDelegate(_Interface):
    def beforeCreateView(self):
        pass

    def afterCreateView(self, view):
        return view

    def getTitle(self):
        return ""

    def onFragmentDestroy(self):
        pass

    def onBackPressed(self):
        return None


class UniversalFragment:
    """Generic ExteraGram fragment facade rendered as an oxDesktop sheet."""

    _java_name = "com.exteragram.messenger.plugins.ui.components.templates.UniversalFragment"

    def __init__(self, delegate):
        self.delegate = delegate
        self.currentAccount = 0
        self._action_bar = _FragmentActionBar(self)
        self._sheet = None
        self._root = None
        self._toolbar = None
        self._title_view = None

    def setCurrentAccount(self, account):
        self.currentAccount = int(account)

    def getActionBar(self):
        return self._action_bar

    def getParentActivity(self):
        return LaunchActivity.instance

    def getContext(self):
        return LaunchActivity.instance

    def getResourceProvider(self):
        return None

    def present(self):
        if self._sheet is not None:
            return False
        try:
            self.delegate.onFragmentCreate()
        except Exception:
            pass
        self.delegate.beforeCreateView()
        root = LinearLayout(LaunchActivity.instance)
        root.setOrientation(LinearLayout.VERTICAL)
        toolbar = LinearLayout(LaunchActivity.instance)
        toolbar.setOrientation(LinearLayout.HORIZONTAL)
        toolbar.setGravity(Gravity.CENTER_VERTICAL)
        toolbar.setPadding(12, 0, 4, 0)
        title = TextView(LaunchActivity.instance, text=str(self.delegate.getTitle() or ""))
        self._title_view = title
        title.setTextSize(17)
        title.setSingleLine(True)
        toolbar.addView(title, LayoutHelper.createLinear(0, -1, 1.0))
        close = TextView(LaunchActivity.instance, text="×")
        close.setGravity(Gravity.CENTER)
        close.setTextSize(24)
        close.setOnClickListener(lambda _view=None: self.finishFragment())
        toolbar.addView(close, LayoutHelper.createLinear(44, -1))
        self._toolbar = toolbar
        root.addView(toolbar, LayoutHelper.createLinear(-1, 48))
        body = FrameLayout(LaunchActivity.instance)
        root.addView(body, LayoutHelper.createLinear(-1, 0, 1.0))
        self._root = self.delegate.afterCreateView(body) or body
        if self._root is not body:
            body.addView(self._root, LayoutHelper.createFrame(-1, -1))
        self._sheet = _Sheet(root, "sheet", self._closed).show()
        return True

    def _closed(self, *args):
        self._sheet = None
        try:
            self.delegate.onFragmentDestroy()
        except Exception:
            pass

    def finishFragment(self):
        if self._sheet is not None:
            self._sheet.dismiss()
            self._sheet = None

    def onBackPressed(self):
        consumed = self.delegate.onBackPressed()
        if consumed is None or not bool(consumed):
            self.finishFragment()
            return True
        return True


class _PluginActionBarLayout:
    def presentFragment(self, fragment):
        return bool(getattr(fragment, "present", lambda: False)())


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
    elif event == "seek" and isinstance(view, SeekBar):
        value = min(view._maximum, max(view._minimum, int(data.get("text") or 0)))
        view._progress = value
        view._props["progress"] = value
        _invoke(view._listener, "onProgressChanged", view, value, True)
    elif event == "seek_start" and isinstance(view, SeekBar):
        _invoke(view._listener, "onStartTrackingTouch", view)
    elif event == "seek_stop" and isinstance(view, SeekBar):
        _invoke(view._listener, "onStopTrackingTouch", view)
    elif event == "touch" and view._touch is not None:
        try:
            details = json.loads(str(data.get("text") or "{}"))
            motion = MotionEvent(
                details.get("action", MotionEvent.ACTION_CANCEL),
                details.get("x", 0.0), details.get("y", 0.0),
                details.get("pointer_id", 0))
            _invoke(view._touch, "onTouch", view, motion)
        except (TypeError, ValueError):
            pass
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
    from android_views import Canvas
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
        "android.view": (View, ViewGroup, Gravity, MotionEvent, TextureView, ViewPropertyAnimator),
        "android.widget": (TextView, EditText, LinearLayout, FrameLayout, ScrollView,
                           HorizontalScrollView, ImageView, BackupImageView, EditTextBoldCursor, SeekBar,
                           ProgressBar, Toast),
        "android.graphics.drawable": (Drawable, ColorDrawable, GradientDrawable,
                                      ShapeDrawable, LayerDrawable, ClipDrawable),
        "android.graphics.drawable.shapes": (RectShape, RoundRectShape, PathShape),
        "android.graphics": (Typeface, Canvas, *isolated_graphics.EXPORTS),
        "android.util": (TypedValue,),
        "android.text": (TextWatcher, InputFilter, TextUtils, InputType, SpannableString),
        "android.content": (DialogInterface, Context, Intent, ClipData),
        "android.os": (Environment,),
        "android.net": (Uri,),
        "dalvik.system": (isolated_dex.DexClassLoader, isolated_dex.InMemoryDexClassLoader,
                          isolated_dex.PathClassLoader),
        "java.nio": (isolated_dex.ByteBuffer,),
        "org.telegram.tgnet": (isolated_tgnet.TLRPC, isolated_tgnet.SerializedData),
        "org.telegram.messenger": (ApplicationLoader,),
        "org.telegram.ui": (LaunchActivity, AspectRatioFrameLayout),
        "android.content.pm": (ActivityInfo,),
        "android.view.inputmethod": (EditorInfo,),
        "android.app": (AlertDialog, Activity, Dialog),
        "android.webkit": (CookieManager, ValueCallback, WebView, WebViewClient,
                            WebChromeClient),
        "androidx.core.graphics": (isolated_graphics.ColorUtils,),
        "org.telegram.ui.ActionBar": (AlertDialog, Theme, BottomSheet),
        "org.telegram.ui.Components": (BottomSheet, LayoutHelper, ScaleStateListAnimator,
                                       BackupImageView, EditTextBoldCursor, SeekBarView, VideoPlayer),
        "com.exteragram.messenger.plugins.ui.components.templates":
            (UniversalFragment, UniversalFragmentDelegate),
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
        "org.telegram.tgnet.SerializedData": isolated_tgnet.SerializedData,
        "org.telegram.tgnet.ConnectionsManager": module("org.telegram.tgnet").ConnectionsManager,
        "java.lang.Runnable": Runnable,
        "android.webkit.ValueCallback": ValueCallback,
        "android.view.View$OnClickListener": View.OnClickListener,
        "android.content.DialogInterface$OnClickListener": DialogInterface.OnClickListener,
        "android.content.DialogInterface$OnDismissListener": DialogInterface.OnDismissListener,
        "android.view.View": View, "android.view.ViewGroup": ViewGroup,
        "android.view.MotionEvent": MotionEvent, "android.view.TextureView": TextureView,
        "android.view.ViewPropertyAnimator": ViewPropertyAnimator,
        "android.view.View$OnTouchListener": View.OnTouchListener,
        "android.widget.TextView": TextView, "android.widget.EditText": EditText,
        "android.widget.TextView$OnEditorActionListener": TextView.OnEditorActionListener,
        "android.widget.LinearLayout": LinearLayout, "android.widget.FrameLayout": FrameLayout,
        "android.widget.ScrollView": ScrollView,
        "android.widget.HorizontalScrollView": HorizontalScrollView,
        "android.widget.ImageView": ImageView, "android.widget.SeekBar": SeekBar,
        "android.widget.ProgressBar": ProgressBar,
        "android.text.TextWatcher": TextWatcher,
        "android.text.InputFilter": InputFilter,
        "android.text.InputType": InputType,
        "android.text.TextUtils": TextUtils,
        "android.text.TextUtils$TruncateAt": TextUtils.TruncateAt,
        "android.text.InputFilter$LengthFilter": InputFilter.LengthFilter,
        "android.content.DialogInterface": DialogInterface,
        "android.app.AlertDialog": AlertDialog,
        "android.app.Dialog": Dialog,
        "android.widget.Toast": Toast,
        "android.text.SpannableString": SpannableString,
        "android.content.Context": Context, "android.app.Activity": Activity,
        "android.os.Environment": Environment,
        "android.content.Intent": Intent,
        "android.content.ClipData": ClipData,
        "android.graphics.Canvas": Canvas,
        "org.telegram.ui.Components.BackupImageView": BackupImageView,
        "org.telegram.ui.Components.EditTextBoldCursor": EditTextBoldCursor,
        **{"android.graphics.drawable." + cls.__name__: cls for cls in
           (Drawable, ColorDrawable, GradientDrawable, ShapeDrawable, LayerDrawable, ClipDrawable)},
        **{"android.graphics.drawable.shapes." + cls.__name__: cls for cls in
           (RectShape, RoundRectShape, PathShape)},
        "android.content.pm.ActivityInfo": ActivityInfo,
        "android.view.inputmethod.EditorInfo": EditorInfo,
        "android.graphics.Typeface": Typeface, "android.util.TypedValue": TypedValue,
        "android.webkit.CookieManager": CookieManager,
        "android.webkit.ValueCallback": ValueCallback,
        "android.webkit.WebView": WebView,
        "android.webkit.WebViewClient": WebViewClient,
        "android.webkit.WebChromeClient": WebChromeClient,
        "androidx.core.graphics.ColorUtils": isolated_graphics.ColorUtils,
        "org.telegram.ui.AspectRatioFrameLayout": AspectRatioFrameLayout,
        "org.telegram.ui.Components.SeekBarView": SeekBarView,
        "org.telegram.ui.Components.VideoPlayer": VideoPlayer,
        "com.exteragram.messenger.plugins.ui.components.templates.UniversalFragment":
            UniversalFragment,
        "com.exteragram.messenger.plugins.ui.components.templates.UniversalFragment$UniversalFragmentDelegate":
            UniversalFragmentDelegate,
        "org.telegram.ui.Components.ScaleStateListAnimator": ScaleStateListAnimator,
        "org.telegram.ui.ActionBar.Theme": Theme,
        "org.telegram.ui.ActionBar.AlertDialog": AlertDialog,
        "org.telegram.ui.Components.BottomSheet": BottomSheet,
        "org.telegram.ui.ActionBar.BottomSheet": BottomSheet,
        "org.telegram.ui.Components.LayoutHelper": LayoutHelper,
    }

    # Android animation APIs are implemented as worker-side shims. Their
    # callbacks are marshalled through the same bounded UI/event bridge used
    # by the declarative Qt widgets.
    import android_animation
    for package, members in android_animation.shims().items():
        target = module(package)
        for name, cls in members.items():
            setattr(target, name, cls)
            classes[package + "." + name] = cls

    classes.update({
        "android.animation.Animator$AnimatorListener": android_animation.Animator.AnimatorListener,
        "android.animation.Animator$AnimatorPauseListener": android_animation.Animator.AnimatorPauseListener,
        "android.animation.ValueAnimator$AnimatorUpdateListener":
            android_animation.ValueAnimator.AnimatorUpdateListener,
        "android.view.ViewTreeObserver": android_animation.ViewTreeObserver,
        "android.view.View$OnAttachStateChangeListener": android_animation.OnAttachStateChangeListener,
        "android.view.View$OnLayoutChangeListener": android_animation.OnLayoutChangeListener,
        "android.view.View$OnLongClickListener": android_animation.OnLongClickListener,
        "android.view.View$OnFocusChangeListener": android_animation.OnFocusChangeListener,
        "android.view.ViewTreeObserver$OnGlobalLayoutListener":
            android_animation.ViewTreeObserver.OnGlobalLayoutListener,
        "android.view.ViewTreeObserver$OnPreDrawListener":
            android_animation.ViewTreeObserver.OnPreDrawListener,
        "android.view.ViewTreeObserver$OnScrollChangedListener":
            android_animation.ViewTreeObserver.OnScrollChangedListener,
        "android.widget.SeekBar$OnSeekBarChangeListener": SeekBar.OnSeekBarChangeListener,
        "android.widget.ImageView$ScaleType": ImageView.ScaleType,
        "android.graphics.Bitmap$Config": isolated_graphics.Bitmap.Config,
        "android.graphics.Bitmap$CompressFormat": isolated_graphics.Bitmap.CompressFormat,
        "android.graphics.BitmapFactory$Options": isolated_graphics.BitmapFactory.Options,
        "android.graphics.Shader$TileMode": isolated_graphics.Shader.TileMode,
        "android.graphics.Paint$Style": isolated_graphics.Paint.Style,
        "android.graphics.Paint$Align": isolated_graphics.Paint.Align,
        "androidx.dynamicanimation.animation.DynamicAnimation$OnAnimationEndListener":
            android_animation.DynamicAnimation.OnAnimationEndListener,
        "androidx.dynamicanimation.animation.DynamicAnimation$OnAnimationUpdateListener":
            android_animation.DynamicAnimation.OnAnimationUpdateListener,
        "androidx.dynamicanimation.animation.DynamicAnimation$ViewProperty":
            android_animation.DynamicAnimation.ViewProperty,
    })

    reflect = module("java.lang.reflect")
    try:
        import android_api
        import oxd_java
        reflect.Modifier = oxd_java.Modifier
        reflect.Method = android_api.JavaMethod
        reflect.Field = android_api.JavaField
        reflect.Constructor = android_api.JavaConstructor
        reflect.AccessibleObject = android_api.JavaMethod
        classes["java.lang.reflect.Modifier"] = oxd_java.Modifier
        classes["java.lang.reflect.Method"] = android_api.JavaMethod
        classes["java.lang.reflect.Field"] = android_api.JavaField
        classes["java.lang.reflect.Constructor"] = android_api.JavaConstructor
    except Exception:
        pass
    _JAVA_SHIMS.update(classes)

    def lookup(name):
        return classes[name] if name in classes else (
            _JAVA_SHIMS[name] if name in _JAVA_SHIMS else original(name))

    java.jclass = lookup
    java.dynamic_proxy = dynamic_proxy
    result["hook_utils"].find_class = lookup
    return result
