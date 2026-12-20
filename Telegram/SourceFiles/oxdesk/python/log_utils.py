from enum import IntEnum
from dataclasses import dataclass
import contextlib
import sys
import time
import traceback

try:
    import _extera
except ImportError:
    _extera = None

__all__ = ["LogLevel", "LogRecord", "Logger", "get_logger", "dump"]


class LogLevel(IntEnum):
    VERBOSE = 2
    DEBUG = 3
    INFO = 4
    WARNING = 5
    ERROR = 6
    OFF = 100


def _level(value):
    if isinstance(value, str):
        return LogLevel[value.strip().upper()]
    return LogLevel(value)


@dataclass
class LogRecord:
    level: LogLevel
    tag: str
    message: str
    location: str
    traceback: str
    created: float

    @property
    def text(self):
        text = f"[{self.location}] {self.message}" if self.location else self.message
        return f"{text}\n{self.traceback}" if self.traceback else text


class Logger:
    def __init__(self, tag: str = "pysdk", *, show_location=True):
        if not isinstance(tag, str) or not tag:
            raise ValueError("tag must be a non-empty string")
        self.tag = tag
        self._level = None
        self._parent = None
        self._children = {}
        self._handlers = ()
        self._show_location = show_location

    @property
    def level(self):
        return self._level

    @level.setter
    def level(self, value):
        self._level = None if value is None else _level(value)

    def effective_level(self):
        if self._level is not None:
            return self._level
        return self._parent.effective_level() if self._parent else LogLevel.INFO

    def is_enabled_for(self, level):
        return _level(level) >= self.effective_level() and _level(level) != LogLevel.OFF

    def child(self, name):
        current = self
        for part in str(name).split("."):
            if not part:
                raise ValueError("Invalid logger name")
            if part not in current._children:
                child = Logger(f"{current.tag}.{part}", show_location=self._show_location)
                child._parent = current
                current._children[part] = child
            current = current._children[part]
        return current

    def add_handler(self, handler):
        if not callable(handler):
            raise TypeError("handler must be callable")
        if handler not in self._handlers:
            self._handlers += (handler,)

    def remove_handler(self, handler):
        if handler not in self._handlers:
            return False
        self._handlers = tuple(item for item in self._handlers if item != handler)
        return True

    def log(self, level, msg, *args, exc_info=None, stacklevel=1):
        level = _level(level)
        if not self.is_enabled_for(level):
            return
        text = str(msg) % args if args else str(msg)
        tb = None
        if exc_info:
            info = ((type(exc_info), exc_info, exc_info.__traceback__)
                    if isinstance(exc_info, BaseException) else
                    exc_info if isinstance(exc_info, tuple) else sys.exc_info())
            if info[0] is not None:
                tb = "".join(traceback.format_exception(*info)).rstrip()
        location = None
        if self._show_location:
            try:
                frame = sys._getframe(stacklevel)
                location = f"{frame.f_code.co_filename}:{frame.f_lineno}"
            except ValueError:
                pass
        record = LogRecord(level, self.tag, text, location, tb, time.time())
        try:
            _extera.log(f"[{self.tag}][{level.name}] {record.text}")
        except (AttributeError, RuntimeError):
            pass
        logger = self
        while logger:
            for handler in logger._handlers:
                try:
                    handler(record)
                except Exception:
                    pass
            logger = logger._parent

    def verbose(self, msg, *args, **kwargs):
        self.log(LogLevel.VERBOSE, msg, *args, **kwargs)

    def debug(self, msg, *args, **kwargs):
        self.log(LogLevel.DEBUG, msg, *args, **kwargs)

    def info(self, msg, *args, **kwargs):
        self.log(LogLevel.INFO, msg, *args, **kwargs)

    def warning(self, msg, *args, **kwargs):
        self.log(LogLevel.WARNING, msg, *args, **kwargs)

    def error(self, msg, *args, **kwargs):
        self.log(LogLevel.ERROR, msg, *args, **kwargs)

    def exception(self, msg, *args, exc_info=True, **kwargs):
        self.log(LogLevel.ERROR, msg, *args, exc_info=exc_info, **kwargs)

    def dump(self, obj, label=None, *, level=LogLevel.DEBUG, depth=2, max_items=20, stacklevel=1):
        import pprint
        value = pprint.pformat(obj, depth=max(1, depth), width=100, compact=True)
        self.log(level, f"{label}: {value}" if label else value, stacklevel=stacklevel + 1)

    @contextlib.contextmanager
    def timed(self, label, level=LogLevel.DEBUG):
        start = time.perf_counter()
        try:
            yield
        finally:
            self.log(level, "%s took %.1f ms", label, (time.perf_counter() - start) * 1000)

    def _emit(self, level: str, msg: object, *args) -> None:
        text = str(msg) % args if args else str(msg)
        try:
            _extera.log(f"[{self.tag}][{level}] {text}")
        except Exception:
            pass

    def v(self, msg: object, *args) -> None:
        self._emit("V", msg, *args)

    def d(self, msg: object, *args) -> None:
        self._emit("D", msg, *args)

    def i(self, msg: object, *args) -> None:
        self._emit("I", msg, *args)

    def w(self, msg: object, *args) -> None:
        self._emit("W", msg, *args)

    def e(self, msg: object, *args) -> None:
        self._emit("E", msg, *args)


_loggers = {}


def get_logger(tag: str = "pysdk") -> Logger:
    if tag not in _loggers:
        _loggers[tag] = Logger(tag)
    return _loggers[tag]


def dump(obj: object, label: str = "dump") -> str:
    text = f"{label}: {obj!r}"
    Logger("dump").d(text)
    return text
