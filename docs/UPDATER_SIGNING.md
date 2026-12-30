# Signed updates

The updater checks that a release was signed by a key the app knows, and refuses one that wasn't. There are
three keys, and `unclefarmer/update_keys.py` lists their public halves:

- `uf-dev-1` signs the **development builds**, in CI's run on `dev`.
- `uf-stable-1` signs the **stable releases**, in CI's run on `master`.
- `uf-backup-1` is kept offline. It can sign in place of either, and withdraw them.

Both channels work the same way, in the app and in CI. While a channel's line in `update_keys.py` is empty, its
releases are neither signed nor checked, and everything goes as before there was any signing. Once a version has
gone out with the key, its copies take signed releases of that channel only, **for good**.

The development builds come first, as a rehearsal with fewer players: they are signed and checked today, and the
stable releases follow once their key is made.

## What is protected, and what is not

The SHA-256 GitHub reports comes from the same answer as the download link, so it catches a damaged
download and nothing more. A signature also covers a release whose files were replaced, or an answer
tampered with on the way, by someone who doesn't hold the key. It does not help if the private key
leaks or the signing PC is compromised, it does not replace TLS or Windows code signing
(SmartScreen, antivirus), and it does not cover the first download of the app or a zip installed by
hand (check those with `verify_release.py`).

The two keys CI signs with are repository secrets. Someone who can push to the repository can write
a workflow that reads them, so they do not protect against that person. That is why each signs its
own channel only (the app refuses the development builds' key for a stable release), and why the
backup key never goes to GitHub. The repository's owner can narrow this: move the stable key's two
secrets into an environment restricted to the `master` branch and name it in the `sign-stable` job
(`environment: <name>`), and the same for `dev` and `sign-dev`. A push to any other branch then
can't read them.

Before CI publishes a development build or drafts a stable release, it reads in the tags of the published
versions which keys their copies hold. It never runs what it reads there. An administrator should also stop
the tags of the stable releases from being moved, with the tag ruleset that stands beside the branch
rulesets (`.github/rulesets/stable-tags.json`; `CONTRIBUTING.md`, "Branch protection").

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

**A development build or a stable release is always checked** once the app lists the key of its channel. No
setting changes that (`update_signature` in `settings.json`, from earlier versions, does nothing any more):

- With no signature, a false one, one by a key the copy doesn't know or that was withdrawn, a
  signature made for another release, or files that aren't the signed ones, the update stops. That
  holds for the first signed release a copy meets too, and when the app's own list of keys can't be read.
- When the signature files can't be downloaded, it stops as well, after three tries that wait longer each
  time.
- An expired signature never stops it. It is written to the log, and the zip and its files are still
  compared with what was signed.

The two signature files are fetched and checked first, before a bot is stopped or a game is closed. A release
that a copy would refuse is not offered when the app starts: the reason goes to `logs/updater/updater.log`, and
**Help, Check for updates** says it. When the files just can't be fetched at that moment, the release is offered
all the same.

A refusal says why, leaves the installed copy as it was, and the same update can be tried again at
any time. A player can always update by hand instead, which needs no signature (`docs/USER_GUIDE.md`,
"Updating manually").

When the manifest, the downloaded zip and the files unpacked from it all pass, nothing is said;
`logs/updater/updater.log` gets the line `signed update <version>: signature ok, key uf-dev-1`.
Without that line, the release was not checked, or its signature had expired, which the log says.

Not every copy out there refuses. Those from before `1.2.5-dev.735` check nothing. That build, and the few
after it that still did so, only warn, and install the new build all the same: their warning goes into
`logs/update-warnings.json`, and the build that starts next says it once and removes the file. All of them keep
updating as before, until they run a build that refuses.

A copy remembers, in `logs/update-trust.json`, the highest sequence and version it accepted on each
channel and the withdrawn keys. It does so once the unpacked files have passed too: a release refused for
its files leaves no mark. Only a withdrawal signed by the backup key can bring the sequence and the version
down, and the version never below the installed one (see "Replacing and withdrawing a key"). Deleting the
file loses that memory and nothing else: it is what to do on a copy that wrongly says a release is older
than one it has already seen.

## Setting up the signing of development builds

Done once, by someone with write access to the repository. In PowerShell, in the repository's folder.
`<owner>` is the account the repository belongs to. The GitHub CLI (`gh auth login`) must be signed in.

**Do the steps in this order**: the secrets first, the public keys last. From the first build that holds the keys,
CI publishes nothing that it can't sign.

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

What the run on `dev` does (`sign-dev`, then `publish-dev`):

- `sign-dev` holds the secrets and only signs. A missing secret, a wrong password, a key that isn't listed or is
  listed as something else, a zip that isn't the one the build job made: the run fails and says why. A build that
  is already published is not signed again.
- `publish-dev` holds no secret. It takes the zip and its signature with the app's own code, as a player's copy
  does: with the keys of the new build, and with those of the versions already published. When copies of the newest
  development build would refuse it, the run fails. Older builds and stable versions whose copies would refuse it
  are named in a warning.
- Then it publishes the pre-release. It never replaces one that is already published.

**When either fails, nothing is published**, and the previous pre-release stays the newest one. Fix the cause, then:

- **Run the failed jobs again** when nothing in the repository had to change: a secret was missing or wrong, GitHub
  or the network failed, a tag stood in the way. The run keeps its commit, its number and the build it made, and
  reads the secrets as they are now. On the run's page it is **Re-run failed jobs**, or:

  ```powershell
  gh run rerun <run id> --failed --repo <owner>/uncle-farmer
  ```

- **Merge the fix** when a file had to change. The merge starts a new run by itself; the old one still has the old
  files, so running it again cannot help.
- **Start a new run** when there is nothing to merge and the old run can't be used: its build is gone (it is kept
  for 14 days, and a run can be run again for 30), or it was started by a merge that Dependabot made
  (`CONTRIBUTING.md`, "Dependabot"). It builds the newest commit of `dev` under a new number:

  ```powershell
  gh workflow run ci.yml --ref dev --repo <owner>/uncle-farmer
  ```

Leave the failed run alone when a newer one is in progress or has published its build. That build has the same changes
and more, running the old one again could cancel a run in progress on `dev`, and CI never publishes a build after a
newer one.

The run on `dev` of a fork fails too, since a fork has no secrets. To publish builds of its own, it needs its own keys
in `update_keys.py` and the secrets that go with them.

While `update_keys.py` lists no key for development builds, they are published unsigned. Never go back to that by
emptying `DEV_PUBLIC_KEY`: the copies out there would refuse those builds, and `publish-dev` stops them.

One mistake needs a new commit: the secret's key listed in `update_keys.py` as anything but the development
builds' own key (the two public keys swapped, or the backup key put in the secret). Copies would trust the key CI
holds as more than it is, as the backup key for instance. Fix `update_keys.py` in a new pull request; running the
same run again cannot help. If the secret holds the backup private key, delete the secret at once and treat that
key as exposed ([The backup key](#the-backup-key)).

A development build's signature lasts 45 days. After that, copies still take the build, and only write to their log
that the signature has expired. To publish a freshly signed build all the same, start a new run (running the old one
again changes nothing, since its build is published):

```powershell
gh workflow run ci.yml --ref dev --repo <owner>/uncle-farmer
```

## Setting up the signing of stable releases

Done once, as above, and **in this order**: the secrets first, the public key last. The tools and the
`uf-keys` folder are those of the development builds' step 1.

1. Make the key, with a password of its own:

   ```powershell
   uv run python sign_release.py new-key --key-id uf-stable-1 --role primary --channel master --out "$HOME\uf-keys\uf-stable-1.pem" | Tee-Object "$HOME\uf-keys\uf-stable-1.public.txt"
   ```

2. Copy the key file to two offline places, and check that the backup key is still at hand: from now
   on it is what saves the players' updates if this one is lost (see [Backup](#backup)).

3. Make the two repository secrets. The second command asks for the password of step 1:

   ```powershell
   Get-Content -Raw "$HOME\uf-keys\uf-stable-1.pem" | gh secret set UPDATE_SIGNING_KEY_MASTER --repo <owner>/uncle-farmer
   gh secret set UPDATE_SIGNING_PASSWORD_MASTER --repo <owner>/uncle-farmer
   gh secret list --repo <owner>/uncle-farmer
   ```

4. In `unclefarmer/update_keys.py`, put the `public_key` text of `uf-stable-1.public.txt` between the
   quotes of `STABLE_PUBLIC_KEY`, then check the list and open a pull request into `dev`:

   ```powershell
   uv run pytest tests/test_ci_signing.py tests/test_stable_signing.py -q
   ```

5. An administrator of the repository adds the tag ruleset, if that isn't done yet (`CONTRIBUTING.md`,
   "Branch protection").

6. Release the next stable version (`CONTRIBUTING.md`, "Releasing"). The run on `master` signs it,
   checks it and makes a draft release. Before publishing it, check it once by hand:

   ```powershell
   gh release download v<version> --repo <owner>/uncle-farmer --dir "$HOME\uf-check"
   uv run python verify_release.py "$HOME\uf-check\UncleFarmer-<version>.zip"
   ```

The copies players have before that version hold no stable key and update to it as before. From that
version on, a copy takes signed stable releases only, **for good**: `STABLE_PUBLIC_KEY` must never be
emptied again, and no stable release may be published by hand without a signature.

What the run on `master` does (`sign-stable`, then `draft-stable`):

- `sign-stable` holds the secrets and only signs. A missing secret, a wrong password, a key that isn't
  listed or is listed as something else, a zip that isn't the one the build job made: the run fails, and
  there is no draft. A version that is already published is not signed.
- `draft-stable` holds no secret. It takes the zip and its signature with the app's own code, as a
  player's copy does: with the keys of the new build, and with those of the versions already published.
  When copies of the newest stable release would refuse the update, the run fails. Older versions and
  development builds whose copies would refuse it are named in a warning.
- Then it makes the draft of `v<version>`, in place of an earlier draft of the same version. It never
  replaces a draft of a later run, nor one signed by hand: it fails and says so. When `v<version>` is
  already published, it changes nothing and says so.

After a failure, publish nothing by hand. A draft that an earlier run made may still be there: the run's summary
names it. It lacks this run's changes. Fix the cause, then do as for a development build:

- **Run the failed jobs again** when nothing in the repository had to change: a secret, GitHub or the network, or a
  draft that had to be deleted first.
- **Merge the fix into `master`** when a file had to change. The merge starts a new run.
- **Start a new run** when there is nothing to merge and the old run is more than 30 days old, too old for GitHub to
  run it again. The new run's draft takes the place of an earlier one of the same version:

  ```powershell
  gh workflow run ci.yml --ref master --repo <owner>/uncle-farmer
  ```

None of the three helps when the copies of the newest release don't know the key that CI signs with, on either
channel: that build has to be signed by hand ([Replacing and withdrawing a key](#replacing-and-withdrawing-a-key)).

**The signatures carry the run's number**, and a copy refuses a lower one than it has seen. Those numbers
belong to the workflow file `ci.yml` in this repository: renaming it, or moving to another repository,
starts them again at 1, and every copy, on either channel, would refuse what follows. If that ever has to be done,
first make CI add a fixed number above the last one used (`--sequence` in the `sign-dev` and `sign-stable` jobs,
what `confirmed_number` in `ci_build.py` expects, and `run_number` there for the versions of the development
builds).

## Backup

- Keep two copies of each private key file, on separate offline media, and the passwords apart from
  them (a password manager).
- A key that is lost cannot be made again.
- A key file other users of the PC can read is refused. After copying one back, restrict it, in
  PowerShell: `icacls <key file> /inheritance:r /grant:r "$($env:USERNAME):F"`. The refusal message
  gives the full command.
- `.gitignore` leaves out `*.pem`, but keep key files outside the repository all the same.

## Signing a stable release with the backup key

When the stable key is lost or withdrawn, or older copies don't know the new one yet. The backup key
is known to every copy that checks stable releases. CI has built the zip, and its signing or its check
has failed; the build is kept with the run for 90 days.

1. Find the run on `master`, and in it its build's name, `UncleFarmer-master-<version>-<short sha>`. Fetch
   the build into an empty folder. `<run id>` is the long number of the run's address, not its short number:

   ```powershell
   gh run list --repo <owner>/uncle-farmer --workflow ci.yml --branch master --event push --limit 3
   gh run download <run id> --repo <owner>/uncle-farmer --name UncleFarmer-master-<version>-<short sha> --dir "$HOME\uf-stable"
   ```

2. Sign it with the backup key:

   ```powershell
   uv run python sign_release.py sign "$HOME\uf-stable\UncleFarmer-master-<version>-<short sha>.zip" --channel master --run <run id> --repo <owner>/uncle-farmer --key uf-backup-1=E:\uf-backup-1.pem
   ```

   Before it asks for the password, it asks GitHub about the run. It signs nothing unless that run belongs to
   this repository itself (a fork's pull request can come from a branch called `master` too), was started by a
   push to `master` or by hand there, built that very commit, and holds that very zip. The run's number becomes
   the sequence number: there is none to type.

3. Check it and make the draft, exactly as CI does, with the same questions about the run. This replaces a
   draft of the same version that CI made:

   ```powershell
   uv run python ci_build.py draft-stable --zip "$HOME\uf-stable\UncleFarmer-master-<version>-<short sha>.zip" --signature-dir "$HOME\uf-stable" --run <run id> --repo <owner>/uncle-farmer
   ```

   No run of CI replaces that draft, and neither does this command. To make it again, delete it on the
   Releases page first.

4. Publish the draft as usual, and put the backup key away.

`sign` refuses to write a signature that wouldn't pass the app's own check. A signature lasts 400 days for a
stable release and 45 for a development build. A stable release that stays the latest for longer needs
nothing: copies still take it. Never replace the files of a published release.

## Signing a development build by hand

When the development builds' key is lost or withdrawn, or when copies that don't know the new key yet must get
through. It goes as for a stable release, with the commands of the `dev` channel. The build is kept with its run for
14 days only.

1. Find the run on `dev`, and in it its build's name, `UncleFarmer-dev-<short sha>`. Fetch the build into an empty
   folder:

   ```powershell
   gh run list --repo <owner>/uncle-farmer --workflow ci.yml --branch dev --limit 3
   gh run download <run id> --repo <owner>/uncle-farmer --name UncleFarmer-dev-<short sha> --dir "$HOME\uf-dev"
   ```

2. When CI could sign and publish that build, delete its pre-release first: the files of a published build never
   change. Copies that already have it are not concerned, and the others see the build before it meanwhile.

   ```powershell
   gh release delete v<version> --repo <owner>/uncle-farmer --cleanup-tag --yes
   ```

3. Sign it, here with the backup key. `--key` can be repeated, to sign with several keys. The run's number becomes
   the sequence number, as for a stable release:

   ```powershell
   uv run python sign_release.py sign "$HOME\uf-dev\UncleFarmer-dev-<short sha>.zip" --channel dev --run <run id> --repo <owner>/uncle-farmer --key uf-backup-1=E:\uf-backup-1.pem
   ```

4. Check it and publish it, exactly as CI does:

   ```powershell
   uv run python ci_build.py publish-dev --zip "$HOME\uf-dev\UncleFarmer-dev-<short sha>.zip" --signature-dir "$HOME\uf-dev" --run <run id> --repo <owner>/uncle-farmer
   ```

**Only the newest build counts**: a copy is offered nothing else. When the build signed by hand is there to let older
copies through, merge nothing into `dev` for some days, so that they have the time to take it.

## Replacing and withdrawing a key

**A key's name (`key_id`) belongs to one key, for good.** Copies remember a withdrawn key by its
name: a new key put under the name of a withdrawn one counts as withdrawn, and those copies refuse
everything it signs. Give every new key a name never used before (`uf-dev-2`, then `uf-dev-3`).

A copy knows the keys of the version it runs. **A release signed with a new key only is refused by every copy
that doesn't have that key yet**, so a new key always comes in with a release that the old key or the backup key
signs. `publish-dev` and `draft-stable` stop a release that breaks this rule.

A copy that skipped that release stays without updates, whatever its channel, until a release comes that is signed
with a key it knows. Its player is told that the update "is signed with a key this copy doesn't know" by **Help,
Check for updates**, and can always update by hand (`docs/USER_GUIDE.md`, "Updating manually").

### The development builds' key

To replace a key that is **neither lost nor leaked**:

1. Make the new key, under a new name:

   ```powershell
   uv run python sign_release.py new-key --key-id uf-dev-2 --role primary --channel dev --out "$HOME\uf-keys\uf-dev-2.pem" | Tee-Object "$HOME\uf-keys\uf-dev-2.public.txt"
   ```

2. In `unclefarmer/update_keys.py`, add its entry beside the old one (`uf-dev-2`, with `"role": "primary"` and
   `"channel": "dev"`), and merge. CI still signs with the old key, so every copy takes that build and those after
   it, and learns the new key.
3. Leave the players some weeks to update: any build since step 2 will do. Then replace the two secrets with the new
   key and its password. From the next build on, CI signs with the new key only. Its run names in a warning the
   published versions whose copies would refuse that, stable ones included.
4. For the copies that took no build during those weeks, sign one build
   [by hand](#signing-a-development-build-by-hand) with both keys, and leave it the newest for some days. One good
   signature is enough for a copy, so all of them take it. Do it again when a player is still stuck:

   ```powershell
   uv run python sign_release.py sign "$HOME\uf-dev\UncleFarmer-dev-<short sha>.zip" --channel dev --run <run id> --repo <owner>/uncle-farmer --key "uf-dev-1=<old key file>" --key "uf-dev-2=<new key file>"
   ```

5. Later, remove the old entry.

If the key **leaks**:

1. Delete the two secrets at once. From then on CI publishes no development build. Check who can write to the
   repository, and delete every pre-release that doesn't come from a run on `dev`: copies would go on taking it,
   and `publish-dev` stops when one has a higher version.
2. Make a new key under a new name, as in step 1 above. In `unclefarmer/update_keys.py`, replace the leaked entry:
   `key_id` becomes `uf-dev-2`, and `DEV_PUBLIC_KEY` the new public key. Merge. The run on `dev` builds the app, then
   fails since it has no secrets: that is expected here.
3. Sign that build [by hand](#signing-a-development-build-by-hand) with the **backup** key and the withdrawal, and
   publish it. Every copy takes it, since they all know the backup key:

   ```powershell
   uv run python sign_release.py sign "$HOME\uf-dev\UncleFarmer-dev-<short sha>.zip" --channel dev --run <run id> --repo <owner>/uncle-farmer --key uf-backup-1=E:\uf-backup-1.pem --revoke uf-dev-1
   ```

   Copies remember the withdrawal and refuse the leaked key for good. They also take this version and its number as
   the last ones seen, however high the stolen key had pushed them.
4. Leave that build the newest for some days, then set the two secrets with the new key and its password: CI signs
   the following builds with it. Its warning names the versions whose copies would refuse them, those that skipped
   the build of step 3. As long as those copies matter, sign a build by hand in the same way from time to time,
   `--revoke uf-dev-1` included.

If the key is **lost** (the key file and its copies are gone, or its password), the two secrets still sign: replace it
calmly, as a key that is neither lost nor leaked, but with the backup key in place of the old one in step 4. When the
secrets are gone too, do as for a leaked key, without `--revoke`.

### The stable key

A new stable key comes in like a new key for the development builds, and `draft-stable` stops a release that skips a
step.

If the stable key is **lost**:

1. Make a new one under a new name (`--key-id uf-stable-2 --role primary --channel master`), as in "Setting up
   the signing of stable releases", and replace the two secrets.
2. In `unclefarmer/update_keys.py`, replace the lost entry: `key_id` becomes `uf-stable-2`, and
   `STABLE_PUBLIC_KEY` the new public key.
3. Release a new version. In the run on `master`, `draft-stable` fails and says that the copies of the
   newest stable release would refuse it: that is expected here.
4. [Sign that build with the backup key](#signing-a-stable-release-with-the-backup-key) and publish it.
   The copies that take it know the new key.
5. CI signs the following releases with the new key. A warning names the older versions whose copies
   would refuse them, those that skipped the release of step 4. As long as those copies matter, sign each
   release with the backup key in the same way: every copy takes it.

If the stable key **leaks**, delete its two secrets at once, then do the same with one more option:
`--revoke uf-stable-1` in the `sign` command of step 4, and each time the backup key signs after that.
Copies remember the withdrawal and refuse the leaked key for good. The withdrawal also sets back what they
remember: a false release with a very high number or version, signed with the stolen key, no longer keeps
them from taking the real ones. It never takes a copy below the version it has installed. Until a copy has
that release, whoever holds the leaked key could make it take a false one, but only from the repository's
own releases: check who can write to it, and what was published.

To replace a stable key that is **neither lost nor leaked**:

1. In `unclefarmer/update_keys.py`, add the new entry beside the old one (`uf-stable-2`, with
   `"role": "primary"` and `"channel": "master"`), and release a version. CI still signs it with the old key,
   so every copy takes it and learns the new one.
2. Replace the two secrets with the new key and its password. From the next release on, CI signs with the new
   key only. Its run names in a warning the versions whose copies would refuse that, development builds
   included: those that skipped the release of step 1.
3. As long as those copies matter, sign each release by hand **with both keys**, the old one and the new one, as
   in [Signing a stable release with the backup key](#signing-a-stable-release-with-the-backup-key). One good
   signature is enough for a copy, so all of them take it:

   ```powershell
   uv run python sign_release.py sign "$HOME\uf-stable\UncleFarmer-master-<version>-<short sha>.zip" --channel master --run <run id> --repo <owner>/uncle-farmer --key "uf-stable-1=<old key file>" --key "uf-stable-2=<new key file>"
   ```

4. Later, remove the old entry, and stop signing with the old key.

### The backup key

If the backup key is **lost**, make a new one (`uf-backup-2`) and replace its entry without waiting. Releases
stay signed with the stable key, and each copy learns the new backup key with its next update.

If the backup key **leaks**, it is the worst key to lose control of: it signs releases of both channels and
withdraws any key. It is no secret of GitHub, so there is none to delete there. Whoever holds it still has to
put a false release among the repository's own: check at once who can write to it, and what was published. Then
have the copies withdraw it. Only a backup key that a copy knows can do that, so the leaked key signs its own
withdrawal, beside the stable key, whose signature is the one that then counts:

1. Make a new backup key under a new name, kept offline as the first one was:

   ```powershell
   uv run python sign_release.py new-key --key-id uf-backup-2 --role backup --out "E:\uf-backup-2.pem" | Tee-Object "$HOME\uf-keys\uf-backup-2.public.txt"
   ```

2. In `unclefarmer/update_keys.py`, replace the leaked entry: `key_id` becomes `uf-backup-2`, and
   `BACKUP_PUBLIC_KEY` the new public key.
3. Release a new version. The run on `master` signs it and makes a draft. **Don't publish that draft**: it
   withdraws nothing.
4. Fetch that build and sign it by hand with both keys, the stable one from its offline copy
   ([Signing a stable release with the backup key](#signing-a-stable-release-with-the-backup-key), with this
   command in step 2):

   ```powershell
   uv run python sign_release.py sign "$HOME\uf-stable\UncleFarmer-master-<version>-<short sha>.zip" --channel master --run <run id> --repo <owner>/uncle-farmer --key "uf-stable-1=<key file>" --key uf-backup-1=E:\uf-backup-1.pem --revoke uf-backup-1
   ```

   It says that `uf-backup-1` is not listed in `update_keys.py`, and that none of the keys is listed there as a
   backup key. Both are expected here: the players' copies still list it.
5. Make the draft with `draft-stable`, which replaces the one of step 3, and publish it.
6. Copies that only follow the Dev channel need the same: sign one development build
   [by hand](#signing-a-development-build-by-hand) with
   `--key "uf-dev-1=<key file>" --key uf-backup-1=E:\uf-backup-1.pem --revoke uf-backup-1`, and leave it the newest for
   some days. While there is no stable key, this step is the whole withdrawal: do steps 1 and 2, merge, then this.
7. A copy that skips the release of step 5, or the build of step 6, still trusts the leaked key. As long as such
   copies matter, sign each stable release as in step 4, and a development build as in step 6 from time to time.
   Keep the leaked key file until then.

A copy that already took a false release in which the leaked key withdrew the stable key refuses what follows.
Its player has to update by hand (below).

### When every key is lost

When both a channel's own key and the backup key are gone, no release of that channel can be signed that today's copies
accept, and no setting makes them accept one. Every player then has to update by hand, once, which needs no signature:
close
Uncle Farmer and every game window, and unpack the new release over the same folder. Characters, plans and
settings stay in place (`README.md`, "Updating Uncle Farmer", and `docs/USER_GUIDE.md`, "Updating manually").
Tell the players where to get the zip.

The release itself needs new keys: make both under new names, replace both entries in `update_keys.py` and the
two secrets, and release a new version. `draft-stable` fails in CI, since the copies of the newest release
refuse it. Fetch the build and its signature from the run, and make the draft by hand:

```powershell
gh run download <run id> --repo <owner>/uncle-farmer --name UncleFarmer-master-<version>-<short sha> --dir "$HOME\uf-stable"
gh run download <run id> --repo <owner>/uncle-farmer --name signature-UncleFarmer-master-<version>-<short sha> --dir "$HOME\uf-stable\sign"
uv run python ci_build.py draft-stable --zip "$HOME\uf-stable\UncleFarmer-master-<version>-<short sha>.zip" --signature-dir "$HOME\uf-stable\sign" --run <run id> --repo <owner>/uncle-farmer --strand-older-copies
```

A run that was run again can hold several artifacts of the same name, and `gh run download` may then fetch a build and
a signature that don't belong together: the command says that a copy would refuse them. Fetch each by its id instead,
the last number of its address on the run's page, into an empty folder:

```powershell
uv run python ci_build.py fetch --id <artifact id> --out "$HOME\uf-stable" --repo <owner>/uncle-farmer
```

`--strand-older-copies` is for this case only. The copies installed by hand from that release on know the new
keys and update by themselves again.

For the development builds it goes the same way, with `UncleFarmer-dev-<short sha>` as the build's name, and
`publish-dev` in place of `draft-stable`. While the stable releases have a key that still signs, a player on the Dev
channel can also go back to the Master channel, and take the next stable release from there.

## Trying it with test keys

A copy run from source (never the built app) also trusts the public keys in the JSON file named by
`UNCLEFARMER_UPDATE_TEST_KEYS`, a list of entries shaped like those of `update_keys.py`. Never put a
test key in `update_keys.py`.
