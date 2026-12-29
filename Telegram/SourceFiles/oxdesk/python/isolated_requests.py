"""Requests-compatible HTTP subset backed by the isolated HTTP broker."""

import base64
import http.cookiejar
import json
import math
import sys
import types
import urllib.request
from email.message import Message
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit


_call = None


class RequestException(Exception):
    pass


class ConnectionError(RequestException):
    pass


class InvalidSchema(RequestException):
    pass


class Timeout(RequestException):
    pass


class HTTPAdapter:
    def __init__(self, **kwargs):
        pass


class CaseInsensitiveDict(dict):
    def __setitem__(self, key, value):
        super().__setitem__(str(key).lower(), value)

    def __getitem__(self, key):
        return super().__getitem__(str(key).lower())

    def get(self, key, default=None):
        return super().get(str(key).lower(), default)

    def update(self, other=(), **kwargs):
        for key, value in dict(other, **kwargs).items():
            self[key] = value


class CookieJar(http.cookiejar.CookieJar):
    def set(self, name, value, domain="", path="/"):
        cookie = http.cookiejar.Cookie(
            0, name, value, None, False, domain, bool(domain), domain.startswith("."),
            path, True, False, None, True, None, None, {}, False)
        self.set_cookie(cookie)


class _CookieResponse:
    def __init__(self, headers):
        self._headers = Message()
        for key, value in headers:
            self._headers.add_header(key, value)

    def info(self):
        return self._headers


class Response:
    def __init__(self, url, info):
        self.url = url
        self.status_code = info["status"]
        self.headers = CaseInsensitiveDict()
        for key, value in info["headers"]:
            self.headers[key] = value
        self._id = info["id"]
        self._content = None
        self.encoding = None

    def iter_content(self, chunk_size=24000):
        try:
            while self._id:
                data = _call("http.read", {"id": self._id})
                if not data:
                    self._id = None
                    break
                chunk = base64.b64decode(data)
                for start in range(0, len(chunk), max(1, chunk_size)):
                    yield chunk[start:start + max(1, chunk_size)]
        finally:
            self.close()

    @property
    def content(self):
        if self._content is None:
            parts = []
            size = 0
            for part in self.iter_content():
                size += len(part)
                if size > 16 * 1024 * 1024:
                    raise RequestException("Response exceeds size limit")
                parts.append(part)
            self._content = b"".join(parts)
        return self._content

    @property
    def text(self):
        encoding = self.encoding or "utf-8"
        try:
            return self.content.decode(encoding, errors="replace")
        except LookupError:
            return self.content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RequestException("HTTP %s" % self.status_code)

    def close(self):
        if self._id:
            _call("http.close", {"id": self._id})
            self._id = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class Session:
    def __init__(self):
        self.headers = CaseInsensitiveDict()
        self.cookies = CookieJar()
        self.proxies = {}

    def mount(self, prefix, adapter):
        pass

    def request(self, method, url, headers=None, timeout=None, stream=False,
                allow_redirects=True, params=None, **kwargs):
        if method.upper() not in ("GET", "HEAD") or kwargs or self.proxies:
            raise InvalidSchema("Only direct GET and HEAD requests are supported")
        if timeout is not None:
            if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                    or not math.isfinite(timeout) or not 0.1 <= timeout <= 15):
                raise ValueError("timeout must be between 0.1 and 15 seconds")
            timeout = float(timeout)
        if params:
            parts = urlsplit(url)
            query = params if isinstance(params, str) else urlencode(params, doseq=True)
            url = urlunsplit(parts._replace(query="&".join(filter(None, (parts.query, query)))))
        send_session_credentials = True
        for _ in range(6):
            if urlsplit(url).scheme not in ("http", "https"):
                raise InvalidSchema("Unsupported URL scheme")
            merged = CaseInsensitiveDict()
            merged.update(self.headers)
            merged.update(headers or {})
            if not send_session_credentials:
                merged.pop("authorization", None)
                merged.pop("cookie", None)
            cookie_request = urllib.request.Request(url)
            self.cookies.add_cookie_header(cookie_request)
            if "cookie" not in merged and cookie_request.get_header("Cookie"):
                merged["cookie"] = cookie_request.get_header("Cookie")
            try:
                request = {"url": url, "method": method.upper(), "headers": dict(merged)}
                if timeout is not None:
                    request["timeout"] = timeout
                info = _call("http.open", request)
            except Exception as error:
                raise ConnectionError("Network request failed") from error
            self.cookies.extract_cookies(_CookieResponse(info["headers"]), cookie_request)
            response = Response(url, info)
            location = response.headers.get("location")
            if not (allow_redirects and location and response.status_code in
                    (301, 302, 303, 307, 308)):
                return response
            response.close()
            target = urljoin(url, location)
            if (urlsplit(target).scheme, urlsplit(target).netloc) != (
                    urlsplit(url).scheme, urlsplit(url).netloc):
                send_session_credentials = False
                headers = {k: v for k, v in (headers or {}).items()
                           if k.lower() not in ("authorization", "cookie")}
            url = target
        raise RequestException("Too many redirects")

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def close(self):
        pass


def install(call):
    global _call
    _call = call
    module = types.ModuleType("requests")
    module.Session = Session
    module.Response = Response
    module.RequestException = RequestException
    module.request = lambda method, url, **kwargs: Session().request(method, url, **kwargs)
    module.get = lambda url, **kwargs: Session().get(url, **kwargs)
    module.head = lambda url, **kwargs: Session().request("HEAD", url, **{
        "allow_redirects": False, **kwargs})
    module.exceptions = types.ModuleType("requests.exceptions")
    for cls in (RequestException, ConnectionError, InvalidSchema, Timeout):
        setattr(module.exceptions, cls.__name__, cls)
    adapters = types.ModuleType("requests.adapters")
    adapters.HTTPAdapter = HTTPAdapter
    module.adapters = adapters
    sys.modules.update({"requests": module, "requests.adapters": adapters,
                        "requests.exceptions": module.exceptions})
