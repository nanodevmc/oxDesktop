"""Plugin storage broker with fail-closed platform checks."""

import os
import sys


def request(plugin_id, capability, args):
    import extera_host

    if (not plugin_id or plugin_id in (".", "..") or os.path.basename(plugin_id) != plugin_id
            or "/" in plugin_id or "\\" in plugin_id):
        raise ValueError("Invalid plugin id")
    if not extera_host.PLUGINS_DIR:
        raise ValueError("Plugin storage is unavailable")
    base = os.path.abspath(extera_host.PLUGINS_DIR)
    if sys.platform == "win32":
        import isolated_file_host_windows
        return isolated_file_host_windows.request(base, plugin_id, capability, args)
    if not sys.platform.startswith("linux"):
        raise PermissionError(
            "Plugin storage is unavailable: secure file operations are not supported on this platform")
    import isolated_file_host_posix
    return isolated_file_host_posix.request(base, plugin_id, capability, args)
