"""Local graphics values for isolated plugins. No client objects are exposed."""

_bitmap_decoder = None
_bitmap_renderer = None


def configure_bitmap_decoder(callback, renderer=None):
    global _bitmap_decoder, _bitmap_renderer
    _bitmap_decoder = callback
    _bitmap_renderer = renderer


class Color:
    BLACK = 0xff000000
    DKGRAY = 0xff444444
    GRAY = 0xff888888
    LTGRAY = 0xffcccccc
    WHITE = 0xffffffff
    RED = 0xffff0000
    GREEN = 0xff00ff00
    BLUE = 0xff0000ff
    YELLOW = 0xffffff00
    CYAN = 0xff00ffff
    MAGENTA = 0xffff00ff
    TRANSPARENT = 0

    @staticmethod
    def rgb(r, g, b):
        return Color.argb(255, r, g, b)

    @staticmethod
    def argb(a, r, g, b):
        return ((int(a) & 255) << 24 | (int(r) & 255) << 16
                | (int(g) & 255) << 8 | (int(b) & 255))

    @staticmethod
    def alpha(color):
        return (int(color) >> 24) & 255

    @staticmethod
    def red(color):
        return (int(color) >> 16) & 255

    @staticmethod
    def green(color):
        return (int(color) >> 8) & 255

    @staticmethod
    def blue(color):
        return int(color) & 255

    @staticmethod
    def parseColor(value):
        names = {name.lower(): color for name, color in vars(Color).items()
                 if name.isupper() and isinstance(color, int)}
        value = str(value).lower()
        if value in names:
            return names[value]
        if value.startswith("#") and len(value) in (7, 9):
            number = int(value[1:], 16)
            return number | 0xff000000 if len(value) == 7 else number
        raise ValueError("Unknown color: " + value)


class ColorUtils:
    @staticmethod
    def setAlphaComponent(color, alpha):
        return (int(color) & 0x00ffffff) | ((max(0, min(255, int(alpha))) & 255) << 24)

    @staticmethod
    def blendARGB(color1, color2, ratio):
        ratio = max(0.0, min(1.0, float(ratio)))
        inverse = 1.0 - ratio
        return Color.argb(
            round(Color.alpha(color1) * inverse + Color.alpha(color2) * ratio),
            round(Color.red(color1) * inverse + Color.red(color2) * ratio),
            round(Color.green(color1) * inverse + Color.green(color2) * ratio),
            round(Color.blue(color1) * inverse + Color.blue(color2) * ratio))


class RectF:
    def __init__(self, left=0, top=0, right=0, bottom=0):
        if isinstance(left, RectF):
            left, top, right, bottom = left.left, left.top, left.right, left.bottom
        self.set(left, top, right, bottom)

    def set(self, left, top=None, right=None, bottom=None):
        if isinstance(left, RectF):
            left, top, right, bottom = left.left, left.top, left.right, left.bottom
        self.left, self.top, self.right, self.bottom = map(float, (left, top, right, bottom))

    def width(self):
        return self.right - self.left

    def height(self):
        return self.bottom - self.top

    def centerX(self):
        return (self.left + self.right) / 2

    def centerY(self):
        return (self.top + self.bottom) / 2

    def inset(self, x, y):
        self.left += x
        self.top += y
        self.right -= x
        self.bottom -= y

    def contains(self, x, y):
        return self.left <= x < self.right and self.top <= y < self.bottom


class Rect(RectF):
    """Integer Android Rect value, backed by the same safe geometry fields."""

    def __init__(self, left=0, top=0, right=0, bottom=0):
        super().__init__(left, top, right, bottom)
        self.set(left, top, right, bottom)

    def set(self, left, top=None, right=None, bottom=None):
        if isinstance(left, RectF):
            left, top, right, bottom = left.left, left.top, left.right, left.bottom
        self.left, self.top, self.right, self.bottom = map(int, (left, top, right, bottom))

    def width(self):
        return self.right - self.left

    def height(self):
        return self.bottom - self.top


class Matrix:
    """Serializable Android Matrix value used by BitmapShader local matrices."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.values = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]

    def setScale(self, sx, sy, px=0.0, py=0.0):
        self.values = [float(sx), 0.0, float(px) * (1.0 - float(sx)),
                       0.0, float(sy), float(py) * (1.0 - float(sy)),
                       0.0, 0.0, 1.0]

    def setTranslate(self, dx, dy):
        self.values = [1.0, 0.0, float(dx), 0.0, 1.0, float(dy), 0.0, 0.0, 1.0]

    def postScale(self, sx, sy, px=0.0, py=0.0):
        self.setScale(sx, sy, px, py)
        return True

    def postTranslate(self, dx, dy):
        self.setTranslate(dx, dy)
        return True

    def getValues(self, values):
        for index, value in enumerate(self.values):
            values[index] = value


class ColorMatrixColorFilter:
    def __init__(self, matrix):
        self.matrix = tuple(float(value) for value in matrix)


class Path:
    class Direction:
        CW = 0
        CCW = 1

    def __init__(self):
        self.commands = []

    def reset(self):
        self.commands.clear()

    rewind = reset

    def moveTo(self, x, y):
        self.commands.append(["move", x, y])

    def lineTo(self, x, y):
        self.commands.append(["line", x, y])

    def quadTo(self, *values):
        self.commands.append(["quad", *values])

    def cubicTo(self, *values):
        self.commands.append(["cubic", *values])

    def close(self):
        self.commands.append(["close"])

    def addCircle(self, x, y, radius, direction):
        self.commands.append(["circle", x, y, radius])

    def addRoundRect(self, rect, rx, ry, direction):
        self.commands.append(["rrect", rect.left, rect.top, rect.right, rect.bottom, rx, ry])


class Paint:
    ANTI_ALIAS_FLAG = 1

    class Style:
        FILL = 0
        STROKE = 1
        FILL_AND_STROKE = 2

    class Align:
        LEFT = 0
        CENTER = 1
        RIGHT = 2

    class Cap:
        BUTT = 0
        ROUND = 1
        SQUARE = 2

    class Join:
        MITER = 0
        ROUND = 1
        BEVEL = 2

    def __init__(self, flags=0):
        self.flags = int(flags)
        self.color = Color.BLACK
        self.style = self.Style.FILL
        self.stroke_width = 1.0
        self.text_size = 16.0
        self.text_align = self.Align.LEFT
        self.shader = None
        self.color_filter = None
        self.cap = self.Cap.BUTT
        self.join = self.Join.MITER

    def reset(self):
        self.__init__()

    def setColor(self, color):
        self.color = int(color)

    def getColor(self):
        return self.color

    def setAlpha(self, alpha):
        self.color = (self.color & 0xffffff) | (max(0, min(255, int(alpha))) << 24)

    def getAlpha(self):
        return Color.alpha(self.color)

    def setStyle(self, style):
        self.style = style

    def setStrokeWidth(self, width):
        self.stroke_width = float(width)

    def getStrokeWidth(self):
        return self.stroke_width

    def setTextSize(self, size):
        self.text_size = float(size)

    def setTextAlign(self, align):
        self.text_align = align

    def setStrokeCap(self, cap):
        self.cap = cap

    def setStrokeJoin(self, join):
        self.join = join

    def setAntiAlias(self, enabled):
        self.flags = (self.flags | self.ANTI_ALIAS_FLAG if enabled
                      else self.flags & ~self.ANTI_ALIAS_FLAG)

    def setShader(self, shader):
        previous, self.shader = self.shader, shader
        return previous

    def setColorFilter(self, color_filter, mode=None):
        self.color_filter = color_filter
        return color_filter

    def clearShadowLayer(self):
        return None

    def _data(self):
        color_filter = self.color_filter
        if isinstance(color_filter, PorterDuffColorFilter):
            filter_data = {"kind": "porter_duff", "color": color_filter.color,
                           "mode": color_filter.mode}
        elif isinstance(color_filter, ColorMatrixColorFilter):
            filter_data = {"kind": "matrix", "values": list(color_filter.matrix)}
        else:
            filter_data = None
        return {"color": self.color, "style": self.style,
                "stroke_width": self.stroke_width, "text_size": self.text_size,
                "text_align": self.text_align, "filter": filter_data}


class PorterDuff:
    class Mode:
        CLEAR = 0
        SRC = 1
        DST = 2
        SRC_OVER = 3
        DST_OVER = 4
        SRC_IN = 5
        DST_IN = 6
        SRC_OUT = 7
        DST_OUT = 8
        SRC_ATOP = 9
        DST_ATOP = 10
        XOR = 11
        DARKEN = 16
        LIGHTEN = 17
        MULTIPLY = 13
        SCREEN = 14
        ADD = 12


class PorterDuffColorFilter:
    def __init__(self, color, mode):
        self.color = int(color)
        self.mode = mode


class Shader:
    class TileMode:
        CLAMP = 0
        REPEAT = 1
        MIRROR = 2


class Bitmap:
    """Opaque bitmap value accepted by graphics shims without exposing host memory."""

    _java_name = "android.graphics.Bitmap"

    class Config:
        ARGB_8888 = 0
        RGB_565 = 1
        ALPHA_8 = 2

    class CompressFormat:
        JPEG = "JPEG"
        PNG = "PNG"
        WEBP = "WEBP"

    def __init__(self, width=0, height=0, config=None, data=None):
        self._width = max(0, int(width))
        self._height = max(0, int(height))
        self._config = config
        self._data = bytes(data or b"")
        self._recycled = False
        self.ops = []
        self._id = None

    def _render(self):
        if self._rendered:
            return self._id
        if self.ops and _bitmap_renderer is not None:
            result = _bitmap_renderer(self._width, self._height, self.ops)
            self._id = int(result["id"])
            self._rendered = True
        return self._id

    @staticmethod
    def createBitmap(width, height, config=None):
        return Bitmap(width, height, config)

    def getWidth(self):
        return self._width

    def getHeight(self):
        return self._height

    def isRecycled(self):
        return self._recycled

    def recycle(self):
        self._recycled = True

    def getConfig(self):
        return self._config

    def compress(self, format, quality, stream):
        if self._recycled or not self._data:
            return False
        writer = getattr(stream, "write", None)
        if not callable(writer):
            return False
        writer(self._data)
        return True


class BitmapShader(Shader):
    _java_name = "android.graphics.BitmapShader"

    def __init__(self, bitmap, tile_x=Shader.TileMode.CLAMP,
                 tile_y=Shader.TileMode.CLAMP):
        if not isinstance(bitmap, Bitmap):
            raise TypeError("BitmapShader requires an Android Bitmap shim")
        if bitmap.isRecycled():
            raise ValueError("Bitmap is recycled")
        self.bitmap = bitmap
        self.tile_x = int(tile_x)
        self.tile_y = int(tile_y)
        self.local_matrix = None

    def setLocalMatrix(self, matrix):
        self.local_matrix = matrix

    def getLocalMatrix(self, matrix=None):
        if matrix is None:
            return self.local_matrix
        if self.local_matrix is None:
            return False
        return True


class BitmapFactory:
    _java_name = "android.graphics.BitmapFactory"

    class Options:
        def __init__(self):
            self.inJustDecodeBounds = False
            self.inSampleSize = 1
            self.inPreferredConfig = Bitmap.Config.ARGB_8888
            self.inMutable = False
            self.outWidth = -1
            self.outHeight = -1
            self.outMimeType = None

    @staticmethod
    def _dimensions(data):
        if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"), "image/png"
        if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
            return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little"), "image/gif"
        if data.startswith(b"BM") and len(data) >= 26:
            return abs(int.from_bytes(data[18:22], "little", signed=True)), abs(
                int.from_bytes(data[22:26], "little", signed=True)), "image/bmp"
        if data.startswith(b"\xff\xd8"):
            index = 2
            while index + 4 <= len(data):
                if data[index] != 0xff:
                    index += 1
                    continue
                marker = data[index + 1]
                index += 2
                if marker in (0xd8, 0xd9) or 0xd0 <= marker <= 0xd7:
                    continue
                if index + 2 > len(data):
                    break
                size = int.from_bytes(data[index:index + 2], "big")
                if marker in (0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7,
                              0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf) and size >= 7:
                    return (int.from_bytes(data[index + 5:index + 7], "big"),
                            int.from_bytes(data[index + 3:index + 5], "big"), "image/jpeg")
                index += max(2, size)
        return 0, 0, None

    @staticmethod
    def decodeByteArray(data, offset=0, length=None, options=None):
        payload = bytes(data or b"")
        start = max(0, int(offset))
        stop = len(payload) if length is None else min(len(payload), start + max(0, int(length)))
        payload = payload[start:stop]
        width, height, mime = BitmapFactory._dimensions(payload)
        if options is not None:
            options.outWidth, options.outHeight, options.outMimeType = width, height, mime
            if options.inJustDecodeBounds:
                return None
        if not width or not height:
            return None
        sample = max(1, int(getattr(options, "inSampleSize", 1) or 1))
        bitmap = Bitmap(max(1, width // sample), max(1, height // sample),
                        getattr(options, "inPreferredConfig", Bitmap.Config.ARGB_8888), payload)
        if _bitmap_decoder is not None:
            details = _bitmap_decoder(payload, sample)
            bitmap._id = int(details["id"])
            bitmap._rendered = True
            bitmap._width = int(details["width"])
            bitmap._height = int(details["height"])
        return bitmap

    @staticmethod
    def decodeFile(path, options=None):
        try:
            import file_utils
            return BitmapFactory.decodeByteArray(file_utils.read_file_bytes(str(path)), 0, None, options)
        except Exception:
            return None


class LinearGradient:
    def __init__(self, x1, y1, x2, y2, colors, positions, mode):
        self.points = (x1, y1, x2, y2)
        self.colors = tuple(colors)
        self.positions = tuple(positions) if positions is not None else None
        self.mode = mode


class RadialGradient:
    def __init__(self, x, y, radius, colors, positions, mode):
        self.points = (x, y, radius)
        self.colors = tuple(colors)
        self.positions = tuple(positions) if positions is not None else None
        self.mode = mode


EXPORTS = (Color, Rect, RectF, Matrix, ColorMatrixColorFilter, Path, Paint, PorterDuff, PorterDuffColorFilter,
           Shader, LinearGradient, RadialGradient, Bitmap, BitmapShader, BitmapFactory)
