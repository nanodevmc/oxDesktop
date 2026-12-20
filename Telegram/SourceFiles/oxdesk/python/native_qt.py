"""Access Qt's registered objects and methods from trusted, in-process plugins."""

import json


def _request(op, **args):
    import _extera

    return json.loads(_extera.qt_bridge(json.dumps({"op": op, **args})))


class QtObject:
    def __init__(self, handle):
        self._handle = str(handle)

    def _call(self, op, **args):
        return _request(op, id=self._handle, **args)

    def describe(self):
        return self._call("describe")

    def children(self):
        return [QtObject(item["id"]) for item in self._call("children")["children"]]

    def get(self, name):
        return self._call("get", name=name)["value"]

    def set(self, name, value):
        self._call("set", name=name, value=value)

    def invoke(self, name, *args):
        return self._call("invoke", name=name, args=args).get("value")


def root(kind="active"):
    if kind not in ("active", "focus"):
        raise ValueError("Expected active or focus")
    handle = _request("root", kind=kind)["id"]
    return QtObject(handle) if handle != "0" else None
