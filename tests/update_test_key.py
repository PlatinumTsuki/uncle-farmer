"""TEST ONLY signing keys and manifests for the signed-update tests. Their private halves are
public knowledge (the seeds are right here), so they must never be among unclefarmer/update_keys.py."""

import base64
import hashlib
import json
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from unclefarmer.update_keys import TrustedKey

PRIMARY = "TEST-ONLY-DO-NOT-TRUST"
BACKUP = "TEST-ONLY-DO-NOT-TRUST-BACKUP"
OTHER = "TEST-ONLY-DO-NOT-TRUST-OTHER"
STABLE = "TEST-ONLY-DO-NOT-TRUST-STABLE"


def private(key_id: str) -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(hashlib.sha256(key_id.encode()).digest())


def public_bytes(key_id: str) -> bytes:
    return private(key_id).public_key().public_bytes_raw()


def trusted(key_id: str = PRIMARY, role: str = "primary", valid_from: str = "", valid_until: str = "") -> TrustedKey:
    return {"key_id": key_id, "public_key": base64.b64encode(public_bytes(key_id)).decode(), "role": role,
            "valid_from": valid_from, "valid_until": valid_until}


KEYS = [trusted(PRIMARY), trusted(BACKUP, "backup")]
ZIP = b"not really a zip"


def fields(**changed: Any) -> dict[str, Any]:
    return {"format": 1, "product": "UncleFarmer", "version": "2.0.0", "channel": "master",
            "asset": "UncleFarmer-2.0.0.zip", "size": len(ZIP), "sha256": hashlib.sha256(ZIP).hexdigest(),
            "issued_at": "2030-01-01T00:00:00Z", "expires_at": "2031-01-01T00:00:00Z", "sequence": 7,
            **changed}


def encode(value: Any) -> bytes:
    return json.dumps(value, indent=2).encode()


def sign(data: bytes, *key_ids: str) -> bytes:
    return encode({"signatures": [{"key_id": k, "signature": base64.b64encode(private(k).sign(data)).decode()}
                                  for k in (key_ids or (PRIMARY,))]})
