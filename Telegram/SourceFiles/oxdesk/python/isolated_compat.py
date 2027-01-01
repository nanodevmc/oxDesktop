"""Plugin SDK shim for ordinary plugins running in an isolated worker.

The worker has no `_extera` or host client objects. This module exposes the
ExteraGram-compatible Python and Android facade and routes supported client
operations through explicit broker capabilities. Java-facing values remain
worker-local; unsupported direct client and Telegram internals stay unavailable.

  - BasePlugin lifecycle, settings, log/logger
  - on_send_message_hook (default / cancel / modify text)
  - on_update_hook for updateNewMessage
  - create_settings() pages, on_change / on_click callbacks
  - BulletinHelper toasts, android_utils.log / run_on_ui_thread
  - client_utils send and message operations (brokered to the active account)

Unimplemented APIs fail with PermissionError instead of exposing host objects.
isolation_classifier checks plugin imports and the worker shim registry before
automatic activation.
"""

import importlib.machinery
import importlib.util
import os
import sys
import threading
import time
import types


_transport = None
_plugin_id = None
_instance = None
_hooks = {"send": False, "updates": False, "settings": False,
          "update_batches": False, "pre_request": False, "post_request": False}
_request_hooks = {}
from isolated_input_hooks import InputClass, InputHooks, InputTokenList, modules as input_modules
import isolated_input_hooks
import isolated_ui
import isolated_message_hooks
from saved_tags import reaction_key
Toast = isolated_ui.Toast
_input_hooks = InputHooks()
_message_hooks = isolated_message_hooks.MessageHooks()
_update_names = set()
_settings_cache = {}


def _call(capability, args):
    if _transport is None:
        raise RuntimeError("isolated worker transport is not initialized")
    return _transport.call(capability, args)


def _log(message):
    text = str(message)
    while text:
        _call("host.log", {"message": text[:4000]})
        text = text[4000:]


def _toast(text):
    text = str(text or "").strip()
    if text:
        _call("ui.toast", {"text": text[:512]})


class SavedTagsController:
    def getSavedTagName(self, reaction):
        def read(value):
            key = reaction_key(value)
            return _call("tags.get", {"kind": key[0], "value": key[1]}) if key else None

        return _message_hooks.invoke(
            "MessagesController", "getSavedTagName", [reaction], 0, read)

    def renameSavedReactionTag(self, reaction, name):
        def rename(value, title):
            key = reaction_key(value)
            if key:
                _call("tags.rename", {"kind": key[0], "value": key[1],
                                      "title": str(title or "")})

        return _message_hooks.invoke(
            "MessagesController", "renameSavedReactionTag", [reaction, name], 0, rename)


def _unsupported(name):
    raise PermissionError(
        "%s is not available to isolated plugins (no Java/client access)" % name)


class _Unsupported:
    """Module stand-in: any attribute access names the missing API."""

    def __init__(self, module):
        self._module = module

    def __getattr__(self, item):
        def fail(*_args, **_kwargs):
            _unsupported("%s.%s" % (self._module, item))
        return fail


# base_plugin -----------------------------------------------------------------

class HookStrategy:
    DEFAULT = "DEFAULT"
    CANCEL = "CANCEL"
    MODIFY = "MODIFY"
    MODIFY_FINAL = "MODIFY_FINAL"
    NONE = DEFAULT


class HookResult:
    __slots__ = ("strategy", "request", "response", "update", "updates", "params", "result")

    def __init__(self, strategy=HookStrategy.DEFAULT, request=None, response=None,
                 update=None, updates=None, params=None, result=None):
        self.strategy = strategy
        self.request = request
        self.response = response
        self.update = update
        self.updates = updates
        self.params = params
        self.result = result

    @classmethod
    def cancel(cls):
        return cls(strategy=HookStrategy.CANCEL)

    @classmethod
    def default(cls):
        return cls(strategy=HookStrategy.DEFAULT)

    @classmethod
    def modify(cls, params=None, request=None, response=None, update=None, result=None):
        return cls(strategy=HookStrategy.MODIFY, params=params, request=request,
                   response=response, update=update, result=result)


class AppEvent:
    START = "START"
    STOP = "STOP"
    PAUSE = "PAUSE"
    RESUME = "RESUME"


class MenuItemType:
    MESSAGE_CONTEXT_MENU = "MESSAGE_CONTEXT_MENU"
    DRAWER_MENU = "DRAWER_MENU"
    CHAT_ACTION_MENU = "CHAT_ACTION_MENU"
    PROFILE_ACTION_MENU = "PROFILE_ACTION_MENU"
    CHAT_CONTEXT = MESSAGE_CONTEXT_MENU
    MAIN_MENU = "MAIN_MENU"


class MenuItemData:
    def __init__(self, menu_type=None, text="", on_click=None, item_id=None,
                 icon=None, subtext=None, condition=None, priority=0, **_kwargs):
        self.menu_type = menu_type
        self.text = text
        self.on_click = on_click
        self.item_id = item_id
        self.icon = icon
        self.subtext = subtext
        self.condition = condition
        self.priority = priority


class MethodHook:
    def before_hooked_method(self, param):
        pass

    def after_hooked_method(self, param):
        pass


class MethodReplacement:
    def replace_hooked_method(self, param):
        return None


class _Logger:
    def __init__(self, plugin):
        self._plugin = plugin

    def _write(self, level, message, args):
        if args:
            try:
                message = str(message) % args
            except Exception:
                message = "%s %r" % (message, args)
        self._plugin.log("%s: %s" % (level, message))

    def debug(self, message, *args):
        self._write("DEBUG", message, args)

    def info(self, message, *args):
        self._write("INFO", message, args)

    def warning(self, message, *args):
        self._write("WARNING", message, args)

    def error(self, message, *args):
        self._write("ERROR", message, args)

    def exception(self, message, *args):
        import traceback
        self._write("ERROR", "%s\n%s" % (message, traceback.format_exc(limit=6)), args)


class BasePlugin:
    MenuType = MenuItemType
    id = None
    enabled = True
    error_message = None

    def on_plugin_load(self):
        fallback = getattr(self, "on_load", None)
        if callable(fallback) and fallback != self.on_plugin_load:
            return fallback()

    def on_plugin_unload(self):
        fallback = getattr(self, "on_unload", None)
        if callable(fallback) and fallback != self.on_plugin_unload:
            return fallback()

    def on_app_event(self, event_type):
        pass

    def create_settings(self):
        return None

    def on_send_message_hook(self, account, params):
        return None

    def on_update_hook(self, update_name, account, update):
        return None

    def on_updates_hook(self, container_name, account, updates):
        return None

    def pre_request_hook(self, request_name, account, request):
        return None

    def post_request_hook(self, request_name, account, response, error):
        return None

    @property
    def plugin_id(self):
        return _plugin_id

    def log(self, msg):
        _log("[%s] %s" % (_plugin_id, msg))

<<<<<<< HEAD
=======
    def toast(self, message):
        """Show a short client notification through the isolated UI API."""
        _toast(message)

>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
    @property
    def logger(self):
        if "_oxd_logger" not in self.__dict__:
            self.__dict__["_oxd_logger"] = _Logger(self)
        return self.__dict__["_oxd_logger"]

    def get_setting(self, key, default=None):
        key = str(key)
        if key in _settings_cache:
            value = _settings_cache[key]
        else:
            value = _call("settings.get", {"key": key})
            _settings_cache[key] = value
        return default if value is None else value

    def set_setting(self, key, value, reload_settings=False):
        key = str(key)
        if _call("settings.set", {"key": key, "value": value}):
            _settings_cache[key] = value

    def export_settings(self):
        return dict(_settings_cache)

    def import_settings(self, settings, reload_settings=True):
        for key, value in dict(settings or {}).items():
            self.set_setting(key, value)

    def add_on_send_message_hook(self, priority=0):
        _hooks["send"] = True

    def remove_on_send_message_hook(self):
        _hooks["send"] = False

    def add_hook(self, name, match_substring=False, priority=0):
        name = str(name)
        if name == "on_send_message_hook":
            _hooks["send"] = True
        elif name in ("updateNewMessage", "TL_updateNewMessage"):
            _update_names.add(name)
            _hooks["updates"] = True
        else:
            import re
            if (not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]{0,127}", name)
                    or not isinstance(match_substring, bool)
                    or isinstance(priority, bool) or not isinstance(priority, int)
                    or not -1000 <= priority <= 1000):
                raise ValueError("Invalid isolated request hook")
            if name not in _request_hooks and len(_request_hooks) >= 32:
                raise ValueError("Too many isolated request hooks")
            _request_hooks[name] = (match_substring, priority)

    def remove_hook(self, name):
        name = str(name)
        if name == "on_send_message_hook":
            _hooks["send"] = False
        _request_hooks.pop(name, None)
        _update_names.discard(name)
        _hooks["updates"] = bool(_update_names) or (
            _instance is not None
            and type(_instance).on_update_hook is not BasePlugin.on_update_hook)

    def add_menu_item(self, menu_item_data, text=None, *, on_click=None,
                      condition=None, priority=0, icon=None, subtext=None, item_id=None):
        if isinstance(menu_item_data, str) and text is not None:
            menu_item_data = MenuItemData(menu_item_data, text, on_click, item_id, icon,
                                          subtext, condition, priority)
        elif not isinstance(menu_item_data, MenuItemData) or text is not None:
            raise TypeError("Expected MenuItemData or menu type and text")
        return isolated_ui.add_menu(menu_item_data)

    def remove_menu_item(self, item_id):
        isolated_ui.remove_menu(item_id)

    def hook_method(self, method, handler=None, priority=50, before=None, after=None, **kwargs):
        if isinstance(method, str):
            method = isolated_input_hooks.resolve_method(method)
        if handler is None:
            handler = types.SimpleNamespace(before_hooked_method=before, after_hooked_method=after)
        hooks = (_message_hooks if getattr(getattr(method, "owner", None), "name", None)
                 in isolated_message_hooks.MESSAGE_CLASSES else _input_hooks)
        return hooks.add(method, handler, priority)

    def hook_all_methods(self, clazz, method_name, handler=None, priority=50,
                         before=None, after=None, **kwargs):
        if not isinstance(clazz, InputClass):
            _unsupported("hook_all_methods")
        token = self.hook_method(clazz.getDeclaredMethod(method_name), handler,
                                 priority, before, after)
        return InputTokenList([token], token.hooks)

    def unhook_method(self, token):
        unhook = getattr(token, "unhook", None)
        if callable(unhook):
            unhook()
        else:
            _input_hooks.remove(token)

    def hook_all_constructors(self, *args, **kwargs):
        _unsupported("hook_all_constructors")


# ui.bulletin / android_utils / client_utils ---------------------------------

class BulletinHelper:
    @staticmethod
    def show_info(message, *args, **kwargs):
        _toast(message)

    show_success = show_info
    show_error = show_info
    show_simple = show_info
    show_two_line = staticmethod(
        lambda title, subtitle=None, *args, **kwargs: _toast(
            "%s\n%s" % (title, subtitle) if subtitle else title))

    @staticmethod
    def show_with_button(message, *args, **kwargs):
        _toast(message)

    @staticmethod
    def show_copied_to_clipboard(*args, **kwargs):
        _unsupported("clipboard")

    def __getattr__(self, item):
        return lambda message="", *args, **kwargs: _toast(message)


def _run_now(func, delay=0):
    if func is None:
        return
    if delay:
        timer = threading.Timer(
            min(max(float(delay) / 1000.0, 0.0), 300.0),
            _run_now,
            args=(func, 0),
        )
        timer.daemon = True
        timer.start()
        return
    run = getattr(func, "run", None)
    try:
        (run if callable(run) else func)()
    except Exception:
        import traceback
        _log("callback failed:\n" + traceback.format_exc())


class _AlertBuilder(isolated_ui.AlertDialog.Builder):
    set_title = isolated_ui.AlertDialog.Builder.setTitle
    set_message = isolated_ui.AlertDialog.Builder.setMessage
    set_positive_button = isolated_ui.AlertDialog.Builder.setPositiveButton
    set_negative_button = isolated_ui.AlertDialog.Builder.setNegativeButton
    set_neutral_button = isolated_ui.AlertDialog.Builder.setNeutralButton
    set_items = isolated_ui.AlertDialog.Builder.setItems
    set_view = isolated_ui.AlertDialog.Builder.setView
    set_on_dismiss_listener = isolated_ui.AlertDialog.Builder.setOnDismissListener

    def set_cancelable(self, value):
        return self

    setCancelable = set_cancelable


class _UserObject:
    @staticmethod
    def isReplyUser(user):
        value = user.get("id", 0) if isinstance(user, dict) else getattr(user, "id", 0)
        return int(value or 0) == 1271266957


def _send(peer, text):
    try:
        peer = int(peer)
    except (TypeError, ValueError):
        _unsupported("sending to a non-numeric dialog")
    if not _call("messages.send", {"peer": peer, "text": str(text)[:4096]}):
        raise PermissionError("the client refused to send this message")


def _send_message(params, *args, **kwargs):
    if isinstance(params, dict):
        peer = params.get("peer") or params.get("dialog_id")
        text = params.get("message") or params.get("text") or ""
    else:
        peer = getattr(params, "peer", None) or getattr(params, "dialog_id", None)
        text = getattr(params, "message", None) or getattr(params, "text", "") or ""
    _send(peer, text)


def _send_text(peer, text, *args, **kwargs):
    _send(peer, text)


def _isolated_sdk_capabilities():
    import sdk_capabilities
    module = types.ModuleType("sdk_capabilities")
    capabilities = {"messages.send": 1}
    module.available = lambda: dict(capabilities)
    module.supports = lambda name, version=1, capabilities=None: sdk_capabilities.supports(
        name, version, module.available() if capabilities is None else capabilities)
    module.missing = lambda requirements, capabilities=None: sdk_capabilities.missing(
        requirements, module.available() if capabilities is None else capabilities)
    def require(name, version=1):
        if not module.supports(name, version):
            raise RuntimeError("Isolated SDK capability %s v%s is unavailable" % (name, version))
    module.require = require
    return module


def _urllib_request_module():
    """Expose bounded GET/HEAD requests through the worker's HTTP broker."""
    import io
    import urllib.error
    import urllib.parse
    import urllib.request
    import isolated_requests

    module = types.ModuleType("urllib.request")
    request_class = urllib.request.Request
    module.Request = request_class
    module.quote = urllib.parse.quote

    def urlopen(url, data=None, timeout=None, *, cafile=None, capath=None, cadefault=False, context=None):
        if data is not None or any((cafile, capath, cadefault, context)):
            raise ValueError("Only direct GET and HEAD requests are supported")
        if isinstance(url, request_class):
            method = url.get_method().upper()
            if url.data is not None:
                raise ValueError("Request bodies are not supported")
            headers = dict(url.header_items())
            target = url.full_url
        else:
            method, headers, target = "GET", {}, str(url)
        if method not in ("GET", "HEAD"):
            raise ValueError("Only direct GET and HEAD requests are supported")
        response = isolated_requests.Session().request(method, target, headers=headers, timeout=timeout)
        try:
            body = response.content
            if response.status_code >= 400:
                raise urllib.error.HTTPError(response.url, response.status_code, "HTTP error", response.headers, io.BytesIO(body))
            stream = io.BytesIO(body)
            stream.status = stream.code = response.status_code
            stream.headers = response.headers
            stream.getcode = lambda: stream.status
            stream.geturl = lambda: response.url
            stream.info = lambda: stream.headers
            stream.getheader = lambda name, default=None: stream.headers.get(name, default)
            return stream
        finally:
            response.close()

    module.urlopen = urlopen
    return module


def _make_modules():
    import isolated_files
    base = types.ModuleType("base_plugin")
    for name, value in (
        ("BasePlugin", BasePlugin), ("HookResult", HookResult),
        ("HookStrategy", HookStrategy), ("AppEvent", AppEvent),
        ("MenuItemType", MenuItemType), ("MenuItemData", MenuItemData),
        ("MethodHook", MethodHook), ("MethodReplacement", MethodReplacement),
    ):
        setattr(base, name, value)

    bulletin = types.ModuleType("ui.bulletin")
    bulletin.BulletinHelper = BulletinHelper()
    alert = types.ModuleType("ui.alert")
    alert.AlertDialogBuilder = _AlertBuilder
    modules = isolated_ui.modules(input_modules())
    typing_extensions = types.ModuleType("typing_extensions")
    import typing
    for name in ("Any", "cast", "Literal", "Protocol", "TypedDict", "NotRequired", "Required"):
        if hasattr(typing, name):
            setattr(typing_extensions, name, getattr(typing, name))
    modules["typing_extensions"] = typing_extensions

    fcntl = types.ModuleType("fcntl")
    fcntl.LOCK_SH, fcntl.LOCK_EX, fcntl.LOCK_NB, fcntl.LOCK_UN = 1, 2, 4, 8
    lock_guard = threading.Lock()
    locks = {}
    owners = {}
    def flock(fd, operation):
        fd = int(fd)
        if operation & fcntl.LOCK_UN:
            with lock_guard:
                lock = owners.pop(fd, None)
            if lock is not None:
                lock.release()
            return 0
        if operation & ~(fcntl.LOCK_SH | fcntl.LOCK_EX | fcntl.LOCK_NB):
            raise ValueError("Unsupported file lock operation")
        with lock_guard:
            lock = locks.setdefault(fd, threading.Lock())
            if fd in owners:
                return 0
            owners[fd] = lock
        acquired = lock.acquire(blocking=not bool(operation & fcntl.LOCK_NB))
        if not acquired:
            with lock_guard:
                owners.pop(fd, None)
            raise BlockingIOError("Plugin file lock is busy")
        return 0
    fcntl.flock = flock
    modules["fcntl"] = fcntl
    # The same worker-only interface is available through direct imports and jclass.
    modules["java.lang"].Runnable = isolated_ui.Runnable
    modules["urllib.request"] = _urllib_request_module()
    # The clock is local to the worker and exposes no host objects.
    class SystemClock:
        @staticmethod
        def elapsedRealtime():
            import time
            return int(time.monotonic() * 1000)

        @staticmethod
        def uptimeMillis():
            return SystemClock.elapsedRealtime()

    android_os = types.ModuleType("android.os")
    android_os.Environment = isolated_ui.Environment
    android_os.SystemClock = SystemClock
    class Process:
        @staticmethod
        def myPid():
            return os.getpid()

        @staticmethod
        def killProcess(pid):
            if int(pid) != os.getpid():
                raise PermissionError("Only the plugin process can be stopped")
            raise SystemExit()

    android_os.Process = Process
    modules["android.os"] = android_os
    modules["android"].os = android_os
    lookup = modules["java"].jclass
    def find_class(name):
        if name == "android.os.SystemClock":
            return SystemClock
        if name == "android.os.Process":
            return Process
        return lookup(name)
    modules["java"].jclass = find_class
    modules["hook_utils"].find_class = find_class
    class LocaleController:
<<<<<<< HEAD
=======
        class LocaleInfo:
            def __init__(self, language):
                self.shortName = str(language or "en")
                self.baseLangCode = self.shortName

            def hasBaseLang(self):
                return False

            def getLangCode(self):
                return self.shortName

>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
        @staticmethod
        def getInstance():
            return LocaleController()

        @staticmethod
        def getCurrentLocale():
            return modules["java.util"].Locale.getDefault()

        @staticmethod
<<<<<<< HEAD
=======
        def getCurrentLocaleInfo():
            locale = LocaleController.getCurrentLocale()
            return LocaleController.LocaleInfo(locale.getLanguage())

        @staticmethod
>>>>>>> ac5ce4f1a79592bd201e41fcd8a496be2ec4c59d
        def getLanguageOverride():
            return LocaleController.getCurrentLocale().getLanguage()

    modules["org.telegram.messenger"].LocaleController = LocaleController
    previous_find_class = modules["java"].jclass
    def find_locale_class(name):
        if name == "org.telegram.messenger.LocaleController":
            return LocaleController
        if isinstance(name, str) and name.startswith("org.telegram.tgnet.TLRPC$"):
            import tl_runtime
            tl_class = tl_runtime.lookup(name.rsplit("$", 1)[-1])
            if tl_class is not None:
                return tl_class
        return previous_find_class(name)
    modules["java"].jclass = find_locale_class
    modules["hook_utils"].find_class = find_locale_class
    modules["org.telegram.messenger"].UserObject = _UserObject
    modules["org.telegram.messenger"].R = isolated_ui.R
    class AndroidUtilities:
        dp = staticmethod(isolated_ui.dp)
        # Do not request UI metrics while the worker's module table is built;
        # the transport is connected only after imports are installed.
        density = 1.0
        runOnUIThread = staticmethod(_run_now)
        @staticmethod
        def isDarkColor(color):
            import isolated_graphics
            luminance = (0.2126 * isolated_graphics.Color.red(color)
                         + 0.7152 * isolated_graphics.Color.green(color)
                         + 0.0722 * isolated_graphics.Color.blue(color))
            return luminance < 128
        @staticmethod
        def addToClipboard(text):
            _call("clipboard.write", {"text": str(text)})
        @staticmethod
        def hideKeyboard(view=None):
            return None

    modules["org.telegram.messenger"].AndroidUtilities = AndroidUtilities

    android = types.ModuleType("android_utils")
    android.log = lambda data: _log("[%s] %s" % (_plugin_id, data))
    android.run_on_ui_thread = _run_now
    def safe_call(fn, *args, **kwargs):
        if fn is None:
            return None
        try:
            return fn(*args, **kwargs)
        except Exception:
            import traceback
            _log("callback failed:\n" + traceback.format_exc())
            return None

    android.safe_call = safe_call
    class Runnable:
        def __init__(self, callback):
            self.callback = callback

        def run(self):
            safe_call(self.callback)

    android.R = Runnable
    android.dp = isolated_ui.dp
    android.get_context = isolated_ui.Activity
    def copy_to_clipboard(text):
        _call("clipboard.write", {"text": str(text)})
        _toast("Copied to clipboard")
        return True
    android.copy_to_clipboard = copy_to_clipboard
    class OnClickListener:
        def __init__(self, callback):
            self.callback = callback

        def onClick(self, view=None):
            return safe_call(self.callback, view)

    class OnLongClickListener:
        def __init__(self, callback):
            self.callback = callback

        def onLongClick(self, view=None):
            return bool(safe_call(self.callback, view))

    android.OnClickListener = OnClickListener
    android.OnLongClickListener = OnLongClickListener
    android.__getattr__ = lambda name: _Unsupported("android_utils").__getattr__(name)

    client = types.ModuleType("client_utils")
    def list_dialogs(*args, **kwargs):
        import isolated_tgnet
        return isolated_tgnet.list_dialogs(*args, **kwargs)
    client.list_dialogs = list_dialogs
    def get_public_user(peer_id):
        import isolated_tgnet
        return isolated_tgnet.get_public_user(peer_id)
    def get_public_chat(peer_id):
        import isolated_tgnet
        return isolated_tgnet.get_public_chat(peer_id)
    client.get_public_user = get_public_user
    client.get_public_chat = get_public_chat
    def message_request(operation, peer_id, message_id, text=None):
        import isolated_tgnet
        return isolated_tgnet.message_request(operation, peer_id, message_id, text)
    client.get_message = lambda peer_id, message_id: message_request(
        "messages.get", peer_id, message_id)
    client.edit_message = lambda peer_id, message_id, text: message_request(
        "messages.edit", peer_id, message_id, text)
    client.delete_message = lambda peer_id, message_id: message_request(
        "messages.delete", peer_id, message_id)
    client.send_message = _send_message
    client.send_text = _send_text
    client.run_on_queue = lambda fn, *a, **k: fn()
    class FragmentContext:
        def getParentActivity(self):
            return isolated_ui.Activity()

        def getContext(self):
            return isolated_ui.Activity()

    client.get_last_fragment = FragmentContext
    client.get_current_fragment = FragmentContext
    client.get_selected_account = lambda: 0
    class UserConfigMeta(type):
        @property
        def selectedAccount(cls):
            return int(_call("client.account", {})["account"])

    class UserConfig(metaclass=UserConfigMeta):
        def __init__(self):
            data = _call("client.account", {})
            self.currentAccount = int(data["account"])
            self.clientUserId = int(data["user_id"])

        @classmethod
        def getInstance(cls, account):
            config = cls()
            if isinstance(account, bool) or int(account) != config.currentAccount:
                raise PermissionError("account is unavailable to this plugin")
            return config

        def getClientUserId(self):
            return self.clientUserId

        def isClientActivated(self):
            return bool(self.clientUserId)

    modules["org.telegram.messenger"].UserConfig = UserConfig
    client.get_user_config = lambda account=None: (
        UserConfig() if account is None else UserConfig.getInstance(account))
    client.get_selected_account = lambda: UserConfig.selectedAccount
    client.get_locale_controller = lambda account=None: LocaleController.getInstance()
    class MessagesController(SavedTagsController):
        UPDATE_MASK_ALL = 0x7fffffff
        UPDATE_MASK_EMOJI_STATUS = 1 << 22

        @classmethod
        def getClass(cls):
            from isolated_input_hooks import InputClass
            return InputClass("MessagesController")

        @classmethod
        def getDeclaredMethod(cls, name, *types):
            return cls.getClass().getDeclaredMethod(name, *types)

        getMethod = getDeclaredMethod

        @classmethod
        def getDeclaredMethods(cls):
            return cls.getClass().getDeclaredMethods()

        getMethods = getDeclaredMethods

        @classmethod
        def getInstance(cls, account):
            UserConfig.getInstance(account)
            return cls()

        @staticmethod
        def _snapshot(value):
            if value is None:
                return None
            from types import SimpleNamespace
            return SimpleNamespace(**value)

        def getUser(self, peer_id):
            return self._snapshot(get_public_user(peer_id))

        def getChat(self, peer_id):
            value = get_public_chat(peer_id)
            if value is not None:
                value = dict(value)
                value["title"] = value.get("name", "")
            return self._snapshot(value)

    modules["org.telegram.messenger"].MessagesController = MessagesController

    class NotificationCenter:
        updateInterfaces = 4
        userInfoDidLoad = 16
        dialogsNeedReload = 13
        _instances = {}

        def __init__(self, account=0):
            self.currentAccount = int(account)
            self._observers = {}

        @classmethod
        def getInstance(cls, account=0):
            account = int(account or 0)
            return cls._instances.setdefault(account, cls(account))

        @classmethod
        def getGlobalInstance(cls):
            return cls.getInstance(0)

        def addObserver(self, observer, event):
            observers = self._observers.setdefault(int(event), [])
            if observer not in observers:
                observers.append(observer)

        def removeObserver(self, observer, event):
            event = int(event)
            self._observers[event] = [item for item in self._observers.get(event, [])
                                      if item != observer]

        def postNotificationName(self, event, *args):
            for observer in tuple(self._observers.get(int(event), ())):
                try:
                    method = getattr(observer, "didReceivedNotification", None)
                    if callable(method):
                        method(int(event), self.currentAccount, args)
                    elif callable(observer):
                        observer(int(event), self.currentAccount, *args)
                except Exception as error:
                    _log("notification observer failed: %s" % error)

    class ImageLocation:
        def __init__(self, document=None, thumb=None):
            self.document = document
            self.photoSize = thumb

        @classmethod
        def getForDocument(cls, document, thumb=None):
            return cls(document, thumb) if document is not None else None

    class Browser:
        @staticmethod
        def openUrl(context, url, *args):
            from isolated_uri import Uri
            target = str(url)
            if isinstance(url, Uri):
                target = str(url)
            if target.lower().startswith(("https://", "http://")):
                _call("webview.open", {
                    "url": target, "title": "oxDesktop Plugin Browser"})
            elif target.lower().startswith("tg://"):
                _call("url.open", {"url": target})
            else:
                raise ValueError("Only web and Telegram links can be opened")
            return True

    modules["org.telegram.messenger"].NotificationCenter = NotificationCenter
    modules["org.telegram.messenger"].ImageLocation = ImageLocation
    modules["org.telegram.messenger"].Browser = Browser
    modules["org.telegram.messenger"].MessagesController = MessagesController
    modules["org.telegram.messenger.browser"] = types.ModuleType(
        "org.telegram.messenger.browser")
    modules["org.telegram.messenger.browser"].Browser = Browser
    modules["org.telegram.messenger"].browser = modules["org.telegram.messenger.browser"]

    isolated_ui._JAVA_SHIMS.update({
        "android.widget.Toast": Toast,
        "android.text.SpannableString": isolated_ui.SpannableString,
        "android.content.ClipData": isolated_ui.ClipData,
        "android.graphics.Rect": __import__("isolated_graphics").Rect,
        "android.graphics.Matrix": __import__("isolated_graphics").Matrix,
        "android.graphics.ColorMatrixColorFilter":
            __import__("isolated_graphics").ColorMatrixColorFilter,
        "android.graphics.Canvas": __import__("android_views").Canvas,
        "android.app.Dialog": isolated_ui.Dialog,
        "org.telegram.messenger.NotificationCenter": NotificationCenter,
        "org.telegram.messenger.ImageLocation": ImageLocation,
        "org.telegram.messenger.Browser": Browser,
        "org.telegram.messenger.browser.Browser": Browser,
        "org.telegram.ui.Components.BackupImageView": isolated_ui.BackupImageView,
    })
    client.get_messages_controller = lambda account=None: MessagesController.getInstance(
        UserConfig.selectedAccount if account is None else account)
    client.show_info_bulletin = lambda message, *a, **k: _toast(message)
    client.show_error_bulletin = lambda message, *a, **k: _toast(message)
    client.__getattr__ = lambda name: _Unsupported("client_utils").__getattr__(name)
    return {
        **modules,
        "file_utils": isolated_files.module(_plugin_id, _call),
        "pathlib": isolated_files.pathlib_module(_call),
        "base_plugin": base,
        "ui.bulletin": bulletin,
        "ui.alert": alert,
        "android_utils": android,
        "client_utils": client,
        "sdk_capabilities": _isolated_sdk_capabilities(),
    }


# Event payloads ---------------------------------------------------------------

class _Obj:
    def __init__(self, **values):
        self.__dict__.update(values)

    def __getattr__(self, item):
        return None

    def __repr__(self):
        return "<%s>" % ", ".join("%s=%r" % kv for kv in self.__dict__.items())


def _peer(dialog_id):
    dialog_id = int(dialog_id or 0)
    if dialog_id > 0:
        return _Obj(user_id=dialog_id, chat_id=0, channel_id=0)
    if dialog_id < -1000000000000:
        return _Obj(user_id=0, chat_id=0, channel_id=abs(dialog_id) - 1000000000000)
    return _Obj(user_id=0, chat_id=abs(dialog_id), channel_id=0)


class SendMessageParams:
    def __init__(self, peer=None, message="", reply_to=0):
        self.peer = peer
        self.message = str(message or "")
        self.caption = None
        self.entities = []
        self.replyToMsg = _Obj(id=int(reply_to)) if reply_to else None
        self.replyToTopMsg = None
        self.replyQuote = None
        self.notify = True
        self.scheduleDate = 0
        self.searchLinks = True

    @property
    def text(self):
        return self.message

    @text.setter
    def text(self, value):
        self.message = str(value or "")

    @property
    def dialog_id(self):
        return self.peer

    @property
    def peer_id(self):
        return self.peer


def _message(data):
    dialog_id = int(data.get("dialog_id") or 0)
    sender_id = int(data.get("sender_id") or 0)
    return _Obj(
        id=int(data.get("id") or 0),
        message=str(data.get("text") or ""),
        out=bool(data.get("out")),
        date=int(data.get("date") or 0),
        dialog_id=dialog_id,
        peer_id=_peer(dialog_id),
        from_id=_peer(sender_id) if sender_id else _peer(dialog_id),
    )


# Loading and dispatch -----------------------------------------------------------

def load(path, plugin_id, transport, module_name="oxd_isolated_plugin"):
    """Import the plugin with the shim modules and start it."""
    global _transport, _plugin_id, _instance
    _transport = transport
    _plugin_id = plugin_id
    import os
    import isolated_http_server
    import isolated_requests
    import isolated_dex
    import isolated_graphics

    wheels = os.path.join(os.path.dirname(__file__), "vendor_wheels")
    if os.path.isdir(wheels):
        for name in sorted(os.listdir(wheels)):
            if name.endswith(".whl"):
                sys.path.insert(0, os.path.join(wheels, name))
    isolated_requests.install(_call)
    isolated_http_server.install(_call)
    isolated_ui.configure(_call)
    import base64
    isolated_graphics.configure_bitmap_decoder(
        lambda payload, sample: _call("ui.bitmap.decode", {
            "data": base64.b64encode(payload).decode("ascii"),
            "sample": int(sample),
        }),
        lambda width, height, operations: _call("ui.bitmap.render", {
            "width": int(width), "height": int(height), "operations": operations,
        }))
    isolated_dex.configure(_call)
    for name, module in _make_modules().items():
        sys.modules[name] = module
    # Keep dotted imports and the urllib package attribute consistent.
    import urllib
    urllib.request = sys.modules["urllib.request"]
    import ui  # real package: settings descriptors are pure data
    ui.bulletin = sys.modules["ui.bulletin"]
    ui.alert = sys.modules["ui.alert"]
    parent, _, _ = module_name.rpartition(".")
    if parent:
        importlib.import_module(parent)
    spec = importlib.util.spec_from_file_location(
        module_name, path, loader=importlib.machinery.SourceFileLoader(module_name, path))
    if spec is None or spec.loader is None:
        raise ImportError("cannot load isolated plugin")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    plugin_class = None
    for value in vars(module).values():
        if (isinstance(value, type) and issubclass(value, BasePlugin)
                and value is not BasePlugin):
            plugin_class = value
    if plugin_class is None:
        raise RuntimeError("No BasePlugin subclass found")
    instance = plugin_class()
    instance.id = plugin_id
    _instance = instance
    _hooks["settings"] = type(instance).create_settings is not BasePlugin.create_settings
    if type(instance).on_update_hook is not BasePlugin.on_update_hook:
        _hooks["updates"] = True
    _hooks["update_batches"] = type(instance).on_updates_hook is not BasePlugin.on_updates_hook
    _hooks["pre_request"] = type(instance).pre_request_hook is not BasePlugin.pre_request_hook
    _hooks["post_request"] = type(instance).post_request_hook is not BasePlugin.post_request_hook
    instance.on_plugin_load()
    return instance


def unload():
    try:
        if _instance is not None:
            _instance.on_plugin_unload()
    finally:
        try:
            import dex_bridge
            dex_bridge.close_isolated_modules()
        except Exception:
            pass
        _input_hooks.clear()
        _message_hooks.clear()
        _request_hooks.clear()


def hooks():
    message_targets = _message_hooks.advertised()
    return {**_hooks,
            "send": _hooks["send"] or any(x[0] == "SendMessagesHelper" for x in message_targets),
            "updates": _hooks["updates"] or ["MessagesController", "processNewMessages"] in message_targets,
            "tags": ["MessagesController", "renameSavedReactionTag"] in message_targets,
            "tag_names": ["MessagesController", "getSavedTagName"] in message_targets,
            "input": _input_hooks.advertised(),
            "requests": [[name, match, priority]
                         for name, (match, priority) in _request_hooks.items()]}


def _saved_tag_name(data):
    from saved_tags import ReactionsLayoutInBubble

    reaction = (ReactionsLayoutInBubble.VisibleReaction.fromCustomEmoji(int(data["value"]))
                if data["kind"] == "custom"
                else ReactionsLayoutInBubble.VisibleReaction.fromEmojicon(data["value"]))

    return _message_hooks.invoke(
        "MessagesController", "getSavedTagName", [reaction], 0,
        lambda value: data.get("title", ""))


def _saved_tag_rename(data):
    from saved_tags import ReactionsLayoutInBubble

    reaction = (ReactionsLayoutInBubble.VisibleReaction.fromCustomEmoji(int(data["value"]))
                if data["kind"] == "custom"
                else ReactionsLayoutInBubble.VisibleReaction.fromEmojicon(data["value"]))

    def original(value, title):
        key = reaction_key(value)
        return {"kind": key[0], "value": key[1], "title": str(title or "")} if key else None

    return _message_hooks.invoke(
        "MessagesController", "renameSavedReactionTag", [reaction, data["title"]], 0, original)


def _strategy(result):
    return getattr(result, "strategy", HookStrategy.DEFAULT) if result is not None else None


def _on_send(data):
    if not hooks()["send"]:
        return {"strategy": "default"}
    params = SendMessageParams(
        data.get("peer"), data.get("text", ""), data.get("reply_to", 0))
    before = params.message
    result = None
    if _hooks["send"]:
        try:
            result = _instance.on_send_message_hook(int(data.get("account") or 0), params)
        except TypeError:
            result = _instance.on_send_message_hook(params)
    strategy = _strategy(result)
    if getattr(result, "params", None) is not None:
        params = result.params
    if strategy == HookStrategy.CANCEL:
        return {"strategy": "cancel"}
    param = _message_hooks.send(params, int(data.get("account") or 0))
    if param is not None:
        if param.returnEarly:
            return {"strategy": "cancel"}
        if param.args and isinstance(param.args[0], SendMessageParams):
            params = param.args[0]
    text = str(getattr(params, "message", None) or getattr(params, "caption", None) or "")
    if strategy in (HookStrategy.MODIFY, HookStrategy.MODIFY_FINAL) or text != before:
        return {"strategy": "modify", "text": text[:4096]}
    return {"strategy": "default"}


def _on_update(data):
    name = str(data.get("name") or "")
    message = data.get("message")
    if not isinstance(message, dict):
        return None
    account = int(data.get("account") or 0)
    value = _message(message)
    _message_hooks.incoming(value, account)
    if _hooks["updates"]:
        update = _Obj(message=value, pts=0, pts_count=0)
        _invoke_legacy(_instance.on_update_hook, (name, account, update))
    return None


def _settings_page(page):
    import ui.settings as settings
    key = settings.page_key(_plugin_id, page)
    if not page:
        settings.unregister_pages(_plugin_id)
        items = _instance.create_settings() or []
    else:
        parent, _, index = page.rpartition("/")
        parent_key = settings.page_key(_plugin_id, parent)
        if parent_key not in settings._registered:
            _settings_page(parent)
        item = settings.find_item(parent_key, int(index))
        create = getattr(item, "create_sub_fragment", None)
        items = (create() or []) if callable(create) else []
    flat = settings.register_items(key, items)
    rows = []
    for index, item in enumerate(flat):
        try:
            row = settings.describe(item, index)
        except Exception as error:
            row = {"index": index, "kind": "unsupported",
                   "api": type(item).__name__, "text": str(error)[:120]}
        if row is None:
            continue
        row = settings.json_safe(row)
        if row.get("kind") == "selector":
            row["selector_values"] = [
                settings.selector_stored_value(item, i)
                for i in range(len(row.get("items") or []))]
        rows.append(row)
    return rows


def _on_setting_changed(data):
    import ui.settings as settings
    page = str(data.get("page") or "")
    item = settings.find_item(settings.page_key(_plugin_id, page), int(data.get("index", -1)))
    if item is None:
        return False
    value = data.get("value")
    if type(item).__name__.lower() == "selector":
        value = settings.selector_stored_value(item, value)
    key = getattr(item, "key", None)
    if key:
        _instance.set_setting(key, value)
    callback = getattr(item, "on_change", None)
    if callable(callback):
        callback(value)
    return True


def _on_setting_click(data):
    import ui.settings as settings
    page = str(data.get("page") or "")
    index = int(data.get("index", -1))
    item = settings.find_item(settings.page_key(_plugin_id, page), index)
    if item is None:
        return False
    if data.get("long"):
        callback = getattr(item, "on_long_click", None)
    else:
        callback = getattr(item, "on_click", None)
        if callback is None and callable(getattr(item, "create_sub_fragment", None)):
            return {"page": "%s/%d" % (page, index)}
    if not callable(callback):
        return False
    view = _Obj()
    try:
        callback(view)
    except TypeError:
        callback()
    return True


def _invoke_legacy(callback, args):
    import inspect
    # Select a legacy signature before invoking the callback, so an exception
    # raised by the callback never causes it to run twice.
    signature = inspect.signature(callback)
    for candidate in (args, args[1:], args[2:]):
        try:
            signature.bind(*candidate)
        except TypeError:
            continue
        callback(*candidate)
        return
    raise TypeError("Unsupported hook signature")


def _observe_updates(data):
    _invoke_legacy(_instance.on_updates_hook, (
        str(data.get("name") or ""), int(data.get("account") or 0), data.get("updates")))


def handle(name, data):
    data = data if isinstance(data, dict) else {}
    if name == "saved_tag_name":
        return _saved_tag_name(data)
    if name == "saved_tag_rename":
        return _saved_tag_rename(data)
    if name == "menu_click":
        return isolated_ui.menu_click(data)
    if name == "ui_event":
        return isolated_ui.handle(data)
    if name == "input_hook":
        return _input_hooks.handle(data)
    if name == "send_message":
        return _on_send(data)
    if name == "update":
        return _on_update(data)
    if name == "updates":
        if _hooks["update_batches"]:
            _observe_updates(data)
        return None
    if name == "pre_request":
        if _hooks["pre_request"]:
            _instance.pre_request_hook(str(data.get("name") or ""),
                                       int(data.get("account") or 0),
                                       data.get("request"))
        return None
    if name == "post_request":
        if _hooks["post_request"]:
            _instance.post_request_hook(str(data.get("name") or ""),
                                        int(data.get("account") or 0),
                                        data.get("response"), data.get("error"))
        return None
    if name == "app_event" and data.get("event") == "oxdesktop_language_changed":
        isolated_input_hooks.set_language(data.get("language"))
        return None
    if name == "app_event":
        _instance.on_app_event(str(data.get("event") or ""))
        return None
    if name == "settings":
        return _settings_page(str(data.get("page") or ""))
    if name == "setting_changed":
        return _on_setting_changed(data)
    if name == "setting_click":
        return _on_setting_click(data)
    raise ValueError("unknown event")
