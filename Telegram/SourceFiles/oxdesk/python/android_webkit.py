import email.utils
import time
from http.cookies import SimpleCookie, CookieError
from urllib.parse import urlsplit


class CookieManager:
    _instances = {}

    def __init__(self, owner=None, isolated=False):
        self._owner = owner
        self._isolated = isolated
        self._accept = True
        self._cookies = {}
        self._loaded = False

    @classmethod
    def getInstance(cls):
        import sys
        host = sys.modules.get("extera_host")
        isolated = sys.modules.get("isolated_compat")
        if host is not None:
            owner = host.current_plugin_id()
            key = ("host", owner)
        else:
            owner = getattr(isolated, "_plugin_id", None)
            key = ("worker", owner)
        if key not in cls._instances:
            cls._instances[key] = cls(owner, host is None)
        return cls._instances[key]

    def _storage(self, value=None, write=False):
        if not self._owner:
            return None
        if self._isolated:
            import isolated_compat
            plugin = isolated_compat._instance
            if plugin is None:
                return None
            if write:
                plugin.set_setting("__oxd_web_cookies", value)
            else:
                return plugin.get_setting("__oxd_web_cookies")
        else:
            import extera_host
            if write:
                extera_host.set_setting(self._owner, "__oxd_web_cookies", value)
            else:
                return extera_host.get_setting(self._owner, "__oxd_web_cookies")

    def _load(self):
        if self._loaded:
            return
        self._loaded = True
        data = self._storage()
        if isinstance(data, list):
            for entry in data:
                if isinstance(entry, list) and len(entry) == 7:
                    domain, path, name, value, secure, host_only, expires = entry
                    self._cookies[(domain, path, name)] = (value, secure, host_only, expires)

    def setAcceptCookie(self, accept):
        self._accept = bool(accept)

    def acceptCookie(self):
        return self._accept

    def setCookie(self, url, value, callback=None):
        self._load()
        success = False
        try:
            parsed = urlsplit(str(url))
            host = (parsed.hostname or "").lower()
            if self._accept and parsed.scheme in ("http", "https") and host:
                cookie = SimpleCookie()
                cookie.load(str(value))
                for name, morsel in cookie.items():
                    domain = morsel["domain"].lstrip(".").lower() or host
                    host_only = not bool(morsel["domain"])
                    if domain != host and not host.endswith("." + domain):
                        continue
                    if not host_only and "." not in domain:
                        continue
                    secure = bool(morsel["secure"])
                    if secure and parsed.scheme != "https":
                        continue
                    default_path = (parsed.path.rsplit("/", 1)[0] or "/")
                    path = morsel["path"] if morsel["path"].startswith("/") else default_path
                    expires = None
                    if morsel["max-age"]:
                        expires = time.time() + int(morsel["max-age"])
                    elif morsel["expires"]:
                        expires = email.utils.parsedate_to_datetime(morsel["expires"]).timestamp()
                    key = (domain, path, name)
                    if expires is not None and expires <= time.time():
                        self._cookies.pop(key, None)
                    else:
                        self._cookies[key] = (morsel.value, secure, host_only, expires)
                    success = True
        except (ValueError, TypeError, OverflowError, CookieError):
            pass
        self._callback(callback, success)

    @staticmethod
    def _callback(callback, value):
        if callable(callback):
            callback(value)
        elif callback is not None and hasattr(callback, "onReceiveValue"):
            callback.onReceiveValue(value)

    def getCookie(self, url):
        self._load()
        try:
            parsed = urlsplit(str(url))
            host = (parsed.hostname or "").lower()
        except ValueError:
            return None
        if parsed.scheme not in ("http", "https"):
            return None
        path = parsed.path or "/"
        matches = []
        for (domain, prefix, name), (value, secure, host_only, expires) in self._cookies.items():
            if expires is not None and expires <= time.time():
                continue
            if host != domain and (host_only or not host.endswith("." + domain)):
                continue
            if not (path == prefix or path.startswith(prefix.rstrip("/") + "/")):
                continue
            if secure and parsed.scheme != "https":
                continue
            matches.append((len(prefix), name, value))
        return "; ".join(name + "=" + value for _, name, value in
                         sorted(matches, key=lambda item: -item[0])) or None

    def flush(self):
        self._load()
        data = [[*key, *value] for key, value in self._cookies.items()
                if value[3] is not None and value[3] > time.time()]
        import json
        while data and len(json.dumps(data, ensure_ascii=False).encode("utf-8")) > 12000:
            data.pop(0)
        self._storage(data, write=True)

    def hasCookies(self):
        self._load()
        return any(v[3] is None or v[3] > time.time() for v in self._cookies.values())

    def removeAllCookies(self, callback=None):
        self._load()
        had = self.hasCookies()
        self._cookies.clear()
        self.flush()
        self._callback(callback, had)

    def removeSessionCookies(self, callback=None):
        self._load()
        keys = [key for key, value in self._cookies.items() if value[3] is None]
        for key in keys:
            del self._cookies[key]
        self._callback(callback, bool(keys))


class ScaleStateListAnimator:
    @staticmethod
    def apply(view):
        install = getattr(view, "_set_pressed_feedback", None)
        if callable(install):
            install()
        return view
