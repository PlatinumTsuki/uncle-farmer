# pyright: reportPrivateUsage=false
"""Updates between versions: journals stay readable by older and newer builds.

Two builds share every update. The running app begins the journal, and the NEW release's copier
continues it. If something goes wrong, the copy's rescue runtime recovers it. That runtime is
published once and never updated, so it is often 1.2.0's code. A copier that wanted its own
"protected" list exactly once refused every 1.2.0 app's journal, so every update rolled back.

tests/data/compat/update_recovery_1_2_0.py.txt is update_recovery.py exactly as tag v1.2.0 has it,
the code inside every 1.2.0 rescue runtime. Never edit it: add the next frozen version beside it."""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import updater
from test_updater_hardening import app as app, flat  # noqa: F401  (app is a fixture)

COMPAT = Path(__file__).parent / "data" / "compat"


def frozen_recovery(version: str) -> Any:
    """A released update_recovery.py, loaded as its own module."""
    source = (COMPAT / ("update_recovery_%s.py.txt" % version.replace(".", "_"))).read_text(encoding="utf-8")
    name = "update_recovery_" + version.replace(".", "_")
    spec = importlib.util.spec_from_loader(name, loader=None)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module          # dataclasses and typing look the module up by name
    exec(compile(source, str(COMPAT / name), "exec"), module.__dict__)
    return module


@pytest.fixture(scope="module")
def v1_2_0() -> types.ModuleType:
    return frozen_recovery("1.2.0")


def test_the_journal_stamp_is_the_one_1_2_0_writes(v1_2_0: Any) -> None:
    assert sorted(updater.recovery.JOURNAL_STAMP) == v1_2_0.protected_names()


@pytest.mark.parametrize("fails", [False, True])
def test_every_journal_this_build_writes_is_readable_by_a_1_2_0_rescue_runtime(
        app: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, v1_2_0: Any, fails: bool) -> None:  # noqa: F811
    """At every journal write of a whole update (and of a rollback), the 1.2.0 code can load it."""
    flat(app, "old")
    src = flat(tmp_path / "release")
    seen: list[str] = []
    original = updater.recovery.checkpoint

    def check(operation: str) -> None:
        journal = v1_2_0.load(str(app))        # raises if the 1.2.0 rescue runtime would refuse it
        if journal is not None:
            seen.append(journal["state"])
        original(operation)

    monkeypatch.setattr(updater.recovery, "checkpoint", check)
    if fails:
        copy, calls = updater.shutil.copy2, [0]

        def failing(source: Any, target: Any, **kwargs: Any) -> Any:
            calls[0] += 1
            if calls[0] == 3:
                raise OSError("injected copy failure")
            return copy(source, target, **kwargs)

        monkeypatch.setattr(updater.shutil, "copy2", failing)
        with pytest.raises((OSError, updater.UpdateError)):
            updater.apply(str(app), str(src), lambda text: None)
    else:
        updater.apply(str(app), str(src), lambda text: None)
    assert seen and seen[-1] == ("ROLLED_BACK" if fails else "COMMITTED")


def test_this_copier_continues_the_journal_a_1_2_0_app_began(app: Path, tmp_path: Path, v1_2_0: Any) -> None:  # noqa: F811
    """The real failure: a 1.2.0 app begins the journal while it downloads, then this build's
    copier carries the update out."""
    flat(app, "old")
    src = flat(tmp_path / "release")
    v1_2_0.begin(str(app), "0.4.0", "0.5.0", "DOWNLOADING")
    updater.apply(str(app), str(src), lambda text: None)
    journal = updater.recovery.load(str(app))
    assert journal is not None and journal["state"] == "COMMITTED"


@pytest.mark.parametrize("stamp", [
    ["agent/run", ".recovery", "bootstrap.exe", "data/game_texts.json", "logs", "market", "messages", "plans",
     "profiles", "results", "schedules.json", "scripts", "settings.json", "survey", "update"],   # dev.364-.370
    [".recovery", "agent/run", "data/game_texts.json", "logs", "messages", "plans", "profiles", "results",
     "schedules.json", "scripts", "settings.json", "survey", "unclefarmer.exe", "update"],       # front-door layout
    ["a-future-folder", "agent/run", ".recovery", "bootstrap.exe", "data/game_texts.json", "logs", "messages",
     "plans", "profiles", "results", "schedules.json", "scripts", "settings.json", "survey", "update"],  # later
])
def test_a_journal_another_build_stamped_is_continued(app: Path, stamp: list[str]) -> None:  # noqa: F811
    record = updater.recovery.begin(str(app), "1.2.0", "1.2.1", "DOWNLOADING")
    record["protected"] = stamp
    updater.recovery.save(str(app), record, "DOWNLOADING", "other-build")
    continued = updater.recovery.begin(str(app), "1.2.0", "1.2.1", "STAGING")
    assert continued["id"] == record["id"] and continued["state"] == "STAGING"


@pytest.mark.parametrize("stamp", [None, "logs", [], ["logs", "LOGS"], ["logs", 3], [""]])
def test_a_malformed_stamp_is_still_refused(app: Path, stamp: object) -> None:  # noqa: F811
    record = updater.recovery.begin(str(app), "1.2.0", "1.2.1")
    record["protected"] = stamp
    with pytest.raises(updater.recovery.RecoveryError, match="preservation rules"):
        updater.recovery.validate(record, str(app))


def test_the_dev_build_the_ci_updates_from_is_the_one_the_players_are_offered(monkeypatch: pytest.MonkeyPatch) -> None:
    import json
    import update_compat

    def rel(tag: str, **over: Any) -> dict[str, Any]:
        name = "UncleFarmer-%s.zip" % tag.lstrip("v")
        out: dict[str, Any] = {"tag_name": tag, "prerelease": True, "draft": False,
                               "assets": [{"name": name, "state": "uploaded", "browser_download_url": "https://github.com/afnannasir/uncle-farmer/releases/download/x/" + name}]}
        out.update(over)
        return out

    listing = [rel("v1.2.4-dev.9"), rel("v1.2.4-dev.10"),
               rel("v1.2.4-dev.11", assets=[{"name": "UncleFarmer-1.2.4-dev.11.zip", "state": "starter", "browser_download_url": "https://github.com/afnannasir/uncle-farmer/releases/download/x/x"}]),
               rel("v1.2.4-dev.12", draft=True), rel("v1.2.3", prerelease=False)]
    def gh(*args: str, cwd: str | None = None) -> str:
        return json.dumps(listing)

    monkeypatch.setattr(update_compat, "run", gh)
    assert update_compat.resolve("dev") == "v1.2.4-dev.10"


def test_the_failure_of_an_update_is_found_in_either_update_log(tmp_path: Path) -> None:
    import update_compat
    for name in ("logs/updater/updater.log", "logs/update.log"):
        app = tmp_path / name.replace("/", "_")
        (app / Path(name).parent).mkdir(parents=True)
        assert not update_compat.update_failed(str(app), "1.2.5")
        (app / name).write_text("the update to 1.2.5 didn't finish\n", encoding="utf-8")
        assert update_compat.update_failed(str(app), "1.2.5")
        assert not update_compat.update_failed(str(app), "1.2.6")


def test_the_wait_for_an_update_ends_when_the_new_updater_log_says_it_failed(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import update_compat
    log = tmp_path / "logs" / "updater" / "updater.log"
    log.parent.mkdir(parents=True)
    log.write_text("the update to 1.2.5 didn't finish: no room\n", encoding="utf-8")
    seen: list[str] = []

    def report(app: str) -> None:
        seen.append("report")

    def stop(app: str) -> None:
        seen.append("stop")

    def sleep(seconds: float) -> None:
        pytest.fail("it kept waiting")

    monkeypatch.setattr(update_compat, "report", report)
    monkeypatch.setattr(update_compat, "stop", stop)
    monkeypatch.setattr(update_compat.time, "sleep", sleep)
    with pytest.raises(SystemExit):
        update_compat.wait("the restarted app", lambda: False, str(tmp_path), "1.2.5")
    assert seen == ["report", "stop"]


@pytest.mark.parametrize("installed,leftover,passes", [
    (3, None, True),
    (4, "bootstrap-old-0123456789abcdef.tmp", True),        # newer is fine; the replaced copy is swept
    (2, None, False),                                       # the exchange did not happen
    (3, "bootstrap-0123456789abcdef.tmp", False),           # a leftover that cannot be removed
])
def test_the_ci_checks_the_exchanged_bootstrap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                               installed: int, leftover: str | None, passes: bool) -> None:
    import zipfile
    import update_compat

    def program(number: int) -> bytes:
        mark = b"" if number == 2 else updater.BOOTSTRAP_REVISION_MARKER + b"%d" % number
        return updater.BOOTSTRAP_MARKER + b"\0" + mark

    new_zip = tmp_path / "new.zip"
    with zipfile.ZipFile(new_zip, "w") as z:
        z.writestr("Uncle Farmer/" + updater.BOOTSTRAP, program(3))
    revision = update_compat.shipped_revision(str(new_zip), str(tmp_path))
    assert revision == 3
    app = tmp_path / "Uncle Farmer"
    (app / updater.recovery.HERE).mkdir(parents=True)
    (app / updater.BOOTSTRAP).write_bytes(program(installed))
    if leftover:
        (app / updater.recovery.HERE / leftover).write_bytes(b"x")
    if not passes and leftover:
        def held(path: str) -> None:
            raise PermissionError("held")
        monkeypatch.setattr(updater.os, "remove", held)

    def nothing(app: str) -> None:
        pass

    monkeypatch.setattr(update_compat, "report", nothing)
    monkeypatch.setattr(update_compat, "stop", nothing)
    monkeypatch.setattr(update_compat, "WAIT", .5)
    if passes:
        update_compat.check_bootstrap(str(app), revision, "1.2.5")
    else:
        with pytest.raises(SystemExit):
            update_compat.check_bootstrap(str(app), revision, "1.2.5")


@pytest.mark.parametrize("version", ["2.0.0", "2.0.1-dev.7"])
def test_the_release_offered_to_old_copies_carries_the_signature_files(tmp_path: Path, version: str) -> None:
    import update_compat
    zip_path = tmp_path / "new.zip"
    zip_path.write_bytes(b"not really a zip")
    answer: Any = update_compat.offer(version, str(zip_path))
    names = [a["name"] for a in answer["assets"]]
    assert names[:2] == ["UncleFarmer-%s.manifest.json" % version, "UncleFarmer-%s.manifest.sig" % version]
    pick = updater._dev if updater.is_dev(version) else updater._stable
    rel = pick(answer)
    assert rel is not None and rel["asset"] == "UncleFarmer-%s.zip" % version
    assert rel["size"] == 16 and len(rel["sha256"]) == 64
    # this code of ours runs there once published, on a build that isn't signed yet: it must not ask for
    # the check, or no build could ever follow this one
    assert "path = updater.download(rel)\n" in update_compat.OLD_APP
