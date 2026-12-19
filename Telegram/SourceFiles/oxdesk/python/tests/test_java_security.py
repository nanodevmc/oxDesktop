import base64
import os
import sys
import unittest

PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PARENT not in sys.path:
    sys.path.insert(0, PARENT)

import oxd_java

PUBLIC = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAr1U9SlutR3VqBJ4zWUs6"
    "Sg6iiFijqrzBndgZsTAbreYwtE4RXTZUjCK2no+M33Fqq8vAn3fgt1OBc37fbaVt"
    "eJMUijvVchx5DA4kP4yzWhcDFpegS1LnbQd7PW1eFX1MA991fUtjXCEPDLkgyA5N6"
    "c9g+HxIFY0w+sxItx85/Fq5Xca1bGtRVUtWxkgZuhalGfuzJoVaW3EqojO9RLtiVM"
    "sVQMBmvUOueoO7o2BBOUbPXwUeso/tWaE+utqmm3w6nqBkXlWdb2TpsWyuImNphm"
    "j/AUK0cOWJi7Z0V6B40aAr+IakDwy+pnfDAv9oFfzAjxBXUepqOtD2gH7RyC9YAwIDAQAB"
)
SIGNED = (
    "qPKFMA1XpoVxp/o7DbFLtK0lHVmYOEJ6fo/KR0s4Fb8RH2c2GDkO2U9oVjyjr7Fw"
    "6g8tzM6G8PxE5vo6JsKuQgs4CihvSvWVYYjHj+AfBEZyNRwdEGWlM3Ta0VuG/Yg"
    "WqXM6vPIqu9hx/SE4lOPmZOuUk1vTYswWOvCPRfcqRKolyBAFvc21JUFkXkJzCIy"
    "x04jOVXPBW32G3myZTmvb0mNzc5WaohpTmHu5efz5I5IDiEYSSpAYjz1F4lOP59Az"
    "ifYdhMyMBCfndl9uQKxsLf7Ze3qZ0UGBoR9xpyrVP9zlO9Bbz789rxmtkkeoHj9ES"
    "MLWBMrPVBVbVtJqKFIwLw=="
)


class JavaSecurityTests(unittest.TestCase):
    def test_rsa_verification_and_reset(self):
        factory = oxd_java.lookup("java.security.KeyFactory").getInstance("RSA")
        spec = oxd_java.lookup("java.security.spec.X509EncodedKeySpec")
        key = factory.generatePublic(spec(base64.b64decode(PUBLIC)))
        signature = oxd_java.lookup("java.security.Signature").getInstance("SHA256withRSA")
        signature.initVerify(key)
        signature.update(b"oxDesktop signature verification test")
        self.assertTrue(signature.verify(base64.b64decode(SIGNED)))
        signature.update(b"modified")
        self.assertFalse(signature.verify(base64.b64decode(SIGNED)))
        buffer = oxd_java.ByteBuffer.wrap(b"oxDesktop signature verification test")
        signature.update(buffer)
        self.assertEqual(buffer.remaining(), 0)
        self.assertTrue(signature.verify(base64.b64decode(SIGNED)))

    def test_invalid_key_and_algorithm_are_rejected(self):
        factory = oxd_java.KeyFactory.getInstance("RSA")
        with self.assertRaises(ValueError):
            factory.generatePublic(oxd_java.X509EncodedKeySpec(b"invalid"))
        with self.assertRaises(ValueError):
            oxd_java.Signature.getInstance("unknown")


if __name__ == "__main__":
    unittest.main()
