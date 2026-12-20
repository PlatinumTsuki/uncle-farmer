"""Ed25519 (RFC 8032) signature verification, in plain Python: the app only ever checks signatures
(of an update's manifest, update_trust.py), so it needs no native cryptography library.

Verification only, and everything here is public, so nothing is written to run in constant time.
Strict about the shapes: a key or signature part that isn't 32 or 64 bytes, a scalar S that isn't
below the group order, a point written in a non-canonical way or a point of low order is refused.
The equation is the one without the cofactor, [S]B = R + [k]A, as OpenSSL has it.

tests/test_ed25519.py holds it to the RFC's vectors and compares it with the cryptography library.
"""

from __future__ import annotations

import hashlib

P = 2 ** 255 - 19                                           # the field
L = 2 ** 252 + 27742317777372353535851937790883648493       # the order of the base point
D = -121665 * pow(121666, -1, P) % P                        # the curve: -x^2 + y^2 = 1 + d x^2 y^2
SQRT_M1 = pow(2, (P - 1) // 4, P)

Point = tuple[int, int, int, int]       # extended coordinates: x = X/Z, y = Y/Z, xy = T/Z
IDENTITY: Point = (0, 1, 1, 0)


def _add(p: Point, q: Point) -> Point:
    a = (p[1] - p[0]) * (q[1] - q[0]) % P
    b = (p[1] + p[0]) * (q[1] + q[0]) % P
    c = 2 * p[3] * q[3] * D % P
    d = 2 * p[2] * q[2] % P
    e, f, g, h = b - a, d - c, d + c, b + a
    return e * f % P, g * h % P, f * g % P, e * h % P


def _multiply(n: int, p: Point) -> Point:
    result = IDENTITY
    while n:
        if n & 1:
            result = _add(result, p)
        p = _add(p, p)
        n >>= 1
    return result


def _same(p: Point, q: Point) -> bool:
    return (p[0] * q[2] - q[0] * p[2]) % P == 0 and (p[1] * q[2] - q[1] * p[2]) % P == 0


def _x_of(y: int, sign: int) -> int | None:
    """The x of the curve's point with this y and this low bit, or None when there is none."""
    u, v = (y * y - 1) % P, (D * y * y + 1) % P
    x = u * pow(v, 3, P) * pow(u * pow(v, 7, P), (P - 5) // 8, P) % P
    if (v * x * x - u) % P:
        if (v * x * x + u) % P:
            return None
        x = x * SQRT_M1 % P
    if x == 0 and sign:
        return None                     # "-0": a second way of writing the same point
    return P - x if x & 1 != sign else x


def decode_point(data: bytes) -> Point | None:
    """The point written in these 32 bytes, or None: not a point of the curve, written in a
    non-canonical way, or of low order (8 times it is the identity)."""
    if len(data) != 32:
        return None
    number = int.from_bytes(data, "little")
    y, sign = number & ((1 << 255) - 1), number >> 255
    if y >= P:
        return None
    x = _x_of(y, sign)
    if x is None:
        return None
    point = (x, y, 1, x * y % P)
    return None if _same(_multiply(8, point), IDENTITY) else point


def _base() -> Point:
    y = 4 * pow(5, -1, P) % P
    x = _x_of(y, 0)
    assert x is not None
    return x, y, 1, x * y % P


BASE = _base()


def verify(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """True when signature is public_key's signature of message. False for anything else,
    malformed input included."""
    if len(signature) != 64:
        return False
    a, r = decode_point(public_key), decode_point(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if a is None or r is None or s >= L:
        return False
    k = int.from_bytes(hashlib.sha512(signature[:32] + public_key + message).digest(), "little") % L
    return _same(_multiply(s, BASE), _add(r, _multiply(k, a)))
