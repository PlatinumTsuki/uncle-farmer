# pyright: reportPrivateUsage=false
# White-box tests: _open is replaced by a fake GitHub (a leading-underscore name of the updater).
"""Release channels (updater.py): Master reads GitHub's latest stable release, Dev the newest CI
pre-release of the dev branch, and neither ever takes the other's. Also the setting itself, the
built copy's own version (build.json) and how versions of both channels compare. No network."""

from __future__ import annotations

import io
import json
import os
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from email.utils import formatdate
from pathlib import Path
from typing import Any

import pytest

from unclefarmer import __version__, settings, updater

BASE = ".".join(str(n) for n in updater.version_tuple(__version__)[:3])


def asset(name: str, **over: Any) -> dict[str, Any]:
    a: dict[str, Any] = {"name": name, "size": 10, "digest": "sha256:" + "ab" * 32, "state": "uploaded",
                         "browser_download_url": "https://github.com/dl/" + name, "url": "https://api.github.com/assets/" + name}
    a.update(over)
    return a


def stable(version: str, **over: Any) -> dict[str, Any]:
    rel: dict[str, Any] = {"tag_name": "v" + version, "body": "stable notes", "draft": False, "prerelease": False,
                           "assets": [asset("UncleFarmer-%s.zip" % version)]}
    rel.update(over)
    return rel


def dev(version: str, **over: Any) -> dict[str, Any]:
    rel: dict[str, Any] = {"tag_name": "v" + version, "body": "dev notes", "draft": False, "prerelease": True,
                           "assets": [asset("UncleFarmer-%s.zip" % version),
                                      asset("UncleFarmer-%s.zip.sha256" % version)]}
    rel.update(over)
    return rel


class GitHub:
    """A pretend GitHub API: the latest stable release at LATEST, the release list at RELEASES."""

    def __init__(self, latest: Any = None, releases: Any = None) -> None:
        self.latest: Any = latest
        self.releases: Any = releases if releases is not None else []
        self.asked: list[str] = []

    def open(self, url: str, accept: str, timeout: float) -> io.BytesIO:
        self.asked.append(url)
        answer: Any
        if url == updater.LATEST % updater.REPO:
            answer = self.latest
        elif url == updater.RELEASES % (updater.REPO, updater.DEV_PAGE):
            answer = self.releases
        else:
            raise AssertionError("asked an unknown address: " + url)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)    # type: ignore[arg-type]
        return io.BytesIO(json.dumps(answer).encode())


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> GitHub:
    gh = GitHub()
    monkeypatch.setattr(updater, "_open", gh.open)
    monkeypatch.setattr(updater, "REPO", "owner/uncle-farmer")
    return gh


@pytest.fixture
def copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """This copy's folder, where build.json says which build it is."""
    monkeypatch.setattr(updater.paths, "APP", str(tmp_path))
    return tmp_path


# ---------------------------------------------------------------- the setting
@pytest.mark.parametrize("value, want", [(None, "master"), ("", "master"), ("beta", "master"), (1, "master"),
                                         ("master", "master"), ("dev", "dev")])
def test_the_channel_is_master_unless_dev_is_chosen(value: object, want: str) -> None:
    assert updater.channel(value) == want


def test_existing_settings_without_a_channel_are_on_master() -> None:
    with open(updater.paths.SETTINGS, "w", encoding="utf-8") as f:
        json.dump({"language": "en", "check_updates": True}, f)        # written by an older version
    assert settings.load_app()["update_channel"] == "master"
    assert settings.APP_DEFAULTS["update_channel"] == "master"


def test_dev_stays_chosen_after_a_restart() -> None:
    s = settings.load_app()
    s["update_channel"] = "dev"
    settings.save_app(s)
    assert settings.load_app()["update_channel"] == "dev"            # read again, as the next start does
    s["update_channel"] = "master"
    settings.save_app(s)
    assert settings.load_app()["update_channel"] == "master"


def test_an_unknown_channel_in_the_file_falls_back_to_master_and_keeps_the_rest() -> None:
    with open(updater.paths.SETTINGS, "w", encoding="utf-8") as f:
        json.dump({"update_channel": "nightly", "language": "ur"}, f)
    s = settings.load_app()
    assert s["update_channel"] == "master" and s["language"] == "ur"


# ---------------------------------------------------------------- master
def test_master_reads_the_latest_stable_release(github: GitHub) -> None:
    github.latest = stable("0.10.0")
    rel = updater.latest(update_channel="master")
    assert rel is not None and rel["version"] == "0.10.0" and rel["asset"] == "UncleFarmer-0.10.0.zip"
    assert github.asked == [updater.LATEST % updater.REPO]


def test_master_is_the_default_channel(github: GitHub) -> None:
    github.latest = stable("0.10.0")
    rel = updater.latest()
    assert rel is not None and rel["version"] == "0.10.0"
    assert github.asked == [updater.LATEST % updater.REPO]


@pytest.mark.parametrize("rel", [
    dev("0.10.0-dev.5"),                                   # a pre-release
    dev("0.10.0-dev.5", prerelease=False),                 # a dev build that wasn't marked pre-release
    stable("0.10.0", assets=[asset("UncleFarmer-0.10.0-dev.5.zip")]),    # only a dev zip on it
    stable("0.10.0", draft=True),
], ids=["pre-release", "dev tag", "dev asset", "draft"])
def test_master_never_takes_a_dev_build(github: GitHub, rel: dict[str, Any]) -> None:
    github.latest = rel
    assert updater.latest(update_channel="master") is None


def test_master_with_no_release_is_none(github: GitHub) -> None:
    assert updater.latest(update_channel="master") is None


# ---------------------------------------------------------------- dev
def test_dev_takes_the_newest_dev_build_and_nothing_else(github: GitHub) -> None:
    github.releases = [
        stable("0.11.0"),                                   # newer, but stable: not on this channel
        dev("0.10.0-dev.99", draft=True),
        dev("0.10.0-dev.98", assets=[asset("UncleFarmer-0.10.0-dev.98.zip", state="new")]),   # still uploading
        dev("0.10.0-dev.97", assets=[asset("UncleFarmer-0.10.0.zip")]),    # asset doesn't match the tag
        dev("0.10.0-dev.96", prerelease=False),
        dev("0.10.0-beta.1"),                               # a pre-release, but not a dev build
        dev("0.10.0-dev.9"),
        dev("0.10.0-dev.10"),                               # newer than dev.9 by number, not by text
        dev("0.9.0-dev.80"),
    ]
    rel = updater.latest(update_channel="dev")
    assert rel is not None
    assert rel["version"] == "0.10.0-dev.10" and rel["tag"] == "v0.10.0-dev.10"
    assert rel["asset"] == "UncleFarmer-0.10.0-dev.10.zip" and rel["sha256"] == "ab" * 32
    assert rel["url"] == "https://github.com/dl/UncleFarmer-0.10.0-dev.10.zip"
    assert github.asked == [updater.RELEASES % (updater.REPO, updater.DEV_PAGE)]


def test_dev_with_only_stable_releases_is_none(github: GitHub) -> None:
    github.releases = [stable("0.10.0"), stable("0.9.0")]
    assert updater.latest(update_channel="dev") is None


def test_dev_with_no_releases_at_all_is_none(github: GitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    tick = 100.0
    monkeypatch.setattr(updater.time, "monotonic", lambda: tick)
    github.releases = None                                 # 404
    assert updater.latest(update_channel="dev") is None
    tick += updater.RELEASE_TTL + 1
    github.releases = []
    assert updater.latest(update_channel="dev") is None
    assert len(github.asked) == 2


@pytest.mark.parametrize("answer, match", [
    ({"message": "odd"}, "isn't a list"),
    (urllib.error.HTTPError("u", 500, "boom", {}, None), "500"),    # type: ignore[arg-type]
    (urllib.error.URLError("no dns"), "no dns"),
])
def test_a_failed_dev_check_is_an_update_error(github: GitHub, answer: Any, match: str) -> None:
    github.releases = answer
    with pytest.raises(updater.UpdateError, match=match):
        updater.latest(update_channel="dev")


def test_check_swallows_a_failed_dev_check_and_logs_it(github: GitHub) -> None:
    github.releases = urllib.error.URLError("offline")
    assert updater.check(update_channel="dev") is None
    with open(os.path.join(updater.paths.LOGS, "updater", "updater.log"), encoding="utf-8") as f:
        assert "update check (dev) failed: offline" in f.read()


def test_no_repository_asks_nobody_on_either_channel(github: GitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(updater, "REPO", "")
    assert updater.latest(update_channel="dev") is None and updater.latest(update_channel="master") is None
    assert github.asked == []


# ---------------------------------------------------------------- switching
def test_switching_channels_switches_the_source(github: GitHub, copy: Path) -> None:
    github.latest = stable("99.0.0")
    github.releases = [dev("99.0.0-dev.3"), stable("99.0.0")]
    on_dev = updater.check(update_channel="dev")
    on_master = updater.check(update_channel="master")
    assert on_dev is not None and on_dev["version"] == "99.0.0-dev.3"
    assert on_master is not None and on_master["version"] == "99.0.0"
    assert github.asked == [updater.RELEASES % (updater.REPO, updater.DEV_PAGE), updater.LATEST % updater.REPO]


def test_startup_and_help_share_recent_release_metadata(github: GitHub) -> None:
    github.releases = [dev("99.0.0-dev.3")]
    assert updater.check(update_channel="dev") is not None
    assert updater.latest(update_channel="dev") is not None
    assert github.asked == [updater.RELEASES % (updater.REPO, updater.DEV_PAGE)]


def test_primary_rate_limit_blocks_both_channels_until_reset(
        github: GitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1_800_000_000
    monkeypatch.delenv("UNCLEFARMER_GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(updater.time, "time", lambda: now)
    headers = Message()
    headers["X-RateLimit-Remaining"] = "0"
    headers["X-RateLimit-Reset"] = str(now + 120)
    github.releases = urllib.error.HTTPError("u", 403, "Forbidden", headers, io.BytesIO(
        b'{"message":"API rate limit exceeded"}'))

    assert updater.check(update_channel="dev") is None
    # A restarted copy still sees the anonymous cooldown on disk.
    monkeypatch.setattr(updater, "_rate_limits", {})
    with pytest.raises(updater.RateLimited, match="Try again in 2 minutes"):
        updater.latest(update_channel="master")
    assert github.asked == [updater.RELEASES % (updater.REPO, updater.DEV_PAGE)]
    now += 121
    github.latest = stable("99.0.0")
    assert updater.latest(update_channel="master") is not None
    assert len(github.asked) == 2


@pytest.mark.parametrize("code, header", [(403, "seconds"), (429, "date"), (403, "body"), (429, None)])
def test_secondary_limit_and_retry_after(github: GitHub, monkeypatch: pytest.MonkeyPatch,
                                         code: int, header: str | None) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(updater.time, "time", lambda: now)
    headers = Message()
    if header in ("seconds", "date"):
        headers["Retry-After"] = "95" if header == "seconds" else formatdate(now + 95, usegmt=True)
    message = b'{"message":"You have exceeded a secondary rate limit."}' if header == "body" else b""
    github.latest = urllib.error.HTTPError("u", code, "Slow down", headers, io.BytesIO(message))
    with pytest.raises(updater.RateLimited) as caught:
        updater.latest()
    assert caught.value.until == now + (95 if header in ("seconds", "date") else 60)
    with pytest.raises(updater.RateLimited):
        updater.latest()
    assert len(github.asked) == 1


def test_an_ordinary_403_does_not_block_other_checks(github: GitHub) -> None:
    github.latest = urllib.error.HTTPError("u", 403, "Forbidden", Message(), io.BytesIO(
        b'{"message":"Resource not accessible by personal access token"}'))
    with pytest.raises(updater.UpdateError, match="GitHub answered 403"):
        updater.latest()
    github.releases = [dev("99.0.0-dev.3")]
    assert updater.latest(update_channel="dev") is not None
    assert len(github.asked) == 2


def test_anonymous_cooldown_does_not_block_a_configured_token(
        github: GitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UNCLEFARMER_GITHUB_TOKEN", raising=False)
    headers = Message()
    headers["Retry-After"] = "60"
    github.latest = urllib.error.HTTPError("u", 429, "Slow down", headers, io.BytesIO())
    with pytest.raises(updater.RateLimited):
        updater.latest()
    monkeypatch.setenv("UNCLEFARMER_GITHUB_TOKEN", "test-token")
    github.latest = stable("99.0.0")
    rel = updater.latest()
    assert rel is not None and rel["url"].startswith("https://api.github.com/assets/")
    assert len(github.asked) == 2


def test_concurrent_update_checks_share_one_request(github: GitHub) -> None:
    github.latest = stable("99.0.0")
    with ThreadPoolExecutor(max_workers=4) as workers:
        results = list(workers.map(_check_version, range(8)))
    assert results == ["99.0.0"] * 8
    assert len(github.asked) == 1


def _check_version(_number: int) -> str | None:
    rel = updater.latest()
    return rel["version"] if rel else None


# ---------------------------------------------------------------- this copy and comparing
@pytest.mark.parametrize("newer, older", [
    ("0.9.0-dev.57", "0.9.0"), ("0.10.0", "0.9.0-dev.57"), ("0.9.0-dev.58", "0.9.0-dev.57"),
    ("0.9.0-dev.100", "0.9.0-dev.99"), ("1.0.0-dev.1", "0.99.0-dev.500"),
    ("1.0.1-dev.3", "1.0.1-dev.2"), ("1.0.2-dev.1", "1.0.1"), ("1.0.1-dev.3", "1.0.1"),
    ("1.0.2", "1.0.1-dev.3"), ("1.0.2", "1.0.1-dev.129"), ("1.1.0", "1.0.1-dev.129"),
])
def test_dev_builds_come_after_their_release_and_before_the_next(newer: str, older: str) -> None:
    # dev keeps the last release's version and CI adds its run number: 1.0.1-dev.129 was built
    # after 1.0.1 was released, so it is newer than 1.0.1 and older than 1.0.2 (not semver's order)
    assert updater.is_newer(newer, older) and not updater.is_newer(older, newer)


@pytest.mark.parametrize("version, same", [
    ("1.0.1", "1.0.1"), ("v1.0.1", "1.0.1"), ("1.0.1-dev.3", "1.0.1-dev.3"),
])
def test_a_version_is_never_newer_than_itself(version: str, same: str) -> None:
    assert not updater.is_newer(version, same) and not updater.is_newer(same, version)


def test_a_copy_without_build_json_is_its_own_version(copy: Path) -> None:
    assert updater.installed_version() == __version__


def test_a_dev_build_knows_its_build_number(copy: Path) -> None:
    updater.write_build(str(copy), BASE + "-dev.57", "dev", "0" * 40)
    assert updater.installed_version() == BASE + "-dev.57"
    with open(copy / updater.BUILD_FILE, encoding="utf-8") as f:
        assert json.load(f) == {"version": BASE + "-dev.57", "channel": "dev", "commit": "0" * 40,
                                "files": [updater.BUILD_FILE]}


def test_a_stable_build_says_its_version(copy: Path) -> None:
    updater.write_build(str(copy), __version__, "master")
    assert updater.installed_version() == __version__


@pytest.mark.parametrize("content", [
    json.dumps({"version": "0.0.1-dev.5"}),             # another version's leftover
    json.dumps({"version": "999.0.0"}),
    json.dumps({"version": "junk"}),
    "{broken", "[]",
])
def test_a_build_json_that_isnt_this_copys_counts_for_nothing(copy: Path, content: str) -> None:
    (copy / updater.BUILD_FILE).write_text(content, encoding="utf-8")
    assert updater.installed_version() == __version__


def test_a_dev_build_is_not_offered_itself_again(github: GitHub, copy: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    tick = 100.0
    monkeypatch.setattr(updater.time, "monotonic", lambda: tick)
    updater.write_build(str(copy), BASE + "-dev.57", "dev")
    github.releases = [dev(BASE + "-dev.57")]
    assert updater.check(update_channel="dev") is None
    tick += updater.RELEASE_TTL + 1
    github.releases = [dev(BASE + "-dev.58"), dev(BASE + "-dev.57")]
    newer = updater.check(update_channel="dev")
    assert newer is not None and newer["version"] == BASE + "-dev.58"


def test_back_on_master_a_dev_build_waits_for_a_newer_stable_release(
        github: GitHub, copy: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tick = 100.0
    monkeypatch.setattr(updater.time, "monotonic", lambda: tick)
    updater.write_build(str(copy), BASE + "-dev.57", "dev")
    github.latest = stable(BASE)                           # the release this dev build came after
    assert updater.check(update_channel="master") is None
    tick += updater.RELEASE_TTL + 1
    major, minor = updater.version_tuple(BASE)[:2]
    github.latest = stable("%d.%d.0" % (major, minor + 1))
    newer = updater.check(update_channel="master")
    assert newer is not None and not updater.is_dev(newer["version"])


def test_a_dev_build_on_master_is_offered_the_next_patch_release(github: GitHub, copy: Path) -> None:
    updater.write_build(str(copy), BASE + "-dev.129", "dev")
    major, minor, patch = updater.version_tuple(BASE)[:3]
    github.latest = stable("%d.%d.%d" % (major, minor, patch + 1))
    newer = updater.check(update_channel="master")
    assert newer is not None and newer["version"] == "%d.%d.%d" % (major, minor, patch + 1)


def test_a_release_switched_to_dev_is_offered_the_builds_made_after_it(github: GitHub, copy: Path) -> None:
    assert updater.installed_version() == BASE                # a stable copy, no build.json
    github.releases = [dev(BASE + "-dev.129"), dev(BASE + "-dev.125")]
    newer = updater.check(update_channel="dev")
    assert newer is not None and newer["version"] == BASE + "-dev.129"


def test_the_channel_shapes_are_the_ci_builds() -> None:
    import ci_build
    assert ci_build.DEV_VERSION.pattern == updater.DEV_VERSION.pattern
    for v in ("0.9.0-dev.57", "10.20.30-dev.0"):
        assert updater.is_dev(v) and ci_build.DEV_TAG.match("v" + v)
    for v in ("0.9.0", "0.9.0-beta.1", "0.9.0-dev", "0.9-dev.1", "v0.9.0-dev.1"):
        assert not updater.is_dev(v)


# ---------------------------------------------------------------- quota delays and the clock
def _limited(code: int, now: float, **headers: str) -> urllib.error.HTTPError:
    message = Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    return urllib.error.HTTPError("u", code, "Limited", message, io.BytesIO(b'{"message":"API rate limit exceeded"}'))


def _fixed_clock(monkeypatch: pytest.MonkeyPatch, now: float) -> None:
    monkeypatch.setattr(updater.time, "time", lambda: now)


@pytest.mark.parametrize("error_in_hours", [-2, 2])
def test_a_wrong_local_clock_does_not_change_the_wait_github_asked_for(
        monkeypatch: pytest.MonkeyPatch, error_in_hours: int) -> None:
    """GitHub says "again in 30 minutes" by its own clock (Date and X-RateLimit-Reset); a clock two hours
    off must neither cut that wait short (ahead) nor stretch it (behind)."""
    real = 1_800_000_000
    now = real + error_in_hours * 3600
    _fixed_clock(monkeypatch, now)
    error = _limited(403, now, X_RateLimit_Remaining="0", X_RateLimit_Reset=str(real + 1800),
                     Date=formatdate(real, usegmt=True))
    limited = updater._rate_limit(error)
    assert limited is not None and limited.until == now + 1800


def test_a_retry_after_date_is_read_against_githubs_own_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    real = 1_800_000_000
    now = real + 3 * 3600
    _fixed_clock(monkeypatch, now)
    error = _limited(429, now, Retry_After=formatdate(real + 90, usegmt=True), Date=formatdate(real, usegmt=True))
    limited = updater._rate_limit(error)
    assert limited is not None and limited.until == now + 90


def test_without_a_date_header_the_local_clock_is_trusted(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1_800_000_000
    _fixed_clock(monkeypatch, now)
    limited = updater._rate_limit(_limited(403, now, X_RateLimit_Remaining="0", X_RateLimit_Reset=str(now + 300)))
    assert limited is not None and limited.until == now + 300
    limited = updater._rate_limit(_limited(403, now, X_RateLimit_Remaining="0", X_RateLimit_Reset=str(now - 300)))
    assert limited is not None and limited.until == now + updater.RATE_RETRY     # already past: ask again soon


@pytest.mark.parametrize("date", ["", "not a date", "Mon, 99 Foo 2026 25:61:61 GMT"])
def test_an_unreadable_date_header_is_ignored(monkeypatch: pytest.MonkeyPatch, date: str) -> None:
    now = 1_800_000_000
    _fixed_clock(monkeypatch, now)
    error = _limited(403, now, X_RateLimit_Remaining="0", X_RateLimit_Reset=str(now + 300), Date=date)
    limited = updater._rate_limit(error)
    assert limited is not None and limited.until == now + 300


def test_a_retry_after_date_without_a_zone_is_read_as_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1_800_000_000
    _fixed_clock(monkeypatch, now)
    stamp = formatdate(now + 120, usegmt=True).replace("GMT", "-0000")
    limited = updater._rate_limit(_limited(429, now, Retry_After=stamp))
    assert limited is not None and limited.until == now + 120


@pytest.mark.parametrize("seconds", [86400, 86401, 10**12])
def test_one_odd_header_cannot_block_the_checks_for_a_day(monkeypatch: pytest.MonkeyPatch, seconds: int) -> None:
    now = 1_800_000_000
    _fixed_clock(monkeypatch, now)
    limited = updater._rate_limit(_limited(429, now, Retry_After=str(seconds)))
    assert limited is not None and limited.until == now + updater.RATE_MAX


@pytest.mark.parametrize("header, expected", [
    ({"X_RateLimit_Remaining": "0", "X_RateLimit_Reset": "1" + "0" * 400}, 3600),
    ({"X_RateLimit_Remaining": "0", "X_RateLimit_Reset": "-1" + "0" * 400}, 60),
    ({"X_RateLimit_Remaining": "0", "X_RateLimit_Reset": "9" * 5000}, 60),
    ({"Retry_After": "1" + "0" * 400}, 3600),
    ({"Retry_After": "9" * 5000}, 60),
])
def test_an_absurdly_large_header_number_is_a_wait_not_a_crash(
        monkeypatch: pytest.MonkeyPatch, header: dict[str, str], expected: int) -> None:
    now = 1_800_000_000.25      # time.time() is a float: adding a huge int to it overflows
    _fixed_clock(monkeypatch, now)
    limited = updater._rate_limit(_limited(403 if "X_RateLimit_Reset" in header else 429, now, **header))
    assert limited is not None and limited.until == now + expected


def test_a_saved_wait_longer_than_the_most_one_asks_is_not_believed(
        github: GitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    """A file written by a version that allowed a whole day (or before the clock was set back): GitHub is asked."""
    now = 1_800_000_000
    monkeypatch.delenv("UNCLEFARMER_GITHUB_TOKEN", raising=False)
    _fixed_clock(monkeypatch, now)
    state = os.path.join(updater.paths.LOGS, updater.RATE_STATE)
    with open(state, "w", encoding="utf-8") as f:
        json.dump({"until": now + 80000}, f)
    github.latest = stable("99.0.0")
    assert updater.latest() is not None
    assert len(github.asked) == 1


@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, "soon", None, [], -5])
def test_a_damaged_saved_wait_is_ignored(github: GitHub, monkeypatch: pytest.MonkeyPatch, value: object) -> None:
    monkeypatch.delenv("UNCLEFARMER_GITHUB_TOKEN", raising=False)
    state = os.path.join(updater.paths.LOGS, updater.RATE_STATE)
    with open(state, "w", encoding="utf-8") as f:
        f.write('{"until": %s}' % json.dumps(value))
    github.latest = stable("99.0.0")
    assert updater.latest() is not None


@pytest.mark.parametrize("seconds, spoken", [(1, "less than a minute"), (59, "less than a minute"),
                                              (60, "1 minute"), (61, "2 minutes"), (120, "2 minutes"),
                                              (3600, "60 minutes")])
def test_the_wait_is_said_in_words_a_screen_reader_reads_well(
        monkeypatch: pytest.MonkeyPatch, seconds: int, spoken: str) -> None:
    now = 1_800_000_000
    _fixed_clock(monkeypatch, now)
    assert str(updater.RateLimited(now + seconds)) == "GitHub's update request limit was reached. Try again in %s." % spoken
