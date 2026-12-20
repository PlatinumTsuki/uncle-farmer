"""The public keys an update's manifest may be signed with (update_trust.py). Public keys only:
a private key never belongs in this repository.

The list is empty until the maintainer puts keys here. With no usable key, the update_signature
setting's "require" acts as "warn", so no configuration of this file blocks updates.

A key is one entry:

    {"key_id": "...",           # the name the signature file uses for it
     "public_key": "...",       # the 32 bytes of the Ed25519 public key, in base64
     "role": "primary",         # or "backup": kept offline, the only one that can withdraw a key
     "valid_from": "2027-01-01T00:00:00Z",     # "" for no start
     "valid_until": ""}                        # "" for no end
"""

from __future__ import annotations

from typing import TypedDict


class TrustedKey(TypedDict):
    key_id: str
    public_key: str
    role: str
    valid_from: str
    valid_until: str


KEYS: list[TrustedKey] = []
