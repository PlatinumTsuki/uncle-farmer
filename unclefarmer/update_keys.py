"""The public keys an update's manifest may be signed with (update_trust.py). Public keys only:
a private key never belongs in this repository.

A public key below is the text between the quotes of the "public_key" line that
`sign_release.py new-key` prints (docs/UPDATER_SIGNING.md, "Setting up the signing of development
builds"). An empty one counts for nothing: with both empty the app holds no key and every update
goes as it did before there was any signing.

With no usable key, the update_signature setting's "require" acts as "warn", so no configuration
of this file blocks updates.

A key_id names one key for good. Copies remember a withdrawn key by that name, so a new key, above
all one that replaces a leaked key, gets a name never used before (uf-dev-2, then uf-dev-3): under
a withdrawn name it would count as withdrawn, and the checking would stop without a word.

A key is one entry of KEYS:

    {"key_id": "...",           # the name the signature file uses for it
     "public_key": "...",       # the 32 bytes of the Ed25519 public key, in base64
     "role": "primary",         # or "backup": kept offline, the only one that can withdraw a key
     "valid_from": "2027-01-01T00:00:00Z",     # "" for no start
     "valid_until": "",                        # "" for no end
     "channel": "dev"}          # the only channel it may sign; left out: both
"""

from __future__ import annotations

from typing import NotRequired, TypedDict


class TrustedKey(TypedDict):
    key_id: str
    public_key: str
    role: str
    valid_from: str
    valid_until: str
    channel: NotRequired[str]


# uf-dev-1: signs the development builds. Its private half is a GitHub secret, so it is never
# accepted for a stable release. A replacement needs a new key_id below (see above), not this one.
DEV_PUBLIC_KEY = "AlEzCYkFuFJ74pVYz+NcLWSJaZgHBH4aXQBKKibTDb8="
# uf-backup-1: kept offline, never on GitHub. The only one that can withdraw another key.
BACKUP_PUBLIC_KEY = "aejlavdHYJS6nxzVTCaMm8Nqts6O9BSut+b5WYoixRs="

_ENTRIES: list[TrustedKey] = [
    {"key_id": "uf-dev-1", "public_key": DEV_PUBLIC_KEY, "role": "primary", "valid_from": "", "valid_until": "",
     "channel": "dev"},
    {"key_id": "uf-backup-1", "public_key": BACKUP_PUBLIC_KEY, "role": "backup", "valid_from": "",
     "valid_until": ""},
]
KEYS: list[TrustedKey] = [key for key in _ENTRIES if key["public_key"]]


def lists_dev_key() -> bool:
    """A key that signs development builds is listed: CI (sign_release.py, ci_build.py) then warns
    when one goes out unsigned, since the copies holding the key will. Standard library only."""
    return any(k["role"] == "primary" and k.get("channel", "") in ("", "dev") for k in KEYS)
