import copy
import unittest

from bot import CompanionBot, LIMITS, decode, defaults, valid


class FakeBot(CompanionBot):
    def __init__(self):
        super().__init__("unused", "unused")
        self.sent = []
        self.writes = []
        self.roles = {123: "donor"}
        self.current = {}

    def telegram(self, method, data):
        self.sent.append((method, data))
        return {}

    def role(self, uid):
        return self.roles.get(uid)

    def profile(self, uid, role):
        return copy.deepcopy(self.current.get(uid, defaults(role)))

    def publish(self, uid, role, value):
        self.writes.append((uid, role, copy.deepcopy(value)))
        self.current[uid] = copy.deepcopy(value)


def message(uid, text):
    return {"message": {"chat": {"id": uid, "type": "private"},
                        "from": {"id": uid}, "text": text}}


class CompanionTests(unittest.TestCase):
    def test_defaults_are_allowed(self):
        for role in LIMITS:
            with self.subTest(role=role):
                self.assertTrue(valid(role, defaults(role)))

    def test_limits_and_types(self):
        value = defaults("donor")
        for key, invalid in [("model", 5), ("outfit", 4), ("palette", 5),
                             ("color", 0), ("motion", 1), ("size", 3),
                             ("model", True)]:
            with self.subTest(key=key):
                self.assertFalse(valid("donor", dict(value, **{key: invalid})))
        self.assertTrue(valid("owner", dict(defaults("owner"), color=0xabcdef)))

    def test_link_has_no_identity(self):
        value = decode("pet1_12_4_8_abcdef_0_2")
        self.assertTrue(valid("owner", value))
        self.assertFalse(valid("donor", value))
        for payload in ["pet1_0_0_0_x_1_1_123", "../123", "pet1_0_0_0_bad_1_1"]:
            with self.assertRaises(ValueError):
                decode(payload)

    def test_sender_is_authoritative(self):
        bot = FakeBot()
        bot.handle(message(456, "/start pet1_0_1_1_x_1_1"))
        self.assertEqual(bot.writes, [])
        bot.handle(message(123, "/start pet1_0_1_1_x_1_1"))
        self.assertEqual(bot.writes[0][0:2], (123, "donor"))

    def test_rejects_unavailable_and_revoked(self):
        bot = FakeBot()
        bot.handle(message(123, "/start pet1_12_4_8_abcdef_1_1"))
        self.assertEqual(bot.writes, [])
        del bot.roles[123]
        bot.handle(message(123, "/start pet1_0_1_1_x_1_1"))
        self.assertEqual(bot.writes, [])

    def test_callback_cannot_change_another_user(self):
        bot = FakeBot()
        update = {"callback_query": {"id": "q", "from": {"id": 123},
                  "message": {"chat": {"id": 456, "type": "private"}},
                  "data": "p:set:model:0"}}
        self.assertFalse(bot.handle(update))
        self.assertEqual(bot.writes, [])

    def test_color_permission_and_reset(self):
        bot = FakeBot()
        bot.handle(message(123, "/reset"))
        self.assertEqual(bot.writes[-1][2], defaults("donor"))
        value = defaults("donor")
        value["color"] = 0xabcdef
        self.assertFalse(valid("donor", value))


if __name__ == "__main__":
    unittest.main()
