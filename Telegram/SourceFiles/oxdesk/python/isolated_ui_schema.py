"""Bounds and validation for isolated plugin UI descriptions."""

MAX_SHEETS = 4
MAX_NODES = 128
MAX_DEPTH = 8
MAX_TEXT = 4096
MAX_MENUS = 32
THEME_COLORS = frozenset(("windowFg", "windowSubFg", "windowActiveTextFg", "windowBg"))
MENU_TYPES = frozenset((
    "MESSAGE_CONTEXT_MENU", "DRAWER_MENU", "MAIN_MENU",
    "CHAT_ACTION_MENU", "PROFILE_ACTION_MENU",
))
KINDS = frozenset(("view", "linear", "frame", "scroll", "hscroll",
                   "text", "edit", "image", "seek", "progress"))
CONTAINERS = frozenset(("linear", "frame", "scroll"))
PROPERTIES = frozenset((
    "text", "hint", "color", "size", "size_px", "bold", "gravity", "single_line",
    "visibility", "padding", "background", "click", "watch", "orientation", "max_length", "pressed_feedback",
    "ellipsize", "hint_color", "input_type",
    "alpha", "translation_x", "translation_y", "scale_x", "scale_y", "rotation", "touch",
    "resource", "scale_type", "progress", "minimum", "maximum", "indeterminate", "tint",
    "bitmap",
    "opaque",
))


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _identifier(value):
    return _integer(value, 1, 2147483647)


def _edges(value):
    return (isinstance(value, list) and len(value) == 4
            and all(_integer(x, 0, 512) for x in value))


def valid_property(key, value):
    if key in ("text", "hint"):
        return isinstance(value, str) and len(value) <= MAX_TEXT
    if key == "ellipsize":
        return isinstance(value, str) and value in ("", "START", "MIDDLE", "END", "MARQUEE")
    if key == "input_type":
        return _integer(value, 0, 2147483647)
    if key in ("color", "hint_color"):
        return _integer(value, -2147483648, 4294967295)
    if key in ("size", "size_px"):
        return _integer(value, 1, 256)
    if key in ("alpha", "scale_x", "scale_y", "rotation",
               "translation_x", "translation_y"):
        return type(value) in (int, float) and abs(value) <= 100000
    if key in ("progress", "minimum", "maximum"):
        return _integer(value, -1000000, 1000000)
    if key in ("scale_type",):
        return _integer(value, 0, 16)
    if key == "resource":
        return (type(value) is int and 0 <= value <= 2147483647
                or isinstance(value, str) and len(value) <= 256)
    if key == "bitmap":
        return _integer(value, 1, 2147483647)
    if key == "indeterminate":
        return type(value) is bool
    if key == "opaque":
        return type(value) is bool
    if key == "tint":
        return _integer(value, -2147483648, 4294967295)
    if key == "gravity":
        return _integer(value, 0, 16777215)
    if key == "max_length":
        return _integer(value, 0, 2147483647)
    if key in ("bold", "single_line", "click", "watch", "pressed_feedback", "touch"):
        return type(value) is bool
    if key == "visibility":
        return type(value) is int and value in (0, 4, 8)
    if key == "orientation":
        return type(value) is int and value in (0, 1)
    if key == "padding":
        return _edges(value)
    if key == "background":
        if value is None:
            return True
        if not isinstance(value, dict) or set(value) - {"color", "radius"}:
            return False
        return (("color" not in value or valid_property("color", value["color"]))
                and ("radius" not in value or _integer(value["radius"], 0, 256)))
    return False


def _params(value):
    if not isinstance(value, dict) or set(value) - {"w", "h", "gravity", "margins", "weight"}:
        return False
    return (all(_integer(value[key], -2, 4096) for key in ("w", "h") if key in value)
            and ("weight" not in value or (type(value["weight"]) in (int, float)
                                          and 0 <= value["weight"] <= 100))
            and ("gravity" not in value or valid_property("gravity", value["gravity"]))
            and ("margins" not in value or _edges(value["margins"])))


def valid_tree(root):
    seen = set()

    def visit(node, depth):
        if (depth > MAX_DEPTH or not isinstance(node, dict)
                or set(node) != {"id", "kind", "props", "children"}):
            return False
        ident, kind, props, children = (
            node["id"], node["kind"], node["props"], node["children"])
        if (not _identifier(ident) or ident in seen or len(seen) >= MAX_NODES
                or not isinstance(kind, str) or kind not in KINDS
                or not isinstance(props, dict) or set(props) - PROPERTIES
                or not all(valid_property(k, v) for k, v in props.items())
                or not isinstance(children, list)):
            return False
        seen.add(ident)
        if children and kind not in CONTAINERS:
            return False
        if kind in ("scroll", "hscroll") and len(children) != 1:
            return False
        if "watch" in props and kind != "edit":
            return False
        for child in children:
            if (not isinstance(child, dict) or set(child) != {"node", "params"}
                    or not _params(child["params"]) or not visit(child["node"], depth + 1)):
                return False
        return True

    return visit(root, 0)


def valid_request(operation, args):
    if not isinstance(args, dict):
        return False
    if operation == "bitmap.decode":
        return (set(args) == {"data", "sample"} and isinstance(args["data"], str)
                and 16 <= len(args["data"]) <= 48000
                and _integer(args["sample"], 1, 16))
    if operation == "bitmap.render":
        if (set(args) != {"width", "height", "operations"}
                or not _integer(args["width"], 1, 2048)
                or not _integer(args["height"], 1, 2048)
                or not isinstance(args["operations"], list)
                or len(args["operations"]) > 512):
            return False
        import json
        try:
            return len(json.dumps(args["operations"], ensure_ascii=False,
                                  separators=(",", ":")).encode("utf-8")) <= 48000
        except (TypeError, ValueError, UnicodeError):
            return False
    if operation == "metrics.get":
        return not args
    if operation == "theme.color":
        return (set(args) == {"key"} and isinstance(args["key"], str)
                and args["key"] in THEME_COLORS)
    if operation == "menu.add":
        return (set(args) == {"menu", "type", "text", "subtext", "priority"}
                and _identifier(args["menu"]) and isinstance(args["type"], str)
                and args["type"] in MENU_TYPES
                and isinstance(args["text"], str) and 0 < len(args["text"]) <= 128
                and isinstance(args["subtext"], str) and len(args["subtext"]) <= 256
                and _integer(args["priority"], -100, 100))
    if operation == "menu.remove":
        return set(args) == {"menu"} and _identifier(args["menu"])
    if operation == "show":
        return (set(args) == {"sheet", "style", "root"}
                and _identifier(args["sheet"]) and args["style"] in ("sheet", "alert")
                and valid_tree(args["root"]))
    if operation == "dismiss":
        return set(args) == {"sheet"} and _identifier(args["sheet"])
    if operation == "update":
        return (set(args) == {"sheet", "id", "key", "value"}
                and _identifier(args["sheet"]) and _identifier(args["id"])
                and isinstance(args["key"], str)
                and args["key"] in PROPERTIES - {"click", "watch", "orientation"}
                and valid_property(args["key"], args["value"]))
    return False
