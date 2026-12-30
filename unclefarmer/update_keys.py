"""The public keys an update's manifest may be signed with (update_trust.py). Public keys only:
a private key never belongs in this repository.

A public key below is the text between the quotes of the "public_key" line that
`sign_release.py new-key` prints (docs/UPDATER_SIGNING.md, "Setting up the signing of development
builds"). An empty one counts for nothing: with all of them empty the app holds no key and every
update goes as it did before there was any signing.

Once a key is listed for a channel, development builds or stable releases, a copy refuses every
release of that channel that isn't signed by it or by the backup key, and never goes back on that. A
mistake in this file can leave the players of a version without updates, so it only changes as the
guide says.

A key_id names one key for good. Copies remember a withdrawn key by that name, so a new key, above
all one that replaces a leaked key, gets a name never used before (uf-dev-2, then uf-dev-3): under
a withdrawn name it would count as withdrawn, and copies would refuse what it signs.

CI reads this file in the versions already published to know what their copies accept, and never runs
it (ci_build.py, literal_keys): below, only plain values, and KEYS made as it is.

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


# uf-dev-1: signs the development builds and nothing else, in CI's run on dev. Its private half is a
# GitHub secret, so it is never accepted for a stable release. A replacement needs a new key_id below
# (see above), not this one. Never empty it: the copies out there refuse unsigned development builds.
DEV_PUBLIC_KEY = "AlEzCYkFuFJ74pVYz+NcLWSJaZgHBH4aXQBKKibTDb8="
# uf-backup-1: kept offline, never on GitHub. The only one that can withdraw another key.
BACKUP_PUBLIC_KEY = "aejlavdHYJS6nxzVTCaMm8Nqts6O9BSut+b5WYoixRs="
# uf-stable-1: signs the stable releases and nothing else, in CI's run on master. While it is empty
# they are neither signed nor checked. Never empty it again once a version has gone out with it: the
# copies of that version refuse unsigned stable releases for good.
STABLE_PUBLIC_KEY = ""

_ENTRIES: list[TrustedKey] = [
    {"key_id": "uf-dev-1", "public_key": DEV_PUBLIC_KEY, "role": "primary", "valid_from": "", "valid_until": "",
     "channel": "dev"},
    {"key_id": "uf-backup-1", "public_key": BACKUP_PUBLIC_KEY, "role": "backup", "valid_from": "",
     "valid_until": ""},
    {"key_id": "uf-stable-1", "public_key": STABLE_PUBLIC_KEY, "role": "primary", "valid_from": "",
     "valid_until": "", "channel": "master"},
]
KEYS: list[TrustedKey] = [key for key in _ENTRIES if key["public_key"]]


def names_signer(keys: list[TrustedKey], channel: str) -> bool:
    """These keys hold one that signs the releases of this channel: none of them may go out unsigned
    any more. Any text counts, a mistyped one too: that is for CI to stop at."""
    return any(k["role"] == "primary" and k.get("channel", "") in ("", channel) for k in keys)


def lists_dev_key() -> bool:
    """names_signer() for development builds, with this version's own list (CI's run on dev)."""
    return names_signer(KEYS, "dev")


def lists_stable_key() -> bool:
    """The same for stable releases (CI's run on master, release.py)."""
    return names_signer(KEYS, "master")
