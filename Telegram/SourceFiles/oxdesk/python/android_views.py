"""
oxDesktop Android View Emulation Hierarchy.
Provides View, TextView, LinearLayout, and GradientDrawable emulation for Qt mapping.
"""

import json
import threading

import _compat
try:
    import _extera
except ImportError:
    # The isolated plugin worker has no host extension. Canvas and the
    # compatibility value classes remain usable; host-only calls still fail.
    _extera = None


# State

_ids = [0]
_bitmaps = [0]
_lock = threading.RLock()
_views = {}
_sheets = {}
_metrics = None
_metrics_lock = threading.Lock()


def _nid():
    with _lock:
        _ids[0] += 1
        return _ids[0]


def _native(name):
    return getattr(_extera, name, None)


def decode_bitmap_bytes(data, sample=1):
    native = _native("views_decode_bitmap")
    if native is None:
        raise RuntimeError("Native bitmap decoding is unavailable")
    data = bytes(data)
    sample = max(1, min(16, int(sample)))
    with _lock:
        _bitmaps[0] += 1
        ident = _bitmaps[0]
    width, height = native(ident, data, sample)
    if int(width) <= 0 or int(height) <= 0:
        raise ValueError("Invalid image data")
    bitmap = Bitmap(int(width), int(height))
    bitmap._id = ident
    bitmap._rendered = True
    return bitmap


def render_canvas_bitmap(width, height, operations):
    native = _native("views_render_canvas")
    if native is None:
        raise RuntimeError("Native canvas rendering is unavailable")
    width = max(1, min(2048, int(width)))
    height = max(1, min(2048, int(height)))
    with _lock:
        _bitmaps[0] += 1
        ident = _bitmaps[0]
    native(ident, width, height, json.dumps(operations, ensure_ascii=False,
                                             separators=(",", ":")))
    return {"id": ident, "width": width, "height": height}


def _send_update(op):
    native = _native("views_update")
    if native is None:
        return
    try:
        native(json.dumps(op, ensure_ascii=False))
    except Exception:
        pass


def _metrics_data():
    global _metrics
    with _metrics_lock:
        if _metrics is None:
            native = _native("ui_metrics")
            if native is None:
                _metrics = {"dp": 2.0, "width": 1080, "height": 1920}
            else:
                try:
                    _metrics = json.loads(native())
                except Exception:
                    _metrics = {"dp": 2.0, "width": 1080, "height": 1920}
        return _metrics


class _DisplaySize:
    @property
    def x(self):
        return int(_metrics_data().get("width", 1080))

    @property
    def y(self):
        return int(_metrics_data().get("height", 1920))


displaySize = _DisplaySize()


def dp(value):
    try:
        return int(round(float(value) * float(_metrics_data().get("dp", 2.0))))
    except Exception:
        return int(value)


def density():
    try:
        return float(_metrics_data().get("dp", 2.0))
    except Exception:
        return 2.0


def theme_color(name):
    native = _native("theme_color")
    if native is None:
        return 0
    try:
        return int(native(str(name)))
    except Exception:
        return 0


def dispatch_click(view_id):
    with _lock:
        view = _views.get(view_id)
    if view is None:
        return False
    from android_utils import call_for_plugin
    listener = view._click
    callback = getattr(listener, "onClick", None)
    if callable(callback):
        call_for_plugin(view._owner, callback, view)
    elif callable(listener):
        call_for_plugin(view._owner, listener, view)
    else:
        return False
    return True


def dispatch_long_click(view_id):
    with _lock:
        view = _views.get(view_id)
    if view is None:
        return False
    listener = view.__dict__.get("_long_click")
    callback = getattr(listener, "onLongClick", listener)
    if not callable(callback):
        return False
    from android_utils import call_for_plugin
    return bool(call_for_plugin(view._owner, callback, view))


def dispatch_text_changed(view_id, text):
    with _lock:
        view = _views.get(view_id)
    if view is None:
        return False
    from android_utils import call_for_plugin
    for watcher in getattr(view, "_watchers", []):
        call_for_plugin(view._owner, getattr(watcher, "afterTextChanged", None), str(text))
    return True


def dispatch_editor_action(view_id, action_id=0):
    with _lock:
        view = _views.get(view_id)
    if view is None:
        return False
    listener = getattr(view, "_editor_action_listener", None)
    callback = getattr(listener, "onEditorAction", None)
    if callback is None:
        return False
    from android_utils import call_for_plugin
    result = call_for_plugin(view._owner, callback, view, int(action_id), None)
    return bool(result)


class MotionEvent:
    ACTION_DOWN = 0
    ACTION_UP = 1
    ACTION_MOVE = 2
    ACTION_CANCEL = 3

    def __init__(self, action, x, y, raw_x=None, raw_y=None):
        self._action = int(action)
        self._x = float(x)
        self._y = float(y)
        self._raw_x = float(x if raw_x is None else raw_x)
        self._raw_y = float(y if raw_y is None else raw_y)

    def getAction(self):
        return self._action

    def getActionMasked(self):
        return self._action

    def getX(self, pointer_index=0):
        return self._x

    def getY(self, pointer_index=0):
        return self._y

    def getRawX(self):
        return self._raw_x

    def getRawY(self):
        return self._raw_y

    def getPointerCount(self):
        return 1


def dispatch_touch(view_id, action, x, y, raw_x=None, raw_y=None):
    with _lock:
        view = _views.get(view_id)
    if view is None:
        return False
    listener = getattr(view, "_touch", None)
    callback = getattr(listener, "onTouch", None)
    if callback is None:
        return False
    from android_utils import call_for_plugin
    event = MotionEvent(action, x, y, raw_x, raw_y)
    return bool(call_for_plugin(view._owner, callback, view, event))


def dispatch_seek_event(view_id, event, progress=0.0):
    with _lock:
        view = _views.get(view_id)
    if view is None:
        return False
    if event in ("dragged", "released"):
        view._props["progress"] = min(1.0, max(0.0, float(progress)))
    callback = getattr(view, "_seek_event", None)
    if callback is not None:
        callback(event, progress)
        return True
    delegate = getattr(view, "_delegate", None)
    if delegate is None:
        return False
    from android_utils import safe_call
    if event == "pressed":
        safe_call(getattr(delegate, "onSeekBarPressed", None), True)
    elif event == "released":
        safe_call(getattr(delegate, "onSeekBarDrag", None), True, float(progress))
        safe_call(getattr(delegate, "onSeekBarPressed", None), False)
    elif event == "dragged":
        safe_call(getattr(delegate, "onSeekBarDrag", None), False, float(progress))
    return True


def handle_sheet_closed(sheet_id):
    entry = _sheets.pop(sheet_id, None)
    with _lock:
        for view in list(_views.values()):
            if view._sheet == sheet_id:
                view._sheet = None
                view._live = False
    if entry and entry.get("dismiss"):
        from android_utils import safe_call
        safe_call(entry["dismiss"])
    return True


# Drawables

class GradientDrawable:
    RECTANGLE = 0
    OVAL = 1
    LINE = 2
    RING = 3
    LINEAR_GRADIENT = 0
    RADIAL_GRADIENT = 1
    SWEEP_GRADIENT = 2

    class Orientation:
        TOP_BOTTOM = "TOP_BOTTOM"
        TR_BL = "TR_BL"
        RIGHT_LEFT = "RIGHT_LEFT"
        BR_TL = "BR_TL"
        BOTTOM_TOP = "BOTTOM_TOP"
        BL_TR = "BL_TR"
        LEFT_RIGHT = "LEFT_RIGHT"
        TL_BR = "TL_BR"

    def __init__(self, orientation=None, colors=None):
        self.kind = "rounded"
        self.radius = 0
        self.color = None
        self.gradient = list(colors) if colors else None
        self.orientation = orientation
        self.stroke = None

    def setCornerRadius(self, radius):
        self.radius = float(radius)
        return self

    def setShape(self, shape):
        self.shape = shape
        return self

    def __getattr__(self, item):
        if item.startswith(("set", "mutate", "invalidate")):
            return lambda *args, **kwargs: self
        raise AttributeError(item)

    def setColor(self, color):
        self.color = int(color) if color is not None else None
        return self

    def setColors(self, colors):
        self.gradient = list(colors) if colors else None
        return self

    def setOrientation(self, orientation):
        self.orientation = orientation
        return self

    def setStroke(self, width, color):
        self.stroke = [float(width), int(color)]
        return self

    def _data(self):
        data = {"kind": "rounded", "radius": self.radius}
        if self.color is not None:
            data["color"] = self.color
        if self.gradient:
            data["gradient"] = [int(c) for c in self.gradient]
        if self.stroke:
            data["stroke"] = self.stroke
        return data


class ColorDrawable:
    def __init__(self, color):
        self.color = int(color)

    def _data(self):
        return {"kind": "flat", "color": self.color}


class BitmapDrawable:
    def __init__(self, resources=None, bitmap=None):
        self.bitmap = bitmap

    def _data(self):
        if self.bitmap is not None:
            self.bitmap._render()
            return {"kind": "bitmap", "bitmap": self.bitmap._id}
        return {"kind": "flat", "color": 0}


class Drawable:
    pass


class LayerDrawable:
    def __init__(self, layers=None):
        self.layers = list(layers or [])

    def setLayerInset(self, index, left, top, right, bottom):
        return self

    def _data(self):
        base = self.layers[0]._data() if self.layers else {"kind": "flat", "color": 0}
        return base


# Graphics

class Typeface(metaclass=_compat.LenientMeta):
    NORMAL = 0
    BOLD = 1
    ITALIC = 2
    BOLD_ITALIC = 3
    DEFAULT = 0
    DEFAULT_BOLD = 1
    MONOSPACE = 2
    SANS_SERIF = 3
    SERIF = 4

    @staticmethod
    def create(family_or_typeface, style=0):
        return int(style) & Typeface.BOLD_ITALIC


class RectF:
    def __init__(self, left=0, top=0, right=0, bottom=0):
        self.left = float(left)
        self.top = float(top)
        self.right = float(right)
        self.bottom = float(bottom)

    def set(self, *args):
        if len(args) == 1:
            rect = args[0]
            args = (rect.left, rect.top, rect.right, rect.bottom)
        self.left, self.top, self.right, self.bottom = map(float, args)

    def width(self):
        return self.right - self.left

    def height(self):
        return self.bottom - self.top

    def centerX(self):
        return (self.left + self.right) / 2

    def centerY(self):
        return (self.top + self.bottom) / 2

    def contains(self, x, y):
        return self.left <= x < self.right and self.top <= y < self.bottom

    def inset(self, x, y):
        self.left += x
        self.right -= x
        self.top += y
        self.bottom -= y


class Path:
    class Direction:
        CW = 0
        CCW = 1

    def __init__(self):
        self.commands = []

    def rewind(self):
        self.commands.clear()

    reset = rewind

    def moveTo(self, x, y):
        self.commands.append(["move", x, y])

    def lineTo(self, x, y):
        self.commands.append(["line", x, y])

    def quadTo(self, x1, y1, x2, y2):
        self.commands.append(["quad", x1, y1, x2, y2])

    def cubicTo(self, x1, y1, x2, y2, x3, y3):
        self.commands.append(["cubic", x1, y1, x2, y2, x3, y3])

    def close(self):
        self.commands.append(["close"])

    def addCircle(self, x, y, radius, direction):
        self.commands.append(["circle", x, y, radius])

    def addRoundRect(self, rect, rx, ry, direction):
        self.commands.append(["rrect", rect.left, rect.top, rect.right, rect.bottom, rx, ry])


class Paint(metaclass=_compat.LenientMeta):
    ANTI_ALIAS_FLAG = 1

    def __getattr__(self, item):
        if item.startswith("__"):
            raise AttributeError(item)
        return lambda *args, **kwargs: self

    class Style:
        FILL = 0
        STROKE = 1
        FILL_AND_STROKE = 2

    class Align:
        LEFT = 0
        CENTER = 1
        RIGHT = 2

    def __init__(self, flags=0):
        self.style = Paint.Style.FILL
        self.color = 0xFF000000
        self.stroke_width = 1.0
        self.text_size = 16.0
        self.text_align = Paint.Align.LEFT
        self.typeface = Typeface.DEFAULT
        self.alpha = 255
        self.shader = None

    def reset(self):
        self.__init__()

    def setAlpha(self, alpha):
        self.alpha = max(0, min(255, int(alpha)))

    def setShader(self, shader):
        old, self.shader = self.shader, shader
        return old

    def getStrokeWidth(self):
        return self.stroke_width

    def setAntiAlias(self, enabled):
        pass

    def setSubpixelText(self, enabled):
        pass

    def setStrokeCap(self, cap):
        pass

    def setStrokeJoin(self, join):
        pass

    def setLetterSpacing(self, spacing):
        self.letter_spacing = float(spacing)

    def setStyle(self, style):
        self.style = style
        return self

    def setColor(self, color):
        self.color = int(color)
        return self

    def setStrokeWidth(self, width):
        self.stroke_width = float(width)
        return self

    def setTextSize(self, size):
        self.text_size = float(size)
        return self

    def setTextAlign(self, align):
        self.text_align = align
        return self

    def setTypeface(self, typeface):
        self.typeface = typeface if typeface is not None else Typeface.DEFAULT
        return self

    def measureText(self, text):
        native = _native("measure_text")
        if native is None:
            return float(len(str(text)) * self.text_size * 0.55)
        try:
            return float(native(str(text), int(self.text_size),
                                int(self.typeface) == Typeface.DEFAULT_BOLD))
        except Exception:
            return float(len(str(text)) * self.text_size * 0.55)

    def _data(self):
        return {
            "style": int(self.style),
            "color": int(self.color),
            "stroke_width": self.stroke_width,
            "text_size": self.text_size,
            "text_align": int(self.text_align),
            "bold": int(self.typeface) == Typeface.DEFAULT_BOLD,
            "alpha": self.alpha,
            "gradient": self.shader.data if isinstance(self.shader, (LinearGradient, RadialGradient)) else None,
        }


class LinearGradient:
    def __init__(self, x1, y1, x2, y2, colors, positions, mode):
        self.data = {"points": [x1, y1, x2, y2], "colors": list(colors),
                     "positions": list(positions) if positions else None}


class RadialGradient:
    def __init__(self, x, y, radius, colors, positions, mode):
        self.data = {"radial": [x, y, radius], "colors": list(colors),
                     "positions": list(positions) if positions else None}


class Bitmap:
    class Config:
        ARGB_8888 = 0
        RGB_565 = 1
        ALPHA_8 = 2

    def __init__(self, width, height, config=None):
        self._id = None
        self.width = int(width)
        self.height = int(height)
        self.ops = []
        self._rendered = False

    def isRecycled(self):
        return getattr(self, "_recycled", False)

    def recycle(self):
        self._recycled = True

    @staticmethod
    def createBitmap(width, height, config=None):
        return Bitmap(width, height, config)

    def _render(self):
        if self._rendered:
            return
        self._rendered = True
        with _lock:
            _bitmaps[0] += 1
            self._id = _bitmaps[0]
        native = _native("views_render_canvas")
        if native is None:
            return
        try:
            native(self._id, self.width, self.height,
                   json.dumps(self.ops, ensure_ascii=False))
        except Exception:
            pass


class Canvas:
    def __init__(self, bitmap):
        self._bitmap = bitmap
        self._save_count = 1

    def save(self):
        count = self._save_count
        self._save_count += 1
        self._bitmap.ops.append({"op": "save"})
        return count

    def restoreToCount(self, count):
        while self._save_count > max(1, count):
            self._bitmap.ops.append({"op": "restore"})
            self._save_count -= 1

    def translate(self, x, y):
        self._bitmap.ops.append({"op": "translate", "values": [x, y]})

    def scale(self, x, y):
        self._bitmap.ops.append({"op": "scale", "values": [x, y]})

    def rotate(self, angle, *pivot):
        self._bitmap.ops.append({"op": "rotate", "values": [angle, *pivot]})

    def clipRect(self, left, top, right, bottom):
        self._bitmap.ops.append({"op": "clip_rect", "rect": [left, top, right, bottom]})
        return True

    def clipPath(self, path):
        self._bitmap.ops.append({"op": "clip_path", "path": list(path.commands)})
        return True

    def drawPath(self, path, paint):
        self._draw(paint)
        self._op({"op": "path", "path": list(path.commands)})

    def _op(self, data):
        data["paint"] = self._paint._data() if getattr(self, "_paint", None) else None
        self._bitmap.ops.append(data)

    def _draw(self, paint):
        self._paint = paint

    def drawRoundRect(self, *args):
        if len(args) == 7:
            left, top, right, bottom, rx, ry, paint = args
            rect = RectF(left, top, right, bottom)
        else:
            rect, rx, ry, paint = args
        self._draw(paint)
        self._op({"op": "rrect", "rect": [rect.left, rect.top, rect.right, rect.bottom],
                  "rx": float(rx), "ry": float(ry)})

    def drawRect(self, *args):
        if len(args) == 5:
            left, top, right, bottom, paint = args
            rect = RectF(left, top, right, bottom)
        else:
            rect, paint = args
        self._draw(paint)
        self._op({"op": "rect", "rect": [rect.left, rect.top, rect.right, rect.bottom]})

    def drawCircle(self, cx, cy, radius, paint):
        self._draw(paint)
        self._op({"op": "circle", "cx": float(cx), "cy": float(cy), "radius": float(radius)})

    def drawLine(self, x1, y1, x2, y2, paint):
        self._draw(paint)
        self._op({"op": "line", "from": [float(x1), float(y1)], "to": [float(x2), float(y2)]})

    def drawArc(self, rect, start, sweep, use_center, paint):
        self._draw(paint)
        self._op({"op": "arc", "rect": [rect.left, rect.top, rect.right, rect.bottom],
                  "start": float(start), "sweep": float(sweep)})

    def drawText(self, text, x, y, paint):
        self._draw(paint)
        self._op({"op": "text", "text": str(text), "x": float(x), "y": float(y)})

    def drawBitmap(self, bitmap, *args):
        if len(args) == 3 and not isinstance(args[0], (float, int)):
            _, rect, paint = args
            left, top = rect.left, rect.top
            dest = [rect.left, rect.top, rect.right, rect.bottom]
        else:
            left, top = args[:2]
            paint = args[2] if len(args) > 2 else None
            dest = None
        bitmap._render()
        self._draw(paint)
        self._op({"op": "bitmap", "bitmap": bitmap._id,
                  "x": float(left), "y": float(top), "rect": dest})


# Views

_UI_JAVA_NAMES = {
    "View": "android.view.View",
    "AlertDialog": "org.telegram.ui.ActionBar.AlertDialog",
}


class _UiClassMeta(type):
    def __getattr__(cls, item):
        if item.startswith("__"):
            raise AttributeError(item)
        if item in ("_java_name", "java_name"):
            return _UI_JAVA_NAMES.get(cls.__name__, "android.widget." + cls.__name__)
        if item.startswith("_"):
            raise AttributeError(item)
        outer = cls.__dict__.get("_java_name") or _UI_JAVA_NAMES.get(cls.__name__) or \
            "android.widget." + cls.__name__
        nested = "%s$%s" % (outer, item)
        import android_api
        if android_api.is_interface(nested):
            created = android_api.interface_type(nested)
        else:
            value = android_api.static_field(outer, item, android_api._SENTINEL)
            if value is not android_api._SENTINEL:
                setattr(cls, item, value)
                return value
            created = _compat.LenientMeta(item, (), {"_java_name": nested, "java_name": nested})
        setattr(cls, item, created)
        return created


class _ThemeMeta(type):
    def __getattr__(cls, item):
        if item.startswith("key_"):
            return "windowFg"
        if item.startswith("__"):
            raise AttributeError(item)
        return _compat.Stub("Theme." + item)


class Gravity:
    LEFT = 3
    TOP = 48
    RIGHT = 5
    BOTTOM = 80
    CENTER = 17
    CENTER_VERTICAL = 16
    CENTER_HORIZONTAL = 1
    NO_GRAVITY = 0
    START = 8388611
    END = 8388613
    FILL = 119
    FILL_HORIZONTAL = 7
    FILL_VERTICAL = 112


class LayoutParams:
    MATCH_PARENT = -1
    WRAP_CONTENT = -2

    def __init__(self, width=-2, height=-2, gravity=None):
        self.width = width
        self.height = height
        self.gravity = gravity
        self.margins = [0, 0, 0, 0]

    def setMargins(self, left, top, right, bottom):
        self.margins = [int(left), int(top), int(right), int(bottom)]
        return self


class LayoutHelper:
    MATCH_PARENT = -1
    WRAP_CONTENT = -2

    @staticmethod
    def _size(value):
        value = float(value or 0)
        return int(value) if value < 0 else int(dp(value))

    @staticmethod
    def _build(width, height, gravity, margins):
        params = LayoutParams(LayoutHelper._size(width), LayoutHelper._size(height), gravity)
        if margins:
            values = [int(dp(float(m or 0))) for m in (list(margins) + [0, 0, 0, 0])[:4]]
            params.setMargins(*values)
        return params

    @staticmethod
    def createLinear(width=-1, height=-2, *args):
        args = list(args)
        weight = 0.0
        gravity = None
        if args and isinstance(args[0], float):
            weight = args.pop(0)
        if len(args) in (1, 5):
            gravity = int(args.pop(0))
        params = LayoutHelper._build(width, height, gravity, args)
        params.weight = weight
        return params

    @staticmethod
    def createFrame(width=-1, height=-2, *args):
        args = list(args)
        gravity = None
        if len(args) in (1, 5):
            gravity = int(args.pop(0))
        return LayoutHelper._build(width, height, gravity, args)

    @staticmethod
    def createRelative(width=-1, height=-2, *args):
        return LayoutHelper._build(width, height, None, list(args)[:4])

    @staticmethod
    def createScroll(width=-1, height=-2, gravity=None, *args):
        return LayoutHelper._build(width, height, gravity, list(args)[:4])

    createLinearRelatively = createLinear
    createFrameRelatively = createFrame


class ViewPropertyAnimator:
    def __init__(self, view):
        self._view = view
        self._alpha = None
        self._tx = None
        self._ty = None
        self._duration = None

    def alpha(self, value):
        self._alpha = float(value)
        return self

    def translationX(self, value):
        self._tx = float(value)
        return self

    def translationY(self, value):
        self._ty = float(value)
        return self

    def alphaBy(self, value):
        return self.alpha(float(value) + (self._alpha or 0.0))

    def translationXBy(self, value):
        return self.translationX(float(value) + (self._tx or 0.0))

    def translationYBy(self, value):
        return self.translationY(float(value) + (self._ty or 0.0))

    def setDuration(self, ms):
        self._duration = int(ms)
        return self

    def getDuration(self):
        return self._duration if self._duration is not None else 200

    def setStartDelay(self, ms):
        self.__dict__["_delay"] = max(0, int(ms))
        return self

    def getStartDelay(self):
        return self.__dict__.get("_delay", 0)

    def setInterpolator(self, i):
        self.__dict__["_interpolator"] = i
        return self

    def getInterpolator(self):
        return self.__dict__.get("_interpolator")

    def setListener(self, listener):
        self.__dict__["_listener"] = listener
        return self

    def setUpdateListener(self, listener):
        self.__dict__["_update"] = listener
        return self

    def withStartAction(self, action):
        self.__dict__["_start_action"] = action
        return self

    def withEndAction(self, action):
        self.__dict__["_end_action"] = action
        return self

    def withLayer(self):
        return self

    def __getattr__(self, item):
        # scaleX/rotation/... are animated by the client only for alpha and
        # translation; other properties are accepted and ignored.
        if item.startswith("_"):
            raise AttributeError(item)
        return lambda *args, **kwargs: self

    def start(self):
        import android_animation as anim
        delay = self.getStartDelay()
        duration = self.getDuration()
        listener = self.__dict__.get("_listener")
        token = object()
        self.__dict__["_token"] = token

        def begin():
            if self.__dict__.get("_token") is not token:
                return
            anim._call(self.__dict__.get("_start_action"), "run")
            anim._call(listener, "onAnimationStart", self)
            self._view._apply({
                "op": "animate",
                "alpha": self._alpha,
                "tx": self._tx,
                "ty": self._ty,
                "duration": duration,
            })

            def finish():
                if self.__dict__.get("_token") is not token:
                    return
                self.__dict__["_token"] = None
                anim._call(self.__dict__.get("_update"), "onAnimationUpdate", self)
                anim._call(listener, "onAnimationEnd", self)
                anim._call(self.__dict__.get("_end_action"), "run")
            anim._later(finish, duration)

        if delay:
            anim._later(begin, delay)
        else:
            begin()

    def cancel(self):
        import android_animation as anim
        running = self.__dict__.get("_token") is not None
        self.__dict__["_token"] = None
        self._view._apply({"op": "animate_cancel"})
        if running:
            listener = self.__dict__.get("_listener")
            anim._call(listener, "onAnimationCancel", self)
            anim._call(listener, "onAnimationEnd", self)


class WindowInsets:
    class Type:
        @staticmethod
        def ime():
            return 1 << 3


class View(metaclass=_UiClassMeta):
    VISIBLE = 0
    INVISIBLE = 4
    GONE = 8

    class MeasureSpec:
        UNSPECIFIED = 0
        EXACTLY = 0x40000000
        AT_MOST = -0x80000000

        @staticmethod
        def makeMeasureSpec(size, mode):
            value = (int(size) & 0x3FFFFFFF) | (int(mode) & 0xC0000000)
            return value - 0x100000000 if value & 0x80000000 else value

        @staticmethod
        def getSize(spec):
            return int(spec) & 0x3FFFFFFF

        @staticmethod
        def getMode(spec):
            return View.MeasureSpec.makeMeasureSpec(0, spec)

    def __getattr__(self, item):
        if item.startswith("__") or item.startswith("_"):
            raise AttributeError(item)
        return _compat.lenient(type(self).__name__, item)

    class OnClickListener:
        def onClick(self, view):
            pass

    class OnTouchListener:
        _java_name = "android.view.View$OnTouchListener"
        java_name = _java_name

        def onTouch(self, view, event):
            return False

    _java_name = "android.view.View"

    @property
    def _live(self):
        return self.__dict__.get("_live_flag", False)

    @_live.setter
    def _live(self, value):
        value = bool(value)
        old = self.__dict__.get("_live_flag", False)
        if value and not old:
            self._dex_lifecycle("onAttachedToWindow")
        self.__dict__["_live_flag"] = value
        if old and not value:
            self._dex_lifecycle("onDetachedFromWindow")
        listeners = self.__dict__.get("_attach_listeners")
        if value == old or not listeners:
            return
        import android_animation as anim
        method = "onViewAttachedToWindow" if value else "onViewDetachedFromWindow"
        # Deliver outside the view lock the caller may hold.
        for listener in list(listeners):
            anim._later((lambda l: lambda: anim._call(l, method, self))(listener), 0)

    def _dex_lifecycle(self, name):
        binding = self.__dict__.get("_dex_view")
        if not binding:
            return
        module, target, owner = binding
        sig = owner + "->" + name + "()V"
        if sig not in module.methods:
            return
        from android_utils import call_for_plugin

        call_for_plugin(self._owner, module.invoke, sig, target, ())

    def onAttachedToWindow(self):
        pass

    def onDetachedFromWindow(self):
        pass

    def addOnAttachStateChangeListener(self, listener):
        if listener is None:
            return
        listeners = self.__dict__.setdefault("_attach_listeners", [])
        if listener not in listeners:
            listeners.append(listener)

    def removeOnAttachStateChangeListener(self, listener):
        listeners = self.__dict__.get("_attach_listeners") or []
        if listener in listeners:
            listeners.remove(listener)

    def isAttachedToWindow(self):
        return self._live

    def getViewTreeObserver(self):
        observer = self.__dict__.get("_tree_observer")
        if observer is None:
            import android_animation as anim
            observer = anim.ViewTreeObserver(self)
            self.__dict__["_tree_observer"] = observer
        return observer

    def __init__(self, context=None):
        from android_utils import plugin_owner
        self._owner = plugin_owner()
        self._id = _nid()
        with _lock:
            _views[self._id] = self
        self._children = []
        self._parent = None
        self._click = None
        self._touch = None
        self._sheet = None
        self._live = False
        self._props = {
            "type": "view",
            "visible": True,
            "visibility": 0,
            "padding": None,
            "bg": None,
        }

    def _set_prop(self, key, value, op=None):
        self._props[key] = value
        if op:
            op["id"] = self._id
            self._apply(op)

    def _apply(self, op):
        if self._live:
            op["id"] = self._id
            _send_update(op)

    def _data(self):
        data = dict(self._props)
        data["touch_listener"] = self._touch is not None
        data["clickable"] = self._click is not None
        data["long_clickable"] = self.__dict__.get("_long_click") is not None
        drawing = self.__dict__.get("_dex_draw")
        if drawing:
            module, target, method = drawing
            width, height = self.getWidth(), self.getHeight()
            bitmap = Bitmap.createBitmap(width, height)
            module.invoke(method, target, (Canvas(bitmap),))
            bitmap._render()
            data.update({"type": "imageview", "bitmap": bitmap._id})
        return data

    def getWidth(self):
        size = self.__dict__.get("_dex_size")
        return size[0] if size else self.__dict__.get("_layout_width", dp(240))

    def getHeight(self):
        size = self.__dict__.get("_dex_size")
        return size[1] if size else dp(120)

    def setMeasuredDimension(self, width, height):
        self.__dict__["_dex_size"] = (max(1, int(width)), max(1, int(height)))

    def getMeasuredWidth(self):
        return self.getWidth()

    def getMeasuredHeight(self):
        return self.getHeight()

    def onMeasure(self, width_spec, height_spec):
        spec = self.MeasureSpec
        self.setMeasuredDimension(
            spec.getSize(width_spec) or self.getWidth(),
            spec.getSize(height_spec) or self.getHeight())

    def onDraw(self, canvas):
        pass

    def setVisibility(self, visibility):
        visible = visibility == 0
        self._set_prop("visibility", int(visibility), {"op": "visibility", "value": int(visibility)})

    def setAlpha(self, alpha):
        value = float(alpha)
        self._props["alpha"] = value
        self._apply({"op": "alpha", "value": value})

    def getAlpha(self):
        return float(self._props.get("alpha", 1.0))

    def setCameraDistance(self, distance):
        self._props["camera_distance"] = float(distance)

    def setScaleX(self, scale):
        self._props["scale_x"] = float(scale)
        self._apply({"op": "scale_x", "value": float(scale)})

    def setScaleY(self, scale):
        self._props["scale_y"] = float(scale)
        self._apply({"op": "scale_y", "value": float(scale)})

    def getScaleX(self):
        return float(self._props.get("scale_x", 1.0))

    def getScaleY(self):
        return float(self._props.get("scale_y", 1.0))

    def setRotation(self, rotation):
        self._props["rotation"] = float(rotation)
        self._apply({"op": "rotation", "value": float(rotation)})

    def getRotation(self):
        return float(self._props.get("rotation", 0.0))

    def setOverScrollMode(self, mode):
        self._props["overscroll_mode"] = int(mode)

    def setHorizontalScrollBarEnabled(self, enabled):
        self._props["horizontal_scrollbar"] = bool(enabled)

    def setVerticalScrollBarEnabled(self, enabled):
        self._props["vertical_scrollbar"] = bool(enabled)

    def setSystemUiVisibility(self, flags):
        self._props["system_ui_flags"] = int(flags)

    def getSystemUiVisibility(self):
        return self._props.get("system_ui_flags", 0)

    def setTranslationX(self, value):
        value = float(value)
        previous = float(self._props.get("translation_x", 0.0))
        self._props["translation_x"] = value
        self._apply({"op": "translation_x", "value": value - previous})

    def setTranslationY(self, value):
        value = float(value)
        previous = float(self._props.get("translation_y", 0.0))
        self._props["translation_y"] = value
        self._apply({"op": "translation_y", "value": value - previous})

    def getTranslationX(self):
        return float(self._props.get("translation_x", 0.0))

    def getTranslationY(self):
        return float(self._props.get("translation_y", 0.0))

    def setOnTouchListener(self, listener):
        self._touch = listener
        self._apply({"op": "touch_listener", "enabled": listener is not None})

    def _set_pressed_feedback(self):
        if self.__dict__.get("_pressed_feedback"):
            return
        self.__dict__["_pressed_feedback"] = True
        previous = self._touch

        class Feedback:
            def onTouch(listener, view, event):
                action = event.getActionMasked()
                if action == MotionEvent.ACTION_DOWN:
                    view._apply({"op": "press_scale", "value": 0.96})
                elif action in (MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL):
                    view._apply({"op": "press_scale", "value": 1.0})
                callback = getattr(previous, "onTouch", previous)
                return callback(view, event) if callable(callback) else False

        self.setOnTouchListener(Feedback())

    def setClipChildren(self, value):
        pass

    def setClipToPadding(self, value):
        self._props["clip_to_padding"] = bool(value)

    def setFocusableInTouchMode(self, value):
        self._props["focusable"] = bool(value)

    def setContentDescription(self, description):
        self._set_prop("description", str(description or ""),
                       {"op": "description", "value": str(description or "")})

    def setLayoutParams(self, params):
        if params is None:
            return
        gravity = getattr(params, "gravity", None)
        self._apply({"op": "params",
                     "w": int(getattr(params, "width", -2)),
                     "h": int(getattr(params, "height", -2)),
                     "gravity": int(gravity) if gravity is not None else None})

    def setBackgroundColor(self, color):
        self._props["bg"] = ColorDrawable(color)._data()
        self._apply({"op": "bg", "value": self._props["bg"]})

    def setBackground(self, drawable):
        data = drawable._data() if hasattr(drawable, "_data") else None
        self._props["bg"] = data
        self._apply({"op": "bg", "value": data})

    def setBackgroundDrawable(self, drawable):
        self.setBackground(drawable)

    def setPadding(self, left, top, right, bottom):
        self._props["padding"] = [int(left), int(top), int(right), int(bottom)]
        self._apply({"op": "padding", "value": self._props["padding"]})

    def setClipToOutline(self, clip):
        self._set_prop("clip_to_outline", bool(clip),
                       {"op": "clip_to_outline", "value": bool(clip)})

    def setOnLongClickListener(self, listener):
        self._long_click = listener
        self._apply({"op": "long_clickable", "value": listener is not None})

    def setOnClickListener(self, listener):
        self._click = listener
        self._apply({"op": "clickable", "value": listener is not None})

    def performHapticFeedback(self, feedback, flags=0):
        return False

    def animate(self):
        return ViewPropertyAnimator(self)

    def invalidate(self):
        if self._live and self.__dict__.get("_dex_draw") and not self.__dict__.get("_drawing"):
            self.__dict__["_drawing"] = True
            try:
                self._apply({"op": "bitmap", "value": self._data().get("bitmap")})
            finally:
                self.__dict__["_drawing"] = False

    def postInvalidate(self):
        self.invalidate()

    def requestLayout(self):
        pass

    def forceLayout(self):
        pass

    def measure(self, width_spec, height_spec):
        binding = self.__dict__.get("_dex_view")
        if binding:
            module, target, owner = binding
            sig = owner + "->onMeasure(II)V"
            if sig in module.methods:
                from android_utils import call_for_plugin

                call_for_plugin(self._owner, module.invoke, sig, target,
                                (width_spec, height_spec))
                return
        self.onMeasure(width_spec, height_spec)

    def bringToFront(self):
        self._apply({"op": "bring_to_front"})

    def post(self, action, delay=0):
        from android_utils import run_on_ui_thread
        run_on_ui_thread(action, delay)
        return True

    def setTag(self, tag):
        self._tag = tag

    def getTag(self):
        return getattr(self, "_tag", None)

    def getId(self):
        return self._id

    def setId(self, view_id):
        pass

    def setEnabled(self, enabled):
        self._props["enabled"] = bool(enabled)
        self._apply({"op": "enabled", "value": bool(enabled)})

    def getContext(self):
        from android_utils import get_context
        return get_context()

    def getParent(self):
        return self._parent


class ViewGroup(View):
    def __init__(self, context=None):
        View.__init__(self, context)
        self._props["type"] = "viewgroup"

    def setGravity(self, gravity):
        self._props["child_gravity"] = int(gravity)
        self._apply({"op": "child_gravity", "value": int(gravity)})

    def addView(self, child, params=None, index=None):
        if child is None:
            return
        if isinstance(params, int):
            index, params = params, None
        if params is not None:
            width = getattr(params, "width", 0)
            height = getattr(params, "height", 0)
            if width > 0 and height > 0:
                child.__dict__["_dex_size"] = (int(width), int(height))
        if child._parent is not None and child._parent is not self:
            child._parent.removeView(child)
        child._parent = self
        entry = {"view": child, "params": params}
        if index is None or index >= len(self._children):
            self._children.append(entry)
        else:
            self._children.insert(max(0, index), entry)
        if self._live:
            _mark_live(child, self._sheet)
            if (isinstance(self, LinearLayout)
                    and self._props.get("orientation") == 1
                    and any(getattr(e["params"], "weight", 0) for e in self._children)):
                self._apply_children()
                return
            payload = {
                "op": "add_view",
                "parent": self._id,
                "index": self._children.index(entry),
                "view": _node(child, entry["params"], self.getWidth()),
                "params": _params(entry["params"]),
            }
            _send_update(payload)

    def removeView(self, child):
        for entry in list(self._children):
            if entry["view"] is child:
                self._children.remove(entry)
                child._parent = None
                child._live = False
                child._sheet = None
                self._apply_children()

    def removeAllViews(self):
        for entry in self._children:
            entry["view"]._parent = None
            entry["view"]._live = False
            entry["view"]._sheet = None
        self._children = []
        self._apply_children()

    def _apply_children(self):
        if self._live:
            _send_update({"op": "children", "id": self._id,
                          "children": _children(self, self.getWidth())})

    def getChildAt(self, index):
        if 0 <= index < len(self._children):
            return self._children[index]["view"]
        return None

    def getChildCount(self):
        return len(self._children)


class LinearLayout(ViewGroup):
    HORIZONTAL = 0
    VERTICAL = 1

    class LayoutParams(LayoutParams):
        def __init__(self, width=-2, height=-2, weight_or_gravity=None):
            weighted = isinstance(weight_or_gravity, float)
            super().__init__(width, height, None if weighted else weight_or_gravity)
            self.weight = weight_or_gravity if weighted else 0.0

    def __init__(self, context=None):
        ViewGroup.__init__(self, context)
        self._props["type"] = "linearlayout"
        self._props["orientation"] = 1

    def setOrientation(self, orientation):
        orientation = 0 if int(orientation) == self.VERTICAL else 1
        self._set_prop("orientation", orientation, {"op": "orientation", "value": orientation})


class FrameLayout(ViewGroup):
    class LayoutParams(LayoutParams):
        pass

    def __init__(self, context=None):
        ViewGroup.__init__(self, context)
        self._props["type"] = "framelayout"


class TextureView(View):
    def __init__(self, context=None):
        super().__init__(context)
        self._props["type"] = "textureview"


class AspectRatioFrameLayout(FrameLayout):
    RESIZE_MODE_FIT = 0
    RESIZE_MODE_FIXED_WIDTH = 1
    RESIZE_MODE_FIXED_HEIGHT = 2
    RESIZE_MODE_FILL = 3
    RESIZE_MODE_ZOOM = 4

    def __init__(self, context=None):
        super().__init__(context)
        self._props["type"] = "aspectratio"

    def setAspectRatio(self, ratio, rotation=0):
        ratio = float(ratio)
        if int(rotation) % 180:
            ratio = 1.0 / ratio if ratio else 0.0
        self._set_prop("aspect_ratio", ratio, {"op": "aspect_ratio", "value": ratio})

    def setResizeMode(self, mode):
        self._set_prop("resize_mode", int(mode), {"op": "resize_mode", "value": int(mode)})


class ScrollView(ViewGroup):
    def __init__(self, context=None):
        ViewGroup.__init__(self, context)
        self._props["type"] = "scrollview"

    def scrollTo(self, x, y):
        self._apply({"op": "scroll_to", "x": int(x), "y": int(y)})

    def setFillViewport(self, value):
        self._props["fill_viewport"] = bool(value)

    def setVerticalScrollBarEnabled(self, value):
        self._props["vertical_scrollbar"] = bool(value)

    def setHorizontalScrollBarEnabled(self, value):
        self._props["horizontal_scrollbar"] = bool(value)


class HorizontalScrollView(ScrollView):
    def __init__(self, context=None):
        super().__init__(context)
        self._props["type"] = "horizontalscrollview"


class TextView(View):
    class OnEditorActionListener:
        _java_name = "android.widget.TextView$OnEditorActionListener"
        java_name = _java_name

        def onEditorAction(self, view, action_id, event):
            return False

    def __init__(self, context=None, text=None):
        View.__init__(self, context)
        self._props.update({
            "type": "textview",
            "text": text if text is not None else "",
            "color": None,
            "size": None,
            "bold": False,
            "gravity": None,
            "single_line": False,
            "max_lines": None,
        })

    def setText(self, text):
        self._set_prop("text", str(text if text is not None else ""),
                       {"op": "text", "value": str(text if text is not None else "")})

    def set_text(self, text):
        self.setText(text)

    def append(self, text):
        self.setText((self._props.get("text") or "") + str(text))

    def setTextColor(self, color):
        self._set_prop("color", int(color), {"op": "color", "value": int(color)})

    def setTextSize(self, unit_or_size, size=None):
        if size is None:
            size = unit_or_size
        elif int(unit_or_size or 0) == 0:
            self.setTextSizePx(size)
            return
        self._set_prop("size", dp(size), {"op": "size", "value": dp(size)})

    def setTextSizePx(self, px):
        self._set_prop("size", int(px), {"op": "size", "value": int(px)})

    def setTypeface(self, typeface, style=None):
        if style is not None:
            typeface = style
        try:
            bold = int(typeface) in (Typeface.DEFAULT_BOLD, Typeface.BOLD) if typeface is not None else False
        except Exception:
            bold = False
        self._set_prop("bold", bold, {"op": "bold", "value": bold})

    def setGravity(self, gravity):
        self._set_prop("gravity", int(gravity), {"op": "gravity", "value": int(gravity)})

    def setSingleLine(self, single=True):
        self._set_prop("single_line", bool(single), {"op": "single_line", "value": bool(single)})

    def setLines(self, lines):
        self._props["max_lines"] = int(lines)
        self._apply({"op": "max_lines", "value": int(lines)})

    def setMaxLines(self, lines):
        self.setLines(lines)

    def setEllipsize(self, mode):
        value = str(mode) if mode is not None else ""
        self._set_prop("ellipsize", value, {"op": "ellipsize", "value": value})

    def setLineSpacing(self, add, mult):
        self._apply({"op": "line_spacing", "add": float(add), "mult": float(mult)})

    def getText(self):
        return self._props.get("text", "")


class EditText(TextView):
    def __init__(self, context=None):
        TextView.__init__(self, context)
        self._props["type"] = "edittext"
        self._props["hint"] = ""
        self._watchers = []
        self._editor_action_listener = None
        self._filters = []

    def setCursorColor(self, color):
        self._set_prop("cursor_color", int(color),
                       {"op": "cursor_color", "value": int(color)})

    def setCursorSize(self, size):
        self._set_prop("cursor_size", int(size),
                       {"op": "cursor_size", "value": int(size)})

    def setCursorWidth(self, width):
        self._set_prop("cursor_width", int(width),
                       {"op": "cursor_width", "value": int(width)})

    def setHintTextColor(self, color):
        self._set_prop("hint_color", int(color),
                       {"op": "hint_color", "value": int(color)})

    def setImeOptions(self, options):
        self._set_prop("ime_options", int(options),
                       {"op": "ime_options", "value": int(options)})

    def setInputType(self, input_type):
        self._set_prop("input_type", int(input_type),
                       {"op": "input_type", "value": int(input_type)})

    def setFilters(self, filters):
        self._filters = list(filters or [])
        limits = [int(f.getMax()) for f in self._filters
                  if callable(getattr(type(f), "getMax", None))]
        limit = min(limits) if limits else 2147483647
        self._set_prop("max_length", limit, {"op": "max_length", "value": limit})

    def getFilters(self):
        return list(self._filters)

    def setHint(self, hint):
        self._set_prop("hint", str(hint), {"op": "hint", "value": str(hint)})

    def addTextChangedListener(self, watcher):
        if watcher is not None:
            self._watchers.append(watcher)

    def setOnEditorActionListener(self, listener):
        self._editor_action_listener = listener


class SeekBarView(View):
    _java_name = "org.telegram.ui.Components.SeekBarView"

    def __init__(self, context=None, provider=None):
        View.__init__(self, context)
        self._props.update({
            "type": "seekbar",
            "progress": 0.0,
            "buffered_progress": 0.0,
        })
        self._delegate = None
        self._provider = provider

    def setDelegate(self, delegate):
        self._delegate = delegate

    def setProgress(self, progress):
        value = min(1.0, max(0.0, float(progress)))
        self._set_prop("progress", value, {"op": "seek_progress", "value": value})

    def getProgress(self):
        return float(self._props.get("progress", 0.0))

    def setBufferedProgress(self, progress):
        value = min(1.0, max(0.0, float(progress)))
        self._set_prop("buffered_progress", value)

    def getBufferedProgress(self):
        return float(self._props.get("buffered_progress", 0.0))


class SeekBar(SeekBarView):
    _java_name = "android.widget.SeekBar"

    def __init__(self, context=None, *args):
        super().__init__(context)
        self._minimum = 0
        self._maximum = 100
        self._value = 0
        self._listener = None

    def setOnSeekBarChangeListener(self, listener):
        self._listener = listener

    def getMax(self):
        return self._maximum

    def getMin(self):
        return self._minimum

    def getProgress(self):
        return self._value

    def setMax(self, maximum):
        self._maximum = max(self._minimum, int(maximum))
        self._set_value(self._value, False)

    def setMin(self, minimum):
        self._minimum = min(self._maximum, int(minimum))
        self._set_value(self._value, False)

    def setProgress(self, progress, animate=False):
        self._set_value(progress, False)

    def _set_value(self, value, from_user):
        value = min(self._maximum, max(self._minimum, int(value)))
        changed = value != self._value
        self._value = value
        span = self._maximum - self._minimum
        super().setProgress((value - self._minimum) / span if span else 0.0)
        if changed and self._listener is not None:
            from android_utils import safe_call
            safe_call(getattr(self._listener, "onProgressChanged", None), self, value, from_user)

    def _seek_event(self, event, progress):
        from android_utils import safe_call
        if event == "pressed":
            if self._listener is not None:
                safe_call(getattr(self._listener, "onStartTrackingTouch", None), self)
        elif event in ("dragged", "released"):
            value = self._minimum + round(
                min(1.0, max(0.0, float(progress))) * (self._maximum - self._minimum))
            self._set_value(value, True)
            if event == "released" and self._listener is not None:
                safe_call(getattr(self._listener, "onStopTrackingTouch", None), self)


class ImageView(View):
    class ScaleType:
        FIT_CENTER = 0
        CENTER_CROP = 1
        CENTER = 2
        FIT_XY = 3
        CENTER_INSIDE = 4

    def __init__(self, context=None):
        View.__init__(self, context)
        self._props.update({"type": "imageview", "bitmap": None})

    def setScaleType(self, scale_type):
        self._set_prop("scale_type", int(scale_type),
                       {"op": "scale_type", "value": int(scale_type)})

    def setImageBitmap(self, bitmap):
        if bitmap is None:
            return
        bitmap._render()
        self._props["type"] = "imageview"
        self._set_prop("bitmap", bitmap._id, {"op": "bitmap", "value": bitmap._id})

    def setImageResource(self, resource):
        from oxd_android import resource_name
        name = resource_name(resource)
        self._props["bitmap"] = None
        self._set_prop("resource", name, {"op": "resource", "value": name})

    def setColorFilter(self, color, *args):
        self._set_prop("tint", int(color), {"op": "tint", "value": int(color)})


class ProgressBar(View):
    def __init__(self, context=None, *args):
        super().__init__(context)
        self._props["type"] = "progressbar"

    def setIndeterminate(self, value):
        value = bool(value)
        self._props["indeterminate"] = value
        self._apply({"op": "indeterminate", "value": value})

    def setProgress(self, value):
        value = max(0, min(100, int(value)))
        self._props["progress"] = value
        self._apply({"op": "progress", "value": value})


class TextWatcher:
    def beforeTextChanged(self, s, start, before, count):
        pass

    def onTextChanged(self, s, start, before, count):
        pass

    def afterTextChanged(self, s):
        pass


from android_animation import DecelerateInterpolator, OvershootInterpolator  # noqa: E402,F401


def _child(entry, width=None):
    view, params = entry["view"], entry["params"]
    node = _node(view, params, width)
    size = _params(params)
    if view.__dict__.get("_dex_draw") and size.get("h", -2) < 0:
        size["h"] = view.getMeasuredHeight()
    return {
        "params": size,
        "view": node,
    }


def _params(params):
    if params is None:
        return {}
    gravity = getattr(params, "gravity", None)
    return {
        "w": int(getattr(params, "width", -2)),
        "h": int(getattr(params, "height", -2)),
        "weight": float(getattr(params, "weight", 0)),
        "gravity": int(gravity) if gravity is not None else None,
        "margins": [int(m) for m in getattr(params, "margins", [0, 0, 0, 0])],
    }


def _node(view, params=None, width=None):
    requested = getattr(params, "width", -2)
    if requested > 0:
        width = requested
    width = width or view.getWidth()
    view.__dict__["_layout_width"] = width
    if view.__dict__.get("_dex_draw"):
        height = getattr(params, "height", -2)
        height_spec = (View.MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY)
                       if height > 0 else 0)
        view.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                     height_spec)
    data = view._data()
    data["id"] = view._id
    data["children"] = _children(view, width)
    return data


def _children(view, width):
    horizontal = (isinstance(view, LinearLayout)
                  and view._props.get("orientation") == 1)
    padding = view._props.get("padding") or (0, 0, 0, 0)
    available = max(1, width - padding[0] - padding[2])
    margins = lambda e: getattr(e["params"], "margins", (0, 0, 0, 0))
    weight = lambda e: max(0, getattr(e["params"], "weight", 0))
    total_weight = sum(weight(e) for e in view._children) if horizontal else 0
    fixed = sum(
        max(0, getattr(e["params"], "width", 0)) + margins(e)[0] + margins(e)[2]
        for e in view._children) if horizontal else 0
    remaining = max(0, available - fixed)
    return [
        _child(e, max(1, int(remaining * weight(e) / total_weight)
                      if horizontal and weight(e) and total_weight
                      else available - margins(e)[0] - margins(e)[2]))
        for e in view._children
    ]


# Sheets

class _SheetHandle:
    def __init__(self, sheet_id):
        self._sheet_id = sheet_id

    def setCanDismissWithSwipe(self, value):
        return self

    def setAllowNestedScroll(self, value):
        return self

    def setOnDismissListener(self, listener):
        _sheets[self._sheet_id] = {"dismiss": listener}
        return self

    def dismiss(self):
        native = _native("views_dismiss_sheet")
        if native is not None:
            try:
                native(self._sheet_id)
            except Exception:
                pass

    def onDismiss(self):
        entry = _sheets.pop(self._sheet_id, None)
        if entry and entry.get("dismiss"):
            from android_utils import safe_call
            safe_call(entry["dismiss"])


def _show_sheet(root, style):
    with _lock:
        _ids[0] += 1
        sheet_id = _ids[0]
    _mark_live(root, sheet_id)
    tree = _node(root, width=displaySize.x)
    payload = {"id": sheet_id, "style": style, "root": tree}
    native = _native("views_show_sheet")
    if native is None:
        return None
    try:
        native(json.dumps(payload, ensure_ascii=False))
    except Exception:
        return None
    return _SheetHandle(sheet_id)


def _mark_live(view, sheet_id):
    view._sheet = sheet_id
    view._live = True
    for entry in view._children:
        _mark_live(entry["view"], sheet_id)


class BottomSheet(metaclass=_UiClassMeta):
    def __getattr__(self, item):
        if item.startswith("__") or item.startswith("_"):
            raise AttributeError(item)
        return _compat.lenient("BottomSheet", item)

    class Builder:
        def __init__(self, context=None, dark=None, *args):
            self._view = None
            self._title = None

        def setCustomView(self, view):
            self._view = view
            return self

        def setTitle(self, title):
            self._title = title
            return self

        def getResourcesProvider(self):
            return None

        def fixNavigationBar(self, *args):
            return self

        def create(self):
            return self

        def __getattr__(self, item):
            if item.startswith("_"):
                raise AttributeError(item)
            return lambda *args, **kwargs: self

        def show(self):
            if self._view is None:
                return None
            return _show_sheet(self._view, "sheet")

    def __init__(self, *args):
        self._view = None
        self._handle = None
        self._provider = args[2] if len(args) > 2 else None

    def setCustomView(self, view):
        self._view = view
        return self

    def getResourcesProvider(self):
        return self._provider

    def fixNavigationBar(self, *args):
        return self

    def show(self):
        if self._view is not None and self._handle is None:
            self._handle = _show_sheet(self._view, "sheet")
            if self._handle is not None:
                self._handle.setOnDismissListener(self._closed)
        return self._handle

    def _closed(self):
        self._handle = None

    def dismiss(self):
        if self._handle is not None:
            self._handle.dismiss()
            self._handle = None


def _android_listener(listener):
    if listener is None:
        return None
    on_click = getattr(listener, "onClick", None)
    if callable(on_click):
        return lambda dialog, which: on_click(dialog, which)
    if callable(listener):
        return lambda dialog, which: listener(dialog, which)
    return None


class AlertDialog(metaclass=_UiClassMeta):
    _java_name = "org.telegram.ui.ActionBar.AlertDialog"
    BUTTON_POSITIVE = -1
    BUTTON_NEGATIVE = -2
    BUTTON_NEUTRAL = -3

    class Builder:
        def __init__(self, context=None, *args):
            self._view = None
            self._title = ""
            self._message = None
            self._items = None
            self._items_listener = None
            self._buttons = []
            self._cancelable = True
            self._dismiss = None
            self._native = None

        def setView(self, view, *args):
            self._view = view
            return self

        def setTitle(self, title):
            self._title = str(title or "")
            return self

        def setMessage(self, message):
            self._message = str(message or "")
            return self

        def setItems(self, items, listener=None, *args):
            self._items = [str(x) for x in (items or [])]
            self._items_listener = listener
            return self

        def setPositiveButton(self, text, listener=None):
            self._buttons.append(("positive", str(text or ""), listener))
            return self

        def setNegativeButton(self, text, listener=None):
            self._buttons.append(("negative", str(text or ""), listener))
            return self

        def setNeutralButton(self, text, listener=None):
            self._buttons.append(("neutral", str(text or ""), listener))
            return self

        def setCancelable(self, value):
            self._cancelable = bool(value)
            return self

        def setOnDismissListener(self, listener):
            self._dismiss = listener
            return self

        def __getattr__(self, item):
            if item.startswith("_"):
                raise AttributeError(item)
            return lambda *args, **kwargs: self

        def create(self):
            return self

        def getButton(self, which):
            return _compat.Stub("AlertDialog.button")

        def dismiss(self):
            if self._native is not None:
                try:
                    self._native.dismiss()
                except Exception:
                    pass

        def show(self):
            if self._view is not None:
                return _show_sheet(self._view, "alert")
            import ui.alert as alert
            builder = alert.AlertDialogBuilder(None)
            if self._title:
                builder.set_title(self._title)
            if self._message:
                builder.set_message(self._message)
            if self._items:
                builder.set_items(self._items, _android_listener(self._items_listener))
            for kind, text, listener in self._buttons:
                wrapped = _android_listener(listener)
                if kind == "positive":
                    builder.set_positive_button(text, wrapped)
                elif kind == "negative":
                    builder.set_negative_button(text, wrapped)
                else:
                    builder.set_neutral_button(text, wrapped)
            builder.set_cancelable(self._cancelable)
            if self._dismiss is not None:
                on_dismiss = getattr(self._dismiss, "onDismiss", self._dismiss)
                builder.set_on_dismiss_listener(lambda *args: on_dismiss(self))
            self._native = builder
            builder.show()
            return self

    def __init__(self, *args):
        pass


class _Theme(metaclass=_ThemeMeta):
    key_windowBackgroundWhiteBlackText = "windowFg"
    key_windowBackgroundWhiteGrayText = "windowSubFg"
    key_windowBackgroundWhiteValueText = "windowFg"
    key_windowBackgroundWhiteBlueText = "windowActiveTextFg"
    key_windowBackgroundWhiteBlueText4 = "windowActiveTextFg"
    key_featuredStickers_addButton = "windowActiveTextFg"
    key_chats_actionBackground = "windowActiveTextFg"
    key_windowBackgroundWhite = "windowBg"
    key_actionBarDefault = "titleFg"

    @staticmethod
    def getColor(key, *args):
        try:
            return theme_color(key)
        except Exception:
            return 0

    @staticmethod
    def createSimpleSelectorRoundRectDrawable(radius, color, pressed, *args):
        drawable = GradientDrawable().setColor(color).setCornerRadius(radius)
        if len(args) >= 2:
            drawable.setStroke(args[0], args[1])
        return drawable

    @staticmethod
    def getCurrentThemeName():
        return "desktop"

    def __getattr__(self, item):
        if item.startswith("key_"):
            return "windowFg"
        if item.startswith("__"):
            raise AttributeError(item)
        return _compat.Stub("Theme." + item)


Theme = _Theme()
