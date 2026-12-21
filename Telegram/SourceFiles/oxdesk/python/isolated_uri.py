"""Android URI value operations for isolated plugins."""

from urllib.parse import parse_qs, quote, unquote, urlsplit, urlunsplit


class Uri:
    def __init__(self, value):
        self.value = str(value)
        self.parts = urlsplit(self.value)

    @staticmethod
    def parse(value):
        return Uri(value)

    @staticmethod
    def encode(value, allow=None):
        return quote(str(value), safe=allow or "")

    @staticmethod
    def decode(value):
        return unquote(str(value))

    def getScheme(self):
        return self.parts.scheme or None

    def getHost(self):
        return self.parts.hostname

    def getAuthority(self):
        return self.parts.netloc or None

    def getPath(self):
        return unquote(self.parts.path) or None

    def getLastPathSegment(self):
        parts = [part for part in self.parts.path.split("/") if part]
        return unquote(parts[-1]) if parts else None

    def getQuery(self):
        return unquote(self.parts.query) or None

    def getQueryParameter(self, key):
        values = parse_qs(self.parts.query, keep_blank_values=True).get(str(key))
        return values[0] if values else None

    def __str__(self):
        return urlunsplit(self.parts)
