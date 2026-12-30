# Signed updates

The updater can check that a release was signed by a key the app knows. Signing is prepared for the
**development builds** first: CI signs them once the keys below are made. Stable releases are not
signed and not checked yet. Until public keys are in `unclefarmer/update_keys.py`, the app holds no
key and every update goes as before.

## What is protected, and what is not

The SHA-256 GitHub reports comes from the same answer as the download link, so it catches a damaged
download and nothing more. A signature also covers a release whose files were replaced, or an answer
tampered with on the way, by someone who doesn't hold the key. It does not help if the private key
leaks or the signing PC is compromised, it does not replace TLS or Windows code signing
(SmartScreen, antivirus), and it does not cover the first download of the app or a zip installed by
hand (check those with `verify_release.py`).

The development builds' key is a repository secret. Someone who can push to the repository can write
a workflow that reads it, so it does not protect against them. That is why it signs development
builds only (the app refuses it for a stable release), why the backup key never goes to GitHub, and
why stable releases are to get a key of their own, kept outside GitHub. The repository's owner can
narrow this: move the two secrets into an environment restricted to the `dev` branch and name it in
the `sign-dev` job.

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

## What a player's copy does

`update_signature` in `settings.json`:

- `off` (default): a stable release is downloaded as always. A development build is still checked as
  in `warn`, once the app holds a key that signs development builds.
- `warn`: the signature is checked; a problem is written to the log and said, and the update goes on.
  An expired signature is only written to the log, since the player can do nothing about it; the zip
  and its files are still compared with what was signed.
- `require`: a problem stops the update. It acts as `warn` when the app has no usable key for the
  channel, and a release with no signature is only refused once this copy has accepted a signed
  release of the same channel. It is set by hand only and can block a player's updates: **do not use
  it yet**.

A warning is said once the download is done, and again after the restart, with the "Uncle Farmer is
updated to" message: the window closes right after the first time. The copy that downloads keeps it
in `logs/update-warnings.json`; the new one says it once and removes the file.

When the manifest, the downloaded zip and the files unpacked from it all pass, nothing is said;
`logs/updater/updater.log` gets the line `signed update <version>: signature ok, key uf-dev-1`.
Without that line, the release was not checked, or a warning beside it says what was wrong.

A copy remembers, in `logs/update-trust.json`, the highest sequence and version it accepted on each
channel and the withdrawn keys. Only a withdrawal signed by the backup key can bring a sequence down
(see "Replacing and withdrawing a key"). Deleting the file loses that memory and nothing else.

## Setting up the signing of development builds

Done once, by someone with write access to the repository. In PowerShell, in the repository's folder.
`<owner>` is the account the repository belongs to. The GitHub CLI (`gh auth login`) must be signed in.

**Do the steps in this order**: the secrets first, the public keys last. A build that holds the keys
but was not signed warns its players at every update.

1. Get the tools:

   ```powershell
   uv sync
   New-Item -ItemType Directory -Force "$HOME\uf-keys"
   ```

2. Make the primary key, the one CI signs with. It asks for a password twice (nothing is shown while
   you type). It needs 12 characters or more: make a long one in a password manager and keep it there.
   To paste it in a classic console window, click the right mouse button. Ctrl+V there can type an
   invisible character instead, which is refused.

   ```powershell
   uv run python sign_release.py new-key --key-id uf-dev-1 --role primary --channel dev --out "$HOME\uf-keys\uf-dev-1.pem" | Tee-Object "$HOME\uf-keys\uf-dev-1.public.txt"
   ```

3. Make the backup key, with another password. It never goes to GitHub: keep it offline (a USB
   drive; replace `E:` with its letter).

   ```powershell
   uv run python sign_release.py new-key --key-id uf-backup-1 --role backup --out "E:\uf-backup-1.pem" | Tee-Object "$HOME\uf-keys\uf-backup-1.public.txt"
   ```

4. Make the two repository secrets. The first sends the key file's text; the second asks for the
   password of step 2 (paste it, with a right click in a classic console window, then Enter).

   ```powershell
   Get-Content -Raw "$HOME\uf-keys\uf-dev-1.pem" | gh secret set UPDATE_SIGNING_KEY_DEV --repo <owner>/uncle-farmer
   gh secret set UPDATE_SIGNING_PASSWORD_DEV --repo <owner>/uncle-farmer
   gh secret list --repo <owner>/uncle-farmer
   ```

   The list shows both names. GitHub never shows their values again.

5. In `unclefarmer/update_keys.py`, put the `public_key` text of `uf-dev-1.public.txt` between the
   quotes of `DEV_PUBLIC_KEY`, and that of `uf-backup-1.public.txt` in `BACKUP_PUBLIC_KEY`. Then
   check the list and open a pull request into `dev`:

   ```powershell
   uv run pytest tests/test_ci_signing.py -q
   ```

6. After the merge, the run's **Sign the dev build** job says `the development build is signed with
   uf-dev-1`, and the pre-release has the two extra files. Check them as a player's copy would
   (`<version>` is the pre-release's, without the `v`):

   ```powershell
   gh release download v<version> --repo <owner>/uncle-farmer --dir "$HOME\uf-check"
   uv run python verify_release.py "$HOME\uf-check\UncleFarmer-<version>.zip"
   ```

7. To see a copy check it: a copy only checks once it holds the keys itself, so updating *to* the
   first build with them checks nothing. Publish one more build (below), update to it from the Dev
   channel, and look for `signature ok` in `logs/updater/updater.log`.

If CI can't sign (a secret missing, a wrong password, a key the app doesn't list), the job says why
and the build is published unsigned. Players on the Dev channel are warned and update all the same.
Once `update_keys.py` lists a key for development builds, the run's summary page shows this as
warnings, from the signing and from the publishing job. The run still passes, so look for them.

One mistake publishes nothing: the secret's key listed in `update_keys.py` as anything but the
development builds' own key (the two public keys swapped, or the backup key put in the secret).
Copies would trust the key CI holds as more than it is, as the backup key for instance. The signing
job says so in an error and the publishing job fails. Fix `update_keys.py` in a new pull request;
running the same run again cannot help. If the secret holds the backup private key, delete the
secret at once and treat that key as exposed: remove its entry and make a new backup key under a new
name (`uf-backup-2`).

A development build's signature lasts 45 days. After that, a copy only writes to its log that the
signature has expired (unless set to `require`). If `dev` gets nothing for that long, run the
workflow again to publish a freshly signed build:

```powershell
gh workflow run ci.yml --ref dev --repo <owner>/uncle-farmer
```

## Backup

- Keep two copies of each private key file, on separate offline media, and the passwords apart from
  them (a password manager).
- A key that is lost cannot be made again.
- A key file other users of the PC can read is refused. After copying one back, restrict it, in
  PowerShell: `icacls <key file> /inheritance:r /grant:r "$($env:USERNAME):F"`. The refusal message
  gives the full command.
- `.gitignore` leaves out `*.pem`, but keep key files outside the repository all the same.

## Signing a release by hand

The sequence number is per channel and only grows: a copy refuses one lower than it has seen (a
backup key's withdrawal is the exception, below). For a stable release, use the last one plus one
(it is in the previous release's manifest); for a development build, the number after `-dev.` in its
version, as CI does. Signatures last 400 days on master and 45 on dev unless `--days` says otherwise.
A release that stays the latest past its expiry has to be signed again, and the two files replaced.

A stable release needs a key for the `master` channel, made as above with `--channel master` and
listed in `update_keys.py`; there is none yet. Then:

```
uv run python release.py 2.0.0 --notes-file notes.md --draft
uv run python sign_release.py sign dist\UncleFarmer-2.0.0.zip --channel master --sequence 12 --key <name>=<key file>
gh release upload v2.0.0 dist\UncleFarmer-2.0.0.manifest.json dist\UncleFarmer-2.0.0.manifest.sig
uv run python verify_release.py dist\UncleFarmer-2.0.0.zip
```

Then publish the draft. Attach each name once: a release with two manifests is refused as ambiguous.

CI never signs a stable release.

## Replacing and withdrawing a key

**A key's name (`key_id`) belongs to one key, for good.** Copies remember a withdrawn key by its
name: a new key put under the name of a withdrawn one counts as withdrawn, and those copies stop
checking without saying a word. Give every new key a name never used before (`uf-dev-2`, then
`uf-dev-3`).

Planned replacement of the development builds' key:

1. Add the new public key to `update_keys.py` (a new `key_id`, `uf-dev-2`, with `"channel": "dev"`)
   and merge it: that build is still signed with the old key.
2. Some days later, replace the two secrets with the new key and its password. A copy that skipped
   step 1 is warned once and updates all the same.
3. Later, remove the old entry.

If the development builds' key leaks:

1. Delete the two secrets at once.
2. Make a new primary key **under a new name**, never the leaked key's (after `uf-dev-1`, take
   `uf-dev-2`):

   ```powershell
   uv run python sign_release.py new-key --key-id uf-dev-2 --role primary --channel dev --out "$HOME\uf-keys\uf-dev-2.pem" | Tee-Object "$HOME\uf-keys\uf-dev-2.public.txt"
   ```

   In `update_keys.py`, replace the leaked entry with the new one: both its `key_id` and its public
   key. Merge. The build is published unsigned, with a warning.
3. Sign that build by hand with the **backup** key and `--revoke <leaked key id>`, and add the two
   files to its pre-release. `<N>` is the number after `-dev.` in its version. Copies remember the
   withdrawal, and take `<N>` as the last sequence seen, however high the stolen key had pushed it.

   ```powershell
   gh release download v<version> --repo <owner>/uncle-farmer --dir "$HOME\uf-sign"
   uv run python sign_release.py sign "$HOME\uf-sign\UncleFarmer-<version>.zip" --channel dev --sequence <N> --key uf-backup-1=E:\uf-backup-1.pem --revoke uf-dev-1
   gh release upload v<version> "$HOME\uf-sign\UncleFarmer-<version>.manifest.json" "$HOME\uf-sign\UncleFarmer-<version>.manifest.sig" --repo <owner>/uncle-farmer --clobber
   ```

4. Set the two secrets with the new key: CI signs the following builds with it.
5. Tell the players. A copy that skipped the build of step 3 doesn't know the new key: it is warned
   (or, set to `require`, has to be set to `off` for one update).

If both keys are lost or leaked, the checking can't recover by itself: players set
`update_signature` to `off`, or install a new version by hand.

## Trying it with test keys

A copy run from source (never the built app) also trusts the public keys in the JSON file named by
`UNCLEFARMER_UPDATE_TEST_KEYS`, a list of entries shaped like those of `update_keys.py`. Never put a
test key in `update_keys.py`.
