"""Value representations of Telegram saved reaction tags."""


def reaction_key(reaction):
    if isinstance(reaction, str):
        return ("emoji", reaction) if reaction else None
    for field in ("document_id", "documentId"):
        value = getattr(reaction, field, None)
        if type(value) is int and 0 < value < 2 ** 64:
            return ("custom", str(value))
    for field in ("emoticon", "emojicon"):
        value = getattr(reaction, field, None)
        if isinstance(value, str) and value:
            return ("emoji", value)
    return None


class ReactionsLayoutInBubble:
    class VisibleReaction:
        def __init__(self):
            self.emojicon = None
            self.documentId = 0
            self.isStar = False

        @classmethod
        def fromTL(cls, reaction):
            result = cls()
            key = reaction_key(reaction)
            if key:
                if key[0] == "custom":
                    result.documentId = int(key[1])
                else:
                    result.emojicon = key[1]
            else:
                result.isStar = type(reaction).__name__ == "TL_reactionPaid"
            return result

        @classmethod
        def fromEmojicon(cls, reaction):
            result = cls()
            result.emojicon = (reaction if isinstance(reaction, str)
                               else getattr(reaction, "reaction", None))
            return result

        @classmethod
        def fromCustomEmoji(cls, document_id):
            result = cls()
            result.documentId = int(document_id or 0)
            return result

        @classmethod
        def asStar(cls):
            result = cls()
            result.isStar = True
            return result

        def toTLReaction(self):
            from tl_runtime import TLRPC
            if self.isStar:
                return TLRPC.TL_reactionPaid()
            if self.emojicon is not None:
                return TLRPC.TL_reactionEmoji(emoticon=self.emojicon)
            return TLRPC.TL_reactionCustomEmoji(document_id=self.documentId)

        def isSame(self, reaction):
            return self == self.fromTL(reaction)

        def __eq__(self, other):
            return (isinstance(other, type(self))
                    and self.emojicon == other.emojicon
                    and self.documentId == other.documentId
                    and self.isStar == other.isStar)

        def __hash__(self):
            return hash((self.emojicon, self.documentId, self.isStar))

        def __str__(self):
            return f"VisibleReaction{{{self.documentId}, {self.emojicon}}}"
