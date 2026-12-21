"""Local graphics values for isolated plugins. No client objects are exposed."""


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


EXPORTS = (Color, RectF, Path, Paint, PorterDuff, PorterDuffColorFilter,
           Shader, LinearGradient, RadialGradient)
