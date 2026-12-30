"""Strict JSON-lines protocol primitives for the isolated plugin worker.

This module deliberately does not launch a worker, import plugin code, or call
the in-process client bridge. Gated Linux and Windows worker source paths use
this protocol; it does not mark full OS-isolation support as available.
"""

import json
from typing import Any, Dict


PROTOCOL_VERSION = 1
MAX_FRAME_BYTES = 64 * 1024
MAX_LOG_CHARS = 4096
MAX_SETTING_KEY_CHARS = 128
MAX_SETTING_VALUE_BYTES = 16 * 1024
MAX_TOAST_CHARS = 512
MAX_MESSAGE_CHARS = 4096

# These are the only capability names the protocol accepts. There is no
# generic API/method dispatch, filesystem access, URL/network access, process
# launch, UI handle, or arbitrary hook registration.
#   host.log / settings.*  - every worker (API v1 and compat).
#   ui.toast               - a short text notification in the client.
#   messages.send          - plain text to a dialog the plugin was shown in an
#                            event; rate-limited by the broker.
BASE_CAPABILITIES = ("host.log", "settings.get", "settings.set")
COMPAT_CAPABILITIES = BASE_CAPABILITIES + (
    "ui.toast", "clipboard.write", "messages.send", "ui.sheet.show", "ui.sheet.update", "ui.sheet.dismiss",
    "ui.menu.add", "ui.menu.remove", "ui.theme.color", "ui.metrics.get",
    "ui.bitmap.decode",
    "ui.bitmap.render",
    "tags.get", "tags.rename",
    "files.path", "files.read", "files.write", "files.delete", "files.list", "files.mkdir",
    "http.open", "http.read", "http.close",
    "server.open", "server.poll", "server.reply", "server.close",
    "files.exists", "files.replace", "client.account", "dialogs.list", "users.get", "chats.get",
    "messages.get", "messages.edit", "messages.delete",
    "url.open",
    "webview.open",
)
CAPABILITIES = frozenset(COMPAT_CAPABILITIES)

# Worker modes. "v1" runs on_start(api) once; "compat" hosts an ordinary
# BasePlugin (.plugin) for the plugin's lifetime and receives events.
WORKER_MODES = ("v1", "compat")

# Events the broker may send to a compat worker. Each gets exactly one
# event_result with the same id.
EVENTS = frozenset((
    "send_message", "update", "app_event",
    "settings", "setting_changed", "setting_click", "input_hook", "ui_event", "menu_click",
    "saved_tag_rename", "saved_tag_name", "updates", "pre_request", "post_request",
))


class ProtocolError(ValueError):
    """Malformed, oversized, or unsupported worker IPC message."""


def _json_bytes(value: Any) -> bytes:
    try:
        encoded = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as error:
        raise ProtocolError("message is not valid JSON data") from error
    if len(encoded) > MAX_FRAME_BYTES:
        raise ProtocolError("message exceeds IPC frame limit")
    return encoded


def encode_frame(value: Any) -> bytes:
    """Encode one bounded JSON-lines frame."""
    return _json_bytes(value) + b"\n"


def decode_frame(data: bytes) -> Dict[str, Any]:
    """Decode exactly one bounded frame; reject trailing or partial data."""
    if not isinstance(data, bytes) or not data.endswith(b"\n"):
        raise ProtocolError("incomplete IPC frame")
    body = data[:-1]
    if len(body) > MAX_FRAME_BYTES:
        raise ProtocolError("message exceeds IPC frame limit")
    if b"\n" in body or b"\r" in body:
        raise ProtocolError("multiple or non-canonical IPC frames")

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ProtocolError("duplicate key in IPC object")
            result[key] = value
        return result

    def reject_constant(_value):
        raise ProtocolError("non-finite numbers are not valid IPC data")

    try:
        decoded = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
        )
    except ProtocolError:
        raise
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ProtocolError("invalid JSON frame") from error
    if not isinstance(decoded, dict):
        raise ProtocolError("IPC message must be an object")
    return decoded


def _validate_request_args(capability: str, args: Any) -> None:
    if not isinstance(args, dict):
        raise ProtocolError("capability args must be an object")
    if capability in ("messages.get", "messages.edit", "messages.delete"):
        expected = {"peer", "id"} | ({"text"} if capability == "messages.edit" else set())
        if (set(args) != expected or type(args["peer"]) is not int
                or not -(2**63) <= args["peer"] < 2**63 or args["peer"] == 0
                or type(args["id"]) is not int or not 0 < args["id"] < 2**31):
            raise ProtocolError("Invalid message reference")
        if capability == "messages.edit" and (
                not isinstance(args["text"], str) or not args["text"].strip()
                or len(args["text"]) > MAX_MESSAGE_CHARS):
            raise ProtocolError("Invalid message text")
    elif capability in ("users.get", "chats.get"):
        if (set(args) != {"id"} or type(args["id"]) is not int
                or not -(2**63) <= args["id"] < 2**63 or args["id"] == 0):
            raise ProtocolError("Invalid peer id")
    elif capability == "dialogs.list":
        if (set(args) != {"offset", "limit"}
                or type(args["offset"]) is not int or not 0 <= args["offset"] <= 1000000
                or type(args["limit"]) is not int or not 1 <= args["limit"] <= 50):
            raise ProtocolError("Invalid dialog page")
    elif capability == "client.account":
        if args:
            raise ProtocolError("client.account expects no arguments")
    elif capability == "url.open":
        if (set(args) != {"url"} or not isinstance(args["url"], str)
                or not 1 <= len(args["url"]) <= 2048
                or not args["url"].lower().startswith(("https://", "http://", "tg://"))):
            raise ProtocolError("Invalid URL")
    elif capability == "webview.open":
        if (set(args) != {"url", "title"} or not isinstance(args["url"], str)
                or not 1 <= len(args["url"]) <= 2048
                or not args["url"].lower().startswith(("https://", "http://"))
                or not isinstance(args["title"], str) or len(args["title"]) > 128):
            raise ProtocolError("Invalid WebView request")
    elif capability == "ui.bitmap.decode":
        if (set(args) != {"data", "sample"} or not isinstance(args["data"], str)
                or not 16 <= len(args["data"]) <= 48000
                or type(args["sample"]) is not int or not 1 <= args["sample"] <= 16):
            raise ProtocolError("Invalid bitmap data")
    elif capability == "ui.bitmap.render":
        if (set(args) != {"width", "height", "operations"}
                or type(args["width"]) is not int or not 1 <= args["width"] <= 2048
                or type(args["height"]) is not int or not 1 <= args["height"] <= 2048
                or not isinstance(args["operations"], list)
                or len(args["operations"]) > 512
                or len(_json_bytes(args["operations"])) > 48000):
            raise ProtocolError("Invalid canvas data")
    elif capability == "host.log":
        if set(args) != {"message"} or not isinstance(args["message"], str):
            raise ProtocolError("host.log expects only a string message")
        if len(args["message"]) > MAX_LOG_CHARS:
            raise ProtocolError("log message exceeds limit")
    elif capability == "settings.get":
        if set(args) != {"key"} or not isinstance(args["key"], str):
            raise ProtocolError("settings.get expects only a string key")
        if not args["key"] or len(args["key"]) > MAX_SETTING_KEY_CHARS:
            raise ProtocolError("invalid settings key")
    elif capability == "ui.toast":
        if set(args) != {"text"} or not isinstance(args["text"], str):
            raise ProtocolError("ui.toast expects only a string text")
        if not args["text"] or len(args["text"]) > MAX_TOAST_CHARS:
            raise ProtocolError("toast text is empty or exceeds limit")
    elif capability == "clipboard.write":
        if (set(args) != {"text"} or not isinstance(args["text"], str)
                or len(args["text"].encode("utf-8")) > 32768):
            raise ProtocolError("clipboard.write expects bounded text only")
    elif capability.startswith(("ui.sheet.", "ui.menu.", "ui.theme.", "ui.metrics.")):
        from isolated_ui_schema import valid_request
        operation = capability[3:]
        if not valid_request(operation[6:] if operation.startswith("sheet.") else operation, args):
            raise ProtocolError("invalid isolated UI request")
    elif capability in ("tags.get", "tags.rename"):
        expected = {"kind", "value"} | ({"title"} if capability == "tags.rename" else set())
        if set(args) != expected or args["kind"] not in ("emoji", "custom"):
            raise ProtocolError("Invalid saved tag request")
        value = args["value"]
        if (not isinstance(value, str) or not 0 < len(value) <= 64
                or any(ord(char) < 32 or ord(char) == 127 for char in value)):
            raise ProtocolError("Invalid saved tag")
        if args["kind"] == "custom" and (
                not value.isascii() or not value.isdigit() or not 0 < int(value) < 2 ** 64):
            raise ProtocolError("Invalid custom emoji")
        if capability == "tags.rename":
            title = args["title"]
            if (not isinstance(title, str) or len(title) > 12
                    or any(ord(char) < 32 or ord(char) == 127 for char in title)):
                raise ProtocolError("Invalid saved tag title")
    elif capability.startswith("server."):
        def valid_id(value):
            return (isinstance(value, str) and len(value) == 32
                    and all(c in "0123456789abcdef" for c in value))

        if capability == "server.open":
            if (set(args) != {"host", "port"} or args["host"] not in ("", "localhost", "127.0.0.1")
                    or type(args["port"]) is not int or not 0 <= args["port"] <= 65535):
                raise ProtocolError("Invalid loopback server address")
        elif capability in ("server.poll", "server.close", "server.reply"):
            expected = {"id", "request", "data"} if capability == "server.reply" else {"id"}
            if set(args) != expected or not valid_id(args["id"]):
                raise ProtocolError("Invalid loopback server id")
            if capability == "server.reply" and (
                    not valid_id(args["request"]) or not isinstance(args["data"], str)
                    or len(args["data"]) > 32000):
                raise ProtocolError("Invalid loopback server response")
        else:
            raise ProtocolError("Invalid loopback server operation")
    elif capability.startswith("http."):
        if capability == "http.open":
            if (set(args) not in ({"url", "method", "headers"},
                                  {"url", "method", "headers", "timeout"})
                    or not isinstance(args["url"], str) or not 0 < len(args["url"]) <= 4096
                    or args["method"] not in ("GET", "HEAD")
                    or ("timeout" in args and (type(args["timeout"]) not in (int, float)
                        or not 0.1 <= args["timeout"] <= 15))
                    or not isinstance(args["headers"], dict)
                    or len(args["headers"]) > 32
                    or not all(isinstance(k, str) and isinstance(v, str)
                               and 0 < len(k) <= 64 and len(v) <= 4096
                               and "\r" not in k + v and "\n" not in k + v
                               for k, v in args["headers"].items())):
                raise ProtocolError("Invalid HTTP request")
        elif capability in ("http.read", "http.close"):
            if (set(args) != {"id"} or not isinstance(args["id"], str)
                    or len(args["id"]) != 32
                    or any(c not in "0123456789abcdef" for c in args["id"])):
                raise ProtocolError("Invalid HTTP response id")
        else:
            raise ProtocolError("Invalid HTTP operation")
    elif capability.startswith("files."):
        if capability == "files.path":
            if set(args) != {"kind"} or args["kind"] not in ("data", "cache", "plugins", "files"):
                raise ProtocolError("invalid plugin directory")
        else:
            keys = {"path"}
            if capability == "files.read" and "offset" in args:
                keys.add("offset")
                if type(args["offset"]) is not int or not 0 <= args["offset"] <= 8 * 1024 * 1024:
                    raise ProtocolError("Invalid plugin file offset")
            if capability == "files.write":
                keys.add("content")
            if capability == "files.replace":
                keys.add("target")
            if capability == "files.list":
                keys.update(("recursive", "files", "dirs", "extensions"))
            if set(args) != keys or not isinstance(args["path"], str) or not 0 < len(args["path"]) <= 4096:
                raise ProtocolError("invalid plugin file path")
            if capability == "files.write" and (not isinstance(args["content"], str)
                    or len(args["content"]) > 40000):
                raise ProtocolError("invalid plugin file content")
            if capability == "files.replace" and (not isinstance(args["target"], str)
                    or not 0 < len(args["target"]) <= 4096):
                raise ProtocolError("invalid plugin file destination")
            if capability == "files.list" and (not all(isinstance(args[k], bool) for k in
                    ("recursive", "files", "dirs")) or not isinstance(args["extensions"], list)
                    or len(args["extensions"]) > 64
                    or not all(isinstance(x, str) and len(x) <= 64 for x in args["extensions"])):
                raise ProtocolError("invalid plugin file listing")
    elif capability == "messages.send":
        if set(args) != {"peer", "text"} or not isinstance(args["text"], str):
            raise ProtocolError("messages.send expects a peer and a string text")
        peer = args["peer"]
        if not isinstance(peer, int) or isinstance(peer, bool) or peer == 0:
            raise ProtocolError("messages.send expects a numeric dialog id")
        if not args["text"].strip() or len(args["text"]) > MAX_MESSAGE_CHARS:
            raise ProtocolError("message text is empty or exceeds limit")
    elif capability == "settings.set":
        if set(args) != {"key", "value"} or not isinstance(args["key"], str):
            raise ProtocolError("settings.set expects a string key and value")
        if not args["key"] or len(args["key"]) > MAX_SETTING_KEY_CHARS:
            raise ProtocolError("invalid settings key")
        try:
            value_bytes = json.dumps(
                args["value"], ensure_ascii=False, allow_nan=False,
                separators=(",", ":"),
            ).encode("utf-8")
        except (TypeError, ValueError, UnicodeError, RecursionError) as error:
            raise ProtocolError("setting value is not JSON data") from error
        if len(value_bytes) > MAX_SETTING_VALUE_BYTES:
            raise ProtocolError("setting value exceeds limit")


def validate_request(message: Any) -> Dict[str, Any]:
    """Validate one worker-to-broker request without dispatching it."""
    if not isinstance(message, dict):
        raise ProtocolError("IPC message must be an object")
    if set(message) != {"version", "id", "kind", "capability", "args"}:
        raise ProtocolError("unknown or missing request fields")
    if message["version"] != PROTOCOL_VERSION or isinstance(message["version"], bool):
        raise ProtocolError("unsupported IPC protocol version")
    if not isinstance(message["id"], int) or isinstance(message["id"], bool) or message["id"] <= 0:
        raise ProtocolError("request id must be a positive integer")
    if message["kind"] != "request":
        raise ProtocolError("unexpected IPC message kind")
    capability = message["capability"]
    if not isinstance(capability, str) or capability not in CAPABILITIES:
        raise ProtocolError("unsupported capability")
    _validate_request_args(capability, message["args"])
    return message


def request(request_id: int, capability: str, args: Dict[str, Any]) -> bytes:
    """Build a request only when its capability and payload are allowed."""
    message = {
        "version": PROTOCOL_VERSION,
        "id": request_id,
        "kind": "request",
        "capability": capability,
        "args": args,
    }
    validate_request(message)
    return encode_frame(message)


def validate_response(message: Any, expected_id: int) -> Dict[str, Any]:
    """Validate one broker response and bind it to the outstanding request."""
    if not isinstance(message, dict):
        raise ProtocolError("IPC response must be an object")
    if set(message) != {"version", "id", "kind", "ok", "result", "error"}:
        raise ProtocolError("unknown or missing response fields")
    if message["version"] != PROTOCOL_VERSION or isinstance(message["version"], bool):
        raise ProtocolError("unsupported IPC protocol version")
    if message["id"] != expected_id or isinstance(message["id"], bool):
        raise ProtocolError("response id does not match request")
    if message["kind"] != "response" or not isinstance(message["ok"], bool):
        raise ProtocolError("invalid IPC response kind or status")
    if message["ok"]:
        if message["error"] is not None:
            raise ProtocolError("successful response cannot contain an error")
    elif not isinstance(message["error"], str) or message["result"] is not None:
        raise ProtocolError("failed response must contain only an error string")
    return message


def event(event_id: int, name: str, data: Any) -> bytes:
    """Build one broker-to-worker event frame."""
    if not isinstance(event_id, int) or isinstance(event_id, bool) or event_id <= 0:
        raise ProtocolError("event id must be a positive integer")
    if name not in EVENTS:
        raise ProtocolError("unsupported event")
    return encode_frame({
        "version": PROTOCOL_VERSION,
        "kind": "event",
        "id": event_id,
        "name": name,
        "data": data,
    })


def validate_event(message: Any) -> Dict[str, Any]:
    """Validate one broker-to-worker event (worker side)."""
    if not isinstance(message, dict) or set(message) != {
        "version", "kind", "id", "name", "data"
    }:
        raise ProtocolError("invalid event frame")
    if message["version"] != PROTOCOL_VERSION or isinstance(message["version"], bool):
        raise ProtocolError("unsupported IPC protocol version")
    if (message["kind"] != "event"
            or not isinstance(message["id"], int)
            or isinstance(message["id"], bool)
            or message["id"] <= 0
            or message["name"] not in EVENTS):
        raise ProtocolError("invalid event frame")
    if message["name"] in ("updates", "pre_request", "post_request"):
        data = message["data"]
        fields = {
            "updates": {"name", "account", "updates"},
            "pre_request": {"name", "account", "request"},
            "post_request": {"name", "account", "response", "error"},
        }[message["name"]]
        if (not isinstance(data, dict) or set(data) != fields
                or not isinstance(data["name"], str) or len(data["name"]) > 128
                or type(data["account"]) is not int
                or not 0 <= data["account"] < 2**31
                or len(_json_bytes(data)) > 12288
                or (message["name"] == "post_request"
                    and data["error"] not in (None, "request failed"))):
            raise ProtocolError("invalid observation event")
    return message


def event_result(event_id: int, ok: bool, result: Any) -> bytes:
    """Build the worker's single answer to an event."""
    return encode_frame({
        "version": PROTOCOL_VERSION,
        "kind": "event_result",
        "id": event_id,
        "ok": bool(ok),
        "result": result if ok else None,
    })


def validate_event_result(message: Any, expected_id: int) -> Dict[str, Any]:
    """Validate the worker's answer to the outstanding event (broker side)."""
    if not isinstance(message, dict) or set(message) != {
        "version", "kind", "id", "ok", "result"
    }:
        raise ProtocolError("invalid event result frame")
    if message["version"] != PROTOCOL_VERSION or isinstance(message["version"], bool):
        raise ProtocolError("unsupported IPC protocol version")
    if (message["kind"] != "event_result"
            or message["id"] != expected_id
            or isinstance(message["id"], bool)
            or not isinstance(message["ok"], bool)):
        raise ProtocolError("event result does not match the event")
    if not message["ok"] and message["result"] is not None:
        raise ProtocolError("failed event result cannot carry data")
    return message


def dispatch_capability(
    raw_request: bytes,
    *,
    plugin_id: str,
    allowed_capabilities,
    log_callback,
    setting_get_callback,
    setting_set_callback,
    toast_callback=None,
    clipboard_callback=None,
    send_callback=None,
    ui_callback=None,
    tags_callback=None,
    files_callback=None, http_callback=None, server_callback=None, client_callback=None,
    dialogs_callback=None, peers_callback=None, messages_callback=None,
    url_callback=None,
    webview_callback=None,
) -> bytes:
    """Validate and dispatch one request through explicit broker callbacks.

    The caller must pass callbacks that are already scoped to this plugin.
    This function intentionally has no reference to `_extera`, client objects,
    paths, URLs, or generic method dispatch.
    """
    message = decode_frame(raw_request)
    request_id = message.get("id")
    if not isinstance(request_id, int) or isinstance(request_id, bool) or request_id <= 0:
        raise ProtocolError("cannot respond to a request without a valid id")
    # The worker SDK validates every request before sending it, so a request
    # that fails schema validation (unknown capability, extra fields, bad
    # args) was written past the SDK. Treat it as hostile: raise so the broker
    # tears the worker down instead of answering and continuing to serve it.
    message = validate_request(message)
    try:
        capability = message["capability"]
        if not plugin_id or capability not in set(allowed_capabilities):
            raise ProtocolError("capability is not granted to this plugin")
        args = message["args"]
        if capability == "host.log":
            log_callback(plugin_id, args["message"])
            result = None
        elif capability == "settings.get":
            result = setting_get_callback(plugin_id, args["key"])
        elif capability == "settings.set":
            result = bool(setting_set_callback(
                plugin_id, args["key"], args["value"]))
        elif capability == "ui.toast":
            if toast_callback is None:
                raise ProtocolError("capability is not brokered")
            toast_callback(plugin_id, args["text"])
            result = None
        elif capability == "clipboard.write":
            if clipboard_callback is None:
                raise ProtocolError("capability is not brokered")
            result = clipboard_callback(plugin_id, args["text"])
        elif capability.startswith(("ui.sheet.", "ui.menu.", "ui.theme.", "ui.metrics.",
                                    "ui.bitmap.")):
            if ui_callback is None:
                raise ProtocolError("capability is not brokered")
            operation = capability[3:]
            result = ui_callback(
                operation[6:] if operation.startswith("sheet.") else operation, args)
        elif capability in ("tags.get", "tags.rename"):
            if tags_callback is None:
                raise ProtocolError("capability is not brokered")
            result = tags_callback(plugin_id, capability, args)
        elif capability.startswith("server."):
            if server_callback is None:
                raise ProtocolError("capability is not brokered")
            result = server_callback(plugin_id, capability, args)
        elif capability.startswith("http."):
            if http_callback is None:
                raise ProtocolError("capability is not brokered")
            result = http_callback(plugin_id, capability, args)
        elif capability.startswith("files."):
            if files_callback is None:
                raise ProtocolError("capability is not brokered")
            result = files_callback(plugin_id, capability, args)
        elif capability in ("messages.get", "messages.edit", "messages.delete"):
            if messages_callback is None:
                raise ProtocolError("capability is not brokered")
            result = messages_callback(plugin_id, capability, args)
        elif capability in ("users.get", "chats.get"):
            if peers_callback is None:
                raise ProtocolError("capability is not brokered")
            result = peers_callback(plugin_id, capability, args)
        elif capability == "dialogs.list":
            if dialogs_callback is None:
                raise ProtocolError("capability is not brokered")
            result = dialogs_callback(plugin_id, args)
        elif capability == "client.account":
            if client_callback is None:
                raise ProtocolError("capability is not brokered")
            result = client_callback(plugin_id)
        elif capability == "messages.send":
            if send_callback is None:
                raise ProtocolError("capability is not brokered")
            result = bool(send_callback(plugin_id, args["peer"], args["text"]))
        elif capability == "url.open":
            if url_callback is None:
                raise ProtocolError("capability is not brokered")
            result = url_callback(plugin_id, args["url"])
        elif capability == "webview.open":
            if webview_callback is None:
                raise ProtocolError("capability is not brokered")
            result = webview_callback(plugin_id, args["url"], args["title"])
        else:  # Kept fail-closed if the allowlist is extended incorrectly.
            raise ProtocolError("unsupported capability")
        response = {
            "version": PROTOCOL_VERSION,
            "id": request_id,
            "kind": "response",
            "ok": True,
            "result": result,
            "error": None,
        }
        encode_frame(response)  # Bound callback results before crossing IPC.
        return encode_frame(response)
    except Exception:
        # Do not expose host paths, tracebacks, or callback exception details
        # to an untrusted plugin process.
        response = {
            "version": PROTOCOL_VERSION,
            "id": request_id,
            "kind": "response",
            "ok": False,
            "result": None,
            "error": "capability denied or failed",
        }
        return encode_frame(response)
