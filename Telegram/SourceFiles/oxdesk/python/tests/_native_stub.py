import sys


def register(module):
    native = sys.modules.setdefault("_extera", module)
    for name, value in vars(module).items():
        if not name.startswith("__") and not hasattr(native, name):
            setattr(native, name, value)
    return native
