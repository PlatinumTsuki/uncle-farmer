"""The plain Python Ed25519 verification: RFC 8032's vectors, the shapes it refuses, and the same
answers as the cryptography library (a development dependency only)."""

import json
import random
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from unclefarmer import ed25519

VECTORS = json.loads((Path(__file__).parent / "data" / "ed25519_rfc8032.json").read_text(encoding="utf-8"))
L, P = ed25519.L, ed25519.P


def _key(seed: int = 1) -> tuple[Ed25519PrivateKey, bytes]:
    private = Ed25519PrivateKey.from_private_bytes(random.Random(seed).randbytes(32))
    return private, private.public_key().public_bytes_raw()


def _encoded(y: int, sign: int = 0) -> bytes:
    return (y | sign << 255).to_bytes(32, "little")


def _flip(data: bytes, at: int, bit: int = 1) -> bytes:
    return data[:at] + bytes([data[at] ^ bit]) + data[at + 1:]


@pytest.mark.parametrize("vector", VECTORS, ids=[v["name"] for v in VECTORS])
def test_rfc_8032_vectors(vector: dict[str, str]) -> None:
    public, message, signature = (bytes.fromhex(vector[k]) for k in ("public", "message", "signature"))
    assert ed25519.verify(public, message, signature)
    assert not ed25519.verify(public, message + b"x", signature)


def test_all_five_rfc_vectors_are_there() -> None:
    assert [len(v["message"]) // 2 for v in VECTORS] == [0, 1, 2, 1023, 64]


def test_a_changed_byte_anywhere_is_refused() -> None:
    private, public = _key()
    message = b"a message of a few words"
    signature = private.sign(message)
    assert ed25519.verify(public, message, signature)
    assert not any(ed25519.verify(public, message, _flip(signature, i)) for i in range(64))
    assert not any(ed25519.verify(_flip(public, i), message, signature) for i in range(32))
    assert not any(ed25519.verify(public, _flip(message, i), signature) for i in range(len(message)))


def test_a_scalar_at_or_above_the_group_order_is_refused() -> None:
    private, public = _key()
    signature = private.sign(b"m")
    s = int.from_bytes(signature[32:], "little")
    # s + L satisfies the equation just as s does
    assert not ed25519.verify(public, b"m", signature[:32] + (s + L).to_bytes(32, "little"))
    assert not ed25519.verify(public, b"m", signature[:32] + L.to_bytes(32, "little"))


def test_wrong_lengths_are_refused() -> None:
    private, public = _key()
    signature = private.sign(b"m")
    for bad in (b"", signature[:63], signature + b"\0"):
        assert not ed25519.verify(public, b"m", bad)
    for bad in (b"", public[:31], public + b"\0"):
        assert not ed25519.verify(bad, b"m", signature)


def test_a_point_written_non_canonically_is_refused() -> None:
    # a y below 19 can also be written y + p in 255 bits: only the first way is taken
    found = 0
    for y in range(19):
        for sign in (0, 1):
            if ed25519.decode_point(_encoded(y, sign)) is not None:
                found += 1
                assert ed25519.decode_point(_encoded(y + P, sign)) is None
    assert found


def test_low_order_points_are_refused() -> None:
    order_8 = ["26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05",
               "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"]
    points = [bytes.fromhex(h) for h in order_8]
    points += [_flip(p, 31, 0x80) for p in points]
    points += [_encoded(1), _encoded(1, 1), _encoded(P - 1), _encoded(P - 1, 1), _encoded(0), _encoded(0, 1)]
    for point in points:
        assert ed25519.decode_point(point) is None
    # as a key, the identity would accept R = [S]B for every message
    identity_key, s = _encoded(1), 1
    forged = _key()[1]
    assert not ed25519.verify(identity_key, b"anything", forged + s.to_bytes(32, "little"))


def test_bytes_that_are_no_point_are_refused() -> None:
    assert sum(ed25519.decode_point(_encoded(y)) is None for y in range(2, 40)) > 5


def _openssl(public: bytes, message: bytes, signature: bytes) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, message)
    except (InvalidSignature, ValueError):
        return False
    return True


@pytest.mark.slow
def test_the_same_answers_as_the_cryptography_library() -> None:
    rng = random.Random(8032)
    for number in range(500):
        private, public = _key(number)
        message = rng.randbytes(rng.randrange(0, 200))
        signature = private.sign(message)
        assert ed25519.verify(public, message, signature) and _openssl(public, message, signature)
        forged = [(public, message + b"!", signature),
                  (public, message, _flip(signature, rng.randrange(64), 1 << rng.randrange(8))),
                  (_flip(public, rng.randrange(32), 1 << rng.randrange(8)), message, signature),
                  (public, message, rng.randbytes(64))]
        for case in forged:
            assert ed25519.verify(*case) == _openssl(*case) is False
