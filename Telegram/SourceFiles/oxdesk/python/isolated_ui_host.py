"""Host-side broker for the isolated UI facade."""

import threading
import types
import uuid

import android_views as views
from isolated_ui_schema import MAX_MENUS, MAX_SHEETS, valid_request


_menu_lock = threading.RLock()
_menus = {}


def menu_items(kind):
    with _menu_lock:
        return [{"id": ident, "text": data["text"], "subtext": data["subtext"],
                 "priority": data["priority"]}
                for ident, (_, data) in _menus.items() if data["type"] == kind]


def menu_click(ident, context):
    with _menu_lock:
        entry = _menus.get(ident)
    if entry is None:
        return None
    session, data = entry
    session._menu_event(ident, data["menu"], context)
    return True


class _TouchClick:
    def __init__(self, click):
        self.click = click
        self.down = False

    def onTouch(self, view, event):
        action = event.getActionMasked()
        if action == views.MotionEvent.ACTION_DOWN:
            self.down = True
        elif action == views.MotionEvent.ACTION_UP:
            if self.down:
                self.click()
            self.down = False
        elif action == views.MotionEvent.ACTION_CANCEL:
            self.down = False
        return True


class UiSession:
    def __init__(self, post_event):
        self._post = post_event
        self._lock = threading.RLock()
        self._sheets = {}
        self._menus = {}
        self._closed = False

    def _menu_event(self, ident, menu, context):
        with self._lock:
            if self._menus.get(menu) != ident:
                return
            context = context if isinstance(context, dict) else {}
            safe = {key: value for key, value in context.items()
                    if key in ("peer", "dialog_id", "message_id", "account")
                    and type(value) is int and -(2**63) <= value < 2**63}
            if isinstance(context.get("message_text"), str):
                safe["message_text"] = context["message_text"][:4096]
            safe.setdefault("account", 0)
            safe.setdefault("dialog_id", safe.get("peer"))
            self._post("menu_click", {"menu": menu, "context": safe})

    def _menu_request(self, operation, args):
        menu = args["menu"]
        if operation == "menu.add":
            if menu in self._menus or len(self._menus) >= MAX_MENUS:
                raise ValueError("Too many or duplicate menu items")
            ident = "oxd-isolated:" + uuid.uuid4().hex
            with _menu_lock:
                _menus[ident] = (self, args.copy())
            self._menus[menu] = ident
        else:
            ident = self._menus.pop(menu, None)
            if ident is None:
                raise ValueError("Unknown menu item")
            with _menu_lock:
                _menus.pop(ident, None)
        return True

    def _event(self, sheet, item, event, ident=None, text=None):
        with self._lock:
            if self._sheets.get(sheet) is not item:
                return
            data = {"sheet": sheet, "event": event}
            if ident is not None:
                data["id"] = ident
            if text is not None:
                data["text"] = str(text)[:4096]
            self._post("ui_event", data)

    def _build(self, node, sheet, item):
        kind = node["kind"]
        cls = {
            "view": views.View, "linear": views.LinearLayout,
            "frame": views.FrameLayout, "scroll": views.ScrollView,
            "hscroll": views.HorizontalScrollView,
            "text": views.TextView, "edit": views.EditText,
            "image": views.ImageView, "seek": views.SeekBar,
            "progress": views.ProgressBar,
        }[kind]
        view = cls()
        item["views"][node["id"]] = view
        props = node["props"]
        for key, value in props.items():
            if key not in ("click", "watch", "pressed_feedback", "touch"):
                self._apply(view, key, value, kind)
        if props.get("click"):
            click = lambda view=None: self._event(sheet, item, "click", node["id"])
            if kind == "text":
                view.setOnClickListener(click)
            else:
                view.setOnTouchListener(_TouchClick(click))
        if props.get("pressed_feedback"):
            view._set_pressed_feedback()
        if props.get("touch"):
            def forward_touch(_view, event):
                action = int(event.getActionMasked())
                if action in (views.MotionEvent.ACTION_DOWN, views.MotionEvent.ACTION_MOVE,
                              views.MotionEvent.ACTION_UP, views.MotionEvent.ACTION_CANCEL):
                    payload = {
                        "action": action,
                        "x": float(event.getX()),
                        "y": float(event.getY()),
                        "pointer_id": int(event.getPointerId(0)),
                    }
                    self._event(sheet, item, "touch", node["id"], __import__("json").dumps(payload))
                return False
            view.setOnTouchListener(forward_touch)
        if props.get("watch") and kind == "edit":
            view.addTextChangedListener(types.SimpleNamespace(
                afterTextChanged=lambda text: self._event(
                    sheet, item, "text", node["id"], text)))
        if kind == "seek":
            view.setOnSeekBarChangeListener(types.SimpleNamespace(
                onProgressChanged=lambda _bar, value, from_user: (
                    self._event(sheet, item, "seek", node["id"], value)
                    if from_user else None),
                onStartTrackingTouch=lambda _bar: self._event(
                    sheet, item, "seek_start", node["id"]),
                onStopTrackingTouch=lambda _bar: self._event(
                    sheet, item, "seek_stop", node["id"])))
        for child in node["children"]:
            child_view = self._build(child["node"], sheet, item)
            data = child["params"]
            weight = data.get("weight", 0)
            params = views.LinearLayout.LayoutParams(
                data.get("w", -2), data.get("h", -2),
                float(weight) if weight else data.get("gravity"))
            params.setMargins(*data.get("margins", [0, 0, 0, 0]))
            view.addView(child_view, params)
        return view

    @staticmethod
    def _apply(view, key, value, kind=None):
        if key == "text" and isinstance(view, views.TextView):
            view.setText(value)
        elif key == "hint" and isinstance(view, views.EditText):
            view.setHint(value)
        elif key == "max_length" and isinstance(view, views.EditText):
            from android_input_filter import InputFilter
            view.setFilters([InputFilter.LengthFilter(value)])
        elif key == "ellipsize" and isinstance(view, views.TextView):
            view.setEllipsize(value)
        elif key == "hint_color" and isinstance(view, views.EditText):
            view.setHintTextColor(value)
        elif key == "input_type" and isinstance(view, views.EditText):
            view.setInputType(value)
        elif key == "resource" and isinstance(view, views.ImageView):
            view.setImageResource(value)
        elif key == "bitmap" and isinstance(view, views.ImageView):
            bitmap = views.Bitmap(1, 1)
            bitmap._id = int(value)
            bitmap._rendered = True
            view.setImageBitmap(bitmap)
        elif key == "scale_type" and isinstance(view, views.ImageView):
            view.setScaleType(value)
        elif key == "tint" and isinstance(view, views.ImageView):
            view.setColorFilter(value)
        elif key == "minimum" and isinstance(view, views.SeekBar):
            view.setMin(value)
        elif key == "maximum" and isinstance(view, views.SeekBar):
            view.setMax(value)
        elif key == "progress" and isinstance(view, (views.SeekBar, views.ProgressBar)):
            view.setProgress(value)
        elif key == "indeterminate" and isinstance(view, views.ProgressBar):
            view.setIndeterminate(value)
        elif key == "alpha":
            view.setAlpha(value)
        elif key == "translation_x":
            view.setTranslationX(value)
        elif key == "translation_y":
            view.setTranslationY(value)
        elif key == "scale_x":
            view.setScaleX(value)
        elif key == "scale_y":
            view.setScaleY(value)
        elif key == "rotation":
            view.setRotation(value)
        elif key == "opaque":
            view._props["opaque"] = bool(value)
        elif key == "color" and isinstance(view, views.TextView):
            view.setTextColor(value)
        elif key == "size" and isinstance(view, views.TextView):
            view.setTextSize(value)
        elif key == "size_px" and isinstance(view, views.TextView):
            view.setTextSizePx(value)
        elif key == "bold" and isinstance(view, views.TextView):
            view.setTypeface(1 if value else 0)
        elif key == "gravity" and isinstance(view, (views.TextView, views.ViewGroup)):
            view.setGravity(value)
        elif key == "single_line" and isinstance(view, views.TextView):
            view.setSingleLine(value)
        elif key == "pressed_feedback":
            if value:
                view._set_pressed_feedback()
        elif key == "visibility":
            view.setVisibility(value)
        elif key == "padding":
            view.setPadding(*value)
        elif key == "orientation" and isinstance(view, views.LinearLayout):
            view.setOrientation(value)
        elif key == "background":
            if value is None:
                view.setBackground(None)
            elif "radius" in value:
                drawable = views.GradientDrawable()
                drawable.setCornerRadius(value["radius"])
                if "color" in value:
                    drawable.setColor(value["color"])
                view.setBackground(drawable)
            elif "color" in value:
                view.setBackgroundColor(value["color"])
            else:
                view.setBackground(None)
        else:
            raise ValueError("Property is unavailable for this view")

    @staticmethod
    def _release(item):
        with views._lock:
            for view in item["views"].values():
                view._sheet = None
                view._live = False
                views._views.pop(view._id, None)
        item["views"].clear()

    def _finish(self, sheet, item, dismiss, notify):
        with self._lock:
            if self._sheets.get(sheet) is not item:
                return
            if notify:
                self._event(sheet, item, "closed")
            self._sheets.pop(sheet, None)
            handle = item.get("handle")
            if handle is not None:
                views._sheets.pop(handle._sheet_id, None)
                if dismiss:
                    handle.dismiss()
            self._release(item)

    def request(self, operation, args):
        if not valid_request(operation, args):
            raise ValueError("Invalid UI request")
        if operation == "bitmap.decode":
            import base64
            data = base64.b64decode(args["data"], validate=True)
            if len(data) > 36000:
                raise ValueError("Bitmap exceeds the isolated decoder limit")
            bitmap = views.decode_bitmap_bytes(data, args["sample"])
            return {"id": bitmap._id, "width": bitmap.width, "height": bitmap.height}
        if operation == "bitmap.render":
            return views.render_canvas_bitmap(
                args["width"], args["height"], args["operations"])
        with self._lock:
            if self._closed:
                raise ValueError("UI session is closed")
            if operation.startswith("menu."):
                return self._menu_request(operation, args)
            if operation == "theme.color":
                return views.theme_color(args["key"])
            if operation == "metrics.get":
                return {"dp": views.density(), "width": views.displaySize.x,
                        "height": views.displaySize.y}
            sheet = args["sheet"]
            if operation == "show":
                if sheet in self._sheets or len(self._sheets) >= MAX_SHEETS:
                    raise ValueError("Too many or duplicate dialogs")
                item = {"views": {}, "handle": None}
                self._sheets[sheet] = item
                try:
                    root = self._build(args["root"], sheet, item)
                    handle = views._show_sheet(root, args["style"])
                    if handle is None:
                        raise ValueError("Dialog could not be shown")
                    item["handle"] = handle
                    handle.setOnDismissListener(
                        lambda: self._finish(sheet, item, False, True))
                except Exception:
                    self._finish(sheet, item, True, False)
                    raise
                return True
            item = self._sheets.get(sheet)
            if item is None:
                raise ValueError("Unknown dialog")
            if operation == "dismiss":
                self._finish(sheet, item, True, True)
                return True
            view = item["views"].get(args["id"])
            if view is None:
                raise ValueError("Unknown view")
            self._apply(view, args["key"], args["value"])
            return True

    def close(self):
        with self._lock:
            self._closed = True
            with _menu_lock:
                for ident in self._menus.values():
                    _menus.pop(ident, None)
            self._menus.clear()
            for sheet, item in list(self._sheets.items()):
                self._finish(sheet, item, True, False)
