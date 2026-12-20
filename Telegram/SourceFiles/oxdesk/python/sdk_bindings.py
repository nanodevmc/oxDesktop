"""Resolve versioned SDK bindings to the client's native exports."""

import sdk_capabilities


_BINDINGS = {
    "qt.meta": ("qt_bridge", 1),
    "telegram.requests": ("send_request", 1),
    "messages.send": ("send_message", 1),
    "messages.history": ("get_history", 1),
}


def resolve(name):
    export, version = _BINDINGS[name]
    sdk_capabilities.require(name, version)
    import _extera

    return getattr(_extera, export)


def names():
    return tuple(name for name, (_, version) in _BINDINGS.items()
                 if sdk_capabilities.supports(name, version))
