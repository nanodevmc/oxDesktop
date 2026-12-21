import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from isolated_tgnet import ConnectionsManager, TLRPC


class TelegramBrokerTests(unittest.TestCase):
    def test_plain_send_uses_existing_peer_limited_broker(self):
        calls = []
        manager = ConnectionsManager(lambda name, args: calls.append((name, args)) or True)
        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerChannel(42, 123)
        request.message = "hello"
        self.assertEqual(manager.getInstance().sendRequest(request), 1)
        self.assertEqual(calls, [("messages.send", {"peer": -1000000000042, "text": "hello"})])

    def test_rejects_unavailable_operations_and_denied_peers(self):
        manager = ConnectionsManager(lambda name, args: False)
        request = TLRPC.TL_messages_sendMessage()
        request.peer = TLRPC.TL_inputPeerUser(123)
        with self.assertRaises(PermissionError):
            manager.sendRequest(request)
        request.silent = True
        with self.assertRaises(PermissionError):
            manager.sendRequest(request)
        with self.assertRaises(PermissionError):
            manager.sendRequest(object())
        with self.assertRaises(PermissionError):
            manager.getInstance(1)


if __name__ == "__main__":
    unittest.main()
