"""Generate optional Qt object bindings from public C++ methods using libclang."""

import argparse
from collections import Counter
from pathlib import Path
import re


TYPES = {
    "bool": "bool", "int": "int", "unsigned int": "uint",
    "double": "double", "float": "float", "QString": "QString",
    "qint64": "qint64", "quint64": "quint64",
}


def supported_type(spelling):
    if "&" in spelling and not spelling.strip().startswith("const "):
        return None
    spelling = re.sub(r"^const\s+", "", spelling.strip()).removesuffix(" &").strip()
    return TYPES.get(spelling)


def generate(header, classes, clang_args):
    from clang import cindex

    unit = cindex.Index.create().parse(str(header), args=["-x", "c++", *clang_args])
    errors = [str(d) for d in unit.diagnostics if d.severity >= cindex.Diagnostic.Error]
    if errors:
        raise ValueError("\n".join(errors))
    kinds = cindex.CursorKind
    found = {}

    def visit(cursor, scope=()):
        if cursor.kind in (kinds.NAMESPACE, kinds.CLASS_DECL, kinds.STRUCT_DECL):
            name = "::".join((*scope, cursor.spelling))
            if not any(item == name or item.startswith(name + "::") for item in classes):
                return
            if name in classes and cursor.is_definition():
                found[name] = cursor
            for child in cursor.get_children():
                if child.kind in (kinds.NAMESPACE, kinds.CLASS_DECL, kinds.STRUCT_DECL):
                    visit(child, (*scope, cursor.spelling))

    for cursor in unit.cursor.get_children():
        visit(cursor)
    if set(classes) - found.keys():
        raise ValueError("Classes not found: " + ", ".join(sorted(set(classes) - found.keys())))
    lines = ["bool InvokeGeneratedQt(QObject *object, const QByteArray &name,",
             "        const QJsonArray &values, QVariant &result) {"]
    for name in classes:
        cursor = found[name]
        methods = []
        for member in cursor.get_children():
            if (member.kind != kinds.CXX_METHOD
                    or member.access_specifier != cindex.AccessSpecifier.PUBLIC
                    or member.is_static_method()
                    or getattr(member, "is_deleted_method", lambda: False)()
                    or member.type.is_function_variadic()):
                continue
            result = ("void" if member.result_type.spelling == "void"
                      else supported_type(member.result_type.spelling))
            args = [supported_type(arg.type.spelling) for arg in member.get_arguments()]
            if result and all(args):
                methods.append((member.spelling, result, args))
        counts = Counter((method, len(args)) for method, _, args in methods)
        lines.append(f"    if (auto *target = qobject_cast<{name}*>(object)) {{")
        for method, result, args in methods:
            signature = method + "(" + ",".join(args) + ")"
            condition = f'name == "{signature}"'
            if counts[method, len(args)] == 1:
                condition = f'({condition} || name == "{method}")'
            lines.append(f"        if ({condition} && values.size() == {len(args)}) {{")
            for i, arg in enumerate(args):
                lines.append(f"            auto a{i} = QtArgument(values[{i}], "
                             f"QMetaType::fromType<{arg}>()).value<{arg}>();")
            call = f"target->{method}(" + ", ".join(f"a{i}" for i in range(len(args))) + ")"
            lines.append(f"            {call};" if result == "void"
                         else f"            result = QVariant::fromValue({call});")
            lines.extend(["            return true;", "        }"])
        lines.append("    }")
    lines.extend(["    return false;", "}", ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--header", type=Path, required=True)
    parser.add_argument("--class", dest="classes", action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clang-arg", action="append", default=[])
    args = parser.parse_args()
    if any(not re.fullmatch(r"[A-Za-z_]\w*(::[A-Za-z_]\w*)*", name)
           for name in args.classes):
        parser.error("Invalid C++ class name")
    args.output.write_text(generate(args.header, args.classes, args.clang_arg), encoding="utf-8")


if __name__ == "__main__":
    main()
