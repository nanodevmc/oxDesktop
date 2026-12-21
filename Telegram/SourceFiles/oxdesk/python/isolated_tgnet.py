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
