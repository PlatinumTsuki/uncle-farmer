# Signed updates

The updater can check that a release was signed by a key the app knows. It is **switched off**, and
no key exists yet: `unclefarmer/update_keys.py` holds an empty list. Choosing where the key lives,
who holds it and when to turn the checking on is the maintainer's decision.

## What is protected, and what is not

The SHA-256 GitHub reports comes from the same answer as the download link, so it catches a damaged
download and nothing more. A signature made with a key kept outside GitHub also stops a release
published by someone who took over the repository, an account or a CI token. It does not help if the
private key leaks or the signing PC is compromised, it does not replace TLS or Windows code signing
(SmartScreen, antivirus), and it does not cover the first download of the app or a zip installed by
hand (check those with `verify_release.py`).

Expiry dates do not hold against someone who controls the server's answers (a proxy whose
certificate authority is installed on the PC, for instance). The server's `Date` header is not
signed, and it replaces a PC clock more than a day away from it, so it can bring back an expired
manifest or an expired key date. The signature itself, the withdrawn keys and the highest version
already seen still apply.

## The files of a signed release

Beside `UncleFarmer-<version>.zip`:

- `UncleFarmer-<version>.manifest.json`: product, version, channel, the zip's name, size and
  SHA-256, the size and SHA-256 of each file in it, issue and expiry times, a sequence number, and
  optionally `min_version` and `revoked_keys`.
- `UncleFarmer-<version>.manifest.sig`: Ed25519 signatures of the manifest's exact bytes. Never edit
  or reformat the manifest after signing.

Copies without the checking ignore both files.

## The setting

`update_signature` in `settings.json`:

- `off` (default): nothing is downloaded or checked beyond what was always done.
- `warn`: the signature is checked; a problem is written to the log and said, and the update goes on.
- `require`: a problem stops the update. It acts as `warn` when the app has no usable key, and a
  release with no signature is only refused once this copy has accepted a signed release of the same
  channel.

A copy remembers, in `logs/update-trust.json`, the highest sequence and version it accepted on each
channel and the withdrawn keys. Deleting the file loses that memory and nothing else.

## Making the keys

Make two: a **primary** key that signs releases, and a **backup** key that is kept offline, signs
nothing in normal use and is the only one that can withdraw another key.

```
uv run python sign_release.py new-key --key-id uf-2027 --role primary --out <folder outside the repository>\uf-2027.pem
uv run python sign_release.py new-key --key-id uf-backup --role backup --out <offline drive folder>\uf-backup.pem
```

Each command asks for a password, writes the private key protected by it, and prints the public entry
to add to `KEYS` in `unclefarmer/update_keys.py`. Only that public entry goes into the repository.
Set `valid_from` and `valid_until` there if the key should have dates.

## Backup

- Keep two copies of each private key file, on separate offline media, and the passwords apart from
  them (a password manager).
- A key that is lost cannot be made again.
- A key file other users of the PC can read is refused. After copying one back, restrict it, in
  PowerShell: `icacls <key file> /inheritance:r /grant:r "$($env:USERNAME):F"`. The refusal message
  gives the full command.
- `.gitignore` leaves out `*.pem`, but keep key files outside the repository all the same.

## Signing a release

The sequence number is per channel and only grows: use the last one plus one (it is in the previous
release's manifest). Signatures last 400 days on master and 45 on dev unless `--days` says otherwise.
A release that stays the latest past its expiry has to be signed again, with a higher sequence, and
the two files replaced.

For a stable release:

```
uv run python release.py 2.0.0 --notes-file notes.md --draft
uv run python sign_release.py sign dist\UncleFarmer-2.0.0.zip --channel master --sequence 12 --key uf-2027=<key file>
gh release upload v2.0.0 dist\UncleFarmer-2.0.0.manifest.json dist\UncleFarmer-2.0.0.manifest.sig
uv run python verify_release.py dist\UncleFarmer-2.0.0.zip
```

Then publish the draft. Attach each name once: a release with two manifests is refused as ambiguous.

CI signs nothing, and dev pre-releases are not signed. A key stored where a workflow can read it
would not protect against a changed workflow or a stolen token. If CI is ever to sign, use a
protected environment that needs a person's approval, and a key of its own for dev.

## Replacing and withdrawing a key

Planned replacement:

1. Add the new public key to `update_keys.py` and release that build, signed with the old key.
2. Sign the following releases with both (`--key` twice), so copies that skipped step 1 still accept
   them.
3. Later, sign with the new key only and remove the old entry.

If the primary key leaks:

1. Make a new primary key, replace the leaked entry with it in `update_keys.py`, and build.
2. Sign that release with the **backup** key and `--revoke <leaked key id>`. Copies remember the
   withdrawal.
3. For a transition period, sign **every** following release with both the new primary and the
   backup key (`--key` twice), and repeat `--revoke <leaked key id>` on each. A copy that skipped
   the release of step 2 doesn't know the new key: it accepts these through the backup key and
   remembers the withdrawal from them.
4. Only after that period, sign with the new primary alone. A copy that skipped all of those
   releases has to be updated by hand, or with `update_signature` set to `off`.
5. Tell the players.

If both keys are lost or leaked, the checking can't recover by itself: players set
`update_signature` to `off`, or install a new version by hand.

## Trying it with test keys

A copy run from source (never the built app) also trusts the public keys in the JSON file named by
`UNCLEFARMER_UPDATE_TEST_KEYS`, a list of entries shaped like those of `update_keys.py`. Never put a
test key in `update_keys.py`.
