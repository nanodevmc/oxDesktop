"""Decide whether an ordinary plugin can run in the isolated worker.

The worker serves only the API subset in isolated_compat.py. A plugin is
isolated automatically when static analysis finds nothing outside that
subset; otherwise it keeps running in-process and the UI marks it as not
isolated, listing why. The check is conservative: anything unknown (an
import, an attribute of a client module, a request hook) keeps the plugin
in-process rather than isolating a plugin that would then break.

This is a compatibility check, not a security decision: code in the worker
is contained by the OS policy whatever it does.
"""

import ast
import io
import importlib.util
import os
import zipfile


# Pure standard-library modules that need no client or OS access beyond what
# the worker already denies.
_STDLIB = frozenset((
    "re", "json", "math", "cmath", "random", "time", "datetime", "calendar",
    "string", "textwrap", "unicodedata", "collections", "collections.abc",
    "itertools", "functools", "operator", "typing", "dataclasses", "enum",
    "html", "html.parser", "urllib.parse", "base64", "binascii", "hashlib",
    "hmac", "uuid", "copy", "decimal", "fractions", "statistics", "bisect",
    "heapq", "struct", "zlib", "difflib", "secrets", "traceback", "abc",
    "contextlib", "types", "warnings", "inspect", "locale", "pprint",
    "threading", "concurrent.futures", "pathlib", "weakref", "os", "__future__",
    "requests", "requests.adapters", "requests.exceptions", "bs4",
))

_SDK = frozenset(("base_plugin", "ui", "ui.settings", "ui.bulletin", "ui.alert",
                  "saved_tags", "file_utils", "sdk_capabilities"))

_MODULE_ATTRS = {
    "http": frozenset(("server",)),
    "http.server": frozenset(("HTTPServer", "ThreadingHTTPServer", "BaseHTTPRequestHandler",
                               "SimpleHTTPRequestHandler", "CGIHTTPRequestHandler", "HTTPStatus")),
    "file_utils": frozenset((
        "get_plugins_dir", "get_plugin_dir", "get_plugin_cache_dir", "get_cache_dir",
        "get_files_dir", "get_images_dir", "get_videos_dir", "get_audios_dir",
        "get_documents_dir", "ensure_dir_exists", "list_dir", "read_file", "read_file_bytes",
        "write_file", "write_file_bytes", "delete_file",
    )),
    "java": frozenset(("jclass", "dynamic_proxy", "jarray", "cast", "jint", "jlong",
                       "jbyte", "jfloat", "jdouble", "jboolean")),
    "java.lang": frozenset(("Class", "Boolean", "Integer", "Long", "Float")),
    "java.util": frozenset(("Locale",)),
    "gc": frozenset(("collect",)),
    "android.view": frozenset(("View", "ViewGroup", "Gravity")),
    "android.widget": frozenset(("TextView", "EditText", "LinearLayout", "FrameLayout", "ScrollView")),
    "android.graphics.drawable": frozenset(("ColorDrawable", "GradientDrawable")),
    "android.graphics": frozenset(("Typeface", "Color", "RectF", "Path", "Paint",
                                   "PorterDuff", "PorterDuffColorFilter", "Shader",
                                   "LinearGradient", "RadialGradient")),
    "android.util": frozenset(("TypedValue",)),
    "android.text": frozenset(("TextWatcher", "InputFilter", "TextUtils")),
    "android.content.pm": frozenset(("ActivityInfo",)),
    "android.view.inputmethod": frozenset(("EditorInfo",)),
    "android.content": frozenset(("DialogInterface", "Context")),
    "android.net": frozenset(("Uri",)),
    "dalvik.system": frozenset(("DexClassLoader", "InMemoryDexClassLoader", "PathClassLoader")),
    "java.nio": frozenset(("ByteBuffer",)),
    "android.app": frozenset(("AlertDialog", "Activity")),
    "android.webkit": frozenset(("CookieManager",)),
    "org.telegram.ui.ActionBar": frozenset(("AlertDialog", "Theme", "BottomSheet")),
    "hook_utils": frozenset(("find_class",)),
    "org.telegram.ui": frozenset(("ChatActivity",)),
    "org.telegram.messenger": frozenset(("SendMessagesHelper", "MessagesController", "UserObject")),
    "org.telegram.tgnet": frozenset(("TLRPC", "ConnectionsManager")),
    "org.telegram.ui.Components": frozenset((
        "ChatActivityEnterView", "EditTextBoldCursor", "EditTextEmoji",
        "PhotoViewerCaptionEnterView", "BottomSheet", "LayoutHelper", "ScaleStateListAnimator",
    )),
    "android_utils": frozenset(("log", "run_on_ui_thread", "safe_call", "R", "dp", "get_context")),
    "client_utils": frozenset((
        "send_message", "send_text", "run_on_queue", "get_selected_account", "get_user_config",
        "get_last_fragment", "get_current_fragment",
        "show_info_bulletin", "show_error_bulletin",
    )),
}

# Calls or names that need the Java bridge, client internals or hooks the
# worker cannot broker.
_FORBIDDEN_NAMES = frozenset((
    "hook_all_constructors",
    "__import__", "send_request", "get_messages_controller",
    "get_account_instance",
    "get_send_messages_helper", "get_notification_center",
))

_FORBIDDEN_METHODS = frozenset((
    "pre_request_hook", "post_request_hook", "on_updates_hook",
))

_UPDATE_HOOKS = frozenset(("updateNewMessage", "TL_updateNewMessage", "on_send_message_hook"))

MAX_SOURCE = 2 * 1024 * 1024
MAX_ARCHIVE = 16 * 1024 * 1024


def _module_allowed(name):
    return name in _STDLIB or name in _SDK or name in _MODULE_ATTRS


def check(source, meta=None):
    """Return (compatible, reasons) for a plugin's source text."""
    meta = meta or {}
    reasons = []
    if meta.get("requirements"):
        reasons.append("external requirements")
    if isinstance(source, bytes):
        try:
            source = importlib.util.decode_source(source)
        except (SyntaxError, UnicodeError, LookupError):
            return False, reasons + ["source encoding is invalid"]
    if len(source) > MAX_SOURCE:
        return False, reasons + ["source is too large"]
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return False, reasons + ["source cannot be parsed"]

    imported = {}  # local alias -> module for client modules
    class_loaders = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "java":
            class_loaders.update(alias.asname or alias.name for alias in node.names
                                 if alias.name == "jclass")
    has_plugin_class = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if not _module_allowed(alias.name):
                    reasons.append("import " + alias.name)
                elif alias.name in _MODULE_ATTRS:
                    imported[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level or not _module_allowed(module):
                reasons.append("import from " + ("." * node.level) + module)
                continue
            allowed = _MODULE_ATTRS.get(module)
            for alias in node.names:
                if alias.name == "*":
                    if allowed is not None:
                        reasons.append("from %s import *" % module)
                elif allowed is not None and alias.name not in allowed:
                    reasons.append("%s.%s" % (module, alias.name))
        elif isinstance(node, ast.Attribute):
            if node.attr in _FORBIDDEN_NAMES:
                reasons.append(node.attr)
            if (isinstance(node.value, ast.Name)
                    and node.value.id in imported
                    and node.attr not in _MODULE_ATTRS[imported[node.value.id]]):
                reasons.append("%s.%s" % (imported[node.value.id], node.attr))
        elif isinstance(node, ast.Name):
            if node.id in _FORBIDDEN_NAMES:
                reasons.append(node.id)
        elif isinstance(node, ast.ClassDef):
            bases = {getattr(base, "id", getattr(base, "attr", "")) for base in node.bases}
            if "BasePlugin" in bases:
                has_plugin_class = True
                for item in node.body:
                    if (isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                            and item.name in _FORBIDDEN_METHODS):
                        reasons.append("method " + item.name)
        elif isinstance(node, ast.Call):
            func = node.func
            name = getattr(func, "attr", getattr(func, "id", ""))
            if (name in class_loaders or name == "jclass") and node.args:
                value = node.args[0]
                if (not isinstance(value, ast.Constant) or not isinstance(value.value, str)):
                    reasons.append("dynamic Java class lookup")
            if name == "add_hook":
                literal = (node.args and isinstance(node.args[0], ast.Constant)
                           and isinstance(node.args[0].value, str))
                if not literal or node.args[0].value not in _UPDATE_HOOKS:
                    reasons.append("request hook")
            elif isinstance(func, ast.Name) and name in ("eval", "exec", "compile"):
                # Dynamic code may use any API; keep it in-process.
                reasons.append(name)
        elif isinstance(node, (ast.AsyncFunctionDef, ast.Await)):
            reasons.append("async code")
    if not has_plugin_class:
        reasons.append("no BasePlugin subclass")
    seen = []
    for reason in reasons:
        if reason not in seen:
            seen.append(reason)
    return not seen, seen[:64]


_ANDROID_PREFIXES = ("android", "androidx", "java", "javax", "dalvik", "kotlin", "com.")
_HOOKS = frozenset(("hook_method", "hook_all_methods", "hook_all_constructors"))
_REQUESTS = frozenset(("send_request", "request hook", "method pre_request_hook",
                       "method post_request_hook", "method on_updates_hook"))
_DYNAMIC = frozenset(("eval", "exec", "compile", "__import__"))
_JAVA_BRIDGE = frozenset(("find_class", "jclass", "dynamic_proxy"))


def _short_list(items, limit=4):
    items = list(dict.fromkeys(items))
    if len(items) <= limit:
        return ", ".join(items)
    return ", ".join(items[:limit]) + " +%d" % (len(items) - limit)


def describe(reasons, tr):
    """Group raw reasons into a few readable lines.

    tr(key, **kwargs) returns the localized template (oxd_i18n.tr).
    """
    android, telegram, modules, internals, other = [], [], [], [], []
    flags = set()
    for reason in reasons:
        module = None
        if reason.startswith("import from "):
            module = reason[len("import from "):]
        elif reason.startswith("import "):
            module = reason[len("import "):]
        if module is not None:
            root = module.lstrip(".")
            if root == "java" or root.startswith(_ANDROID_PREFIXES):
                android.append(root)
            elif root.startswith("org.telegram"):
                telegram.append(root[len("org.telegram."):] or root)
            else:
                modules.append(module)
        elif reason in _HOOKS:
            flags.add("hooks")
        elif reason in _REQUESTS:
            flags.add("requests")
        elif reason in _DYNAMIC:
            flags.add("dynamic")
        elif reason in _JAVA_BRIDGE:
            android.append(reason)
        elif reason == "add_menu_item":
            flags.add("menu")
        elif reason == "async code":
            flags.add("async")
        elif reason.startswith("get_") or "." in reason:
            internals.append(reason)
        else:
            other.append(reason)
    lines = []
    if android:
        lines.append(tr("ox_py_iso_android", items=_short_list(android)))
    if telegram:
        lines.append(tr("ox_py_iso_telegram", items=_short_list(telegram)))
    if "hooks" in flags:
        lines.append(tr("ox_py_iso_hooks"))
    if "requests" in flags:
        lines.append(tr("ox_py_iso_requests"))
    if "menu" in flags:
        lines.append(tr("ox_py_iso_menu"))
    if internals:
        lines.append(tr("ox_py_iso_internals", items=_short_list(internals)))
    if modules:
        lines.append(tr("ox_py_iso_modules", items=_short_list(modules)))
    if "dynamic" in flags:
        lines.append(tr("ox_py_iso_dynamic"))
    if "async" in flags:
        lines.append(tr("ox_py_iso_async"))
    return lines + other[:4]


def archive_source(snapshot, layout):
    """Read a self-contained archive entry without extracting files."""
    if not isinstance(layout, dict) or not layout.get("main") or not layout.get("metainfo"):
        raise ValueError("archive layout is unavailable")
    if len(snapshot) > MAX_ARCHIVE:
        raise ValueError("archive is too large")
    try:
        with zipfile.ZipFile(io.BytesIO(snapshot)) as archive:
            entries = archive.infolist()
            if len(entries) > 4096 or any(entry.flag_bits & 1 for entry in entries):
                raise ValueError("archive entries are unsupported")
            names = [entry.filename for entry in entries if not entry.is_dir()]
            if len(names) != len(set(names)):
                raise ValueError("archive contains duplicate entries")
            allowed = {layout["main"], layout["metainfo"]}
            refmaps = {"refmap.yaml", "refmap.yml", "refmap.json"}
            if any(name not in allowed and os.path.basename(name).lower() not in refmaps
                   for name in names):
                raise ValueError("archive contains additional files")
            entry = archive.getinfo(layout["main"])
            if entry.file_size > MAX_SOURCE:
                raise ValueError("source is too large")
            with archive.open(entry) as source:
                result = source.read(MAX_SOURCE + 1)
            if len(result) > MAX_SOURCE:
                raise ValueError("source is too large")
            return result
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError) as error:
        raise ValueError("archive cannot be read") from error


def check_file(path, meta=None):
    meta = meta or {}
    archive = meta.get("format") == "elyx" or meta.get("is_archive")
    try:
        with open(path, "rb") as handle:
            source = handle.read((MAX_ARCHIVE if archive else MAX_SOURCE) + 1)
        if archive:
            source = archive_source(source, (meta.get("elyx") or {}).get("layout"))
    except OSError:
        return False, ["source cannot be read"]
    except ValueError as error:
        return False, [str(error)]
    return check(source, meta)
