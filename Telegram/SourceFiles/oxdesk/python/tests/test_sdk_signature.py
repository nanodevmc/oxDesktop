import base64
import unittest
from unittest.mock import patch

import sdk_signature as ed
import sdk_test_signing as signing


class SignatureTests(unittest.TestCase):
    def test_rfc8032_vector(self):
        expected = bytes.fromhex(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
        self.assertEqual(signing.sign(b""), expected)
        self.assertTrue(ed.verify(signing.PUBLIC, b"", expected))
        self.assertFalse(ed.verify(signing.PUBLIC, b"changed", expected))

    def test_rejects_malformed_and_noncanonical_signatures(self):
        signature = signing.sign(b"test")
        for key, candidate in (
                (b"", signature), (signing.PUBLIC, signature[:-1]),
                (signing.PUBLIC, signature[:32] + ed._L.to_bytes(32, "little")),
                (bytes(32), signature), (signing.PUBLIC, bytes(32) + signature[32:]),
                (signing.PUBLIC, b"\xff" * 32 + signature[32:])):
            with self.subTest(key=key, signature=candidate):
                self.assertFalse(ed.verify(key, b"test", candidate))

    def test_manifest_binds_all_fields(self):
        manifest = signing.sign_manifest({"version": "0.2.1", "files": {"a.py": "abc"}})
        with patch.object(ed, "PUBLIC_KEY", signing.PUBLIC_BASE64):
            ed.verify_manifest(manifest)
            for changed in (
                    dict(manifest, version="0.2.2"),
                    dict(manifest, files={"a.py": "def"}),
                    dict(manifest, signature="%%%"), {},
                    dict(manifest, signature=base64.b64encode(bytes(64)).decode())):
                with self.assertRaises(ValueError):
                    ed.verify_manifest(changed)


if __name__ == "__main__":
    unittest.main()
