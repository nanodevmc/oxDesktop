from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import isolated_compat
import isolation_protocol as protocol
from isolated_input_hooks import InputClass, modules
from saved_tags import reaction_key, ReactionsLayoutInBubble


class SavedTagsTests(unittest.TestCase):
    def test_reaction_values(self):
        visible = ReactionsLayoutInBubble.VisibleReaction
        self.assertEqual(reaction_key("👍"), ("emoji", "👍"))
        self.assertEqual(reaction_key(SimpleNamespace(emoticon="👍")), ("emoji", "👍"))
        self.assertEqual(reaction_key(visible.fromCustomEmoji(123)), ("custom", "123"))
        self.assertEqual(reaction_key(visible.fromEmojicon("❤️")), ("emoji", "❤️"))
        self.assertIsNone(reaction_key(visible.asStar()))
        self.assertIsNone(reaction_key(SimpleNamespace(document_id=-1)))

    def test_isolated_controller_uses_explicit_capabilities(self):
        calls = []

        class Transport:
            def call(self, capability, args):
                calls.append((capability, args))
                return "Name" if capability == "tags.get" else None

        old = isolated_compat._transport
        isolated_compat._transport = Transport()
        try:
            controller = InputClass("MessagesController").getInstance(0)
            self.assertEqual(controller.getSavedTagName("👍"), "Name")
            controller.renameSavedReactionTag("👍", "Name")
            self.assertEqual(calls, [
                ("tags.get", {"kind": "emoji", "value": "👍"}),
                ("tags.rename", {"kind": "emoji", "value": "👍", "title": "Name"}),
            ])
            self.assertIs(modules()["java"].jclass(
                "org.telegram.ui.Components.Reactions.ReactionsLayoutInBubble$VisibleReaction"),
                ReactionsLayoutInBubble.VisibleReaction)
        finally:
            isolated_compat._transport = old

    def test_protocol_rejects_invalid_values(self):
        for args in (
                {"kind": "custom", "value": "0"},
                {"kind": "custom", "value": "../file"},
                {"kind": "emoji", "value": "a", "extra": 1}):
            with self.assertRaises(protocol.ProtocolError):
                protocol.request(1, "tags.get", args)
        with self.assertRaises(protocol.ProtocolError):
            protocol.request(1, "tags.rename", {
                "kind": "emoji", "value": "👍", "title": "x" * 13})
        protocol.request(1, "tags.rename", {
            "kind": "custom", "value": "123", "title": ""})


if __name__ == "__main__":
    unittest.main()
