"""Verify detached Ed25519 signatures on SDK manifests."""

import base64
import hashlib
import json


PUBLIC_KEY = "Z/EWT98x81V8naaqJgCTFuY8yZrLwspd1Nhc+z0AnzA="
_Q = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, -1, _Q) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)
_IDENTITY = (0, 1, 1, 0)


def _decode(data):
    if len(data) != 32:
        raise ValueError("Invalid Ed25519 point")
    encoded = int.from_bytes(data, "little")
    y = encoded & ((1 << 255) - 1)
    if y >= _Q:
        raise ValueError("Noncanonical Ed25519 point")
    x2 = (y * y - 1) * pow(_D * y * y + 1, -1, _Q) % _Q
    x = pow(x2, (_Q + 3) // 8, _Q)
    if (x * x - x2) % _Q:
        x = x * _I % _Q
    if (x * x - x2) % _Q or (x == 0 and encoded >> 255):
        raise ValueError("Invalid Ed25519 point")
    if x & 1 != encoded >> 255:
        x = _Q - x
    return x, y, 1, x * y % _Q


def _add(p, q):
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = (y1 - x1) * (y2 - x2) % _Q
    b = (y1 + x1) * (y2 + x2) % _Q
    c = 2 * _D * t1 * t2 % _Q
    d = 2 * z1 * z2 % _Q
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % _Q, g * h % _Q, f * g % _Q, e * h % _Q


def _multiply(point, scalar):
    result = _IDENTITY
    while scalar:
        if scalar & 1:
            result = _add(result, point)
        point = _add(point, point)
        scalar >>= 1
    return result


def _equal(p, q):
    return ((p[0] * q[2] - q[0] * p[2]) % _Q == 0
            and (p[1] * q[2] - q[1] * p[2]) % _Q == 0)


_BASE = _decode(bytes.fromhex("58" + "66" * 31))


def verify(public_key, message, signature):
    if len(public_key) != 32 or len(signature) != 64:
        return False
    try:
        a = _decode(public_key)
        r = _decode(signature[:32])
        s = int.from_bytes(signature[32:], "little")
        if (s >= _L or _equal(a, _IDENTITY) or _equal(r, _IDENTITY)
                or not _equal(_multiply(a, _L), _IDENTITY)
                or not _equal(_multiply(r, _L), _IDENTITY)):
            return False
        h = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(),
                           "little") % _L
        return _equal(_multiply(_BASE, s), _add(r, _multiply(a, h)))
    except ValueError:
        return False


def manifest_bytes(manifest):
    unsigned = {key: value for key, value in manifest.items() if key != "signature"}
    return json.dumps(unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def verify_manifest(manifest):
    try:
        signature = base64.b64decode(manifest["signature"], validate=True)
        key = base64.b64decode(PUBLIC_KEY, validate=True)
    except (KeyError, TypeError, ValueError):
        raise ValueError("Missing or invalid SDK signature") from None
    if not verify(key, manifest_bytes(manifest), signature):
        raise ValueError("Invalid SDK signature")
