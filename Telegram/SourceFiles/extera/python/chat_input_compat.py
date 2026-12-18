import threading

import _extera
import android_views
import oxd_java


_views = {}
_captions = {}
_state = threading.local()


class EditTextBoldCursor(android_views.EditText):
    _java_name = "org.telegram.ui.Components.EditTextBoldCursor"
    _chat_input_shim = True

    def __init__(self, context=None):
        super().__init__(context)
        self._chat_dialog = 0

    def _apply(self, op):
        dialog = self.__dict__.get("_chat_dialog", 0)
        if dialog:
            kind = op.get("op")
            if kind in ("text", "hint"):
                _extera.chat_input(dialog, "set_text" if kind == "text" else "hint",
                                   str(op.get("value") or ""))
            return
        super()._apply(op)

    def setHintText(self, text, animated=False):
        self.setHint(text)

    def getHintText(self):
        return self._props.get("hint", "")

    def requestFocus(self):
        if self._chat_dialog:
            _extera.chat_input(self._chat_dialog, "focus", "")
        return True


class EditTextEmoji(android_views.FrameLayout):
    _java_name = "org.telegram.ui.Components.EditTextEmoji"
    _chat_input_shim = True

    def __init__(self, context=None):
        super().__init__(context)
        self._edit_text = EditTextBoldCursor(context)

    def getEditText(self):
        return self._edit_text

    def onResume(self):
        pass

    def openKeyboard(self):
        return self._edit_text.requestFocus()

    def onDestroy(self):
        self._edit_text._watchers.clear()


class PhotoViewerCaptionEnterView(EditTextEmoji):
    _java_name = "org.telegram.ui.Components.PhotoViewerCaptionEnterView"

    def onCreate(self):
        pass

    def setFieldText(self, text):
        self._edit_text.setText(text)


class ChatActivityEnterView(android_views.FrameLayout):
    _java_name = "org.telegram.ui.Components.ChatActivityEnterView"
    _chat_input_shim = True

    def __init__(self, dialog=0):
        super().__init__()
        self._dialog = int(dialog or 0)
        self._edit = EditTextBoldCursor()
        self._edit._chat_dialog = self._dialog
        self._edit._parent = self
        self._emoji = EditTextEmoji()
        self._emoji._edit_text = self._edit

    def getEditField(self):
        return self._edit

    def onAttachedToWindow(self):
        pass

    def checkSendButton(self, animated=False):
        if self._dialog and not getattr(_state, "observing", False):
            _extera.chat_input(self._dialog, "check", "")

    def sendMessage(self, *args):
        if self._dialog and not getattr(_state, "observing", False):
            _extera.chat_input(self._dialog, "send", "")

    def sendMessageInternal(self, *args):
        self.sendMessage(*args)

    def setEditingMessageObject(self, message, *args):
        if self._dialog and not getattr(_state, "observing", False) and message:
            _extera.chat_input(self._dialog, "edit", "", int(message.getId()))

    def setFieldText(self, text, *args):
        self._edit.setText(text)

    def updateFieldHint(self):
        pass


def install(shims):
    module = shims.setdefault("org.telegram.ui.Components", {})
    for cls in (EditTextBoldCursor, EditTextEmoji, PhotoViewerCaptionEnterView,
                ChatActivityEnterView):
        module[cls.__name__] = cls
        oxd_java._CLASSES[cls._java_name] = cls
        oxd_java._ensure_reflection(cls, cls._java_name)


def enter_view(dialog):
    dialog = int(dialog or 0)
    if not dialog:
        return None
    if dialog not in _views:
        _views[dialog] = ChatActivityEnterView(dialog)
    return _views[dialog]


def open_chat(dialog):
    view = enter_view(dialog)
    if view:
        view.onAttachedToWindow()
        view._emoji.onResume()


def close_chat(dialog):
    view = _views.pop(int(dialog or 0), None)
    if view:
        view._emoji.onDestroy()


def update_hook_events():
    enabled = any(getattr(cls, "_chat_input_shim", False) and entries
                  for (cls, _), entries in oxd_java._SHIM_HOOKS.items())
    _extera.chat_input_events(bool(enabled))


def notify(event):
    import base_plugin
    import extera_host

    dialog = int(event.get("dialog_id") or 0)
    method = str(event.get("method") or "")
    text = str(event.get("text") or "")
    caption_methods = {
        "captionCreate": "onCreate",
        "captionSetFieldText": "setFieldText",
        "captionOpenKeyboard": "openKeyboard",
        "captionDestroy": "onDestroy",
        "captionResume": "onResume",
    }
    caption = method in caption_methods
    if caption:
        if not dialog:
            return {}
        view = _captions.get(dialog)
        if view is None:
            view = _captions[dialog] = PhotoViewerCaptionEnterView()
        method = caption_methods[method]
        classes = (PhotoViewerCaptionEnterView, EditTextEmoji)
    else:
        view = enter_view(dialog)
        if not view:
            return {}
        classes = (ChatActivityEnterView,)
    target = view
    if not caption and method == "setHintText":
        target = view._edit
        classes = (EditTextBoldCursor,)
    if method == "changed":
        view._edit._props["text"] = text
        android_views.dispatch_text_changed(view._edit._id, text)
        return {}
    phase = event.get("phase")
    entries = sorted(
        (entry for cls in classes for entry in oxd_java._SHIM_HOOKS.get((cls, method), ())),
        key=lambda entry: -entry["priority"])
    if not entries:
        if caption and method == "onDestroy" and phase == "after":
            _captions.pop(dialog, None)
        return {}
    if not hasattr(_state, "pending"):
        _state.pending = {}
    key = (caption, dialog, method)
    if phase == "before":
        args = [False] if method == "checkSendButton" else []
        if method == "setFieldText":
            args = [text]
        elif method == "setHintText":
            args = [text, False]
        elif method == "setEditingMessageObject":
            args = [oxd_java.MessageObject(0, {"id": int(text or 0)})]
        cls = classes[0]
        param = base_plugin.VirtualParam(args, target, oxd_java.ShimMethod(cls, method))
        called = []
        for entry in entries:
            called.append(entry)
            before = getattr(entry["handler"], "before_hooked_method", None)
            replace = getattr(entry["handler"], "replace_hooked_method", None)
            try:
                with extera_host._plugin_context(entry["plugin"]):
                    if callable(replace):
                        param.setResult(replace(param))
                    elif callable(before):
                        before(param)
            except Exception as error:
                extera_host.log("Chat input hook failed: %r" % error)
            if param.returnEarly:
                break
        _state.pending.setdefault(key, []).append((param, called))
        result = {"skip": bool(param.returnEarly)}
        if method in ("setFieldText", "setHintText") and param.args:
            result["text"] = str(param.args[0] or "")
        return result
    pending = _state.pending.get(key)
    if phase != "after" or not pending:
        return {}
    param, called = pending.pop()
    if not pending:
        del _state.pending[key]
    for entry in reversed(called):
        callback = getattr(entry["handler"], "after_hooked_method", None)
        if callable(callback):
            try:
                with extera_host._plugin_context(entry["plugin"]):
                    callback(param)
            except Exception as error:
                extera_host.log("Chat input hook failed: %r" % error)
    if caption and method == "onDestroy":
        _captions.pop(dialog, None)
    return {}
