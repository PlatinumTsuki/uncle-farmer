"""The CI build's packaging (ci_build.py): names, checksums, the zip and agent checks, build info and
the built exe's self-test. The Nuitka build itself only runs in CI (half an hour); these use a
pretend folder."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from conftest import returning, stand_in

import build_exe
import ci_build
import sign_release
from fake_github import RUN_ID, SHA, FakeGitHub, built as release_build
from unclefarmer import selftest


def fake_folder(root: Path, leave_out: str = "") -> Path:
    """A built folder holding one file for each of build_exe.REQUIRED (bar leave_out)."""
    out = root / "Uncle Farmer"
    for pattern in build_exe.REQUIRED:
        if pattern == leave_out:
            continue
        name = pattern.replace("*", "x")
        path = out / name / "__init__.py" if pattern in build_exe.updater.RUNTIME_DIRS else out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    if leave_out not in build_exe.updater.LEGACY_DIRS:
        build_exe.legacy_dirs(str(out))
    return out


def zipped(folder: Path, dest: Path) -> Path:
    with zipfile.ZipFile(dest, "w") as z:
        for f in folder.rglob("*"):
            if f.is_file():
                z.write(f, "Uncle Farmer/" + f.relative_to(folder).as_posix())
    return dest


def test_names_say_the_build_type_branch_version_and_commit() -> None:
    assert ci_build.zip_name("development", "0.6.0", SHA) == "UncleFarmer-dev-0123456.zip"
    assert ci_build.zip_name("production", "0.6.0", SHA) == "UncleFarmer-master-0.6.0-0123456.zip"
    with pytest.raises(SystemExit):
        ci_build.zip_name("nightly", "0.6.0", SHA)


def test_the_checksum_is_the_finished_zips_and_sha256sum_readable(tmp_path: Path) -> None:
    z = zipped(fake_folder(tmp_path), tmp_path / "UncleFarmer-dev-0123456.zip")
    digest = ci_build.write_checksum(str(z))
    assert digest == hashlib.sha256(z.read_bytes()).hexdigest()
    assert (tmp_path / "UncleFarmer-dev-0123456.zip.sha256").read_text(encoding="ascii") == \
        "%s *UncleFarmer-dev-0123456.zip\n" % digest


def test_a_complete_zip_passes_and_a_missing_file_is_named(tmp_path: Path) -> None:
    good = zipped(fake_folder(tmp_path / "a"), tmp_path / "good.zip")
    assert ci_build.verify_zip(str(good), build_exe.REQUIRED) == []
    bad = zipped(fake_folder(tmp_path / "b", leave_out="agent/unclefarmer-agent.jar"), tmp_path / "bad.zip")
    assert ci_build.verify_zip(str(bad), build_exe.REQUIRED) == ["agent/unclefarmer-agent.jar"]


def test_a_broken_or_misshapen_zip_stops_the_build(tmp_path: Path) -> None:
    junk = tmp_path / "junk.zip"
    junk.write_bytes(b"not a zip")
    with pytest.raises(SystemExit):
        ci_build.verify_zip(str(junk), build_exe.REQUIRED)
    loose = tmp_path / "loose.zip"
    with zipfile.ZipFile(loose, "w") as z:
        z.writestr("UncleFarmer.exe", "x")              # not inside "Uncle Farmer/"
    with pytest.raises(SystemExit):
        ci_build.verify_zip(str(loose), build_exe.REQUIRED)


def test_the_built_folder_check_names_what_is_missing(tmp_path: Path) -> None:
    build_exe.verify(str(fake_folder(tmp_path / "ok")))
    with pytest.raises(SystemExit) as e:
        build_exe.verify(str(fake_folder(tmp_path / "no", leave_out="data/knowledge.json")))
    assert "data/knowledge.json" in str(e.value)


def klass(major: int) -> bytes:
    return b"\xca\xfe\xba\xbe" + struct.pack(">HH", 0, major) + b"\x00" * 8


def agent_jar(path: Path, major: int = 52, manifest: str = "Premain-Class: unclefarmer.agent.BotAgent\r\n") -> Path:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\r\n" + manifest)
        z.writestr("unclefarmer/agent/BotAgent.class", klass(52))
        z.writestr("unclefarmer/agent/World.class", klass(major))
    return path


def test_the_agent_jar_must_be_java_8_with_its_entry_class(tmp_path: Path) -> None:
    ci_build.verify_agent(str(agent_jar(tmp_path / "ok.jar")))
    with pytest.raises(SystemExit):
        ci_build.verify_agent(str(agent_jar(tmp_path / "new.jar", major=61)))     # Java 17 classes
    with pytest.raises(SystemExit):
        ci_build.verify_agent(str(agent_jar(tmp_path / "plain.jar", manifest="")))
    with pytest.raises(SystemExit):
        ci_build.verify_agent(str(tmp_path / "absent.jar"))
    assert ci_build.class_major(klass(52)) == 52


def test_build_info_describes_the_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in {"GITHUB_RUN_ID": "99", "GITHUB_RUN_NUMBER": "7", "GITHUB_REPOSITORY": "o/uncle-farmer",
                 "RUNNER_OS": "Windows", "UPX_DIR": ""}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(ci_build, "tool_version", stand_in(ci_build.tool_version, lambda cmd: "tool 1.0"))
    z = zipped(fake_folder(tmp_path), tmp_path / "UncleFarmer-master-0.6.0-0123456.zip")
    info = ci_build.build_info("production", "0.6.0", SHA, "master", str(z), "ab" * 32)
    assert info["build_type"] == "production" and info["branch"] == "master" and info["version"] == "0.6.0"
    assert info["commit"] == SHA and info["commit_short"] == "0123456"
    assert info["workflow_run_id"] == "99" and info["workflow_run_number"] == "7"
    assert info["built_at_utc"].endswith("Z") and info["sha256"] == "ab" * 32
    assert info["package"] == z.name and info["package_bytes"] == z.stat().st_size
    assert json.loads(json.dumps(info)) == info


def _smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, report: dict[str, Any] | None, code: int) -> None:
    z = zipped(fake_folder(tmp_path / "f"), tmp_path / "b.zip")

    def run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
        assert cmd[1] == "--self-test" and timeout == ci_build.SMOKE_SECONDS
        if report is not None:
            Path(cmd[2]).write_text(json.dumps(report), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, code)
    monkeypatch.setattr(ci_build.subprocess, "run", run)
    ci_build.smoke_test(str(z), str(tmp_path / "work"))


def test_the_smoke_test_passes_on_a_good_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _smoke(tmp_path, monkeypatch, {"ok": True, "frozen": True,
                                   "checks": [{"check": "imports", "ok": True, "detail": "wx"}]}, 0)


@pytest.mark.parametrize("report,code", [
    ({"ok": False, "frozen": True, "checks": []}, 1),       # a failed check
    ({"ok": True, "frozen": False, "checks": []}, 0),       # ran from source, not the built exe
    (None, 0),                                              # no report at all
])
def test_the_smoke_test_stops_the_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                        report: dict[str, Any] | None, code: int) -> None:
    with pytest.raises(SystemExit):
        _smoke(tmp_path, monkeypatch, report, code)


def test_the_self_test_from_source_reports_every_check(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    code = selftest.run(str(path))
    report = json.loads(path.read_text(encoding="utf-8"))
    assert code == 0 and report["ok"] is True and report["frozen"] is False
    assert [r["check"] for r in report["checks"]] == ["imports", "native routing", "data", "translations", "help texts",
                                                       "game agent"]
    assert all(r["ok"] for r in report["checks"] if r["required"])


def test_a_failing_required_self_test_check_fails_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> str:
        raise RuntimeError("no data")
    monkeypatch.setattr(selftest, "checks", lambda: [("data", broken, True), ("game agent", broken, False)])
    path = tmp_path / "report.json"
    assert selftest.run(str(path)) == 1
    rows = json.loads(path.read_text(encoding="utf-8"))["checks"]
    assert rows[0]["ok"] is False and "no data" in rows[0]["detail"]


def test_the_build_keeps_docstrings_the_help_windows_show() -> None:
    # -OO strips docstrings: Commands for trusted players and Script commands came up empty
    assert build_exe.PYTHON_FLAG == "--python-flag=-O"


def test_the_self_test_fails_when_the_help_texts_are_gone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer import messages
    monkeypatch.setattr(messages, "__doc__", None)
    path = tmp_path / "report.json"
    assert selftest.run(str(path)) == 1
    row = next(r for r in json.loads(path.read_text(encoding="utf-8"))["checks"] if r["check"] == "help texts")
    assert row["ok"] is False and "messages" in row["detail"]


def test_the_self_test_fails_when_certifi_bundle_is_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import certifi
    monkeypatch.setattr(certifi, "where", lambda: str(tmp_path / "missing-cacert.pem"))
    path = tmp_path / "report.json"
    assert selftest.run(str(path)) == 1
    row = next(r for r in json.loads(path.read_text(encoding="utf-8"))["checks"] if r["check"] == "imports")
    assert row["ok"] is False and "certifi" in row["detail"]


def test_upx_comes_from_upx_dir_or_path_never_a_local_drive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "upx.exe").write_bytes(b"")
    monkeypatch.setenv("UPX_DIR", str(tmp_path))
    assert build_exe.upx_dir() == str(tmp_path)
    monkeypatch.setenv("UPX_DIR", str(tmp_path / "nowhere"))
    with pytest.raises(SystemExit):
        build_exe.upx_dir()
    monkeypatch.delenv("UPX_DIR")
    monkeypatch.setattr(build_exe.shutil, "which", returning(None))
    with pytest.raises(SystemExit) as e:
        build_exe.upx_dir()
    assert "UPX not found" in str(e.value)


# ---------------------------------------------------------------- the Dev channel's builds
def test_the_release_version_marks_a_dev_build_with_its_run() -> None:
    assert ci_build.release_version("production", "0.9.0", 57) == "0.9.0"
    assert ci_build.release_version("development", "0.9.0", 57) == "0.9.0-dev.57"
    with pytest.raises(SystemExit):
        ci_build.release_version("nightly", "0.9.0", 57)


@pytest.mark.parametrize("value, want", [("57", 57), ("", 0), ("x", 0), ("-3", 0)])
def test_the_run_number_comes_from_github(monkeypatch: pytest.MonkeyPatch, value: str, want: int) -> None:
    monkeypatch.setenv("GITHUB_RUN_NUMBER", value)
    assert ci_build.run_number() == want


def test_build_info_says_the_release_version_and_channel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ci_build, "tool_version", stand_in(ci_build.tool_version, lambda cmd: "tool 1.0"))
    monkeypatch.setenv("UPX_DIR", "")
    z = zipped(fake_folder(tmp_path), tmp_path / "UncleFarmer-dev-0123456.zip")
    info = ci_build.build_info("development", "0.9.0", SHA, "dev", str(z), "ab" * 32, "0.9.0-dev.57")
    assert info["version"] == "0.9.0" and info["release_version"] == "0.9.0-dev.57" and info["channel"] == "dev"
    assert ci_build.build_info("production", "0.9.0", SHA, "master", str(z), "ab" * 32)["channel"] == "master"


@pytest.mark.parametrize("build_type, want_version, want_channel", [
    ("development", "-dev.41", "dev"), ("production", "", "master")])
def test_every_build_carries_its_build_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, build_type: str,
                                            want_version: str, want_channel: str) -> None:
    import release
    from unclefarmer import __version__
    out = tmp_path / "dist" / "Uncle Farmer"
    monkeypatch.setattr(build_exe, "OUT", str(out))
    monkeypatch.setattr(release, "OUT", str(out))
    monkeypatch.setattr(build_exe, "main", lambda full=False: fake_folder(tmp_path / "dist"))
    monkeypatch.setattr(ci_build, "commit", returning((SHA, "dev")))
    monkeypatch.setattr(ci_build, "git", returning(SHA))
    no_report: dict[str, Any] = {}
    monkeypatch.setattr(ci_build, "smoke_test", returning(no_report))
    monkeypatch.setattr(ci_build, "tool_version", returning("tool 1.0"))
    monkeypatch.setenv("GITHUB_RUN_NUMBER", "41")
    monkeypatch.setenv("UPX_DIR", "")
    github_output = tmp_path / "out.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(github_output))
    ci_build.build(build_type, str(tmp_path / "ci"))
    (zip_path,) = (tmp_path / "ci").glob("*.zip")
    with zipfile.ZipFile(zip_path) as z:
        built = json.loads(z.read("Uncle Farmer/build.json"))
    assert "UncleFarmer.exe" in built.pop("files")
    assert built == {"version": __version__ + want_version, "channel": want_channel, "commit": SHA}
    said = github_output.read_text(encoding="utf-8")
    assert "release_version=%s%s\n" % (__version__, want_version) in said
    assert "sha256=%s\n" % ci_build.sha256_of(str(zip_path)) in said


def published(tag: str, prerelease: bool = True, **over: Any) -> dict[str, Any]:
    rel: dict[str, Any] = {"tag_name": tag, "prerelease": prerelease, "draft": False, "assets": []}
    rel.update(over)
    return rel


DEV = "0.9.0-dev.57"


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ci_build, "DRAFT_WAIT", 0.0)


def unsigned(tmp_path: Path, gh: FakeGitHub, version: str = DEV, sha: str = SHA, repo: str = "o/r",
             keep: int = ci_build.DEV_KEEP) -> str:
    """Publish a build whose version lists no key for development builds (test_dev_publishing has the
    signed ones)."""
    zip_path = release_build(tmp_path / "ci", DEV)
    return ci_build.publish_dev(ci_build.the_build("dev", zip_path, RUN_ID, version, sha, repo), keep=keep, run=gh)


def deleted(gh: FakeGitHub) -> list[str]:
    return [c[2] for c in gh.calls if c[:2] == ["release", "delete"]]


def test_a_dev_build_is_published_as_a_pre_release_never_latest(tmp_path: Path) -> None:
    gh = FakeGitHub(tmp_path / "gh", DEV, [])
    gh.add("0.9.0")
    assert unsigned(tmp_path, gh) == "v" + DEV
    create, change = gh.changes()
    assert create[2] == "v" + DEV and {"--prerelease", "--draft"} <= set(create)
    assert create[create.index("--target") + 1] == SHA and create[create.index("--repo") + 1] == "o/r"
    assert "PATCH" in change and "make_latest=false" in change
    uploads = [os.path.basename(a) for a in create[:create.index("--repo")] if os.path.isfile(a)]
    assert uploads == ["UncleFarmer-0.9.0-dev.57.zip", "UncleFarmer-0.9.0-dev.57.zip.sha256"]
    sha_file = tmp_path / "ci" / "publish" / "UncleFarmer-0.9.0-dev.57.zip.sha256"
    zip_path = tmp_path / "ci" / "UncleFarmer-dev-0123456.zip"
    assert sha_file.read_text(encoding="ascii").split()[0] == hashlib.sha256(zip_path.read_bytes()).hexdigest()
    assert gh.published() == ["v0.9.0", "v" + DEV]              # the stable release is never touched


def test_only_the_newest_dev_pre_releases_are_kept(tmp_path: Path) -> None:
    gh = FakeGitHub(tmp_path / "gh", DEV, [])
    for number in range(40, 52):                               # 12 older dev builds
        gh.add("0.9.0-dev.%d" % number)
    others = [gh.add("0.9.0"), gh.add("0.8.0"),
              gh.add("0.9.0-dev.1", prerelease=False),         # dev-shaped, but not a pre-release
              gh.add("1.0.0-beta.1", prerelease=True), gh.add("x", tag_name="nightly", prerelease=True)]
    unsigned(tmp_path, gh, keep=10)
    assert sorted(deleted(gh)) == ["v0.9.0-dev.40", "v0.9.0-dev.41", "v0.9.0-dev.42"]
    assert all(r in gh.releases for r in others) and "v" + DEV in gh.published()


def test_prune_orders_by_version_not_by_text() -> None:
    rels = [published("v0.9.0-dev.%d" % n) for n in (9, 10, 100)] + [published("v0.10.0-dev.2")]
    assert ci_build.to_prune(rels, 2) == ["v0.9.0-dev.10", "v0.9.0-dev.9"]
    assert ci_build.to_prune(rels, 0) == ci_build.to_prune(rels, 1)      # the newest always stays


def test_a_re_run_of_an_unsigned_build_replaces_its_own_pre_release(tmp_path: Path) -> None:
    gh = FakeGitHub(tmp_path / "gh", DEV, [])
    earlier, draft = gh.add(DEV), gh.add(DEV, draft=True)
    gh.ghosts = {4}                                            # the list still shows the draft it deleted
    unsigned(tmp_path, gh)
    assert deleted(gh) == ["v" + DEV] and gh.published() == ["v" + DEV]
    assert earlier not in gh.releases and draft not in gh.releases


def test_a_stable_release_with_that_tag_is_never_replaced(tmp_path: Path) -> None:
    gh = FakeGitHub(tmp_path / "gh", DEV, [])
    gh.add(DEV, prerelease=False)
    with pytest.raises(SystemExit):
        unsigned(tmp_path, gh)
    assert gh.changes() == []


def test_a_zip_that_reaches_github_with_another_checksum_is_not_published(tmp_path: Path) -> None:
    gh = FakeGitHub(tmp_path / "gh", DEV, [], trouble="a damaged file")
    with pytest.raises(SystemExit):
        unsigned(tmp_path, gh)
    assert gh.releases == []


@pytest.mark.parametrize("version, sha, repo", [
    ("0.9.0", SHA, "o/r"),                  # a stable version is never published here
    ("0.9.0-dev.x", SHA, "o/r"),
    ("0.9.0-dev.57", "abc", "o/r"),
    ("0.9.0-dev.57", SHA, ""),
])
def test_publishing_needs_a_dev_version_a_commit_and_a_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                  version: str, sha: str, repo: str) -> None:
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    gh = FakeGitHub(tmp_path / "gh", DEV, [])
    with pytest.raises(SystemExit):
        unsigned(tmp_path, gh, version, sha, repo)
    assert gh.calls == []


def test_what_gh_prints_can_go_to_a_file_byte_for_byte(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    """gh played by a small Python script: its argument is what it writes, and it fails without one."""
    script = "import sys; a = sys.argv[1]; sys.stderr.write('' if a else 'gh: Not Found'); " \
             "sys.stdout.buffer.write(bytes.fromhex(a)); sys.exit(not a)"
    real = cast(Callable[..., subprocess.CompletedProcess[str]], subprocess.run)

    def played(command: list[str], **more: Any) -> subprocess.CompletedProcess[str]:
        assert command[0] == "gh"
        return real([sys.executable, "-I", "-c", script, *command[1:]], **more)
    monkeypatch.setattr(ci_build.subprocess, "run", played)
    path = tmp_path / "artifact.zip"
    assert ci_build.gh(["504b00ff0d0a0a"], str(path)) == "" and path.read_bytes() == b"PK\x00\xff\r\n\n"
    assert ci_build.gh(["c3a9"]) == "\u00e9"
    for save in ("", str(path)):
        with pytest.raises(SystemExit):
            ci_build.gh([""], save)
        assert "failed: gh: Not Found" in capsys.readouterr().out


def test_an_artifact_is_fetched_by_its_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                          capsys: pytest.CaptureFixture[str]) -> None:
    """The workflow's command, in a run that holds two builds of the same name."""
    old, new = (release_build(tmp_path / name, DEV, extra=name) for name in ("old", "new"))
    gh = FakeGitHub(tmp_path / "gh", DEV, [])
    gh.artifacts = {9001: new, 9002: old}               # the ids don't follow the order of the builds
    monkeypatch.setattr(ci_build.fetch, "__defaults__", (None, gh))
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    out = tmp_path / "dist" / "ci"
    ci_build.main(["fetch", "--id", "9001", "--out", str(out)])
    assert sorted(p.name for p in out.iterdir()) == ["UncleFarmer-dev-0123456.zip", "build-info.json"]
    assert (out / "UncleFarmer-dev-0123456.zip").read_bytes() == Path(new).read_bytes() and gh.fetched() == [9001]
    assert "UncleFarmer-dev-0123456.zip" in capsys.readouterr().out


@pytest.mark.parametrize("number, repo, why", [("", "o/r", "not an artifact's id"), ("UncleFarmer-dev", "o/r", "id"),
                                               ("9001", "", "no repository"), ("9001", "o/r", "didn't come whole")])
def test_an_artifact_that_cannot_be_fetched_stops_the_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, number: str,
                                                          repo: str, why: str,
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    """An empty id is what a job gets when the one before it uploaded nothing."""
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)

    def cut_short(args: list[str], save: str = "") -> str:
        Path(save).write_bytes(b"PK\x03\x04 and no more")
        return ""
    with pytest.raises(SystemExit):
        ci_build.fetch(number, str(tmp_path / "out"), repo, cut_short)
    assert why in capsys.readouterr().out and not (tmp_path / "out").exists()


def workflow() -> tuple[str, dict[str, str]]:
    """ci.yml: what comes before the jobs, and each job's text by its name."""
    text = (Path(ci_build.ROOT) / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    head, jobs = text.split("\njobs:\n", 1)
    pieces = re.split(r"(?m)^  ([a-z][a-z-]*):\n", jobs)
    return head, dict(zip(pieces[1::2], pieces[2::2]))


@pytest.mark.parametrize("channel, signer, taker, command, goes_on", [
    ("dev", "sign-dev", "publish-dev", "publish-dev",
     "(needs.sign-dev.outputs.signature == 'yes' || needs.sign-dev.outputs.signature == 'no')"),
    ("master", "sign-stable", "draft-stable", "draft-stable", "needs.sign-stable.outputs.signature == 'yes'")])
def test_the_workflow_signs_in_one_job_and_checks_in_another(channel: str, signer: str, taker: str, command: str,
                                                             goes_on: str) -> None:
    """The two channels alike: what the signing job made goes out only once a job without the secrets
    has checked it, and whatever fails there fails the run."""
    head, jobs = workflow()
    sign, take = jobs.pop(signer), jobs.pop(taker)
    only = "if: github.event_name != 'pull_request' && github.ref == 'refs/heads/%s'" % channel
    assert only + "\n" in sign and "needs: [build]" in sign
    assert "%s && %s\n" % (only, goes_on) in take and "needs: [build, %s]" % signer in take
    assert "continue-on-error" not in sign + take and "always()" not in take and "cancelled()" not in take
    # the key's two secrets: in the signing step alone, in a job that can't write
    everything_else = head + "".join(jobs.values()) + take
    step = sign.split("- name: Sign the ", 1)[1].split("- name:", 1)[0]
    assert sign.count("${{ secrets.") == step.count("${{ secrets.") == 2 and "${{ secrets." not in take
    for name in sign_release.SECRETS[channel]:
        assert "%s: ${{ secrets.%s }}\n" % (name, name) in step and name not in everything_else
    assert "contents: write" not in sign and "contents: read" in sign and "contents: write" in take
    # beside them: the synced environment's own python
    assert ".venv/Scripts/python.exe sign_release.py ci-sign \"$zip\" --channel %s" % channel in step
    assert not re.search(r"(?m)^ *[^#\s].*uv run", sign + take)
    # signed files only, checked and put on GitHub by one command, never told to strand players
    assert ".venv/Scripts/python.exe ci_build.py %s" % command in take and "--signature-dir dist/sign" in take
    assert "--strand-older-copies" not in take and "gh release" not in sign + take
    # both compare the zip they fetched with what the build job said before it ran anything old
    assert "sha256: ${{ steps.build.outputs.sha256 }}\n" in jobs["build"]
    for job in (sign, take):
        assert "uv sync --locked --only-group signing" in job and "enable-cache: false" in job
        assert "ZIP_SHA256: ${{ needs.build.outputs.sha256 }}\n" in job and '--sha256 "$ZIP_SHA256"' in job
        assert "runs-on: windows-latest" in job
    assert '--run "$GITHUB_RUN_ID"' in take
    # fetched by the ids the uploads gave: after a run was run again, a name can stand for an old artifact
    for job, wanted in ((sign, [("BUILD_ID", "build.outputs.artifact_id", "dist/ci")]),
                        (take, [("BUILD_ID", "build.outputs.artifact_id", "dist/ci"),
                                ("SIGNATURE_ID", signer + ".outputs.signature_id", "dist/sign")])):
        assert re.findall(r'(\w+): \$\{\{ needs\.(\S+) \}\}\n        run: \.venv/Scripts/python\.exe ci_build\.py fetch '
                          r'--id "\$\1" --out (\S+)\n', job) == wanted
        assert job.count("ci_build.py fetch --id") == len(wanted) and "actions: read" in job
    assert "gh run download \"" not in sign + take and "uses: actions/download-artifact" not in head + everything_else
    for job, name, output, upload in ((jobs["build"], "Upload the build", "artifact_id", "upload"),
                                      (sign, "Keep the signature for ", "signature_id", "keep")):
        assert "      %s: ${{ steps.%s.outputs.artifact-id }}\n" % (output, upload) in job
        kept = job.split("- name: " + name, 1)[1].split("- name:", 1)[0]
        assert "        id: %s\n" % upload in kept and "uses: actions/upload-artifact@" in kept
    # a version already out is never signed again: that is known before the step with the secrets
    asked = sign.split("- name: See whether", 1)[1].split("- name:", 1)[0]
    assert "id: version\n" in asked and "ci_build.py is-published" in asked
    assert "if: steps.version.outputs.published == 'no'\n" in step and "${{ secrets." not in asked


def test_no_other_job_of_the_workflow_writes_or_holds_a_secret() -> None:
    head, jobs = workflow()
    text = head + "".join(jobs.values())
    assert "permissions:\n  contents: read\n" in head and "secrets: inherit" not in text      # the default: read-only
    assert text.count("${{ secrets.") == 4
    assert sorted(n for n, job in jobs.items() if "contents: write" in job) == [
        "draft-stable", "leftover-draft", "publish-dev"]
    # both channels are built and uploaded by the same job, which publishes nothing
    assert "github.ref == 'refs/heads/dev' || github.ref == 'refs/heads/master'" in jobs["build"]
    assert "release_version: ${{ steps.build.outputs.release_version }}" in jobs["build"]


def test_the_workflow_names_the_drafts_left_after_a_failure_on_master() -> None:
    """After a failure anywhere: a job that holds no secret and changes nothing."""
    _head, jobs = workflow()
    left = jobs["leftover-draft"]
    named = re.search(r"needs: \[(.*)\]", left)
    assert named and set(named[1].split(", ")) == jobs.keys() - {"sign-dev", "publish-dev", "leftover-draft"}
    assert "contains(needs.*.result, 'failure')" in left and "github.ref == 'refs/heads/master' }}\n" in left
    assert "ci_build.py leftover-draft\n" in left and "${{ secrets." not in left and left.count("run:") == 1


def test_the_uv_beside_the_keys_is_one_version_that_reads_the_lock_in_pull_requests() -> None:
    """Changed in every place together. A uv.lock that this version can't read, or finds out of date,
    fails a check of the pull request, and not the signing after the merge."""
    _head, jobs = workflow()
    pinned = {name: found for name, job in jobs.items()
              if (found := re.findall(r'\n          version: "(\S+)"\n          checksum: "([0-9a-f]{64})"\n', job))}
    assert pinned.keys() == {"static", "sign-dev", "publish-dev", "sign-stable", "draft-stable"}
    assert len({tuple(found) for found in pinned.values()}) == 1 and len(pinned["static"]) == 1
    assert "        run: uv sync --locked\n" in jobs["static"] and "    if: " not in jobs["static"]


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to inspect the lock")
def test_uv_lock_keeps_dev_and_build_tools_out_of_runtime_dependencies() -> None:
    text = subprocess.check_output(
        ["uv", "export", "--locked", "--no-default-groups", "--no-emit-project",
         "--no-header", "--format", "requirements-txt"],
        cwd=ci_build.ROOT, text=True, encoding="utf-8",
    ).lower()
    assert "orjson==" not in text            # (JSON through the standard library since 2026-12)
    for runtime in ("wxpython==", "numpy==", "pydantic==", "certifi=="):
        assert runtime in text
    for tool in ("pytest==", "nuitka==", "pyright=="):
        assert tool not in text
    assert "--hash=sha256:" in text


@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to inspect the lock")
def test_uv_profiling_dependencies_are_opt_in() -> None:
    cmd = ["uv", "export", "--locked", "--no-emit-project", "--no-header", "--format", "requirements-txt"]
    default = subprocess.check_output(cmd, cwd=ci_build.ROOT, text=True, encoding="utf-8").lower()
    profiling = subprocess.check_output(
        [*cmd, "--only-group", "profiling"], cwd=ci_build.ROOT, text=True, encoding="utf-8",
    ).lower()
    assert "cachebox==" not in default + profiling
    for package in ("py-spy==", "yappi=="):
        assert package not in default
        assert package in profiling


def published_notes(tmp_path: Path) -> str:
    gh = FakeGitHub(tmp_path / "gh", DEV, [])
    unsigned(tmp_path, gh)
    create = gh.changes()[0]
    return Path(create[create.index("--notes-file") + 1]).read_text(encoding="utf-8")


def test_a_dev_build_says_what_has_changed_so_far(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "CHANGELOG.md").write_text(
        "# What's new\n\n## Unreleased\n\n- A new thing for the Dev channel.\n\n## 1.2.0\n\n- Older news.\n",
        encoding="utf-8")
    monkeypatch.setattr(ci_build, "ROOT", str(tmp_path))
    notes = published_notes(tmp_path)
    assert "A new thing for the Dev channel." in notes and "Older news." not in notes
    assert notes.startswith("Development build 0.9.0-dev.57")


@pytest.mark.parametrize("changelog", [None, "# What's new\n\n## 1.2.0\n\n- Older news.\n",
                                       "# What's new\n\n## Unreleased\n\n## 1.2.0\n\n- Older news.\n"])
def test_a_dev_build_without_news_still_publishes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                   changelog: str | None) -> None:
    if changelog is not None:
        (tmp_path / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    monkeypatch.setattr(ci_build, "ROOT", str(tmp_path))
    assert published_notes(tmp_path) == ci_build.dev_notes(DEV, SHA)


def test_the_news_in_the_notes_is_cut_to_fit(tmp_path: Path) -> None:
    changes = "- a line with an accent: é\n" * 100000
    notes = ci_build.dev_notes("0.9.0-dev.57", SHA, changes=changes)
    assert len(notes.encode("utf-8")) < ci_build.NOTES_MOST + 1000 and notes.rstrip().endswith("…")
    assert notes.rstrip()[:-1].rstrip().endswith("é")             # cut between lines, not inside one


def test_the_news_of_a_big_unreleased_section_is_kept_whole() -> None:
    changes = "- a change that takes a line to tell, and then a few more words to fill it up\n" * 600
    assert 45000 < len(changes) < ci_build.NOTES_MOST             # about what the changelog holds now
    notes = ci_build.dev_notes("0.9.0-dev.57", SHA, changes=changes)
    assert notes.endswith(changes.strip()) and "…" not in notes
