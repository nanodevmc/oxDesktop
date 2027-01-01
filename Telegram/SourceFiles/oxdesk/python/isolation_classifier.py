"""Check whether a plugin fits the restricted worker API.

Unknown APIs are rejected. Compatibility analysis is not the security
boundary; the worker's operating-system restrictions provide containment.
"""

import ast
import io
import importlib.util
import os
import re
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
    "sys", "io", "ast", "platform", "errno", "stat", "shutil",
    "argparse", "xml", "xml.sax", "xml.sax.saxutils", "queue", "gzip", "zipfile", "lzma",
    "requests", "requests.adapters", "requests.exceptions", "bs4",
))

_SDK = frozenset(("base_plugin", "ui", "ui.settings", "ui.bulletin", "ui.alert",
                  "saved_tags", "file_utils", "sdk_capabilities", "markdown_utils"))

_MODULE_ATTRS = {
    "urllib.request": frozenset(("urlopen", "Request", "quote")),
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
    "java.lang": frozenset(("Class", "String", "Boolean", "Integer", "Long", "Float", "System", "Runnable")),
    "java.lang.reflect": frozenset(("AccessibleObject", "Constructor", "Field", "Method", "Modifier")),
    "java.util": frozenset(("Locale", "ArrayList", "HashMap")),
    "java.io": frozenset(("ByteArrayOutputStream",)),
    "gc": frozenset(("collect",)),
    "android.view": frozenset(("View", "ViewGroup", "Gravity", "MotionEvent", "TextureView",
                                "ViewPropertyAnimator")),
    "android.animation": frozenset(("Animator", "AnimatorListenerAdapter", "AnimatorSet",
                                    "ArgbEvaluator", "FloatEvaluator", "IntEvaluator",
                                    "ObjectAnimator", "TimeInterpolator", "ValueAnimator")),
    "android.view.animation": frozenset(("AccelerateDecelerateInterpolator",
        "AccelerateInterpolator", "AnticipateInterpolator", "AnticipateOvershootInterpolator",
        "BaseInterpolator", "BounceInterpolator", "CycleInterpolator", "DecelerateInterpolator",
        "Interpolator", "LinearInterpolator", "OvershootInterpolator", "PathInterpolator")),
    "androidx.dynamicanimation.animation": frozenset(("DynamicAnimation", "FloatPropertyCompat",
        "FloatValueHolder", "FlingAnimation", "SpringAnimation", "SpringForce")),
    "androidx.interpolator.view.animation": frozenset(("FastOutLinearInInterpolator",
        "FastOutSlowInInterpolator", "LinearOutSlowInInterpolator")),
    "androidx.core.view.animation": frozenset(("PathInterpolatorCompat",)),
    "android.widget": frozenset(("TextView", "EditText", "LinearLayout", "FrameLayout",
                                  "ScrollView", "HorizontalScrollView", "ImageView",
                                  "SeekBar", "ProgressBar", "Toast")),
    "android.graphics.drawable": frozenset(("Drawable", "ColorDrawable", "GradientDrawable",
                                           "ShapeDrawable", "LayerDrawable", "ClipDrawable")),
    "android.graphics.drawable.shapes": frozenset(("RectShape", "RoundRectShape", "PathShape")),
    "android.graphics": frozenset(("Typeface", "Color", "Rect", "RectF", "Path", "Paint",
                                   "PorterDuff", "PorterDuffColorFilter", "Shader",
                                   "LinearGradient", "RadialGradient", "Bitmap", "BitmapFactory",
                                   "BitmapShader", "Canvas", "Matrix", "ColorMatrixColorFilter")),
    "android.util": frozenset(("TypedValue", "Log")),
    "android.os": frozenset(("SystemClock", "Process", "Environment")),
    "android.text": frozenset(("TextWatcher", "InputFilter", "TextUtils", "InputType",
                                "SpannableString")),
    "android.content.pm": frozenset(("ActivityInfo",)),
    "android.view.inputmethod": frozenset(("EditorInfo",)),
    "android.content": frozenset(("DialogInterface", "Context", "Intent", "ClipData")),
    "android.net": frozenset(("Uri",)),
    "dalvik.system": frozenset(("DexClassLoader", "InMemoryDexClassLoader", "PathClassLoader")),
    "java.nio": frozenset(("ByteBuffer",)),
    "android.app": frozenset(("AlertDialog", "Activity", "Dialog")),
    "android.webkit": frozenset(("CookieManager", "ValueCallback", "WebChromeClient",
                                  "WebView", "WebViewClient")),
    "androidx.core.graphics": frozenset(("ColorUtils",)),
    "typing_extensions": frozenset(("Any",)),
    "fcntl": frozenset(("flock", "LOCK_SH", "LOCK_EX", "LOCK_NB", "LOCK_UN")),
    "org.telegram.ui.ActionBar": frozenset(("AlertDialog", "Theme", "BottomSheet")),
    "hook_utils": frozenset(("find_class", "get_private_field", "set_private_field",
                              "get_static_private_field", "set_static_private_field", "set_field")),
    "org.telegram.ui": frozenset(("ChatActivity", "LaunchActivity", "AspectRatioFrameLayout")),
    "org.telegram.messenger": frozenset(("SendMessagesHelper", "MessagesController", "UserObject", "ApplicationLoader", "UserConfig", "AndroidUtilities", "LocaleController", "NotificationCenter", "ImageLocation", "Browser", "R")),
    "org.telegram.messenger.browser": frozenset(("Browser",)),
    "org.telegram.tgnet": frozenset(("TLRPC", "ConnectionsManager", "RequestDelegate", "SerializedData")),
    "org.telegram.ui.Components": frozenset((
        "ChatActivityEnterView", "EditTextBoldCursor", "EditTextEmoji",
        "PhotoViewerCaptionEnterView", "BackupImageView", "BottomSheet", "LayoutHelper", "ScaleStateListAnimator",
        "SeekBarView", "VideoPlayer",
    )),
    "android_utils": frozenset(("log", "run_on_ui_thread", "safe_call", "R", "dp", "get_context",
                                "OnClickListener", "OnLongClickListener", "copy_to_clipboard")),
    "client_utils": frozenset((
        "send_message", "send_text", "run_on_queue", "get_selected_account", "get_user_config",
        "get_last_fragment", "get_current_fragment",
        "show_info_bulletin", "show_error_bulletin", "list_dialogs",
        "get_public_user", "get_public_chat",
        "get_message", "edit_message", "delete_message", "get_messages_controller", "get_locale_controller",
    )),
}

# Calls or names that need the Java bridge, client internals or hooks the
# worker cannot broker.
_FORBIDDEN_NAMES = frozenset((
    "hook_all_constructors",
    "__import__",
    "get_account_instance",
    "get_send_messages_helper", "get_notification_center",
))

_FORBIDDEN_METHODS = frozenset()
_HOOK_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,127}\Z")

MAX_SOURCE = 4 * 1024 * 1024
MAX_ARCHIVE = 16 * 1024 * 1024


def _module_allowed(name, extra=()):
    return (name in _STDLIB or name in _SDK or name in _MODULE_ATTRS
            or name.partition(".")[0] in extra)


def _dependency_modules(requirements):
    from package_names import imports_for_distribution
    from requirements_installer import _requirements_sequence, _requirement_details
    modules = set()
    for spec in _requirements_sequence(requirements):
        name, _, _, _ = _requirement_details(spec)
        if name:
            modules.update(module for module in imports_for_distribution(name)
                           if module.isidentifier())
    return modules


def check(source, meta=None, *, local_modules=(), require_plugin=True):
    """Return (compatible, reasons) for a plugin's source text."""
    meta = meta or {}
    reasons = []
    extra = set(local_modules) | _dependency_modules(meta.get("requirements"))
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
    android_utilities = set()
    system_clocks = set()
    java_systems = set()
    locale_classes = {"LocaleController"}
    locale_factories = {"get_locale_controller"}
    locale_instances = set()
    controller_classes = {"MessagesController"}
    controllers = set()
    controller_factories = {"get_messages_controller"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "java.lang":
            java_systems.update(alias.asname or alias.name for alias in node.names
                                if alias.name == "System")
        if isinstance(node, ast.ImportFrom) and node.module == "android.os":
            system_clocks.update(alias.asname or alias.name for alias in node.names
                                 if alias.name == "SystemClock")
        if isinstance(node, ast.ImportFrom) and node.module == "client_utils":
            locale_factories.update(alias.asname or alias.name for alias in node.names
                                    if alias.name == "get_locale_controller")
            controller_factories.update(alias.asname or alias.name for alias in node.names
                                        if alias.name == "get_messages_controller")
        if isinstance(node, ast.ImportFrom) and node.module == "org.telegram.messenger":
            locale_classes.update(alias.asname or alias.name for alias in node.names
                                  if alias.name == "LocaleController")
            controller_classes.update(alias.asname or alias.name for alias in node.names
                                      if alias.name == "MessagesController")
            android_utilities.update(alias.asname or alias.name for alias in node.names
                                     if alias.name == "AndroidUtilities")
        if isinstance(node, ast.ImportFrom) and node.module == "java":
            class_loaders.update(alias.asname or alias.name for alias in node.names
                                 if alias.name == "jclass")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            if isinstance(value, ast.Call):
                func = value.func
                direct = isinstance(func, ast.Name) and func.id in controller_factories
                class_factory = (isinstance(func, ast.Attribute) and func.attr == "getInstance"
                                 and isinstance(func.value, ast.Name)
                                 and func.value.id in controller_classes)
                locale_direct = isinstance(func, ast.Name) and func.id in locale_factories
                locale_class_factory = (isinstance(func, ast.Attribute) and func.attr == "getInstance"
                                        and isinstance(func.value, ast.Name)
                                        and func.value.id in locale_classes)
                if locale_direct or locale_class_factory:
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    locale_instances.update(target.id for target in targets if isinstance(target, ast.Name))
                if direct or class_factory:
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    controllers.update(target.id for target in targets if isinstance(target, ast.Name))
    has_plugin_class = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if not _module_allowed(alias.name, extra):
                    reasons.append("import " + alias.name)
                elif alias.name in _MODULE_ATTRS:
                    imported[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                if not local_modules:
                    reasons.append("import from " + ("." * node.level) + module)
                continue
            if not _module_allowed(module, extra):
                reasons.append("import from " + module)
                continue
            allowed = _MODULE_ATTRS.get(module)
            for alias in node.names:
                if alias.name == "*":
                    if allowed is not None:
                        reasons.append("from %s import *" % module)
                elif allowed is not None and alias.name not in allowed:
                    reasons.append("%s.%s" % (module, alias.name))
        elif isinstance(node, ast.Attribute):
            if (isinstance(node.value, ast.Name) and node.value.id in java_systems
                    and node.attr not in ("identityHashCode", "currentTimeMillis", "nanoTime")):
                reasons.append("java.lang.System." + node.attr)
            if (isinstance(node.value, ast.Attribute)
                    and isinstance(node.value.value, ast.Name)
                    and node.value.value.id == "urllib"
                    and node.value.attr == "request"
                    and node.attr not in _MODULE_ATTRS["urllib.request"]):
                reasons.append("urllib.request." + node.attr)
            locale_methods = ("getInstance", "getCurrentLocale", "getLanguageOverride")
            if (isinstance(node.value, ast.Name)
                    and node.value.id in locale_classes | locale_instances
                    and node.attr not in locale_methods):
                reasons.append("LocaleController." + node.attr)
            if isinstance(node.value, ast.Call):
                func = node.value.func
                locale_direct = isinstance(func, ast.Name) and func.id in locale_factories
                locale_factory = (isinstance(func, ast.Attribute) and func.attr == "getInstance"
                                  and isinstance(func.value, ast.Name)
                                  and func.value.id in locale_classes)
                if (locale_direct or locale_factory) and node.attr not in locale_methods:
                    reasons.append("LocaleController." + node.attr)
            if (isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Attribute)
                    and node.value.func.attr == "getInstance"
                    and isinstance(node.value.func.value, ast.Name)
                    and node.value.func.value.id in controller_classes
                    and node.attr not in ("getUser", "getChat", "loadFullUser", "getSavedTagName", "renameSavedReactionTag",
                                          "getClass", "getDeclaredMethod", "getMethod",
                                          "getDeclaredMethods", "getMethods")):
                reasons.append("MessagesController." + node.attr)
            if (isinstance(node.value, ast.Call)
                    and isinstance(node.value.func, ast.Name)
                    and node.value.func.id in controller_factories
                    and node.attr not in ("getUser", "getChat", "loadFullUser", "getSavedTagName", "renameSavedReactionTag",
                                          "getClass", "getDeclaredMethod", "getMethod",
                                          "getDeclaredMethods", "getMethods")):
                reasons.append("MessagesController." + node.attr)
            if (isinstance(node.value, ast.Name) and node.value.id in controllers
                    and node.attr not in ("getUser", "getChat", "loadFullUser", "getSavedTagName", "renameSavedReactionTag",
                                          "getClass", "getDeclaredMethod", "getMethod",
                                          "getDeclaredMethods", "getMethods")):
                reasons.append("MessagesController." + node.attr)
            if (isinstance(node.value, ast.Name)
                    and node.value.id in system_clocks
                    and node.attr not in ("elapsedRealtime", "uptimeMillis")):
                reasons.append("SystemClock." + node.attr)
            if (isinstance(node.value, ast.Name)
                    and node.value.id in android_utilities
                    and node.attr not in ("dp", "density", "runOnUIThread", "isDarkColor",
                                          "addToClipboard", "hideKeyboard")):
                reasons.append("AndroidUtilities." + node.attr)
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
            # Every worker class lookup ends in the worker's shim registry;
            # it never opens a JVM class loader or host process class space.
            if name == "add_hook":
                literal = (node.args and isinstance(node.args[0], ast.Constant)
                           and isinstance(node.args[0].value, str))
                if not literal or not _HOOK_NAME.fullmatch(node.args[0].value):
                    reasons.append("request hook")
            elif isinstance(func, ast.Name) and name in ("eval", "exec", "compile"):
                # Dynamic code may use APIs outside the worker subset.
                reasons.append(name)
            elif name in class_loaders and (
                    not node.args or not isinstance(node.args[0], ast.Constant)
                    or not isinstance(node.args[0].value, str)):
                reasons.append("dynamic class lookup")
        elif isinstance(node, (ast.AsyncFunctionDef, ast.Await)):
            reasons.append("async code")
    if require_plugin and not has_plugin_class:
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

# The no-worker fast path is deliberately much narrower than worker
# compatibility. It is only for explicitly trusted, standalone plugins that
# use the small public SDK surface and have no detected capabilities.
_IN_PROCESS_MODULES = frozenset((
    "base_plugin", "ui", "ui.settings", "ui.bulletin", "ui.alert",
    "markdown_utils", "math", "re", "json", "datetime", "collections",
    "collections.abc", "itertools", "functools", "operator", "typing",
    "dataclasses", "enum", "string", "textwrap", "unicodedata", "decimal",
    "fractions", "statistics", "bisect", "heapq", "copy",
))
_IN_PROCESS_FORBIDDEN_NAMES = frozenset((
    "__import__", "eval", "exec", "compile", "open", "getattr", "setattr",
    "delattr", "globals", "locals", "vars", "dir", "breakpoint", "help",
    "memoryview",
))
_IN_PROCESS_METADATA_NAMES = frozenset((
    "__id__", "__name__", "__version__", "__author__", "__description__",
    "__permissions__",
))
_IN_PROCESS_FORBIDDEN_DUNDERS = frozenset((
    "__getattr__", "__getattribute__", "__setattr__", "__delattr__", "__new__",
    "__reduce__", "__reduce_ex__", "__subclasshook__", "__mro_entries__",
))
_IN_PROCESS_FORBIDDEN_METHODS = frozenset((
    "hook_method", "hook_all_methods", "hook_all_constructors", "add_hook",
    "add_request_hook", "send_request", "send_message", "send_text",
    "send_photo", "send_video", "send_document", "send_audio", "edit_message",
    "delete_message", "get_user_config", "get_messages_controller",
))


def simple_in_process(source, meta=None):
    """Whether source fits the tiny, explicitly trusted in-process fast path.

    This is a conservative routing hint, not a security proof. Callers must
    still require explicit source trust and a clean capability/security scan.
    """
    meta = meta or {}
    if meta.get("requirements") or meta.get("is_archive") or meta.get("format") == "elyx":
        return False
    if isinstance(source, bytes):
        try:
            source = importlib.util.decode_source(source)
        except (SyntaxError, UnicodeError, LookupError):
            return False
    if not isinstance(source, str) or len(source) > MAX_SOURCE:
        return False
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return False
    if not check(source, meta)[0]:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name not in _IN_PROCESS_MODULES for alias in node.names):
                return False
        elif isinstance(node, ast.ImportFrom):
            if (node.level or node.module not in _IN_PROCESS_MODULES
                    or any(alias.name == "*" for alias in node.names)):
                return False
        elif isinstance(node, ast.Name):
            if (node.id in _IN_PROCESS_FORBIDDEN_NAMES
                    or (node.id.startswith("_")
                        and node.id not in _IN_PROCESS_METADATA_NAMES)):
                return False
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_") or node.attr in _IN_PROCESS_FORBIDDEN_METHODS:
                return False
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name in _IN_PROCESS_FORBIDDEN_DUNDERS:
                return False
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else (
                func.attr if isinstance(func, ast.Attribute) else "")
            if name in _IN_PROCESS_FORBIDDEN_NAMES | _IN_PROCESS_FORBIDDEN_METHODS:
                return False
    return True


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
        elif reason == "dynamic class lookup":
            flags.add("dynamic")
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
    """Return the entry source after validating the complete archive."""
    from isolated_plugin_bundle import archive_files
    entry, files = archive_files(snapshot, layout)
    return files[entry]


def check_archive(snapshot, layout, meta):
    from isolated_plugin_bundle import archive_files
    entry, files = archive_files(snapshot, layout)
    modules = set()
    for name in files:
        if name.endswith(".py"):
            parts = name.split("/")
            modules.add(parts[0].removesuffix(".py"))
            modules.add(parts[-1][:-3])
    reasons = []
    for name, source in files.items():
        if name.lower().endswith(".py"):
            _, issues = check(source, meta, local_modules=modules,
                              require_plugin=(name == entry))
            reasons.extend(issues)
    return not reasons, list(dict.fromkeys(reasons))[:64]


def check_file(path, meta=None):
    meta = meta or {}
    archive = meta.get("format") == "elyx" or meta.get("is_archive")
    try:
        with open(path, "rb") as handle:
            source = handle.read((MAX_ARCHIVE if archive else MAX_SOURCE) + 1)
        if archive:
            return check_archive(source, (meta.get("elyx") or {}).get("layout"), meta)
    except OSError:
        return False, ["source cannot be read"]
    except ValueError as error:
        return False, [str(error)]
    return check(source, meta)
