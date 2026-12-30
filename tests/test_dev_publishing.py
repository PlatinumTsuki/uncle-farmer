"""Publishing a signed development build (ci_build.py publish-dev): only what players' copies take, and
anything else changes nothing on GitHub. test_ci_build has the builds of a version that lists no key.
Every key is a TEST ONLY one; no network, and gh is a pretend one."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import ci_build
import sign_release
import update_test_key as test_key
from fake_github import RUN, RUN_ID, SHA, FakeGitHub, built as release_build
from test_ci_signing import APP_KEYS, PASSWORD, dev_key, hold, pem, stable_key
from unclefarmer import update_trust, updater
from unclefarmer.update_keys import TrustedKey

VERSION = "2.0.0-dev.740"
TAG = "v" + VERSION
ASSET = "UncleFarmer-%s.zip" % VERSION
MANIFEST, SIGNATURE = update_trust.manifest_name(VERSION), update_trust.signature_name(VERSION)
BACKUP_KEY = test_key.trusted(test_key.BACKUP, "backup")
NEW_KEY = "TEST-ONLY-DO-NOT-TRUST-2"
AFTER: list[TrustedKey] = [dev_key(NEW_KEY), BACKUP_KEY]        # the app once the key is replaced


@pytest.fixture(autouse=True)
def on_github(monkeypatch: pytest.MonkeyPatch) -> None:
    hold(monkeypatch, APP_KEYS)
    for name in (update_trust.TEST_KEYS_VARIABLE, "GITHUB_OUTPUT", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr(ci_build, "DRAFT_WAIT", 0.0)


def sign(built: tuple[str, Path], *key_ids: str, sequence: int = RUN, revoked: list[str] | None = None) -> None:
    built[1].mkdir(exist_ok=True)
    sign_release.sign(built[0], "dev", sequence, [], str(built[1]), revoked=revoked,
                      loaded=[(k, test_key.private(k)) for k in key_ids or (test_key.PRIMARY,)])


@pytest.fixture
def built(tmp_path: Path) -> tuple[str, Path]:
    """The build of a run on dev and its signature, as the publishing job fetches them."""
    both = release_build(tmp_path / "ci", VERSION), tmp_path / "sign"
    sign(both)
    return both


class GitHub(FakeGitHub):
    """GitHub as publish-dev sees it, for this version, with two earlier builds: one from before any
    signing, and one whose copies hold the key."""

    def __init__(self, folder: Path, keys: list[TrustedKey] | None = None, trouble: str = "", artifact: str = "",
                 earlier: bool = True) -> None:
        super().__init__(folder, VERSION, APP_KEYS if keys is None else keys, trouble, artifact)
        if earlier:
            self.add("2.0.0")
            self.add("2.0.0-dev.733")
            self.add_signed("2.0.0-dev.735")

    def add_signed(self, version: str, keys: list[TrustedKey] | None = None, **manifest: Any) -> dict[str, Any]:
        return self.add(version, APP_KEYS if keys is None else keys, manifest={
            "sequence": int(version.rsplit(".", 1)[1]), "version": version, **manifest})


EARLIER = ["v2.0.0", "v2.0.0-dev.733", "v2.0.0-dev.735"]


def publish(built: tuple[str, Path], github: GitHub, sha256: str | None = None, **more: Any) -> str:
    """As CI's job does it; sha256: what the build job said, the zip's own unless given."""
    build = ci_build.the_build("dev", built[0], RUN_ID, VERSION, SHA, "o/r",
                               ci_build.sha256_of(built[0]) if sha256 is None else sha256)
    return ci_build.publish_dev(build, str(built[1]), run=github, **more)


def stopped(built: tuple[str, Path], github: GitHub, capsys: pytest.CaptureFixture[str], why: str, **more: Any) -> None:
    """The job fails with one error that says why; nothing is published, and what was there stays."""
    before = github.published()
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        publish(built, github, **more)
    assert stop.value.code == 1
    errors = [line for line in capsys.readouterr().out.splitlines() if line.startswith("::error::")]
    assert len(errors) == 1 and why in errors[0]
    assert github.published() == before and github.drafts() == []


def warnings(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith("::warning::")]


# ---------------------------------------------------------------- published
def test_a_signed_build_is_published_with_its_two_files(tmp_path: Path, built: tuple[str, Path],
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    capsys.readouterr()
    assert publish(built, github) == TAG
    assert github.published() == [*EARLIER, TAG] and github.drafts() == []
    made = github.releases[-1]
    assert made["prerelease"] and sorted(a["name"] for a in made["assets"]) == sorted(
        [ASSET, ASSET + ".sha256", MANIFEST, SIGNATURE])
    said = capsys.readouterr().out
    assert "signature ok, key %s" % test_key.PRIMARY in said and "::" not in said       # neither warning nor error
    # the updater picks the zip, with the links of the two files beside it
    got = updater._dev(made)    # pyright: ignore[reportPrivateUsage]
    base = "https://github.com/o/r/releases/download/%s/" % TAG
    assert got is not None and got["url"] == base + ASSET
    assert got.get("manifests") == [base + MANIFEST] and got.get("signatures") == [base + SIGNATURE]


def test_it_is_a_draft_until_it_is_checked_and_never_the_latest(tmp_path: Path, built: tuple[str, Path]) -> None:
    github = GitHub(tmp_path / "gh")
    publish(built, github)
    create, change = github.changes()
    assert {"--draft", "--prerelease"} <= set(create) and create[create.index("--target") + 1] == SHA
    assert change[:4] == ["api", "--method", "PATCH", "repos/o/r/releases/%d" % github.releases[-1]["id"]]
    assert "make_latest=false" in change
    between = github.calls[github.calls.index(create) + 1:github.calls.index(change)]
    assert between == [["api", "repos/o/r/releases?per_page=100"]]                     # read back first


def test_the_notes_go_through_a_file(tmp_path: Path, built: tuple[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows takes no command line as long as they can be."""
    news = "- A line of news for the Dev channel.\n" * 2500
    (tmp_path / "CHANGELOG.md").write_text("# What's new\n\n## Unreleased\n\n" + news, encoding="utf-8")
    monkeypatch.setattr(ci_build, "ROOT", str(tmp_path))
    github = GitHub(tmp_path / "gh")
    publish(built, github)
    create = github.changes()[0]
    assert "--notes" not in create and sum(len(a) + 3 for a in create) < 8000
    notes = Path(create[create.index("--notes-file") + 1]).read_text(encoding="utf-8")
    assert notes.startswith("Development build %s" % VERSION) and notes.endswith(news.strip())


# ---------------------------------------------------------------- what is never published
def another_zip(built: tuple[str, Path]) -> None:
    release_build(Path(built[0]).parent, VERSION, extra=" ")


def without(name: str) -> Callable[[tuple[str, Path]], None]:
    return lambda built: (built[1] / name).unlink()


def with_manifest(key_id: str = test_key.PRIMARY, **changed: Any) -> Callable[[tuple[str, Path]], None]:
    def change(built: tuple[str, Path]) -> None:
        manifest = test_key.encode({**json.loads((built[1] / MANIFEST).read_bytes()), **changed})
        (built[1] / MANIFEST).write_bytes(manifest)
        (built[1] / SIGNATURE).write_bytes(test_key.sign(manifest, key_id))
    return change


def altered(built: tuple[str, Path]) -> None:
    (built[1] / MANIFEST).write_bytes((built[1] / MANIFEST).read_bytes() + b" ")


def another_commit(built: tuple[str, Path]) -> None:
    info = Path(built[0]).parent / "build-info.json"
    info.write_text(info.read_text(encoding="utf-8").replace(SHA, "f" * 40), encoding="utf-8")


@pytest.mark.parametrize("change, why", [
    (without(MANIFEST), "can't read"), (without(SIGNATURE), "can't read"), (another_zip, "for another update"),
    (altered, "not valid"), (with_manifest(test_key.OTHER), "doesn't know"),
    (with_manifest(test_key.STABLE), "doesn't know"),
    (with_manifest(files={"Uncle Farmer/UncleFarmer.exe": {"size": 9, "sha256": "0" * 64}}), "match the files"),
    (with_manifest(expires_at="2020-01-01T00:00:00Z"), "has already expired"),
    (with_manifest(channel="master"), "for another update"),
    (with_manifest(sequence=RUN + 1), "signed with the number 741, and its run's is 740"),
    (with_manifest(sequence=int(RUN_ID)), "signed with the number %s" % RUN_ID),
    (another_commit, "describes another build"),
])
def test_what_a_players_copy_would_refuse_is_never_published(tmp_path: Path, built: tuple[str, Path],
                                                             change: Callable[[tuple[str, Path]], None], why: str,
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    for number in range(700, 720):                  # and no older build is removed for it
        github.add("2.0.0-dev.%d" % number)
    change(built)
    stopped(built, github, capsys, why)
    assert github.changes() == []


def test_without_a_signature_nothing_is_published(tmp_path: Path, built: tuple[str, Path],
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    """The workflow never gets here without one; the command doesn't rely on it."""
    github = GitHub(tmp_path / "gh")
    for folder in (tmp_path / "nothing", Path("")):
        stopped((built[0], folder), github, capsys, "can't read")
    assert github.changes() == []


def test_a_mistyped_public_key_stops_at_ci(tmp_path: Path, built: tuple[str, Path],
                                           capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh", [{**dev_key(), "public_key": "a typing mistake"}, BACKUP_KEY])
    stopped(built, github, capsys, "lists no usable key for the dev channel")
    assert github.changes() == []


@pytest.mark.parametrize("change, why", [
    ({"head_repository": {"full_name": "someone/r"}}, "source repository is 'someone/r'"),
    ({"event": "pull_request"}, "its event is 'pull_request'"), ({"head_branch": "master"}, "its branch is 'master'"),
    ({"head_sha": "f" * 40}, "its commit is"), ({"path": ".github/workflows/other.yml"}, "its workflow is"),
    ({"run_number": RUN + 1}, "build-info.json beside the zip is not of the run"),
])
def test_only_a_run_of_this_repository_on_dev_is_published_or_signed(
        tmp_path: Path, built: tuple[str, Path], change: dict[str, Any], why: str, capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub(tmp_path / "gh")
    github.run.update(change)
    stopped(built, github, capsys, why)
    assert github.changes() == []
    monkeypatch.setattr(ci_build.number_to_sign, "__defaults__", (github,))
    with pytest.raises(SystemExit):
        sign_release.main(["sign", built[0], "--channel", "dev", "--run", RUN_ID, "--repo", "o/r", "--key", "a=b",
                           "--out", str(tmp_path / "by-hand")])
    assert why in capsys.readouterr().out and not (tmp_path / "by-hand").exists()


@pytest.mark.parametrize("sha256", ["0" * 64, ""])
def test_another_zip_than_the_runs_is_not_published(tmp_path: Path, built: tuple[str, Path], sha256: str,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    """Compared with what the build job said, or by hand with the run's own artifact."""
    theirs = release_build(tmp_path / "theirs", VERSION, extra=" ")
    github = GitHub(tmp_path / "gh", artifact=theirs)
    stopped(built, github, capsys, "the zip is not the one the run", sha256=sha256)
    assert github.changes() == []


@pytest.mark.parametrize("ours", [9001, 9002, 9003])
def test_by_hand_the_zip_of_any_of_the_runs_builds_is_taken(tmp_path: Path, built: tuple[str, Path], ours: int) -> None:
    """A run that was run again holds one artifact of that name for each build, and `gh run download`
    gives any of them."""
    others = [release_build(tmp_path / name, VERSION, extra=name) for name in ("one", "two")]
    github = GitHub(tmp_path / "gh")
    github.artifacts = dict(zip([ours, *({9001, 9002, 9003} - {ours})], [built[0], *others]))
    assert publish(built, github, sha256="") == TAG


def test_by_hand_none_of_the_runs_builds_is_another_zip(tmp_path: Path, built: tuple[str, Path],
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    others = [release_build(tmp_path / name, VERSION, extra=name) for name in ("one", "two")]
    github = GitHub(tmp_path / "gh")
    github.artifacts = {9001: others[0], 9002: others[1], 9003: built[0], 9004: ""}
    github.expired = {9003}                         # GitHub has thrown it away: nothing left to compare with
    stopped(built, github, capsys, "the run's %s, %s)" % (ci_build.sha256_of(others[1]), ci_build.sha256_of(others[0])),
            sha256="")
    assert github.changes() == [] and github.fetched() == [9004, 9002, 9001]


def test_a_tag_on_another_commit_stops_it(tmp_path: Path, built: tuple[str, Path],
                                          capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.tags = {TAG: "f" * 40}
    stopped(built, github, capsys, "already exists on another commit")
    github.tags = {TAG: SHA}
    assert publish(built, github) == TAG


@pytest.mark.parametrize("trouble, why", [
    ("a damaged file", "didn't reach the draft"), ("a missing file", "the draft of %s holds" % TAG),
    ("a file cut short", "didn't reach the draft"), ("it stays a draft", "didn't come out as a dev pre-release")])
def test_what_goes_wrong_on_github_is_taken_away_again(tmp_path: Path, built: tuple[str, Path], trouble: str, why: str,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    stopped(built, GitHub(tmp_path / "gh", trouble=trouble), capsys, why)


@pytest.mark.parametrize("trouble", ["gh stops halfway", "GitHub doesn't publish it"])
def test_a_command_that_fails_halfway_leaves_nothing(tmp_path: Path, built: tuple[str, Path], trouble: str) -> None:
    github = GitHub(tmp_path / "gh", trouble=trouble)
    with pytest.raises(SystemExit):
        publish(built, github)
    assert github.published() == EARLIER and github.drafts() == []
    github.trouble = ""                             # and the job, run again, publishes it
    assert publish(built, github) == TAG and github.published() == [*EARLIER, TAG]


# ---------------------------------------------------------------- run again, and what is left behind
def test_a_build_already_published_is_left_alone(tmp_path: Path, built: tuple[str, Path],
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    """Its run was run again, or it was signed by hand meanwhile: two signatures of one number would differ."""
    github = GitHub(tmp_path / "gh")
    there = github.add_signed(VERSION)
    assert publish((built[0], tmp_path / "nothing"), github) == TAG
    assert there in github.releases and github.changes() == []
    assert "::notice::%s is already published: nothing is made or changed" % TAG in capsys.readouterr().out


@pytest.mark.parametrize("version, keys, answer", [
    (VERSION, APP_KEYS, "no"), ("2.0.0-dev.735", APP_KEYS, "yes"),
    ("2.0.0-dev.735", [BACKUP_KEY], "no")])          # not signed yet: one replaces the build of its own run
def test_the_workflow_is_told_whether_the_build_is_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str,
                                                       keys: list[TrustedKey], answer: str) -> None:
    hold(monkeypatch, keys)
    output = tmp_path / "output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setattr(ci_build.say_published, "__defaults__", (None, GitHub(tmp_path / "gh")))
    ci_build.main(["is-published", "--version", version])
    assert output.read_text(encoding="utf-8") == "published=%s\n" % answer


@pytest.mark.parametrize("moment", [2, 3])
def test_a_build_published_meanwhile_is_left_alone(tmp_path: Path, built: tuple[str, Path], moment: int,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.before_list[moment] = lambda: github.add_signed(VERSION)
    assert publish(built, github) == TAG
    assert github.changes() == [] and "is already published" in capsys.readouterr().out


def test_a_newer_build_already_published_stops_it(tmp_path: Path, built: tuple[str, Path],
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    """An old run, run again: no copy would be offered it, and those of the newer one would refuse it."""
    github = GitHub(tmp_path / "gh")
    github.add_signed("2.0.0-dev.741")
    stopped(built, github, capsys, "v2.0.0-dev.741 is already published: no copy would be offered")


def test_another_kind_of_release_with_that_tag_is_left_alone(tmp_path: Path, built: tuple[str, Path],
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add(VERSION, prerelease=False)
    stopped(built, github, capsys, "is not a dev pre-release: left alone")
    assert github.changes() == []


def test_the_drafts_stopped_jobs_left_are_removed(tmp_path: Path, built: tuple[str, Path]) -> None:
    """A newer push cancels a run while it publishes. Such a draft has no tag, so it goes by its number."""
    github = GitHub(tmp_path / "gh")
    for version in ("2.0.0-dev.738", VERSION):
        github.add(version, draft=True)
    kept = [github.add("2.0.1", draft=True), github.add("2.0.0-dev.741", draft=True)]
    publish(built, github)
    assert github.drafts() == kept and github.published() == [*EARLIER, TAG]


def test_a_draft_just_deleted_that_the_list_still_shows_is_not_the_new_one(tmp_path: Path,
                                                                           built: tuple[str, Path]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add(VERSION, draft=True)
    github.ghosts = {4, 5, 6}                       # from right after it was deleted
    assert publish(built, github) == TAG
    assert github.published() == [*EARLIER, TAG] and github.drafts() == []


def test_only_the_newest_builds_are_kept(tmp_path: Path, built: tuple[str, Path]) -> None:
    github = GitHub(tmp_path / "gh")
    for number in range(710, 722):
        github.add("2.0.0-dev.%d" % number)
    github.add("2.0.0-dev.739", draft=True)         # doesn't count among them
    publish(built, github, keep=5)
    assert github.published() == [*EARLIER, "v2.0.0-dev.720", "v2.0.0-dev.721", TAG]


# ---------------------------------------------------------------- the copies out there
def test_the_copies_that_only_warn_and_those_that_check_nothing_go_on(tmp_path: Path, built: tuple[str, Path],
                                                                      capsys: pytest.CaptureFixture[str]) -> None:
    """The first build that refuses instead of warning: 733's copies hold no key, 735's do."""
    capsys.readouterr()
    assert publish(built, GitHub(tmp_path / "gh")) == TAG
    assert warnings(capsys) == []


def test_a_key_the_players_do_not_have_yet_stops_it(tmp_path: Path, built: tuple[str, Path],
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    """The dev key leaked or was lost, and its entry was replaced: the new build knows the new key, but
    the copies out there are the ones that check it."""
    github = GitHub(tmp_path / "gh", AFTER)
    sign(built, NEW_KEY)
    stopped(built, github, capsys, "every copy of v2.0.0-dev.735, the newest of its channel, would refuse %s" % VERSION)
    assert github.changes() == []
    # signed with the backup key, which they know, it goes; the old key can be withdrawn with it
    sign(built, test_key.BACKUP, revoked=[test_key.PRIMARY])
    assert publish(built, github) == TAG
    assert warnings(capsys) == []


def test_the_builds_after_a_replaced_key_go_on_and_name_the_copies_left_behind(
        tmp_path: Path, built: tuple[str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh", AFTER)
    github.add("1.9.9", [*APP_KEYS, stable_key()])                          # its players can change to Dev
    github.add_signed("2.0.0-dev.739", AFTER, revoked_keys=[test_key.PRIMARY])   # the one signed by hand
    sign(built, NEW_KEY)
    capsys.readouterr()
    assert publish(built, github) == TAG
    (line,) = warnings(capsys)
    assert "v2.0.0-dev.735, v1.9.9 (The update is signed with a key" in line and "backup key" in line
    assert "dev.733" not in line and "dev.739" not in line
    # that build signed by hand with the backup key instead leaves nobody behind
    github.releases.pop()
    sign(built, test_key.BACKUP)
    assert publish(built, github) == TAG and warnings(capsys) == []


def test_both_keys_leave_no_copy_behind(tmp_path: Path, built: tuple[str, Path],
                                        capsys: pytest.CaptureFixture[str]) -> None:
    """A planned replacement: the new entry beside the old one, first signed by the old key alone."""
    both = [*APP_KEYS, dev_key(NEW_KEY)]
    for signers in ((test_key.PRIMARY,), (test_key.PRIMARY, NEW_KEY)):
        github = GitHub(tmp_path / ("gh%d" % len(signers)), both)
        sign(built, *signers)
        assert publish(built, github) == TAG and warnings(capsys) == []


@pytest.mark.parametrize("theirs, why", [
    ({"sequence": RUN + 1}, "older than one"),                             # the run numbers started again
    ({"revoked_keys": [test_key.PRIMARY]}, "was withdrawn")])
def test_what_the_newest_copies_remember_counts(tmp_path: Path, built: tuple[str, Path], theirs: dict[str, Any],
                                                why: str, capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh")
    github.add_signed("2.0.0-dev.739", **theirs)
    stopped(built, github, capsys, why)
    assert github.changes() == []


def test_with_every_key_lost_a_person_can_still_publish(tmp_path: Path, built: tuple[str, Path],
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    github = GitHub(tmp_path / "gh", [dev_key(NEW_KEY)])
    sign(built, NEW_KEY)
    stopped(built, github, capsys, "would refuse")
    assert publish(built, github, strand=True) == TAG
    assert "would refuse %s" % VERSION in warnings(capsys)[0]


def test_a_key_taken_out_of_the_list_stops_the_unsigned_build(tmp_path: Path, built: tuple[str, Path],
                                                              capsys: pytest.CaptureFixture[str]) -> None:
    """While no key is listed a build goes out unsigned, but the copies out there would refuse this one."""
    github = GitHub(tmp_path / "gh", [BACKUP_KEY])
    stopped(built, github, capsys, "the copies of v2.0.0-dev.735 refuse one that isn't signed. List the key again")
    assert github.changes() == []


# ---------------------------------------------------------------- by hand
def test_a_build_ci_could_not_sign_is_signed_and_published_by_hand(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                   capsys: pytest.CaptureFixture[str]) -> None:
    """docs/UPDATER_SIGNING.md, "Signing a build by hand": the run's artifact in one folder, the two
    commands, and nothing typed but the run."""
    zip_path = release_build(tmp_path / "uf", VERSION)
    github = GitHub(tmp_path / "gh", AFTER, artifact=zip_path)
    monkeypatch.setattr(ci_build.number_to_sign, "__defaults__", (github,))
    monkeypatch.setattr(ci_build.publish_dev, "__defaults__", ("", ci_build.DEV_KEEP, github, False))
    key = tmp_path / "backup.pem"
    key.write_text(pem(test_key.BACKUP), encoding="utf-8")

    def not_shared(path: str) -> list[str]:
        return []

    def typed(prompt: str = "") -> str:
        return PASSWORD
    monkeypatch.setattr(sign_release, "readable_by_others", not_shared)
    monkeypatch.setattr(sign_release.getpass, "getpass", typed)
    command = ["sign", zip_path, "--channel", "dev", "--repo", "o/r", "--key", "%s=%s" % (test_key.BACKUP, key),
               "--revoke", test_key.PRIMARY]
    assert sign_release.main(command) == 1 and "needs --run, the id of the run on dev" in capsys.readouterr().out
    assert sign_release.main([*command, "--run", RUN_ID]) == 0
    assert json.loads((tmp_path / "uf" / MANIFEST).read_bytes())["sequence"] == RUN
    ci_build.main(["publish-dev", "--zip", zip_path, "--signature-dir", str(tmp_path / "uf"), "--run", RUN_ID, "--repo",
                   "o/r"])
    assert github.published() == [*EARLIER, TAG]
    assert github.fetched() == [9001, 9001]                                # compared with the run's artifact
    # once published, it can't be signed another way, unless its pre-release is deleted first
    capsys.readouterr()
    with pytest.raises(SystemExit):
        sign_release.main([*command, "--run", RUN_ID])
    assert "delete its pre-release first" in capsys.readouterr().out
    github.releases.pop()
    assert sign_release.main([*command, "--run", RUN_ID]) == 0


def test_the_workflows_command(built: tuple[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    github = GitHub(tmp_path / "gh")
    monkeypatch.setattr(ci_build.publish_dev, "__defaults__", ("", ci_build.DEV_KEEP, github, False))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    ci_build.main(["publish-dev", "--zip", built[0], "--signature-dir", str(built[1]), "--run", RUN_ID, "--sha256",
                   ci_build.sha256_of(built[0]), "--version", VERSION, "--sha", SHA])
    assert github.published() == [*EARLIER, TAG]
    assert github.fetched() == []                                          # the build job's checksum was enough
    assert not os.path.exists(tmp_path / "output.txt")
