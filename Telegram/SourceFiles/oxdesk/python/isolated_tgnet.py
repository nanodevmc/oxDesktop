"""Restricted Telegram requests backed by the worker's existing message broker."""


class _SendMessage:
    def __init__(self):
        self.peer = None
        self.message = ""
        self.flags = 0
        self.random_id = 0
        self.no_webpage = False
        self.silent = False
        self.reply_to = None
        self.schedule_date = 0


class _InputPeerUser:
    def __init__(self, user_id=0, access_hash=0):
        self.user_id = int(user_id)
        self.access_hash = int(access_hash)


class _InputPeerChat:
    def __init__(self, chat_id=0):
        self.chat_id = int(chat_id)


class _InputPeerChannel:
    def __init__(self, channel_id=0, access_hash=0):
        self.channel_id = int(channel_id)
        self.access_hash = int(access_hash)


class _TLRPCMeta(type):
    def __getattr__(cls, name):
        import tl_runtime
        return getattr(tl_runtime.TLRPC, name)


class TLRPC(metaclass=_TLRPCMeta):
    TL_messages_sendMessage = _SendMessage
    TL_inputPeerUser = _InputPeerUser
    TL_inputPeerChat = _InputPeerChat
    TL_inputPeerChannel = _InputPeerChannel


class SerializedData:
    """TL byte stream facade for plugin code that serializes schema objects."""

    _java_name = "org.telegram.tgnet.SerializedData"

    def __init__(self, data=None):
        import io
        value = bytes(data or b"") if isinstance(data, (bytes, bytearray, memoryview)) else bytes(
            int(item) & 255 for item in (data or ()))
        self._stream = io.BytesIO(value)

    def write(self, data):
        self._stream.write(bytes(data))

    def readData(self, count, exception=True):
        value = self._stream.read(max(0, int(count)))
        if len(value) != int(count) and exception:
            raise EOFError("Not enough data in TL stream")
        return value

    def position(self):
        return self._stream.tell()

    def skip(self, count):
        self._stream.seek(max(0, int(count)), 1)

    def readInt32(self, exception=True):
        import struct
        raw = self._stream.read(4)
        if len(raw) != 4:
            if exception:
                raise EOFError("Not enough data for TL int32")
            return 0
        return struct.unpack("<i", raw)[0]

    def readInt64(self, exception=True):
        import struct
        raw = self._stream.read(8)
        if len(raw) != 8:
            if exception:
                raise EOFError("Not enough data for TL int64")
            return 0
        return struct.unpack("<q", raw)[0]

    def readBool(self, exception=True):
        constructor = self.readInt32(exception)
        if constructor == 0x997275b5:
            return True
        if constructor == 0xbc799737:
            return False
        if exception:
            raise ValueError("Invalid TL bool constructor")
        return False

    def readByteArray(self, exception=True):
        first = self._stream.read(1)
        if not first:
            if exception:
                raise EOFError("Not enough data for TL bytes")
            return b""
        length = first[0]
        prefix = 1
        if length == 254:
            raw = self._stream.read(3)
            if len(raw) != 3:
                raise EOFError("Not enough data for TL bytes length")
            length = raw[0] | raw[1] << 8 | raw[2] << 16
            prefix = 4
        value = self._stream.read(length)
        if len(value) != length:
            raise EOFError("Not enough data for TL bytes payload")
        padding = (-(prefix + length)) % 4
        if padding:
            self._stream.read(padding)
        return value

    def readString(self, exception=True):
        return self.readByteArray(exception).decode("utf-8", "replace")

    def writeInt32(self, value):
        import struct
        self._stream.write(struct.pack("<i", int(value)))

    def writeInt64(self, value):
        import struct
        self._stream.write(struct.pack("<q", int(value)))

    def writeBool(self, value):
        self.writeInt32(0x997275b5 if value else 0xbc799737)

    def writeByteArray(self, value):
        raw = bytes(value)
        if len(raw) < 254:
            prefix = bytes((len(raw),))
        else:
            prefix = bytes((254, len(raw) & 255, (len(raw) >> 8) & 255,
                            (len(raw) >> 16) & 255))
        self._stream.write(prefix)
        self._stream.write(raw)
        self._stream.write(b"\0" * ((-(len(prefix) + len(raw))) % 4))

    def writeString(self, value):
        self.writeByteArray(str(value).encode("utf-8"))

    def toByteArray(self):
        return self._stream.getvalue()

    def remaining(self):
        current = self._stream.tell()
        self._stream.seek(0, 2)
        end = self._stream.tell()
        self._stream.seek(current)
        return end - current


class ConnectionsManager:
    def __init__(self, call):
        self._call = call
        self._next = 1

    def getInstance(self, account=0):
        if account != 0:
            raise PermissionError("Only the active account is available")
        return self

    def sendRequest(self, request, delegate=None):
        if type(request) is not _SendMessage or delegate is not None:
            raise PermissionError("Only plain text sends without callbacks are available")
        if (request.flags or request.no_webpage or request.silent or request.reply_to
                or request.schedule_date):
            raise PermissionError("Message options are not available in isolation")
        peer = request.peer
        user = int(getattr(peer, "user_id", 0) or 0)
        chat = int(getattr(peer, "chat_id", 0) or 0)
        channel = int(getattr(peer, "channel_id", 0) or 0)
        if sum(bool(value) for value in (user, chat, channel)) != 1:
            raise ValueError("A single dialog peer is required")
        dialog = user if user else -(1000000000000 + channel) if channel else -chat
        if not self._call("messages.send", {"peer": dialog, "text": str(request.message)}):
            raise PermissionError("The dialog is unavailable or the send limit was reached")
        result = self._next
        self._next += 1
        return result


def list_dialogs(offset=0, limit=50):
    """Return one page of public dialog summaries and the next offset, if any."""
    from isolated_compat import _call
    _validate_dialog_page(offset, limit)
    return _call("dialogs.list", {"offset": offset, "limit": limit})


def _validate_dialog_page(offset, limit):
    if (type(offset) is not int or not 0 <= offset <= 1000000
            or type(limit) is not int or not 1 <= limit <= 50):
        raise ValueError("Invalid dialog page")


def _dialog_page(native, offset, limit):
    """Run on the client main thread. Never return hashes, phones or other fields."""
    import json
    rows = json.loads(native.dialog_ids() or "[]")
    ids = []
    seen = set()
    for row in rows:
        try:
            dialog = int(row["id"])
        except (KeyError, TypeError, ValueError):
            continue
        if not dialog or dialog in seen:
            continue
        seen.add(dialog)
        ids.append(dialog)
    items = []
    for dialog in ids[offset:offset + limit]:
        try:
            info = json.loads(native.peer_info(dialog) or "{}")
        except (TypeError, ValueError):
            continue
        kind = info.get("type")
        if kind not in ("user", "chat", "channel"):
            continue
        name = info.get("name")
        items.append({"id": dialog, "type": kind,
                      "name": name[:128] if isinstance(name, str) else ""})
    end = offset + limit
    return {"items": items, "next_offset": end if end < len(ids) else None}


def dialogs_request(plugin_id, args):
    """Host callback. All native peer reads are performed on the main thread."""
    if not plugin_id or not isinstance(args, dict) or set(args) != {"offset", "limit"}:
        raise ValueError("Invalid dialog request")
    offset, limit = args["offset"], args["limit"]
    _validate_dialog_page(offset, limit)
    import threading
    import _extera
    done = threading.Event()
    result = []

    def read():
        try:
            result.append(_dialog_page(_extera, offset, limit))
        except Exception:
            pass
        finally:
            done.set()

    _extera.run_on_main(read, 0)
    if not done.wait(2.0) or not result:
        raise RuntimeError("Dialog list is unavailable")
    return result[0]


def get_public_user(peer_id):
    from isolated_compat import _call
    return _call("users.get", {"id": peer_id})


def get_public_chat(peer_id):
    from isolated_compat import _call
    return _call("chats.get", {"id": peer_id})


def message_request(operation, peer_id, message_id, text=None):
    from isolated_compat import _call
    args = {"peer": peer_id, "id": message_id}
    if operation == "messages.edit":
        args["text"] = text
    return _call(operation, args)


def _public_peer(native, capability, peer_id):
    import json
    info = json.loads(native.peer_info(peer_id) or "{}")
    kind = info.get("type")
    if kind not in (("user",) if capability == "users.get" else ("chat", "channel")):
        raise ValueError("Peer type does not match")
    result = {"id": peer_id, "type": kind}
    for key in ("name", "username"):
        value = info.get(key)
        if isinstance(value, str):
            result[key] = value[:128]
    return result


def peers_request(capability, peer_id):
    import threading
    import _extera
    done = threading.Event()
    result = []

    def read():
        try:
            result.append(_public_peer(_extera, capability, peer_id))
        except Exception:
            pass
        finally:
            done.set()

    _extera.run_on_main(read, 0)
    if not done.wait(2.0) or not result:
        raise RuntimeError("Peer is unavailable")
    return result[0]
