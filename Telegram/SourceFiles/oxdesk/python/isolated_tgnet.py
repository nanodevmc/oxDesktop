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


class TLRPC:
    TL_messages_sendMessage = _SendMessage
    TL_inputPeerUser = _InputPeerUser
    TL_inputPeerChat = _InputPeerChat
    TL_inputPeerChannel = _InputPeerChannel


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
