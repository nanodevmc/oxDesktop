import base64
import hashlib

import sdk_signature as ed


SEED = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
PUBLIC = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
PUBLIC_BASE64 = base64.b64encode(PUBLIC).decode("ascii")


def encode(point):
    x, y, z, _ = point
    inverse = pow(z, -1, ed._Q)
    x, y = x * inverse % ed._Q, y * inverse % ed._Q
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def sign(message):
    hashed = hashlib.sha512(SEED).digest()
    scalar = bytearray(hashed[:32])
    scalar[0] &= 248
    scalar[31] = (scalar[31] & 63) | 64
    scalar = int.from_bytes(scalar, "little")
    nonce = int.from_bytes(hashlib.sha512(hashed[32:] + message).digest(), "little") % ed._L
    point = encode(ed._multiply(ed._BASE, nonce))
    challenge = int.from_bytes(hashlib.sha512(point + PUBLIC + message).digest(), "little") % ed._L
    return point + ((nonce + challenge * scalar) % ed._L).to_bytes(32, "little")


def sign_manifest(manifest):
    manifest["signature"] = base64.b64encode(sign(ed.manifest_bytes(manifest))).decode("ascii")
    return manifest
