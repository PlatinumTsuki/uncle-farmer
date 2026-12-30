# pyright: reportPrivateUsage=false
"""Signed stable releases on CI's side: the signing (sign_release.py ci-sign --channel master) and the
draft release (ci_build.py draft-stable). test_update_mandatory has what players' copies then do.
Every key is a TEST ONLY one; no network, and gh is a pretend one."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

import ci_build
import release
import sign_release
import update_test_key as test_key
import verify_release
from conftest import returning
from fake_github import RUN, RUN_ID, SHA, FakeGitHub, built as release_build
from test_ci_signing import PASSWORD, dev_key, hold, pem, says_no_secret, stable_key
from unclefarmer import update_keys, update_trust
from unclefarmer.update_keys import TrustedKey

VERSION = "2.0.0"
ASSET = "UncleFarmer-%s.zip" % VERSION
MANIFEST, SIGNATURE = update_trust.manifest_name(VERSION), update_trust.signature_name(VERSION)
DAY = 24 * 3600

BACKUP_KEY = test_key.trusted(test_key.BACKUP, "backup")
UNTIL_NOW: list[TrustedKey] = [dev_key(), BACKUP_KEY]                 # the app before the stable key is made
APP_KEYS: list[TrustedKey] = [*UNTIL_NOW, stable_key()]


@pytest.fixture(autouse=True)
def app_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app lists the test keys, as it will list the real ones; nothing may ask the keyboard."""
    hold(monkeypatch, APP_KEYS)
    for name in (update_trust.TEST_KEYS_VARIABLE, "GITHUB_OUTPUT", "GITHUB_REPOSITORY", "GITHUB_RUN_ID",
                 *sign_release.SECRETS["dev"], *sign_release.SECRETS["master"]):
        monkeypatch.delenv(name, raising=False)

    def asked(prompt: str = "") -> str:
        raise AssertionError("a keyboard prompt: %s" % prompt)
    monkeypatch.setattr(sign_release.getpass, "getpass", asked)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")


def release_zip(folder: Path, version: str = VERSION, extra: str = "") -> str:
    return release_build(folder, version, extra=extra)


def secrets(monkeypatch: pytest.MonkeyPatch, key: str = "", password: str = PASSWORD) -> None:
    for name, value in zip(sign_release.SECRETS["master"], (key or pem(test_key.STABLE), password)):
        monkeypatch.setenv(name, value)


def sign_by_hand(zip_path: str, out: Path, *key_ids: str, sequence: int = RUN, revoked: list[str] | None = None) -> None:
    """sign_release.py sign, with the key files already read."""
    out.mkdir(exist_ok=True)
    sign_release.sign(zip_path, "master", sequence, [], str(out), revoked=revoked,
                      loaded=[(k, test_key.private(k)) for k in key_ids])


# ================================================================ ci-sign --channel master
def run_ci_sign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, zip_path: str,
                sha256: str | None = None) -> tuple[int, str]:
    """As the workflow's step runs it: (its exit code, what it wrote for the next job). sha256: what
    the build job said, the zip's own unless given."""
    output = tmp_path / "output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    code = sign_release.main(["ci-sign", zip_path, "--channel", "master", "--sequence", str(RUN), "--out",
                              str(tmp_path / "sign"), "--sha256", ci_build.sha256_of(zip_path) if sha256 is None
                              else sha256])
    return code, output.read_text(encoding="utf-8")


def written(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.rglob("*.manifest.*"))


def test_the_stable_secrets_sign_a_stable_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    zip_path = release_zip(tmp_path / "ci")
    secrets(monkeypatch)
    assert run_ci_sign(tmp_path, monkeypatch, zip_path) == (0, "signature=yes\n")
    manifest = json.loads((tmp_path / "sign" / MANIFEST).read_bytes())
    assert (manifest["version"], manifest["channel"], manifest["sequence"]) == (VERSION, "master", RUN)
    lasts = update_trust._moment(manifest["expires_at"]) - update_trust._moment(manifest["issued_at"])
    assert lasts == 400 * DAY
    assert not any(name in os.environ for name in sign_release.SECRETS["master"])
    said = capsys.readouterr().out
    assert "::notice::the stable release is signed with %s" % test_key.STABLE in said
    says_no_secret(said, pem(test_key.STABLE))


@pytest.mark.parametrize("case, message", [
    ("no secrets", "no signing secrets"),
    ("no password", "one of the two secrets is empty"),
    ("no key", "one of the two secrets is empty"),
    ("wrong password", "wrong password"),
    ("another key", "lists no public key"),
    ("an unprotected key", "not protected by a password"),
    ("a mistyped public key", "lists no public key"),
    ("a dev build", "of the dev channel"),
    ("a broken zip", "not a release zip"),
    ("the dev builds' key", "must not be published"),
    ("the backup key", "must not be published"),
    ("a key for both channels", "must not be published"),
])
def test_whatever_stops_a_stable_signing_fails_the_step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str], case: str,
                                                        message: str) -> None:
    key, password, zip_path = pem(test_key.STABLE), PASSWORD, release_zip(tmp_path / "ci")
    if case in ("no password", "no secrets"):
        password = ""
    if case in ("no key", "no secrets"):
        key = " "
    elif case == "wrong password":
        password += " not"
    elif case == "another key":
        key = pem(test_key.OTHER)
    elif case == "an unprotected key":
        key = pem(test_key.STABLE, password="")
    elif case == "a mistyped public key":
        hold(monkeypatch, [*UNTIL_NOW, {**stable_key(), "public_key": "a typing mistake"}])
    elif case == "a dev build":
        zip_path = release_zip(tmp_path / "dev", "2.0.0-dev.7")
    elif case == "a broken zip":
        Path(zip_path).write_bytes(b"not a zip")
    elif case == "the dev builds' key":
        key = pem(test_key.PRIMARY)
    elif case == "the backup key":
        key = pem(test_key.BACKUP)
    elif case == "a key for both channels":
        hold(monkeypatch, [*UNTIL_NOW, test_key.trusted(test_key.STABLE)])
    secrets(monkeypatch, key, password)
    assert run_ci_sign(tmp_path, monkeypatch, zip_path) == (1, "signature=refused\n")
    said = capsys.readouterr().out.strip()
    assert said.startswith("::error::") and message in said and len(said.splitlines()) == 1
    assert written(tmp_path) == []
    says_no_secret(said, key.strip())


@pytest.mark.parametrize("sha256, message", [("0" * 64, "not the one the build job made"), ("", "gave no SHA-256")])
def test_a_zip_changed_since_the_build_is_not_signed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                     capsys: pytest.CaptureFixture[str], sha256: str,
                                                     message: str) -> None:
    secrets(monkeypatch)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path / "ci"), sha256) == (1, "signature=refused\n")
    assert message in capsys.readouterr().out and written(tmp_path) == []


def test_an_unexpected_fault_fails_the_step_and_quotes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    def broken(*args: object, **kwargs: object) -> Any:
        raise RuntimeError(PASSWORD)
    monkeypatch.setattr(sign_release, "sign", broken)
    secrets(monkeypatch)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path / "ci"))[0] == 1
    assert capsys.readouterr().out.strip() == (
        "::error::the stable release is not signed, and nothing is published: RuntimeError")


@pytest.mark.parametrize("with_secrets", [True, False])
def test_until_the_stable_key_is_listed_a_stable_build_stays_an_artifact(tmp_path: Path, with_secrets: bool,
                                                                         monkeypatch: pytest.MonkeyPatch,
                                                                         capsys: pytest.CaptureFixture[str]) -> None:
    hold(monkeypatch, UNTIL_NOW)
    if with_secrets:
        secrets(monkeypatch)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path / "ci")) == (0, "signature=no\n")
    assert capsys.readouterr().out.startswith("::notice::unclefarmer/update_keys.py lists no key for stable releases")
    assert written(tmp_path) == [] and not any(name in os.environ for name in sign_release.SECRETS["master"])


def test_the_dev_secrets_are_never_used_for_a_stable_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in zip(sign_release.SECRETS["dev"], (pem(test_key.STABLE), PASSWORD)):
        monkeypatch.setenv(name, value)
    assert run_ci_sign(tmp_path, monkeypatch, release_zip(tmp_path / "ci"))[0] == 1


# ================================================================ draft-stable
class GitHub(FakeGitHub):
    """GitHub as draft-stable sees it, for this version."""

    def __init__(self, folder: Path, keys: list[TrustedKey] | None = None, trouble: str = "",
                 artifact: str = "") -> None:
        super().__init__(folder, VERSION, APP_KEYS if keys is None else keys, trouble, artifact)


@pytest.fixture
def built(tmp_path: Path) -> tuple[str, Path]:
    """The build of a run on master and its signature, as the draft job fetches them."""
    zip_path, out = release_zip(tmp_path / "ci"), tmp_path / "sign"
    sign_by_hand(zip_path, out, test_key.STABLE)
    return zip_path, out


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ci_build, "DRAFT_WAIT", 0.0)


def draft(built: tuple[str, Path], github: GitHub, sha256: str | None = None, **more: Any) -> str:
    """As CI's job makes it; sha256: what the build job said, the zip's own unless given."""
    build = ci_build.the_build("master", built[0], RUN_ID, VERSION, SHA, "o/r",
                               ci_build.sha256_of(built[0]) if sha256 is None else sha256)
    return ci_build.draft_stable(build, str(built[1]), run=github, **more)


def stopped(built: tuple[str, Path], github: GitHub, capsys: pytest.CaptureFixture[str], why: str,
            **more: Any) -> list[str]:
    """The job fails with one error that says why; no draft of this version is left by it. Returns
    the warnings."""
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        draft(built, github, **more)
    assert stop.value.code == 1
    said = capsys.readouterr().out.splitlines()
    errors = [line for line in said if line.startswith("::error::")]
    assert len(errors) == 1 and why in errors[0]
    return [line for line in said if line.startswith("::warning::")]


def test_a_checked_release_becomes_a_draft_with_its_five_files(tmp_path: Path, built: tuple[str, Path],
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add("1.2.5")                                # from before signing: its copies check nothing
    assert draft(built, github) == "v" + VERSION
    (made,) = github.drafts()
    assert sorted(a["name"] for a in made["assets"]) == sorted(
        [ASSET, ASSET + ".sha256", "build-info.json", MANIFEST, SIGNATURE])
    (create,) = [c for c in github.calls if c[:2] == ["release", "create"]]
    assert "--draft" in create and create[create.index("--target") + 1] == SHA
    assert "--notes" not in create and os.path.isfile(create[create.index("--notes-file") + 1])
    said = capsys.readouterr().out
    assert "signature ok, key %s" % test_key.STABLE in said and "::notice::the draft of v2.0.0 is ready" in said
    assert "::error::" not in said


def test_the_command_reads_what_is_left_out_from_build_info(built: tuple[str, Path], tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub(tmp_path / "gh", artifact=built[0])
    monkeypatch.setattr(ci_build.draft_stable, "__defaults__", (github, False))
    command = ["draft-stable", "--zip", built[0], "--signature-dir", str(built[1]), "--repo", "o/r"]
    with pytest.raises(SystemExit):
        ci_build.main(command)                         # by hand, the run has to be named
    assert github.calls == []
    ci_build.main([*command, "--run", RUN_ID])
    assert [r["tag_name"] for r in github.drafts()] == ["v" + VERSION]
    assert github.fetched() == [9001]                                  # compared with the run's artifact


# ---------------------------------------------------------------- the run that built it
@pytest.mark.parametrize("change, why", [
    ({"head_repository": {"full_name": "someone/r"}}, "source repository is 'someone/r'"),
    ({"head_repository": None}, "source repository is ''"),
    ({"repository": {"full_name": "someone/r"}}, "its repository is 'someone/r'"),
    ({"event": "pull_request"}, "its event is 'pull_request'"),
    ({"head_branch": "dev"}, "its branch is 'dev'"),
    ({"head_sha": "f" * 40}, "its commit is"),
    ({"path": ".github/workflows/other.yml"}, "its workflow is"),
    ({"run_number": RUN + 1}, "build-info.json beside the zip is not of the run"),
])
def test_only_a_run_of_this_repository_on_master_is_signed_or_drafted(
        tmp_path: Path, built: tuple[str, Path], change: dict[str, Any], why: str, capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch) -> None:
    """A pull request from a fork whose branch is called master builds nothing, but shows in the list
    of master's runs; and the build-info.json beside the zip can say anything."""
    github = GitHub(tmp_path / "gh", artifact=built[0])
    github.run.update(change)
    stopped(built, github, capsys, why)
    assert github.changes() == []
    monkeypatch.setattr(ci_build.number_to_sign, "__defaults__", (github,))
    with pytest.raises(SystemExit):
        sign_release.main(["sign", built[0], "--channel", "master", "--run", RUN_ID, "--repo", "o/r", "--key", "a=b",
                           "--out", str(tmp_path / "by-hand")])
    assert why in capsys.readouterr().out and not (tmp_path / "by-hand").exists()


def test_the_run_can_have_been_started_by_hand_and_names_are_compared_without_case(tmp_path: Path,
                                                                                   built: tuple[str, Path]) -> None:
    github = GitHub(tmp_path / "gh")
    github.run.update(event="workflow_dispatch", path=".github/workflows/ci.yml@master",
                      head_repository={"full_name": "O/R"})
    assert draft(built, github) == "v" + VERSION


@pytest.mark.parametrize("case", ["the build job's", "the artifact's", "no zip in the artifact"])
def test_another_zip_than_the_runs_is_not_drafted(tmp_path: Path, built: tuple[str, Path], case: str,
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    artifact = release_zip(tmp_path / "theirs", extra=" ") if case == "the artifact's" else ""
    github = GitHub(tmp_path / "gh", artifact=artifact)
    stopped(built, github, capsys, "the zip is not the one the run", sha256="0" * 64 if case == "the build job's" else "")
    assert github.changes() == []


@pytest.mark.parametrize("sequence", [int(RUN_ID), RUN + 1, RUN - 1])
def test_a_sequence_other_than_the_runs_number_is_not_drafted(tmp_path: Path, built: tuple[str, Path], sequence: int,
                                                              capsys: pytest.CaptureFixture[str]) -> None:
    """The run's id typed instead of its number would make copies refuse every later release."""
    github = GitHub(tmp_path / "gh")
    sign_by_hand(built[0], built[1], test_key.BACKUP, sequence=sequence)
    stopped(built, github, capsys, "signed with the number %d, and its run's is 740" % sequence)
    assert github.changes() == []


@pytest.mark.parametrize("more, why", [
    ([], ""), (["--sequence", str(RUN)], ""), (["--sequence", RUN_ID], "is its run's, 740, not"),
    (["no run"], "needs --run"), (["published"], "already published")])
def test_signing_a_stable_release_by_hand_takes_the_runs_number(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                capsys: pytest.CaptureFixture[str], more: list[str],
                                                                why: str) -> None:
    zip_path = release_zip(tmp_path / "ci")
    github = GitHub(tmp_path / "gh", artifact=zip_path)
    if more == ["published"]:
        github.add(VERSION, APP_KEYS)
    monkeypatch.setattr(ci_build.number_to_sign, "__defaults__", (github,))
    monkeypatch.setattr(sign_release, "load_key", lambda path: test_key.private(test_key.BACKUP))  # pyright: ignore
    command = ["sign", zip_path, "--channel", "master", "--repo", "o/r", "--key", test_key.BACKUP + "=file"]
    command += [] if more == ["no run"] else ["--run", RUN_ID]
    try:
        code = sign_release.main([*command, *(more if more[:1] == ["--sequence"] else [])])
    except SystemExit as stop:
        code = stop.code
    assert code == (1 if why else 0) and why in capsys.readouterr().out
    if why:
        assert written(tmp_path) == []
    else:
        assert json.loads((tmp_path / "ci" / MANIFEST).read_bytes())["sequence"] == RUN


@pytest.mark.parametrize("version, published", [(VERSION, True), ("2.0.1", False), ("1.2.5", True), ("2.0.2", False)])
def test_the_workflow_is_told_whether_the_version_is_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str,
                                                         published: bool, capsys: pytest.CaptureFixture[str]) -> None:
    github, output = GitHub(tmp_path / "gh"), tmp_path / "output.txt"
    github.add(VERSION)
    github.add("1.2.5")
    github.add("2.0.2", draft=True)
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(ci_build.say_published, "__defaults__", (None, github))
    ci_build.main(["is-published", "--version", version])
    assert output.read_text(encoding="utf-8") == "published=%s\n" % ("yes" if published else "no")
    assert ("is already published: this build is not signed" in capsys.readouterr().out) == published


def test_a_question_without_a_version_is_an_error(tmp_path: Path) -> None:
    for version, repo in (("", "o/r"), ("2.0", "o/r"), (VERSION, "")):
        with pytest.raises(SystemExit):
            ci_build.say_published(version, repo, GitHub(tmp_path / (version + repo.replace("/", "-") + "gh")))


@pytest.mark.parametrize("prerelease", [False, True])
def test_a_published_version_is_left_alone(tmp_path: Path, built: tuple[str, Path], prerelease: bool,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add(VERSION, APP_KEYS, prerelease=prerelease)
    github.add(VERSION, draft=True)
    assert draft(built, github) == ""
    assert github.changes() == [] and len(github.releases) == 2
    assert "::notice::v2.0.0 is already published: nothing is made or changed" in capsys.readouterr().out


def test_only_the_drafts_of_the_same_version_are_replaced(tmp_path: Path, built: tuple[str, Path]) -> None:
    github = GitHub(tmp_path / "gh")
    kept = [github.add("1.2.5"), github.add("2.0.1", draft=True), github.add("2.0.0-dev.7", prerelease=True),
            github.add("1.2.6", draft=True)]
    # one gh left halfway, one of an earlier run, one of this very run tried again
    old = [github.add(VERSION, draft=True), github.add_draft(test_key.STABLE, sequence=RUN - 1),
           github.add_draft(test_key.STABLE)]
    draft(built, github)
    assert [c[3] for c in github.calls if "DELETE" in c] == ["repos/o/r/releases/%d" % r["id"] for r in old]
    assert all(r in github.releases for r in kept) and len(github.releases) == len(kept) + 1


@pytest.mark.parametrize("signers, sequence, why", [
    ([test_key.STABLE], RUN + 1, "is of a later run (number 741, this one is 740)"),          # an old run, run again
    ([test_key.BACKUP], RUN - 1, "was signed by hand (%s)" % test_key.BACKUP),
    ([test_key.STABLE, test_key.BACKUP], RUN, "was signed by hand"),
    (["a key this version no longer lists"], RUN - 1, "was signed by hand"),
])
def test_a_draft_worth_keeping_is_never_replaced(tmp_path: Path, built: tuple[str, Path], signers: list[str],
                                                 sequence: int, why: str, capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    kept = github.add_draft(*signers, sequence=sequence)
    warning = stopped(built, github, capsys, why)[-1]
    assert "another draft of v2.0.0 is still on GitHub, made earlier from commit eeeeeee: https://" in warning
    assert github.releases == [kept] and github.changes() == []


@pytest.mark.parametrize("moment", [2, 3])
def test_a_version_published_meanwhile_is_left_alone(tmp_path: Path, built: tuple[str, Path], moment: int,
                                                     capsys: pytest.CaptureFixture[str]) -> None:
    """Someone publishes the earlier draft while this one is being checked, at each look at the list:
    before the drafts are judged, and right before they are taken away."""
    github = GitHub(tmp_path / "gh")
    earlier = github.add_draft(test_key.STABLE, sequence=RUN - 1)
    another = github.add(VERSION, draft=True)
    github.before_list[moment] = lambda: earlier.update(draft=False)
    assert draft(built, github) == ""
    assert earlier in github.releases and not any(c[:2] == ["release", "create"] for c in github.calls)
    assert (another in github.releases) == (moment == 2)
    assert "is already published: nothing is made or changed" in capsys.readouterr().out


def test_the_list_is_read_once_more_right_before_the_draft_is_made(tmp_path: Path, built: tuple[str, Path],
                                                                   capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add_draft(test_key.STABLE)
    github.before_list[4] = lambda: github.add(VERSION)
    assert draft(built, github) == ""
    assert not any(c[:2] == ["release", "create"] for c in github.calls)
    assert "is already published: nothing is made or changed" in capsys.readouterr().out


def test_a_newer_version_published_meanwhile_stops_the_draft(tmp_path: Path, built: tuple[str, Path],
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.before_list[2] = lambda: github.add("2.0.1")
    stopped(built, github, capsys, "v2.0.1 is already published")
    assert github.changes() == []


def test_after_a_failure_the_drafts_left_are_named_when_stable_releases_are_signed(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import unclefarmer
    monkeypatch.setattr(unclefarmer, "__version__", VERSION)
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    github = GitHub(tmp_path / "gh")
    github.add("1.2.5")
    monkeypatch.setattr(ci_build.leftover_draft, "__defaults__", (None, github))
    ci_build.main(["leftover-draft"])
    assert capsys.readouterr().out == ""
    github.add_draft(test_key.STABLE)
    ci_build.main(["leftover-draft"])
    said = capsys.readouterr().out
    assert said.startswith("::warning::another draft of v2.0.0") and github.changes() == []
    hold(monkeypatch, UNTIL_NOW)
    ci_build.main(["leftover-draft"])
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("case, why", [
    ("unsigned", "can't read"), ("no signature file", "can't read"), ("another zip", "for another update"),
    ("a wrong key", "doesn't know"), ("the dev builds' key", "doesn't know"), ("altered manifest", "not valid"),
    ("another file list", "match the files"), ("expired", "has already expired"),
    ("a build without the key", "lists no usable key"), ("another commit's build", "describes another build"),
    ("no build-info.json", "can't read"),
])
def test_what_a_players_copy_would_refuse_is_never_drafted(tmp_path: Path, built: tuple[str, Path], case: str,
                                                           why: str, capsys: pytest.CaptureFixture[str]) -> None:
    (zip_path, out), github = built, GitHub(tmp_path / "gh", UNTIL_NOW if case == "a build without the key" else None)
    github.add(VERSION, draft=True)
    fields = json.loads((out / MANIFEST).read_bytes())
    if case == "unsigned":
        out = tmp_path / "nothing"
    elif case == "no signature file":
        (out / SIGNATURE).unlink()
    elif case == "another zip":
        release_zip(tmp_path / "ci", extra=" ")
    elif case == "altered manifest":
        (out / MANIFEST).write_bytes((out / MANIFEST).read_bytes() + b" ")
    elif case == "another commit's build":
        info = tmp_path / "ci" / "build-info.json"
        info.write_text(info.read_text(encoding="utf-8").replace(SHA, "f" * 40), encoding="utf-8")
    elif case == "no build-info.json":
        (tmp_path / "ci" / "build-info.json").unlink()
    elif case != "a build without the key":
        key = {"a wrong key": test_key.OTHER, "the dev builds' key": test_key.PRIMARY}.get(case, test_key.STABLE)
        if case == "another file list":
            fields["files"] = {"Uncle Farmer/UncleFarmer.exe": {"size": 9, "sha256": "0" * 64}}
        elif case == "expired":
            fields["expires_at"] = "2020-01-01T00:00:00Z"
        manifest = test_key.encode(fields)
        (out / MANIFEST).write_bytes(manifest)
        (out / SIGNATURE).write_bytes(test_key.sign(manifest, key))
    stopped((zip_path, out), github, capsys, why)
    assert github.changes() == [] and len(github.drafts()) == 1            # not even the earlier draft


NEW_KEY = "TEST-ONLY-DO-NOT-TRUST-STABLE-2"
AFTER: list[TrustedKey] = [*UNTIL_NOW, stable_key(NEW_KEY)]


def test_a_key_the_players_do_not_have_yet_stops_the_draft(tmp_path: Path, built: tuple[str, Path],
                                                           capsys: pytest.CaptureFixture[str]) -> None:
    """The new key is in the new build, but the copies out there are the ones that check it."""
    github = GitHub(tmp_path / "gh", AFTER)
    github.add("1.2.6", APP_KEYS)
    sign_by_hand(built[0], built[1], NEW_KEY)
    stopped(built, github, capsys, "every copy of v1.2.6, the newest of its channel, would refuse 2.0.0")
    assert github.changes() == []
    # signed with the backup key, which both versions know, it goes; the old key can be withdrawn with it
    sign_by_hand(built[0], built[1], test_key.BACKUP, revoked=[test_key.STABLE])
    assert draft(built, github) == "v" + VERSION


def test_older_copies_that_would_be_left_behind_are_named(tmp_path: Path, built: tuple[str, Path],
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh", AFTER)
    github.add("1.2.5")
    github.add("1.2.6", APP_KEYS)
    github.add("1.2.10", AFTER)
    sign_by_hand(built[0], built[1], NEW_KEY)
    capsys.readouterr()
    assert draft(built, github) == "v" + VERSION
    (line,) = [x for x in capsys.readouterr().out.splitlines() if x.startswith("::warning::the copies of")]
    assert "v1.2.6 (" in line and "v1.2.5" not in line and "v1.2.10" not in line and "backup key" in line


def test_a_leaked_backup_key_is_replaced_by_a_release_it_signs_beside_the_stable_key(
        tmp_path: Path, built: tuple[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    """The new build lists another backup key; the copies out there still list the leaked one."""
    new_backup = test_key.trusted(test_key.OTHER, "backup")
    github = GitHub(tmp_path / "gh", [dev_key(), new_backup, stable_key()])
    github.add("1.2.6", APP_KEYS)
    github.add_draft(test_key.STABLE)                                       # the one CI made
    sign_by_hand(built[0], built[1], test_key.STABLE, test_key.BACKUP, revoked=[test_key.BACKUP])
    capsys.readouterr()
    assert draft(built, github) == "v" + VERSION and "would refuse" not in capsys.readouterr().out
    assert len(github.drafts()) == 1


def test_development_copies_that_would_be_left_behind_are_named_and_stop_nothing(
        tmp_path: Path, built: tuple[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    """Their players may go back to the Master channel: those copies then check the stable release too."""
    github = GitHub(tmp_path / "gh", AFTER)
    github.add("1.2.6", AFTER)
    github.add("1.2.6-dev.730", UNTIL_NOW, prerelease=True)                 # from before the stable key
    for number in (731, 732):
        github.add("1.2.6-dev.%d" % number, APP_KEYS, prerelease=True,
                   manifest={"sequence": 9000, "version": "1.2.6-dev.%d" % number})
    github.add("1.2.6-dev.733", AFTER, prerelease=True)
    sign_by_hand(built[0], built[1], NEW_KEY)
    capsys.readouterr()
    assert draft(built, github) == "v" + VERSION
    (line,) = [x for x in capsys.readouterr().out.splitlines() if x.startswith("::warning::the copies of")]
    assert "v1.2.6-dev.732, v1.2.6-dev.731 (The update is signed with a key" in line and "older than" not in line
    assert "dev.730" not in line and "dev.733" not in line and "the old key and the new one" in line


def test_both_keys_leave_no_copy_behind(tmp_path: Path, built: tuple[str, Path],
                                        capsys: pytest.CaptureFixture[str]) -> None:
    """The planned replacement of a key: signed by hand with the old one and the new one."""
    github = GitHub(tmp_path / "gh", [*APP_KEYS, stable_key(NEW_KEY)])
    github.add("1.2.6", APP_KEYS)
    github.add("1.2.6-dev.731", APP_KEYS, prerelease=True)
    sign_by_hand(built[0], built[1], test_key.STABLE, NEW_KEY)
    capsys.readouterr()
    assert draft(built, github) == "v" + VERSION and "would refuse" not in capsys.readouterr().out


def test_development_builds_numbered_above_the_release_are_named(tmp_path: Path, built: tuple[str, Path],
                                                                 capsys: pytest.CaptureFixture[str]) -> None:
    """The version was changed on dev before the release: 2.0.0-dev.7 counts as newer than 2.0.0."""
    github = GitHub(tmp_path / "gh")
    github.add("1.9.9-dev.6", prerelease=True)
    github.add("2.0.0-dev.7", prerelease=True)
    assert draft(built, github) == "v" + VERSION
    (line,) = [x for x in capsys.readouterr().out.splitlines() if "count as newer" in x]
    assert line.startswith("::warning::") and "v2.0.0-dev.7." in line and "dev.6" not in line


def test_with_every_key_lost_a_person_can_still_make_the_draft(tmp_path: Path, built: tuple[str, Path],
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    new: list[TrustedKey] = [stable_key(NEW_KEY)]
    github = GitHub(tmp_path / "gh", new)
    github.add("1.2.6", APP_KEYS)
    sign_by_hand(built[0], built[1], NEW_KEY)
    stopped(built, github, capsys, "would refuse")
    assert draft(built, github, strand=True) == "v" + VERSION
    assert "::warning::the copies of these versions would refuse" in capsys.readouterr().out


@pytest.mark.parametrize("theirs, why", [
    ({"sequence": RUN + 1, "version": "1.2.6"}, "older than one"),        # the run numbers started again
    ({"sequence": 1, "version": "1.2.6", "revoked_keys": [test_key.STABLE]}, "was withdrawn"),
])
def test_what_the_newest_copies_remember_counts(tmp_path: Path, built: tuple[str, Path], theirs: dict[str, Any],
                                                why: str, capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add("1.2.6", APP_KEYS, manifest=theirs)
    stopped(built, github, capsys, why)
    assert github.changes() == []


def test_a_version_older_than_the_newest_release_is_not_drafted(tmp_path: Path, built: tuple[str, Path],
                                                                capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add("2.0.10", APP_KEYS)
    stopped(built, github, capsys, "v2.0.10 is already published")


@pytest.mark.parametrize("sha, goes", [(SHA, True), ("f" * 40, False)])
def test_a_tag_already_there_must_be_this_commit(tmp_path: Path, built: tuple[str, Path], sha: str, goes: bool,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.tags = {"v2.0.0-dev.7": "e" * 40, "v" + VERSION: sha}
    if goes:
        assert draft(built, github) == "v" + VERSION
    else:
        stopped(built, github, capsys, "already exists on another commit")
        assert github.changes() == []


@pytest.mark.parametrize("trouble", ["a damaged file", "a missing file", "a file cut short"])
def test_a_draft_that_is_not_whole_is_taken_away_again(tmp_path: Path, built: tuple[str, Path], trouble: str,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh", trouble=trouble)
    other = github.add("2.0.1", draft=True)
    stopped(built, github, capsys, "the draft of v2.0.0")
    assert github.releases == [other]


def test_a_draft_gh_could_not_finish_is_taken_away_again(tmp_path: Path, built: tuple[str, Path]) -> None:
    github = GitHub(tmp_path / "gh", trouble="gh stops halfway")
    with pytest.raises(SystemExit):
        draft(built, github)
    assert github.releases == []


@pytest.mark.parametrize("lag, goes", [(2, True), (50, False)])
def test_github_may_list_the_draft_a_little_late(tmp_path: Path, built: tuple[str, Path], lag: int, goes: bool,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.lag = lag
    if goes:
        assert draft(built, github) == "v" + VERSION
    else:
        stopped(built, github, capsys, "0 new drafts of v2.0.0")


@pytest.mark.parametrize("ghosts", [{4, 5, 6, 7}, {5, 6}])
@pytest.mark.parametrize("lag", [0, 1])
def test_an_earlier_draft_just_deleted_is_not_taken_for_the_new_one(tmp_path: Path, built: tuple[str, Path],
                                                                    ghosts: set[int], lag: int) -> None:
    """GitHub's list can still show it, all along or again, with the new one or before it."""
    github = GitHub(tmp_path / "gh")
    github.add_draft(test_key.STABLE)
    github.ghosts, github.lag = ghosts, lag
    assert draft(built, github) == "v" + VERSION
    (made,) = github.drafts()
    assert made["made_here"] and len(github.deleted) == 1


def test_a_draft_just_deleted_is_not_deleted_twice_after_a_failure(tmp_path: Path, built: tuple[str, Path],
                                                                   capsys: pytest.CaptureFixture[str]) -> None:
    """gh would fail on it, and hide what went wrong."""
    github = GitHub(tmp_path / "gh", trouble="a damaged file")
    github.add_draft(test_key.STABLE)
    github.ghosts = {5, 6}
    stopped(built, github, capsys, "didn't reach the draft")
    assert github.releases == [] and len(github.deleted) == 2


@pytest.mark.parametrize("version, sha, repo", [("2.0.0-dev.7", SHA, "o/r"), ("2.0", SHA, "o/r"),
                                                (VERSION, "abc", "o/r"), (VERSION, SHA, "")])
def test_a_draft_needs_a_stable_version_a_commit_and_a_repository(tmp_path: Path, built: tuple[str, Path],
                                                                  version: str, sha: str, repo: str) -> None:
    github = GitHub(tmp_path / "gh")
    with pytest.raises(SystemExit):
        ci_build.draft_stable(ci_build.the_build("master", built[0], RUN_ID, version, sha, repo), str(built[1]),
                              run=github)
    assert github.calls == []


def test_the_shipped_key_file_is_read_as_a_published_version_has_it(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub(tmp_path / "gh")
    github.sources["v1.2.6"] = Path(update_keys.__file__).read_text(encoding="utf-8")
    shipped = [k for k in update_keys._ENTRIES if k["public_key"]]
    assert ci_build.keys_at("v1.2.6", "o/r", github) == shipped and shipped
    assert ci_build.keys_at("v1.2.5", "o/r", github) == []
    github.sources["v1.2.7"] = "\ufeff" + github.sources["v1.2.6"]          # saved with a byte order mark
    assert ci_build.keys_at("v1.2.7", "o/r", github) == shipped


KEY_TEXT = repr(stable_key())


@pytest.mark.parametrize("source, held", [
    ("KEYS: list[dict] = []", 0),                                            # as it was before there was a key
    ("A = 'x'\nKEYS = [%s]" % KEY_TEXT, 1),
    ("_ENTRIES = [%s]\nKEYS = [key for key in _ENTRIES if key[\"public_key\"]]" % KEY_TEXT, 1),
    ("_ENTRIES = [%s]\nKEYS = [key for key in _ENTRIES if ran()]" % KEY_TEXT, None),
    ("KEYS = [key for key in _ENTRIES if key[\"public_key\"]]", None),
    ("KEYS = [dict(%s)]" % KEY_TEXT, None),
    ("KEYS = ran()", None),
    ("KEYS = [ran()]", None),
    ("KEYS = [%s]\nran()" % KEY_TEXT, None),
    ("import os\nKEYS = []", None),
    ("KEYS = []\nKEYS = [%s]" % KEY_TEXT, None),
    ("KEYS = []\nKEYS += [%s]" % KEY_TEXT, None),
    ("KEYS = []\nif True:\n    KEYS.append(1)", None),
    ("KEYS = [{'key_id': 'x'}]", None),
    ("KEYS = [%s]" % KEY_TEXT.replace("'master'", "3"), None),
    ("KEYS = 'none'", None),
    ("A = B = []", None),
    ("", None),
    ("KEYS = [", None),
])
def test_a_moved_tag_runs_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str, held: int | None,
                                  capsys: pytest.CaptureFixture[str]) -> None:
    """The file is only read: written in any other way than ours, it is an error and never a program."""
    def ran() -> Any:
        raise AssertionError("the file of the tag was run")
    import builtins
    monkeypatch.setattr(builtins, "ran", ran, raising=False)
    github = GitHub(tmp_path / "gh")
    github.sources["v1.2.6"] = source
    if held is not None:
        assert ci_build.keys_at("v1.2.6", "o/r", github) == [stable_key()] * held
        return
    with pytest.raises(SystemExit):
        ci_build.keys_at("v1.2.6", "o/r", github)
    assert "::error::the keys in update_keys.py of v1.2.6 can't be read" in capsys.readouterr().out


@pytest.mark.parametrize("changelog, notes, warned", [
    ("# What's new\n\n## 2.0.0\n\n- New \u00e9.\n\n## 1.2.5\n\n- Old.\n", "- New \u00e9.", False),
    ("# What's new\n\n## Unreleased\n\n- Soon.\n\n## 1.2.5\n\n- Old.\n", "- Soon.", True),
    ("# What's new\n\n## 1.2.5\n\n- Old.\n", "Uncle Farmer 2.0.0", True),
    (None, "Uncle Farmer 2.0.0", True),
])
def test_the_drafts_notes_are_the_versions_own(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                               changelog: str | None, notes: str, warned: bool) -> None:
    path = tmp_path / "CHANGELOG.md"
    if changelog is not None:
        path.write_text(changelog, encoding="utf-8")
    assert ci_build.stable_notes(VERSION, str(path)) == notes
    assert ("no section for 2.0.0" in capsys.readouterr().out) == warned


def test_notes_that_are_cut_are_said(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "CHANGELOG.md"
    path.write_text("# What's new\n\n## 2.0.0\n\n" + "- A line of news.\n" * 10000, encoding="utf-8")
    assert len(ci_build.stable_notes(VERSION, str(path)).encode("utf-8")) < ci_build.NOTES_MOST + 100
    assert "the notes of the draft are cut" in capsys.readouterr().out


# ================================================================ release.py
@pytest.mark.parametrize("draft_option", [True, False])
def test_release_py_publishes_nothing_once_stable_releases_are_signed(monkeypatch: pytest.MonkeyPatch,
                                                                      draft_option: bool) -> None:
    def never(*args: object, **kwargs: object) -> Any:
        raise AssertionError("the release went on")
    options = release.Options(version="9.9.9", notes="n", notes_file=None, draft=draft_option, local=False,
                              no_check=False, full=False)
    monkeypatch.setattr(release, "_args", returning(options))
    monkeypatch.setattr(release, "_checked_version", never)
    with pytest.raises(SystemExit, match="signed by CI"):
        release.main()


@pytest.mark.parametrize("keys, local", [(APP_KEYS, True), (UNTIL_NOW, False)])
def test_release_py_still_builds_locally_and_as_before_without_the_key(monkeypatch: pytest.MonkeyPatch,
                                                                       keys: list[TrustedKey], local: bool) -> None:
    class Went(Exception):
        pass

    def on(*args: object) -> Any:
        raise Went
    hold(monkeypatch, keys)
    options = release.Options(version="9.9.9", notes="n", notes_file=None, draft=False, local=local, no_check=False,
                              full=False)
    monkeypatch.setattr(release, "_args", returning(options))
    monkeypatch.setattr(release, "_checked_version", on)
    with pytest.raises(Went):
        release.main()


def test_verify_release_accepts_what_ci_signed(built: tuple[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    assert verify_release.main([built[0], "--manifest", str(built[1] / MANIFEST)]) == 0
    assert "OK: Uncle Farmer 2.0.0 (master channel, sequence 740)" in capsys.readouterr().out
