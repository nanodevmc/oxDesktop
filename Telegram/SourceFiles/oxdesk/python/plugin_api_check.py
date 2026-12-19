import ast
import importlib.util
import inspect
import zipfile


_PREFIXES = ("android.", "androidx.", "java.", "javax.", "org.telegram.",
             "org.oxdesktop.", "com.exteragram.")
_REFLECTION = frozenset((
    "_class", "getClass", "getName", "getSimpleName", "getCanonicalName",
    "getDeclaredMethod", "getMethod", "getDeclaredField", "getField",
    "getDeclaredMethods", "getMethods", "getDeclaredFields", "getFields",
    "getSuperclass", "getInterfaces", "getDeclaredConstructors", "getConstructors",
    "getDeclaredConstructor", "getConstructor", "isInterface", "isAssignableFrom",
    "getModifiers", "getDeclaredClasses", "getEnclosingClass",
))
_MAX_SOURCE = 2 * 1024 * 1024


def _class_name(name):
    return bool(name and name.startswith(_PREFIXES)
                and name.rsplit(".", 1)[-1][:1].isupper())


def _implemented(name, member):
    import android_api
    import oxd_java
    if (android_api.resolve(name + "." + member)
            or android_api.member(name, member) is not android_api._SENTINEL):
        return True
    cls = oxd_java.lookup(name)
    if cls is None:
        return False
    try:
        value = inspect.getattr_static(cls, member)
    except AttributeError:
        return False
    if isinstance(value, (staticmethod, classmethod)):
        value = value.__func__
    return not getattr(value, "_oxd_default", False)


def analyze(source, implemented=_implemented):
    if isinstance(source, bytes):
        source = importlib.util.decode_source(source)
    if len(source) > _MAX_SOURCE:
        return []
    tree = ast.parse(source)
    names = {}

    def value(node):
        if isinstance(node, ast.Name):
            return names.get(node.id, "")
        if isinstance(node, ast.Attribute):
            base = value(node.value)
            return base + "." + node.attr if base else ""
        if isinstance(node, ast.Call):
            func = value(node.func)
            if func.rsplit(".", 1)[-1] in ("find_class", "jclass") and node.args:
                return literal(node.args[0])
            if isinstance(node.func, ast.Attribute) and node.func.attr == "getInstance":
                base = value(node.func.value)
                return base if _class_name(base) else ""
        return ""

    def literal(node):
        return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""

    missing = {}
    def check(name, member):
        if (_class_name(name) and member and not member.startswith("__")
                and member not in _REFLECTION):
            key = name + "." + member
            if key not in missing:
                missing[key] = not implemented(name, member)

    class Visitor(ast.NodeVisitor):
        def visit_Import(self, node):
            for alias in node.names:
                if alias.name.startswith(_PREFIXES) or alias.name in ("hook_utils", "java"):
                    names[alias.asname or alias.name.split(".")[0]] = (
                        alias.name if alias.asname else alias.name.split(".")[0])

        def visit_ImportFrom(self, node):
            if node.module and (node.module.startswith(_PREFIXES)
                                or node.module in ("java", "android", "hook_utils")):
                for alias in node.names:
                    names[alias.asname or alias.name] = node.module + "." + alias.name

        def visit_Assign(self, node):
            self.generic_visit(node)
            source_value = value(node.value)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    if source_value:
                        names[target.id] = source_value
                    else:
                        names.pop(target.id, None)

        def visit_AnnAssign(self, node):
            self.generic_visit(node)
            if isinstance(node.target, ast.Name) and node.value is not None:
                names[node.target.id] = value(node.value)

        def visit_FunctionDef(self, node):
            previous = names.copy()
            for arg in (node.args.posonlyargs + node.args.args + node.args.kwonlyargs):
                names.pop(arg.arg, None)
            self.generic_visit(node)
            names.clear()
            names.update(previous)

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_ClassDef(self, node):
            previous = names.copy()
            self.generic_visit(node)
            names.clear()
            names.update(previous)

        def visit_Call(self, node):
            if (isinstance(node.func, ast.Name) and node.func.id == "getattr"
                    and len(node.args) >= 2):
                check(value(node.args[0]), literal(node.args[1]))
            elif isinstance(node.func, ast.Attribute):
                method = node.func.attr
                check(value(node.func.value), method)
                if method in ("getDeclaredMethod", "getMethod") and node.args:
                    check(value(node.func.value), literal(node.args[0]))
                elif method in ("hook_all_methods", "hook_method") and len(node.args) >= 2:
                    check(value(node.args[0]), literal(node.args[1]))
                    target = node.args[0]
                    if isinstance(target, ast.Attribute):
                        check(value(target.value), target.attr)
            self.generic_visit(node)

    Visitor().visit(tree)
    return [name for name, absent in missing.items() if absent][:64]


def check_file(path, meta):
    try:
        if meta.get("format") == "elyx":
            main = ((meta.get("elyx") or {}).get("layout") or {}).get("main")
            if not main:
                return []
            with zipfile.ZipFile(path) as archive:
                entry = archive.getinfo(main)
                if entry.file_size > _MAX_SOURCE:
                    return []
                source = archive.read(entry)
        else:
            with open(path, "rb") as source_file:
                source = source_file.read(_MAX_SOURCE + 1)
        return analyze(source)
    except (OSError, ValueError, SyntaxError, UnicodeError, LookupError, ImportError,
            AttributeError, TypeError,
            RecursionError, zipfile.BadZipFile):
        return []
