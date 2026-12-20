import math

from android_views import Paint, Path


class RectShape:
    _java_name = "android.graphics.drawable.shapes.RectShape"

    def __init__(self):
        self.width = 0.0
        self.height = 0.0

    def resize(self, width, height):
        self.width = max(0.0, float(width))
        self.height = max(0.0, float(height))

    def draw(self, canvas, paint):
        canvas.drawRect(0, 0, self.width, self.height, paint)

    def _radius(self):
        return 0


class OvalShape(RectShape):
    _java_name = "android.graphics.drawable.shapes.OvalShape"

    def draw(self, canvas, paint):
        path = Path()
        x, y = self.width / 2, self.height / 2
        k = 4 * (math.sqrt(2) - 1) / 3
        path.moveTo(x * 2, y)
        path.cubicTo(x * 2, y + k * y, x + k * x, y * 2, x, y * 2)
        path.cubicTo(x - k * x, y * 2, 0, y + k * y, 0, y)
        path.cubicTo(0, y - k * y, x - k * x, 0, x, 0)
        path.cubicTo(x + k * x, 0, x * 2, y - k * y, x * 2, y)
        path.close()
        canvas.drawPath(path, paint)

    def _radius(self):
        return 1000000


class RoundRectShape(RectShape):
    _java_name = "android.graphics.drawable.shapes.RoundRectShape"

    def __init__(self, outerRadii=None, inset=None, innerRadii=None):
        super().__init__()
        self.radii = list(outerRadii or [0] * 8)
        self.inset = inset
        self.innerRadii = list(innerRadii or [0] * 8)

    def draw(self, canvas, paint):
        path = Path()
        self._round_path(path, 0, 0, self.width, self.height, self.radii, False)
        if self.inset is not None:
            left, top = self.inset.left, self.inset.top
            right, bottom = self.width - self.inset.right, self.height - self.inset.bottom
            if right > left and bottom > top:
                self._round_path(path, left, top, right, bottom, self.innerRadii, True)
        canvas.drawPath(path, paint)

    @staticmethod
    def _round_path(path, left, top, right, bottom, radii, reverse):
        values = (list(radii) + [0] * 8)[:8]
        corners = [(min((right - left) / 2, max(0, values[i])),
                    min((bottom - top) / 2, max(0, values[i + 1])))
                   for i in range(0, 8, 2)]
        tl, tr, br, bl = corners
        k = 0.5522847498
        path.moveTo(left + tl[0], top)
        if reverse:
            path.cubicTo(left + tl[0] * (1 - k), top, left, top + tl[1] * (1 - k), left, top + tl[1])
            path.lineTo(left, bottom - bl[1])
            path.cubicTo(left, bottom - bl[1] * (1 - k), left + bl[0] * (1 - k), bottom, left + bl[0], bottom)
            path.lineTo(right - br[0], bottom)
            path.cubicTo(right - br[0] * (1 - k), bottom, right, bottom - br[1] * (1 - k), right, bottom - br[1])
            path.lineTo(right, top + tr[1])
            path.cubicTo(right, top + tr[1] * (1 - k), right - tr[0] * (1 - k), top, right - tr[0], top)
        else:
            path.lineTo(right - tr[0], top)
            path.cubicTo(right - tr[0] * (1 - k), top, right, top + tr[1] * (1 - k), right, top + tr[1])
            path.lineTo(right, bottom - br[1])
            path.cubicTo(right, bottom - br[1] * (1 - k), right - br[0] * (1 - k), bottom, right - br[0], bottom)
            path.lineTo(left + bl[0], bottom)
            path.cubicTo(left + bl[0] * (1 - k), bottom, left, bottom - bl[1] * (1 - k), left, bottom - bl[1])
            path.lineTo(left, top + tl[1])
            path.cubicTo(left, top + tl[1] * (1 - k), left + tl[0] * (1 - k), top, left + tl[0], top)
        path.close()

    def _radius(self):
        return max(0, self.radii[0])


class ShapeDrawable:
    _java_name = "android.graphics.drawable.ShapeDrawable"

    _java_name = "android.graphics.drawable.ShapeDrawable"

    def __init__(self, shape=None):
        self.shape = shape or RectShape()
        self.paint = Paint()
        self.bounds = (0, 0, 0, 0)

    def getPaint(self):
        return self.paint

    def getShape(self):
        return self.shape

    def setShape(self, shape):
        self.shape = shape or RectShape()

    def setBounds(self, left, top, right, bottom):
        self.bounds = (left, top, right, bottom)
        self.shape.resize(right - left, bottom - top)

    def draw(self, canvas):
        save = canvas.save()
        canvas.translate(self.bounds[0], self.bounds[1])
        self.shape.draw(canvas, self.paint)
        canvas.restoreToCount(save)

    def _data(self):
        return {"kind": "rounded", "radius": self.shape._radius(),
                "color": self.paint.color}
