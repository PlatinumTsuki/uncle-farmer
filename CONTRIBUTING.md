# Contributing to Uncle Farmer

Thanks for your interest in helping with Uncle Farmer!

Whether you're reporting a bug, fixing something, improving a translation, or sharing a useful map tip, your contribution helps make the bot better for everyone.

You don't need to contribute code to help. Every useful report, suggestion, and improvement is appreciated.

## Table of contents

- [Reporting a bug](#reporting-a-bug)
- [Contributing code](#contributing-code)
- [Development checks and tests](#development-checks-and-tests)
- [Dependencies](#dependencies)
- [CI/CD](#cicd)
- [Releasing](#releasing)
- [Translating](#translating)
- [Licence](#licence)

## Reporting a bug

Found something that doesn't work as expected? Please open an issue and tell us what happened.

Include as much of the following information as you can:

- What you did.
- What you expected to happen.
- What happened instead.
- Which map you were on.
- Which plan or script you were running.
- The log of your character from the `logs/chars` folder (and `logs/errors.log`, if it exists), if available.

Before sharing a log, please check it for private information. It may contain the names of players who sent your character private messages. You can remove those names before attaching the log.

If Uncle Farmer won't start or won't close, please include the relevant file:

- `logs/bootup.log` when startup fails.
- `logs/app/teardown.log` when shutdown fails.
- `logs/updater/updater.log` when an update fails.

Each startup and shutdown is recorded as a sequence of stages, from `BEGIN` to `END`. Failed stages include their traceback, which helps identify what went wrong.

### Bug report template

You can copy this template when opening an issue:

```text
## What happened?

Describe the problem.

## What did you expect to happen?

Describe what should have happened instead.

## Steps to reproduce

1.
2.
3.

## Game information

Map:
Plan or script:

## Logs

Attach the relevant log file, if available.
Remember to remove private player names before sharing it.
```

You don't have to fill in every section. Even a small report can help, especially if it includes clear steps to reproduce the problem.

## Contributing code

Ready to work on the code? Here's how to get started.

### 1. Fork the repository

Create your own fork of Uncle Farmer on GitHub.

Then create a branch for your changes from `dev`:

```powershell
git switch -c my-change dev
```

Replace `my-change` with a short name describing your work.

See [CI/CD](#cicd) for more information about the project's branches.

### 2. Set up the development environment

Follow the [Running from source](README.md#running-from-source) instructions in the README.

Once everything is set up, test your changes in the game whenever practical.

### 3. Follow the project's coding style

A few rules are especially important when working on Uncle Farmer.

**Screen readers come first.**

- Use native wx controls only.
- Create a label immediately before every field. Use `gui/common.py`'s `Form` for this.
- Keep labels short.
- Put units in brackets.
- Avoid special numeric codes such as `0 = off`. If a setting is optional, give it a checkbox.
- Never give two labels of one page the same Alt letter (the `&` in a label; the tab titles count as part of each
  page), and never two entries of one menu. Every entry of a menu has a letter (it is how a keyboard player reaches
  it without the arrow keys); a box on a page may go without one, but a check box or a button should have one when a
  letter of its own words is free on every page it is on (a text that is also said or written, such as a channel or a
  day, gets a lettered text of its own for the box, so the sentence stays plain).
  `uv run pytest tests/test_alt_letters.py tests/test_alt_letters_languages.py -k could_have -n0 -s` lists the boxes
  and buttons that could have a letter and have none, in each language; it is a report and never fails.
  `tests/test_alt_letters.py` and `tests/test_alt_letters_languages.py` check every window, menu and message box in
  every language. A new window class goes in `windows()` of `tests/alt_letters.py` (the test fails and says so
  when one is missing; `tests/test_ui_consistency.py` has a list of its own for margins and tab order); a box that
  is hidden until something happens, or a label that changes while the window is open, needs its states in `STATES`
  of `tests/alt_survey.py`. The menu of a list with the common keys (`ListGestures`) is read from the window, so
  each of its entries needs its letter too.
- Text that comes from the game or from a player (a name, a chat line) and goes into a label passes through
  `literal()` of `gui/common.py`: wx reads a single `&` in a label as an Alt letter, so the `&` would vanish and the
  next letter would become a shortcut.

**Make every player-facing string translatable.**

Every string the player sees must go through `_()`.

**Read the game instead of guessing.**

Prefer information provided by the game itself, such as its text and messages, rather than relying on fixed numbers in settings.

**Keep player information private.**

Nothing should leave the computer except for the explicitly permitted connections:

- Communication with the agent on `127.0.0.1`.
- The update check in `unclefarmer/updater.py`, which checks GitHub's latest release or release list on the Dev channel.

The update check sends no information about the player and can be turned off.

The agent must not log chat messages or packets.

**Keep personal details out of the code.**

Do not include character names, account details, or other players' names in code or comments. Use made-up examples instead.

## Development checks and tests

Before submitting a pull request, run the project's checks.

### 1. Install the dependencies

From the project folder, run:

```powershell
uv sync
```

This installs the exact package versions listed in `uv.lock` into `.venv`.

### 2. Run the checks

Run:

```powershell
uv run python check.py
```

The script runs:

- Ruff
- Pyright
- check-manifest
- pytest with coverage

It reports either `all checks passed` or which checks failed.

You can also run individual tools:

```powershell
uv run pytest
uv run ruff check .
uv run pyright
```

### 3. Understand the coverage requirements

The project has two coverage requirements:

- **78% overall coverage**, enforced by `fail_under` in `pyproject.toml`.
- **92% coverage for `unclefarmer/engine`**, enforced by `CORE_FLOOR` in `check.py`.

The engine has a higher requirement because the GUI has relatively few tests and should not hide regressions in the core engine.

A plain `uv run pytest` does not measure coverage. Use `--cov` when you want pytest to enforce the coverage requirement.

To skip the slower real-time tests:

```powershell
uv run python check.py --quick
```

### 4. Understand how the tests run

The test suite does not need the actual game.

It uses a pretend game to test fighting, walking, following, and other behavior. It also replays a recorded fight from `tests/data` and checks map data, translations, and CPU use.

The tests use:

- `pytest-xdist` to run tests in parallel.
- `pytest-randomly` to run tests in random order.

If you need to reproduce a failure, you can disable parallel execution and choose a specific random seed:

```powershell
uv run pytest -n0 --randomly-seed=123
```

Replace `123` with the seed you want to use.

### 5. Running specific tests

To skip tests marked as slow:

```powershell
uv run pytest -m "not slow"
```

These tests normally include CPU measurements and searches for real map routes.

Bot fights and waits use an injected clock, making them deterministic and fast.

Test data must remain anonymous. Use made-up player names and IDs.

#### The freeze tests: what a save must never lose

Everything the app keeps for a player (character profiles, plans, scripts, schedules, the character chain, the
transfer files, `settings.json`, `shortcuts.txt`, the results, the runs to carry on, the learned files, the market's
files, ...) is pinned by three test files, so that a change to the engine or to a window cannot lose or alter a player's
data without a test saying so:

- `tests/test_freeze_files.py` and `tests/test_freeze_learned.py` build each file the way a player's comes (written by
  the app, written by an older version with keys missing, edited in Notepad with a byte order mark and Windows line
  ends, written by a newer version with keys this one does not know) and check what a load followed by a save may
  change: a file the app wrote is the same bytes after another load and save, no value is lost or renamed except by a
  documented upgrade step, and the keys of a newer version stay. Every file the app writes again from its own model
  (schedules, the chain, the transfer files, the market list, the Before/After lists, the chat filters, the reply and
  goodbye lists and `shortcuts.txt`) carries over what it does not know: unknown keys of the file and of each row, rows
  it cannot use (a Before/After step of an action this version does not have stays in the list and fails when a run
  reaches it), the player's own comments (`unclefarmer/keepkeys.py` does it; tests/test_keepkeys*.py has the cases). A
  new file that is rebuilt from a model has to do the same, and its fixture here has a key and a row this version does
  not know. A file read just before it is written is waited for when another program holds it (`keepkeys.patiently`).
  Where a file deliberately drops something, that is pinned as it is, in a test whose docstring says "PINNED AS IT IS"
  (the lists of piece numbers of the transfer's state, a block of the wrong type).
- `tests/test_freeze_windows.py` opens each window that edits a file on the player's real choices (values that are not
  the defaults, a key a newer version wrote), presses its OK or Save without changing anything, and checks the file
  is the same, key set included. A window that must add something on a first OK has a test that says what.
- `tests/freeze_support.py` holds what they share (`put` writes a fixture with a byte order mark or Windows line ends;
  `differences` lists what a save lost or changed, all the way down).

A failing freeze test means a format changed. If the change is wanted, change the test in the same commit and say why;
a new kind of file, or a new key in an existing one, gets its fixture here.

### 6. Long-running tests

The project also includes a simulated game for testing longer runs.

`tests/simgame.py` acts as a pretend game behind the agent's own protocol. The real bot connects to it just as it would connect to the actual game, using the port file, authentication, and one-line-in, one-line-out communication.

It then runs a complete `Run`:

- Scanning
- Setup
- Script execution
- Fighting
- Results
- Shutdown

The simulator uses a real map with monsters that spawn, fight back, die, and drop loot.

Waiting advances the simulated game clock immediately. This means an hour of farming takes approximately 20 seconds.

`tests/test_simgame.py` runs ten simulated game minutes during every normal test run.

For longer tests, use the soak tests. These are skipped unless you explicitly request them.

Run the default soak test:

```powershell
uv run pytest --soak -m soak -n 0 -s tests/test_soak.py
```

To run an eight-hour simulated test:

```powershell
$env:UNCLEFARMER_SOAK_HOURS = "8"
uv run pytest --soak -m soak -n 0 -s tests/test_soak.py
```

The soak tests monitor:

- Memory usage at the start, middle, and end. Memory use should level off.
- Threads and open handles. They should return to their previous levels after every start and stop.
- Results compared with what actually happened in the simulated game. There should be no drift.
- `errors.log` and the `ERROR` lines of the character logs under `logs/chars`, which should remain empty (a run's crash goes to its character's log).
- Stuck walks, which should not occur.
- Keyboard keys, which every run must release before its connection closes.

The tests also inject faults, such as dropped connections, stalled or garbled responses, a killed character, and a full bag. Every run must stop or recover safely.

A simulator can only find problems it knows how to reproduce. When a long run fails in the real game, add the behavior as an event in `Events` inside `simgame.py`, then add a corresponding test in `test_soak.py`.

This keeps real-world problems covered by future tests.

Run soak tests on a quiet PC. They can take several minutes and use a few hundred megabytes of memory.

### 7. Install the Git hook (optional)

The same checks can run automatically before every commit.

Install the hook with:

```powershell
git config core.hooksPath .githooks
```

To skip the hook for one commit:

```powershell
git commit --no-verify -m "your commit message"
```

### 8. Understand what the tools check

**Ruff** checks code style and looks for likely bugs.

**Pyright** checks types in standard mode. It must report no errors.

Every part of the bot declares what it needs in `engine/botparts/parts.py`. This allows a mixin's calls on `self` to be checked even when another part implements those methods.

Snapshots and profiles use `dict[str, Any]`, matching the data sent by the agent, rather than defining every field separately.

Test files have `reportAttributeAccessIssue=false` at the top. Their stand-ins replace real methods with fakes, so running the tests is what checks those replacements.

When changing a function, add the type hints it needs instead of weakening `pyrightconfig.json`.

## Dependencies

Every package used by the project is listed in `pyproject.toml`.

Packages are grouped by purpose:

- `dependencies`: Packages the application needs.
- `dev`: Tools used for development and checks.
- `build`: Build tools, including Nuitka.
- `signing`: What `sign_release.py` needs, for CI's signing job.
- `profiling`: Profilers, installed only when asked for.

`uv.lock` records the exact version of each package.

CI uses `uv sync --locked` and fails if `pyproject.toml` and `uv.lock` disagree. When changing dependencies, commit both files together.

### Common dependency commands

Add a package required by the application:

```powershell
uv add <package>
```

Add a development tool:

```powershell
uv add --group dev <package>
```

Upgrade every package to the newest allowed version:

```powershell
uv lock --upgrade
```

Upgrade only one package:

```powershell
uv lock --upgrade-package numpy
```

### Checking for vulnerable dependencies

To check the locked package versions for known vulnerabilities, run:

```powershell
uv export --locked --all-groups --no-emit-project --format requirements-txt --output-file locked.txt
uv run pip-audit --requirement locked.txt --require-hashes --disable-pip
```

This is the same dependency audit used by CI.

## CI/CD

Uncle Farmer uses two long-lived branches.

### Branches

**`dev`**

This is where new work comes together.

Create your feature branch from `dev`, then open a pull request back into `dev`.

For example:

```powershell
git switch -c my-change dev
```

**`master`**

This contains the stable, production code.

It only changes through a pull request from `dev` or a release branch. Only changes that pass every required check should reach `master`.

### Continuous integration

The workflow is defined in:

```text
.github/workflows/ci.yml
```

It runs the project's checks automatically.

The workflow has ten jobs.

**1. Static checks (ruff, pyright)**

Runs on every pull request into `dev` or `master`, and every push to those branches.

It runs:

```powershell
uv sync --locked
uv run python check.py --only ruff,pyright,manifest
```

This checks Ruff, Pyright, and check-manifest.

check-manifest builds the source distribution using the locked setuptools and compares the files in the distribution with the files tracked by Git. It uses `MANIFEST.in` and the tracked project tree.

This job installs with the version of uv that the signing and publishing jobs use, so that a `uv.lock` which that version cannot read, or finds out of date, fails here and not on `dev` after the merge. Then either write `uv.lock` with that version, or change the version and its checksum in the five jobs of `ci.yml` that have them.

**2. Tests (Windows, Python 3.14)**

Runs on the same pull requests and pushes.

It runs:

```powershell
uv sync --locked
uv run pytest --cov --cov-report=term-missing
uv run python check.py --only core
```

The first test command runs the full suite and measures coverage of `unclefarmer/`, showing which lines were missed. It fails below 78%.

The second command checks the engine's 92% coverage requirement.

JUnit and coverage XML reports are saved as the `test-reports` artifact, including when tests fail.

**3. Dependency audit (pip-audit)**

Checks every package in `uv.lock` using pip-audit. Hashes are required.

**4. Java agent (build, Java 8 check, tests)**

Builds the agent with `agent/build_agent.py` using `--release 8`, with warnings treated as errors.

Then:

- `ci_build.py verify-agent` checks the agent's manifest and verifies that every class is Java 8 compatible.
- `agent/java_tests.py` runs the agent's tests and packet parser fuzzing.

**5. Workflow lint (actionlint)**

Checks every workflow in `.github/workflows` using actionlint 1.7.12.

The release binary's SHA-256 is checked before use. The Ubuntu runner's shellcheck also checks each `run:` script.

When upgrading actionlint, update both `ACTIONLINT_VERSION` and `ACTIONLINT_SHA256` in `ci.yml` using the release's checksums file.

**6. Windows build (development / production)**

Runs only on pushes to `dev` and `master`, after all five check jobs have passed.

It builds the application from the same commit that passed the tests using:

```powershell
uv run python ci_build.py build --type development
```

The build process is described below.

**7. Sign the dev build**

Runs only for `dev`, after the build, never for a pull request.

`sign_release.py ci-sign` signs the build's manifest with the development builds' key, from the repository's secrets. It installs only the `signing` dependency group, and it cannot write to the repository.

Players' copies refuse an unsigned build, so any failure (a missing secret, a wrong password, a key that is not listed in `unclefarmer/update_keys.py` or is listed as something else, a zip that is no longer the one the build job made) fails the run, and nothing is published. The previous Dev build stays the newest. A build that is already published is not signed again.

The run on the `dev` branch of a fork fails here, since a fork has no secrets.

[docs/UPDATER_SIGNING.md](docs/UPDATER_SIGNING.md) says how the keys and secrets are made.

**8. Check and publish the dev build**

Runs only for `dev`, after a successful signing, and has no secret. It is described under [The Dev release channel](#the-dev-release-channel).

**9. Sign the stable release**

Runs only for `master`, after the build, never for a pull request.

It does what the dev signing job does, with a key and two secrets of its own.

**10. Check the signature and draft the stable release**

Runs only for `master`, after a successful signing, and has no secret.

`ci_build.py draft-stable` takes the zip and its signature as the Dev publishing job does, and asks GitHub whether the run it was given built that zip on `master`. Only then does it make a **draft** release. Players see nothing until someone publishes it.

If the version is already published, it changes nothing and says so. Otherwise it replaces an earlier draft of the same version, unless that one is of a later run or was signed by hand: then it fails and says why. It touches no other release.

After a failed run on `master`, a last job names the drafts of that version that are still on GitHub, so that nobody publishes an old one by mistake.

While `unclefarmer/update_keys.py` lists no key for stable releases, neither job does anything, and the build is only kept as an artifact.

### When CI runs

Pull requests are tested but are not built.

Other branches do not run the workflow. Push a branch as a pull request if you want CI to test it.

A newer push to a pull request or to `dev` cancels the run still in progress. A run on `master` is never cancelled.

Every job except actionlint and the one that names leftover drafts runs on `windows-latest` with Python 3.14. This is the only supported Python version because the application, its paths, and its tests are Windows-only.

The five check jobs run at the same time, so the workflow takes approximately as long as its slowest job.

The tests do not need the actual game or developer files. The agent jar, `game_texts.json`, player folders, and temporary files are created inside each run's own folders.

### The build

The project's own build command is:

```powershell
uv run python ci_build.py build --type development
```

For a production build, use:

```powershell
uv run python ci_build.py build --type production
```

This is not a separate build process. It uses:

- `build_exe.py --full` to build the agent jar, run Nuitka, use UPX, include the data, and check the folder.
- `release.py`'s `make_zip` to create the application archive.

The build then checks the following:

1. The output folder and zip contain everything listed in `build_exe.REQUIRED`, including the executable, Python and wx DLLs, agent jar, NVDA bridge, routing DLL, data, translations, and guides. The zip is read back and checked member by member.
2. The built executable runs its own test without opening a window:

   ```powershell
   UncleFarmer.exe --self-test report.json
   ```

   This checks the libraries, routing DLL, data, translations, and agent jar through `unclefarmer/selftest.py`. It must finish within two minutes. The exit code is 0 when every required check passed, 1 when one failed and 2 when the report file itself could not be written (its folder is created when it is missing).

3. The build creates `build-info.json` and `<zip>.sha256`, containing the SHA-256 hash of the finished zip.

UPX is installed by the workflow. Its version and SHA-256 are pinned in `ci.yml` and it is located through `UPX_DIR`.

On your PC, `build_exe.py` uses `UPX_DIR` if set. Otherwise, it looks for `upx` on PATH.

You can install UPX with:

```powershell
winget install UPX.UPX
```

Without UPX, the build stops with a message instead of silently building something different.

### Caches

setup-uv keeps the downloaded package cache, keyed by `uv.lock` and `pyproject.toml`.

Only the tests job saves this cache. The `.venv` folder is never cached. Each job creates a fresh environment using `uv sync --locked`.

Nuitka's compile cache is not kept: builds are rare, so each Windows build compiles everything from nothing, which takes about 18 minutes.

### Build artifacts

Artifacts are available under:

```text
GitHub Actions -> Select a workflow run -> Artifacts
```

They are zip files containing the application archive, its checksum, and `build-info.json`.

**Development builds (`dev`)**

- Artifact name: `UncleFarmer-dev-<short sha>`
- Retention: 14 days

**Production builds (`master`)**

- Artifact name: `UncleFarmer-master-<version>-<short sha>`
- Retention: 90 days

Each artifact contains:

- The application zip with the same name.
- Its `.zip.sha256` checksum file.
- `build-info.json`.

The build information records the application, version, build type, branch, full and short commit, UTC time, run ID and number, Python, Java and UPX versions, runner, package size, and SHA-256.

The version comes from `unclefarmer/__init__.py`. CI never changes it.

To check a downloaded archive, run:

```powershell
certutil -hashfile UncleFarmer-dev-1a2b3c4.zip SHA256
type UncleFarmer-dev-1a2b3c4.zip.sha256
```

Replace the example filename with the one you downloaded.

The two hashes must match.

A `dev` artifact is a development build. Do not distribute it as a stable release.

### The Dev release channel

After a `dev` build has passed and is signed, the `publish-dev` job publishes it for installed copies whose Settings say:

```text
Release channel: Dev
```

The job uses `ci_build.py publish-dev`. It first takes the zip and its signature with the application's own code, as a player's copy does: with the keys of the new build and with those of the versions already published. When the copies of the newest Dev build would refuse it, or anything else is wrong, the run fails and nothing is published.

Then it uploads the build as a draft, reads it back, and publishes it as a GitHub pre-release.

A tag looks like:

```text
v0.9.0-dev.57
```

The asset name looks like:

```text
UncleFarmer-0.9.0-dev.57.zip
```

The zip has a `.sha256` file beside it, and the two files of its signature, `UncleFarmer-<version>.manifest.json` and `.manifest.sig`. While `unclefarmer/update_keys.py` lists no key for development builds, a build is published without a signature.

Dev pre-releases are never marked as the latest release.

The run number only increases. The version remains the last released version from `unclefarmer/__init__.py`. For example, `0.9.0-dev.57` is a build made after `0.9.0` and before `0.10.0`. The updater orders releases accordingly.

The updater keeps the two channels separate:

- The Master channel reads GitHub's latest release, which is never a pre-release. It also refuses tags or assets containing `-dev.`.
- The Dev channel reads the release list and accepts only pre-releases whose tag, version, and asset all follow the Dev naming format.

Every build, whether from CI or `release.py`, has a `build.json` beside the executable. It contains the version, channel, and commit. An installed Dev build uses this information to identify its own build number. An update replaces this file as well.

A build that is already published is left as it is when its run is run again.

Only the newest ten Dev pre-releases are kept. Older ones and their tags are deleted.

The job only deletes a release if it is both a pre-release and has a Dev tag. Stable releases are never touched.

A newer push to `dev` cancels a run that is still in progress, including the publishing job. If this leaves a draft, no copy is offered it, and the next build that is published removes it.

Master builds work differently: CI builds, signs and checks them, then makes a draft release. It never publishes one. See [Releasing](#releasing).

### Running the CI checks on your PC

You can run the same checks locally.

Start by syncing the locked dependencies:

```powershell
uv sync --locked
```

Run the main checks:

```powershell
uv run python check.py
```

This runs the static and test checks together, plus the Java tests if you have a JDK installed.

To build and verify the Java agent:

```powershell
uv run python agent/build_agent.py dist\agent-check.jar
uv run python ci_build.py verify-agent dist\agent-check.jar
uv run python agent/java_tests.py
```

To run the complete development build job:

```powershell
uv run python ci_build.py build --type development
```

The complete build takes about half an hour.

### Secrets and permissions

The CI workflow uses four repository secrets:

- `UPDATE_SIGNING_KEY_DEV` and `UPDATE_SIGNING_PASSWORD_DEV`. Only the signing step of the `sign-dev` job sees them, and only for `dev`.
- `UPDATE_SIGNING_KEY_MASTER` and `UPDATE_SIGNING_PASSWORD_MASTER`. Only the signing step of the `sign-stable` job sees them, and only for `master`.

Every job except `publish-dev`, `draft-stable` and `leftover-draft` gets read-only access to the repository.

The `publish-dev` job gets the token belonging to its own workflow run, with:

- `contents: write` for releases and tags.
- `actions: read` for accessing the uploaded artifact.

It only runs for `dev` itself, never for a pull request, and installs only the `signing` dependency group, which checking a signature needs.

The `draft-stable` job gets the same two permissions, for `master` itself, and installs the same.

The `leftover-draft` job runs only after a failed run on `master`. It gets `contents: write` because GitHub shows draft releases to no other token. It changes nothing: it names the drafts that an earlier run left.

Pull requests from forks use a read-only token. A pull request is never signed.

### Branch protection

The branch protection rules are stored in:

```text
.github/rulesets/
```

To apply them, the GitHub CLI must be logged in with administrator permissions for the repository.

Replace `OWNER/REPO` with the repository owner and name, then run:

```powershell
gh api -X POST repos/OWNER/REPO/rulesets --input .github/rulesets/master.json
gh api -X POST repos/OWNER/REPO/rulesets --input .github/rulesets/dev.json
gh api -X POST repos/OWNER/REPO/rulesets --input .github/rulesets/stable-tags.json
```

You can also configure the rules manually in:

```text
GitHub -> Settings -> Rules -> Rulesets
```

Create one ruleset for `master`, another for `dev`, and a tag ruleset for the tags of the stable releases.

The tag ruleset keeps a published stable version on its commit. CI reads the keys that players' copies hold from those tags, so nobody should be able to move one:

- Include the tags `v*` and exclude `v*-dev.*`: CI deletes the tags of old Dev builds.
- Set enforcement to **Active** and leave the bypass list empty.
- Enable **Restrict updates**, **Restrict deletions** and **Block force pushes**. Leave **Restrict creations** off: publishing a draft creates its tag.

Use these settings for both branches:

- Target the appropriate branch.
- Set enforcement to **Active**.
- Leave the bypass list empty, including for administrators.
- Enable **Restrict deletions**.
- Enable **Block force pushes**.
- Require a pull request before merging.
- Require the following status checks:

  - `Static checks (ruff, pyright)`
  - `Tests (Windows, Python 3.14)`
  - `Dependency audit (pip-audit)`
  - `Java agent (build, Java 8 check, tests)`
  - `Workflow lint (actionlint)`

  These checks appear in the list after the workflow has run for the first time.

For `master`, also:

- Dismiss stale approvals.
- Require conversation resolution.
- Require branches to be up to date before merging.

Required approvals can be set to zero while one person maintains the project. Set this to one once other collaborators are available to review changes.

The build job is intentionally not a required check because it does not run for pull requests.

### Dependabot

Dependabot is configured in:

```text
.github/dependabot.yml
```

It opens pull requests into `dev` every Monday.

It creates:

- One pull request for minor and patch updates to locked Python packages (`pyproject.toml` and `uv.lock`).
- One pull request for updates to workflow actions, which remain pinned to commit SHAs.
- Separate pull requests for major updates.

It allows up to five open pull requests per ecosystem.

These pull requests go through the same checks as other changes. They are never merged automatically.

Merge them yourself. The run after a merge made by Dependabot itself is believed to get none of the repository's secrets, so its build could not be signed and nothing would be published. If that happens, start the workflow by hand afterwards: `gh workflow run ci.yml --ref dev`.

## Releasing

Stable releases come from `master`. CI builds, signs and checks them and makes a draft release, and a person publishes the draft.

CI never publishes a stable release and never changes the version. The Dev pre-releases are the only releases it publishes by itself.

### Rules for everyone who can write to the repository

Players' copies refuse a release that is not signed, on the Dev channel and on the Master one, so a mistake here can leave every player without updates.

- Never publish a stable release by hand. Publish only the draft that a successful run on `master` made (or one signed by hand as [docs/UPDATER_SIGNING.md](docs/UPDATER_SIGNING.md) says).
- Never publish a Dev pre-release by hand either, except as that guide says.
- Never add, replace or delete a file of a published release. If something is wrong, release a new version.
- Never withdraw a published version to release a lower one: copies that took the first refuse the second. Always go up.
- Never move or delete the tag of a stable release.
- Never rename `.github/workflows/ci.yml` or move the repository without a plan for the signatures. They carry the number of the run, copies refuse a lower one than they have seen, and the numbers would start again at 1.
- Never change the signing secrets or `unclefarmer/update_keys.py` without the agreement of the other maintainers.
- Never write a private key or its password anywhere: not in the repository, an issue, a pull request, a chat or a log.
- If the signing or its check fails, publish nothing. Find out why first.

### Preparing a release

The example releases 0.5.1 after 0.5.0. The version changes on a branch of its own, which goes into `master` only. `dev` gets it back **after** the release is published, never before: Dev builds made with the new version (`0.5.1-dev.60`) count as newer than 0.5.1, and the players who have them would not be offered it.

Merge each of these pull requests with **Create a merge commit**, not with a squash or a rebase: Git must see that the two branches share their history.

1. **Bring `master` back into `dev`.** Skip this step when the last release ended with step 8.

   ```powershell
   git fetch origin
   git switch -c master-into-dev origin/dev
   git merge origin/master
   ```

   Solve the conflicts if there are any, then open a pull request into `dev`. For a file of code that a release changed on `master`, `dev` usually has the newer text: compare the two and keep what both need.

   **Read the top of `CHANGELOG.md` even when Git reports no conflict there.** Git can put the last release's heading in the place of `## Unreleased`, and everything done since would then belong to that release. The file must have, in this order: `## Unreleased`, the changes made since the last release, then `## 0.5.0` with exactly the text it has on `master`.

2. **Make the release branch**, once `dev` contains what is to be released:

   ```powershell
   git fetch origin
   git switch -c release-0.5.1 origin/dev
   uv run python -c "import release; release.set_version('0.5.1')"
   ```

   This changes `unclefarmer/__init__.py`, `pyproject.toml` and `uv.lock`.

3. In `CHANGELOG.md`, leave `## Unreleased` at the top and put the heading `## 0.5.1` right under it, above the changes. That section becomes the notes of the draft. Notes longer than 100,000 bytes are cut, with a warning: shorten them in the draft then.
4. Commit, push the branch, and open a pull request **into `master`** (not into `dev`). It must have no conflict. If it has one, step 1 was not done.
5. After the merge, wait for the run on `master`. Its summary says `the draft of v0.5.1 is ready, signed and checked`.

   If the run fails, publish nothing. A draft that an earlier run made may still be on the Releases page: the summary names it, and it does not hold this run's changes. Fix the cause, then run the failed jobs again, merge the fix or start a new run: [docs/UPDATER_SIGNING.md](docs/UPDATER_SIGNING.md) says which.

6. Open the draft on the repository's Releases page. It holds five files: the zip, its `.sha256`, `build-info.json`, the `.manifest.json` and the `.manifest.sig`. Read the notes and correct them if needed. Change nothing else.
7. Publish it, as the latest release:

   ```powershell
   gh release edit v0.5.1 --repo OWNER/REPO --draft=false --latest
   ```

   Or on the page of the draft: leave the tag and the target as they are, leave **Set as a pre-release** unchecked, check **Set as the latest release**, then **Publish release**. A copy only sees the release that is marked as the latest.

8. **Bring `master` back into `dev`** as in step 1. From then on the Dev builds are numbered `0.5.1-dev.N`. When `dev` got new changes meanwhile, `CHANGELOG.md` has a conflict: keep both sides, the new changes under `## Unreleased`, then `## 0.5.1`.

Every installed copy then finds the release through its updater. The release notes are also what the application displays under "What's new" when `CHANGELOG.md` on `master` has no section for that version.

Another push to `master` with the same version makes a new draft in place of the old one, corrected notes included. Notes corrected in the old draft go with it, so correct `CHANGELOG.md` instead. A draft of a later run, or one signed by hand, is never replaced: the run fails and says so, and a person deletes that draft first if it is not wanted. Once the version is published, such a push is not signed and changes nothing.

While `unclefarmer/update_keys.py` lists no key for stable releases, CI makes no draft. A release is then made by hand, from the run's artifact or with `release.py` as below.

### Building a release on your PC

`release.py` runs `check.py`, sets the version, builds the application folder and creates `dist/UncleFarmer-0.5.1.zip`.

Once `unclefarmer/update_keys.py` lists a key for stable releases, it only builds locally, and refuses to create a GitHub release, which would be unsigned. Before that, it can create one (`gh` must be installed and logged in), or a draft with `--draft`.

Build locally without creating a GitHub release:

```powershell
uv run python release.py 0.5.1 --notes-file notes.md --local
```

The local build includes the notes as `What's new.txt` inside the zip and as `UncleFarmer-0.5.1.txt` beside it.

## Translating

Translations help make Uncle Farmer accessible to more players.

You can contribute a translation even if you don't work on the code.

### 1. Create a translation file

Start with the translation template:

```text
lang/unclefarmer.pot
```

Copy it and name the new file using the language code:

```text
lang/<language code>.po
```

For example, use the appropriate language code for the language you're translating.

### 2. Update the header

In the new `.po` file, set:

- `Language` to the language code.
- `X-Language-Name` to the language's own name.

The language name is what appears in the application's Settings.

### 3. Translate the strings

Fill in the `msgstr` lines with your translations.

Keep these rules in mind:

- An empty `msgstr` means the application continues to display the English text.
- Keep every `{placeholder}` exactly as it appears in the original string.
- Do not translate or remove placeholders.
- A translation tool may mark an entry `#, fuzzy` (a guess). `--strings` keeps it, still flagged, but the
  application does not use it until you check it and remove the flag.
- A translation whose string was reworded or removed moves to the `#~` lines at the end of the file; it comes
  back by itself if the English text returns.
- A `&` marks the letter used with Alt. Keep it in each label that has one, and give two labels of the same
  window or tab different letters; `tests/test_alt_letters_languages.py` fails when a letter is used twice, and says
  which letters of each label no other label of the page uses. A translation of a label that has a `&` has one `&`
  too, or none when no letter of the translated words is free on every page the label is on (a letter used twice is
  a failure, a box without a letter is not; a translation never adds a `&` to a text that has none). Spanish and
  Turkish keep the English letter (in the word when it has it, else `(&X)` at the end); the same test file lists the
  check boxes and buttons that could still take a letter (`-k could_have -n0 -s`), and says when only the translation
  could take it and there is nothing to do.

### 4. Refresh the translation files

When new strings are added to the application, refresh the template and translation files with:

```powershell
uv run python -m unclefarmer --strings
```

This command:

- Refreshes the translation template.
- Merges the template into your translation file.
- Keeps translations for removed strings as `#~` lines.
- Compiles `lang/<code>/LC_MESSAGES/unclefarmer.mo`.

The application loads the compiled translation using gettext.

wx also loads the same translation catalog, along with its own `wxstd` catalog for standard buttons and menus.

### 5. Translate the standard buttons

wx's standard buttons (Cancel, Yes, No, Close...) come from a second catalog, because the built application
has none of wx's own. For a new language, also copy `lang/fr/LC_MESSAGES/wxstd.po` to
`lang/<language code>/LC_MESSAGES/wxstd.po`, translate it the same way and run `--strings`, which compiles it.
`tests/test_i18n.py` fails for a language without this file.

Always commit the compiled `lang/<code>/LC_MESSAGES/*.mo` files with their `.po`: a test compares each
`unclefarmer.mo` with a fresh compilation of its `.po`.

## Licence

By contributing, you agree that your work is shared under the project's licence, the GNU GPL v3.0.

Thanks again for helping make Uncle Farmer better!