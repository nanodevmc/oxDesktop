import base64
import struct
import sys
import types
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _native_stub import register

register(types.ModuleType("_extera"))
import capability_scan
import tgnet_bridge


class DexScanTests(unittest.TestCase):
    def test_assignment_with_adjacent_strings_is_scanned(self):
        dex = bytearray(112)
        dex[:8] = b"dex\n035\0"
        struct.pack_into("<I", dex, 32, len(dex))
        encoded = base64.b64encode(zlib.compress(dex)).decode()
        block = (
            "# __DEX_BEGIN__\n_PAYLOAD = (\n"
            f'    "{encoded[:12]}"\n    "{encoded[12:]}"\n'
            ")\n# __DEX_END__\nDexClassLoader\n"
        )
        result = capability_scan._scan_embedded_dex(block)
        self.assertIn("loaded:yes", result[capability_scan.KEY_DEX])
        self.assertNotIn("obfuscation", result)

    def test_invalid_or_executable_block_remains_opaque(self):
        for block in ("_PAYLOAD = call()", "_PAYLOAD = 'invalid'"):
            self.assertIsNone(capability_scan._decode_dex_comment_block(block))

    def test_comment_block_still_decodes(self):
        dex = b"dex\n035\0" + bytes(104)
        encoded = base64.b64encode(dex).decode()
        self.assertEqual(capability_scan._decode_dex_comment_block("# " + encoded), dex)

    def test_dialog_lists_and_membership(self):
        rows = '[{"id":"12","channel":false},{"id":"-34","channel":true}]'
        with patch.object(tgnet_bridge._extera, "dialog_ids", return_value=rows, create=True):
            controller = tgnet_bridge.MessagesController.getInstance(0)
            storage = tgnet_bridge.MessagesStorage.getInstance(0)
            self.assertEqual([row.id for row in controller.allDialogs], [12, -34])
            self.assertEqual([row.id for row in controller.dialogsChannelsOnly], [-34])
            self.assertTrue(storage.containsLocalDialog(-34))
            self.assertFalse(storage.containsLocalDialog(99))


if __name__ == "__main__":
    unittest.main()
