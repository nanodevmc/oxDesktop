import math
import random
from functools import lru_cache

from android_views import AlertDialog, Bitmap, Canvas, FrameLayout, Paint, Path, View


def _linear(channel):
    value = channel / 255
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


@lru_cache(maxsize=256)
def _lch(color):
    r, g, b = (_linear((color >> shift) & 255) for shift in (16, 8, 0))
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    light = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
    b = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s
    return light, math.hypot(a, b), math.atan2(b, a)


def _rgb(light, chroma, hue):
    a, b = chroma * math.cos(hue), chroma * math.sin(hue)
    l = (light + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (light - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (light - 0.0894841775 * a - 1.291485548 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s)


def _color(light, chroma, hue):
    for _ in range(40):
        rgb = _rgb(light, chroma, hue)
        if all(-0.001 <= channel <= 1.001 for channel in rgb):
            break
        chroma *= 0.95
    def encode(channel):
        channel = max(0, min(1, channel))
        value = 12.92 * channel if channel <= 0.0031308 else 1.055 * channel ** (1 / 2.4) - 0.055
        return round(value * 255)
    r, g, b = map(encode, rgb)
    return 0xff000000 | r << 16 | g << 8 | b


def _max_chroma(light, hue):
    low, high = 0.0, 0.5
    for _ in range(18):
        middle = (low + high) / 2
        if all(0 <= channel <= 1 for channel in _rgb(light, middle, hue)):
            low = middle
        else:
            high = middle
    return low


@lru_cache(maxsize=1)
def _stock_ink():
    light, _, hue = _lch(0xff0071cc)
    light *= 1 + (0.443 - 1) * 0.221
    best, best_chroma = hue, _max_chroma(light, hue)
    for degrees in range(-15, 16):
        candidate = hue + math.radians(degrees)
        chroma = _max_chroma(light, candidate)
        if chroma > best_chroma + 0.002:
            best, best_chroma = candidate, chroma
    hue += (best - hue) * 0.723
    return _color(light, _max_chroma(light, hue), hue)


def _luminance(color):
    return sum(weight * _linear((color >> shift) & 255)
               for shift, weight in ((16, 0.2126), (8, 0.7152), (0, 0.0722)))


@lru_cache(maxsize=128)
def _face_ink(center, edge):
    face = WalletGiftPalette._surface_color(center, edge)
    _, chroma, hue = _lch(face)
    ratio = (_luminance(0xff088fee) + 0.05) / (_luminance(_stock_ink()) + 0.05)
    lum = _luminance(face)
    target = (lum + 0.05) / ratio - 0.05
    if target < 0.004:
        target = lum * 0.3
    vivid = max(0, min(1, chroma / 0.1))
    low, high = 0.0, 1.0
    for _ in range(18):
        light = (low + high) / 2
        color = _color(light, _max_chroma(light, hue) * vivid, hue)
        if _luminance(color) < target:
            low = light
        else:
            high = light
    light = (low + high) / 2
    return _color(light, _max_chroma(light, hue) * vivid, hue)


class WalletCardComponent(FrameLayout):
    _java_name = "org.telegram.ui.Wallet.WalletCardComponent"

    def __init__(self, context=None, *args):
        super().__init__(context)
        self.context = context
        self.account = 0
        self.user = None
        self.card = None
        self.balance = 0
        self.cardNumber = ""
        self.faceSize = (336, 205)
        self.stickerStyle = None
        self.balanceTransitionProgress = 0.0
        self.balanceActionBarWidth = 0.0
        self.wallet = None
        self.diamondTint = WalletGiftPalette.diamondTint(None)
        self.cardView = WalletCard2DView(context)
        self.cardView.component = self
        self.addView(self.cardView)

    def setProfileCard(self, account, user, card):
        self.account, self.user, self.card = int(account), user, card
        address = str(getattr(card, "address", "") or "").upper().replace(" ", "")
        self.cardNumber = " ".join(address[i:i + 4] for i in range(0, len(address), 4))
        self.setCardBalance(account, getattr(card, "balance", 0))
        self.cardView.hasCardNumber = bool(self.cardNumber)
        self.cardView.invalidate()

    def update(self, wallet):
        if wallet is None:
            return
        address = wallet.getAddress()
        if address:
            self.cardNumber = str(address).upper()
        if wallet.isReady():
            self.setCardBalance(self.account, wallet.getBalance())

    def listen(self, account, wallet):
        from oxd_android import NotificationCenter

        if self.wallet is not None:
            NotificationCenter.getInstance(self.account).removeObserver(
                self, NotificationCenter.walletUpdate)
        self.account, self.wallet = int(account), wallet
        if wallet is not None:
            NotificationCenter.getInstance(self.account).addObserver(
                self, NotificationCenter.walletUpdate)

    def didReceivedNotification(self, notification, account, args):
        from oxd_android import NotificationCenter

        if notification == NotificationCenter.walletUpdate and args and args[0] is self.wallet:
            self.update(self.wallet)

    def setCardBalance(self, account, nanotons):
        self.account, self.balance = int(account), int(nanotons)
        self.cardView.invalidate()

    def setStickerStyle(self, style):
        self.stickerStyle = style
        self.updateDiamondSpriteTint()
        self.cardView.setStickerStyle(style)

    def setBalanceTransition(self, progress, actionBarWidth):
        self.balanceTransitionProgress = float(progress)
        self.balanceActionBarWidth = float(actionBarWidth)

    def updateDiamondSpriteTint(self):
        self.diamondTint = WalletGiftPalette.diamondTint(self.stickerStyle)

    def drawCardNumber(self, canvas, progress):
        if not self.cardNumber:
            return
        from android_views import Paint

        paint = Paint(Paint.ANTI_ALIAS_FLAG)
        paint.setColor(WalletGiftPalette.cardNumber2DColor(self.stickerStyle))
        paint.setTextAlign(Paint.Align.CENTER)
        width, height = self.faceSize
        scale = width / 336
        paint.setTextSize(9.7 * scale)
        groups = self.cardNumber.split()
        split = len(groups) // 2
        lines = (" ".join(groups[:split]), " ".join(groups[split:])) if split else (self.cardNumber,)
        save = canvas.save()
        canvas.translate(313 * scale, height * 102.5 * (1640 / 336) / 1000)
        canvas.rotate(90)
        for index, line in enumerate(lines):
            canvas.drawText(line, 0, (index * 2 - 1) * 5.6 * scale + 3 * scale, paint)
        canvas.restoreToCount(save)

    def getFrontFace(self):
        return self.cardView


class WalletGiftPalette:
    _java_name = "org.telegram.ui.Wallet.WalletGiftPalette"

    @staticmethod
    def _blend(first, second, progress):
        t = max(0.0, min(1.0, float(progress)))
        return sum(round(((first >> shift) & 255) * (1 - t)
                         + ((second >> shift) & 255) * t) << shift
                   for shift in (0, 8, 16, 24))

    @staticmethod
    @lru_cache(maxsize=256)
    def _surface_color(center, edge):
        middle = WalletGiftPalette._blend(center | 0xff000000, edge | 0xff000000, 0.5)
        light, chroma, hue = _lch(middle)
        cl, cc, _ = _lch(center)
        el, _, _ = _lch(edge)
        sl, sc, _ = _lch(0xff088fee)
        position = 0.0
        violet = math.exp(-((math.degrees(hue) % 360 - 300) / 38) ** 2)
        saturation = max(0.15, min(1, chroma * 1.5 / 0.155)) * (1 + 0.18 * violet)
        darkness = max(0, min(1, (0.6 - (cl + el) / 2) / 0.15))
        target = el - 0.02 + position * (cl - el)
        out_light = sl + (target - sl) * darkness - 0.025 * violet
        out_chroma = (min(sc * saturation, cc * 1.2 * sc / 0.173) * (1 - darkness)
                      + cc * 1.1 * darkness)
        return _color(max(0.05, min(0.97, out_light)), out_chroma, hue)

    @staticmethod
    @lru_cache(maxsize=256)
    def surface2DEdge(stock, center, edge):
        blend = WalletGiftPalette._blend(center | 0xff000000, edge | 0xff000000, 0.7)
        light, chroma, hue = _lch(blend)
        cl, cc, ch = _lch(center)
        el, ec, eh = _lch(edge)
        sl, sc, _ = _lch(stock)
        dark = _lch(0xff088fee)[0]
        bright = _lch(0xff16abf9)[0]
        position = max(-2, min(3, (sl - dark) / (bright - dark)))
        violet = math.exp(-((math.degrees(hue) % 360 - 300) / 38) ** 2)
        saturation = max(0.15, min(1, chroma * 1.5 / 0.155)) * (1 + 0.18 * violet)
        darkness = max(0, min(1, (0.6 - (cl + el) / 2) / 0.15))
        target_light = el - 0.02 + position * (cl - el)
        out_light = sl + (target_light - sl) * darkness - 0.025 * violet
        out_chroma = (min(sc * saturation, cc * 1.2 * sc / 0.173) * (1 - darkness)
                      + cc * 1.1 * darkness)
        ml, mc, mh = _lch(blend) if stock == 0xff16abf9 else (el, ec, eh)
        out_light += (ml - out_light) * 0.399
        out_chroma += (mc - out_chroma) * 0.399
        out_hue = hue + math.atan2(math.sin(mh - hue), math.cos(mh - hue)) * 0.399
        pure = max(0, min(1, (chroma - 0.06) / 0.055))
        pure *= 1 - max(0, min(1, (chroma - 0.125) / 0.015))
        warm = math.exp(-((math.degrees(out_hue) % 360 - 70) / 35) ** 2)
        out_chroma *= 1 + 0.35 * pure * (1 - 0.75 * warm)
        cap = max(cc, ec) * 1.3 * (1 - 0.15 * warm)
        if out_chroma > cap > 0:
            out_chroma += (cap - out_chroma) * 0.8
        return _color(max(0.05, min(0.97, out_light - 0.025 * warm)), out_chroma, out_hue)

    @staticmethod
    def card2DEdgeTone(stock, style):
        fallback = 0xff2368d5 if stock == 0xff088fee else 0xff278ff7
        if style is None or len(style) < 18:
            return fallback
        first = (WalletGiftPalette.surface2DEdge(stock, int(style[10]), int(style[11]))
                 if style[10] >= 0 else fallback)
        second = (WalletGiftPalette.surface2DEdge(stock, int(style[14]), int(style[15]))
                  if style[14] >= 0 else fallback)
        return WalletGiftPalette._blend(first, second, style[8])

    @staticmethod
    def cardNumber2DColor(style):
        if style is None or len(style) < 18:
            return _stock_ink()
        colors = [_face_ink(int(style[offset]), int(style[offset + 1]))
                  if style[offset] >= 0 else _stock_ink() for offset in (10, 14)]
        return WalletGiftPalette._blend(*colors, style[8])

    @staticmethod
    def diamondTint(style):
        stock = (0.0, 0.47809, 1.0)
        if style is None or len(style) < 18:
            return stock

        def tint(center):
            if center < 0:
                return stock
            rgb = tuple(((int(center) >> shift) & 255) / 255 for shift in (16, 8, 0))
            low, high = min(rgb), max(rgb)
            chroma = high - low
            gray = sum(a * b for a, b in zip(stock, (0.2126, 0.7152, 0.0722)))
            strength = min(1.0, chroma / 0.15)
            return tuple(gray + (((channel - low) / chroma if chroma else 0) - gray)
                         * strength for channel in rgb)

        first, second = tint(style[10]), tint(style[14])
        progress = max(0.0, min(1.0, float(style[8])))
        return tuple(a + (b - a) * progress for a, b in zip(first, second))


class WalletCard2DMaterial:
    _java_name = "org.telegram.ui.Wallet.WalletCard2DMaterial"

    def __init__(self, context=None, icon=None, rightPadding=46, invalidate=None):
        self.rotationX = self.rotationY = 0.0
        self._invalidate = invalidate
        self._paint = Paint(Paint.ANTI_ALIAS_FLAG)
        rng = random.Random(21)
        self._stars = [(rng.uniform(12, 324), rng.uniform(12, 193),
                        rng.uniform(0.5, 2.2)) for _ in range(90)]

    def setRotation(self, x, y):
        self.rotationX, self.rotationY = float(x), float(y)
        if self._invalidate:
            self._invalidate()

    def drawSurface(self, canvas, style):
        dark = WalletGiftPalette.card2DEdgeTone(0xff088fee, style)
        light = WalletGiftPalette.card2DEdgeTone(0xff16abf9, style)
        from android_views import LinearGradient

        paint = self._paint
        paint.setColor(0xffffffff)
        paint.setShader(LinearGradient(0, 0, 336, 205, [dark, light, dark], None, None))
        canvas.drawRoundRect(0, 0, 336, 205, 25.2, 25.2, paint)
        paint.setShader(None)

    def drawDepth(self, canvas, style):
        tilt = max(abs(math.sin(math.radians(self.rotationX))),
                   abs(math.sin(math.radians(self.rotationY))))
        if tilt < 0.01:
            return
        self._paint.setColor(WalletGiftPalette.card2DEdgeTone(0xff088fee, style))
        canvas.drawRoundRect(0, 3 * tilt, 336, 205 + 3 * tilt, 25.2, 25.2, self._paint)

    def drawStars(self, canvas, hasCardNumber):
        self._paint.setColor(0x99ffffff)
        for x, y, radius in self._stars:
            if hasCardNumber and 298 <= x <= 328:
                continue
            star = Path()
            star.moveTo(x - radius, y)
            star.lineTo(x, y - radius)
            star.lineTo(x + radius, y)
            star.lineTo(x, y + radius)
            star.close()
            canvas.drawPath(star, self._paint)


class WalletCard2DView(View):
    _java_name = "org.telegram.ui.Wallet.WalletCard2DView"

    def __init__(self, context=None, *args):
        super().__init__(context)
        self.style = None
        self.hasCardNumber = False
        self.material = WalletCard2DMaterial(context)
        self.rotationX = self.rotationY = 0.0
        self.component = None

    def setStickerStyle(self, style):
        self.style = style
        self.invalidate()

    def applyRotation(self, x, y):
        self.rotationX, self.rotationY = float(x), float(y)
        self.material.setRotation(x, y)
        self.invalidate()

    def onDraw(self, canvas):
        save = canvas.save()
        canvas.scale(self.getWidth() / 336, self.getHeight() / 205)
        canvas.translate(168, 102.5)
        canvas.scale(max(0.01, abs(math.cos(math.radians(self.rotationY)))),
                     max(0.01, abs(math.cos(math.radians(self.rotationX)))))
        canvas.translate(-168, -102.5)
        self.material.drawDepth(canvas, self.style)
        self.material.drawSurface(canvas, self.style)
        self.material.drawStars(canvas, self.hasCardNumber)
        if self.component is not None:
            self.component.drawCardNumber(canvas, 0)
        canvas.restoreToCount(save)

    def _data(self):
        data = super()._data()
        bitmap = Bitmap.createBitmap(self.getWidth(), self.getHeight())
        self.onDraw(Canvas(bitmap))
        bitmap._render()
        data.update(type="imageview", bitmap=bitmap._id)
        return data

    def invalidate(self):
        if self._live:
            self._apply({"op": "bitmap", "value": self._data().get("bitmap")})


class ProfileWalletCardDialog:
    _java_name = "org.telegram.ui.Wallet.ProfileWalletCardDialog"

    def __init__(self, fragment, anchor, user, profileCard):
        self.fragment, self.anchor = fragment, anchor
        self.user, self.profileCard = user, profileCard
        self.progress = 0.0
        self.card = None
        self._dialog = None

    def onCreate(self, savedInstanceState=None):
        if self.card is None:
            self.card = WalletCardComponent(self.fragment)
            self.card.setProfileCard(0, self.user, self.profileCard)

    def updateProgress(self):
        if self.card is not None:
            self.card.setBalanceTransition(self.progress, 0)

    def show(self):
        self.onCreate(None)
        self._dialog = AlertDialog.Builder(self.fragment).setView(self.card).show()
        return self

    def dismiss(self):
        if self._dialog is not None:
            self._dialog.dismiss()
            self._dialog = None


def install(shims):
    shims.setdefault("org.telegram.ui.Wallet", {}).update({
        "WalletCardComponent": WalletCardComponent,
        "WalletGiftPalette": WalletGiftPalette,
        "WalletCard2DView": WalletCard2DView,
        "WalletCard2DMaterial": WalletCard2DMaterial,
        "ProfileWalletCardDialog": ProfileWalletCardDialog,
    })


def has_hooks():
    import oxd_java

    return any(oxd_java.has_shim_hooks(WalletCardComponent, name)
               for name in ("__init__", "setProfileCard", "setCardBalance"))


def update_profile(full, user=None):
    card = getattr(full, "wallet_card", None)
    if card is not None and has_hooks():
        from android_views import _views

        component = WalletCardComponent()
        try:
            component.setProfileCard(0, user, card)
        finally:
            for view in (component, component.cardView):
                if not view._live:
                    _views.pop(view._id, None)
