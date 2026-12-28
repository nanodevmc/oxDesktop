"""Small, public-field snapshots for observation-only worker events."""

import json

_FIELDS = frozenset((
    "_", "id", "dialog_id", "peer_id", "user_id", "chat_id", "channel_id",
    "sender_id", "from_id", "text", "message", "date", "out", "flags",
    "updates", "update", "messages", "users", "chats", "title", "name",
))


def snapshot(value):
    """Drop unknown fields, binary data and oversized structures."""
    def copy(item, depth):
        if depth > 4:
            return None
        if item is None or type(item) is bool:
            return item
        if type(item) is int:
            return item if -(2**63) <= item < 2**64 else None
        if type(item) is str:
            return item[:1024].encode("utf-8", "replace").decode("utf-8")
        if type(item) is list or type(item) is tuple:
            return [copy(child, depth + 1) for child in item[:32]]
        if type(item) is dict:
            return {key: copy(child, depth + 1)
                    for key, child in item.items() if key in _FIELDS}
        return None

    try:
        result = copy(value, 0)
        if len(json.dumps(result, ensure_ascii=False).encode("utf-8")) <= 8192:
            return result
    except (ValueError, UnicodeError, RecursionError):
        pass
    return None
