"""Versioned capabilities provided by the client native SDK."""


def available():
    try:
        import _extera
        return dict(_extera.native_capabilities())
    except (ImportError, AttributeError):
        return {}


def supports(name, version=1, capabilities=None):
    capabilities = available() if capabilities is None else capabilities
    actual = capabilities.get(name, 0)
    return type(actual) is int and type(version) is int and 0 < version <= actual


def missing(requirements, capabilities=None):
    capabilities = available() if capabilities is None else capabilities
    return {name: version for name, version in requirements.items()
            if not supports(name, version, capabilities)}


def require(name, version=1):
    if not supports(name, version):
        raise RuntimeError(f"Native SDK capability {name} v{version} is unavailable")
