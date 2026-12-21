"""Assignability for DEX classes and the desktop's Android type metadata."""


def _descriptor(name):
    return "L" + name.replace(".", "/") + ";"


def install(hierarchy, data, resolver, framework):
    from dextrace.vm.class_hierarchy import _build_full_parent_map

    parents = _build_full_parent_map(data, resolver)
    for name, info in framework.items():
        direct = list(info.get("i", ()))
        if info.get("s"):
            direct.append(info["s"])
        parents.setdefault(_descriptor(name), set()).update(map(_descriptor, direct))
    original = hierarchy.is_subtype

    def is_subtype(child, parent):
        if not child or not parent:
            return False
        pending, seen = [child], set()
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            if current == parent or original(current, parent):
                return True
            if parent == "Ljava/lang/Object;" and current.startswith(("L", "[")):
                return True
            pending.extend(parents.get(current, ()))
        return False

    hierarchy.is_subtype = is_subtype
