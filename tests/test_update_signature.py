# pyright: reportPrivateUsage=false
"""Checking a signed update (update_trust.py): what is accepted, what is refused and why, the
modes, and the remembered state. Only TEST ONLY keys (update_test_key.py)."""

import base64
import hashlib
from pathlib import Path
from typing import Any

import pytest
from update_test_key import BACKUP, KEYS, OTHER, PRIMARY, ZIP, encode, fields, public_bytes, sign, trusted

from unclefarmer import ed25519, settings, update_keys, update_trust, updater
from unclefarmer.update_keys import TrustedKey
from unclefarmer.update_trust import Seen, State, TrustError

NOW = 1_900_000_000.0       # 2030-03-17, inside the manifest's dates
DAY = 24 * 3600.0
EXPIRES = 1_924_992_000.0   # 2031-01-01T00:00:00Z


def verify(manifest: bytes, signature: bytes | None = None, *, keys: list[TrustedKey] = KEYS,
           state: State | None = None, version: str = "2.0.0", channel: str = "master",
           asset: str = "UncleFarmer-2.0.0.zip", local_time: float = NOW,
           server_time: float | None = NOW, installed: str = "") -> update_trust.Verified:
    return update_trust.verify(manifest, sign(manifest) if signature is None else signature, keys=keys,
                               state=state or State(), version=version, channel=channel, asset=asset,
                               local_time=local_time, server_time=server_time, installed=installed)


def refused(reason: str, *args: Any, **kwargs: Any) -> None:
    with pytest.raises(TrustError) as caught:
        verify(*args, **kwargs)
    assert caught.value.reason == reason
    assert str(caught.value)


def test_a_signed_manifest_is_accepted() -> None:
    got = verify(encode(fields()))
    assert got.manifest.version == "2.0.0" and got.manifest.sequence == 7
    assert got.revoked_keys == frozenset()
    update_trust.check_download(got.manifest, len(ZIP), hashlib.sha256(ZIP).hexdigest().upper())


def test_names_of_the_two_files() -> None:
    assert update_trust.manifest_name("2.0.0-dev.5") == "UncleFarmer-2.0.0-dev.5.manifest.json"
    assert update_trust.signature_name("2.0.0") == "UncleFarmer-2.0.0.manifest.sig"


@pytest.mark.parametrize("name, value", [
    ("format", 2), ("product", "Other"), ("version", "2.0.1"), ("channel", "dev"), ("asset", "other.zip"),
    ("size", 1), ("sha256", "0" * 64), ("issued_at", "2029-01-01T00:00:00Z"),
    ("expires_at", "2099-01-01T00:00:00Z"), ("sequence", 8), ("min_version", "1.0.0"),
    ("revoked_keys", [BACKUP]), ("files", {})])
def test_any_field_changed_under_the_signature_is_refused(name: str, value: Any) -> None:
    signature = sign(encode(fields()))
    refused("invalid", encode(fields(**{name: value})), signature)


def test_the_bytes_are_checked_not_the_meaning() -> None:
    refused("invalid", encode(fields()) + b" ", sign(encode(fields())))


@pytest.mark.parametrize("name, value", [("product", "Other"), ("version", "2.0.1"), ("channel", "dev"),
                                         ("asset", "UncleFarmer-2.0.1.zip")])
def test_a_properly_signed_manifest_of_another_release_is_refused(name: str, value: str) -> None:
    refused("mismatch", encode(fields(**{name: value})))


def test_a_dev_manifest_is_not_taken_for_master_or_the_other_way() -> None:
    refused("mismatch", encode(fields(channel="dev")))
    refused("mismatch", encode(fields()), channel="dev")


@pytest.mark.parametrize("name, value", [
    ("size", "16"), ("size", 16.0), ("size", True), ("size", 0), ("size", -1), ("sequence", "7"), ("sequence", -1),
    ("sha256", "abc"), ("sha256", None), ("version", 2), ("version", "2.0"), ("version", "２.0.0"),
    ("min_version", "soon"), ("expires_at", "tomorrow"), ("expires_at", "2031-01-01T00:00:00"),
    ("issued_at", 5), ("revoked_keys", "all"), ("revoked_keys", [1]), ("format", "1"), ("format", None)])
def test_wrong_shapes_are_unreadable(name: str, value: Any) -> None:
    refused("unreadable", encode(fields(**{name: value})))


def test_a_missing_field_is_unreadable() -> None:
    short = fields()
    del short["sha256"]
    refused("unreadable", encode(short))


def test_an_unknown_field_is_ignored() -> None:
    assert verify(encode(fields(comment="hello"))).manifest.sequence == 7


def test_an_unknown_format_is_said_as_such() -> None:
    refused("format", encode({"format": 2, "something": "else"}))


@pytest.mark.parametrize("data", [b"", b"{", b"[]", b"\xff\xfe\x00", b"[" * 60_000, b" " * (64 * 1024 + 1)])
def test_a_broken_or_huge_manifest_is_refused(data: bytes) -> None:
    refused("unreadable", data)


@pytest.mark.parametrize("signature", [
    b"", b"{", b"[]", b"{}", b'{"signatures": []}', b'{"signatures": {}}', b'{"signatures": [1]}',
    b'{"signatures": [{"key_id": "a", "signature": "***"}]}', b" " * (64 * 1024 + 1)])
def test_a_broken_signature_file_is_refused(signature: bytes) -> None:
    refused("unreadable", encode(fields()), signature)


def test_a_truncated_manifest_is_refused() -> None:
    data = encode(fields())
    refused("invalid", data[:-10], sign(data))


def test_an_unknown_key_is_refused() -> None:
    data = encode(fields())
    refused("unknown_key", data, sign(data, OTHER))
    refused("unknown_key", data, keys=[])


def test_another_key_under_a_known_name_is_refused() -> None:
    data = encode(fields())
    refused("invalid", data, sign(data, OTHER).replace(OTHER.encode(), PRIMARY.encode()))


def test_one_good_signature_of_two_is_enough() -> None:
    data = encode(fields())
    assert verify(data, sign(data, OTHER, PRIMARY))
    assert verify(data, sign(data, PRIMARY, OTHER))


@pytest.mark.parametrize("key", [
    trusted(valid_until="2030-01-01T00:00:00Z"), trusted(valid_from="2030-06-01T00:00:00Z")])
def test_a_key_outside_its_window_is_refused(key: TrustedKey) -> None:
    refused("key_window", encode(fields()), keys=[key])


def test_a_key_inside_its_window_is_accepted() -> None:
    assert verify(encode(fields()), keys=[trusted(valid_from="2030-01-01T00:00:00Z",
                                                  valid_until="2031-01-01T00:00:00Z")])


@pytest.mark.parametrize("public", ["", "???", base64.b64encode(b"short").decode(),
                                    base64.b64encode(b"\x01" + bytes(31)).decode()])
def test_a_malformed_key_in_the_app_signs_nothing(public: str) -> None:
    refused("unknown_key", encode(fields()), keys=[{**trusted(), "public_key": public}])


def test_a_remembered_withdrawn_key_is_refused() -> None:
    state = State(revoked_keys=frozenset({PRIMARY}))
    refused("revoked", encode(fields()), state=state)
    data = encode(fields())
    assert verify(data, sign(data, BACKUP), state=state)


def test_the_backup_key_withdraws_a_key() -> None:
    data = encode(fields(revoked_keys=[PRIMARY]))
    got = verify(data, sign(data, BACKUP))
    assert got.revoked_keys == {PRIMARY}
    # once remembered, the withdrawn key signs nothing any more
    refused("revoked", encode(fields()), state=update_trust.accepted(State(), got, NOW))
    # in a manifest both signed, only the backup's signature counts
    assert verify(data, sign(data, PRIMARY, BACKUP)).revoked_keys == {PRIMARY}


def test_an_everyday_key_cannot_withdraw_the_backup() -> None:
    data = encode(fields(revoked_keys=[BACKUP]))
    assert verify(data, sign(data, PRIMARY)).revoked_keys == frozenset()


OUT_OF_REACH = Seen(10 ** 18, "2.0.0")      # what a stolen everyday key could leave behind


def test_a_withdrawal_by_the_backup_is_not_held_back_by_the_sequence() -> None:
    state = State({"master": OUT_OF_REACH, "dev": Seen(5, "1.0.0-dev.5")})
    refused("rollback", encode(fields()), state=state)                    # a normal release is
    data = encode(fields(revoked_keys=[PRIMARY]))
    for signature in (sign(data, BACKUP), sign(data, PRIMARY, BACKUP)):
        got = verify(data, signature, state=state)
        after = update_trust.accepted(state, got, NOW)
        assert after.channels == {"master": Seen(7, "2.0.0"), "dev": Seen(5, "1.0.0-dev.5")}
        assert after.revoked_keys == {PRIMARY}
    # the releases that follow, signed by the replacement key, pass again
    following = encode(fields(sequence=8, version="2.0.1", asset="UncleFarmer-2.0.1.zip"))
    assert verify(following, sign(following, OTHER), keys=[*KEYS, trusted(OTHER)], state=after, version="2.0.1",
                  asset="UncleFarmer-2.0.1.zip")


@pytest.mark.parametrize("signer, revoked", [(PRIMARY, [OTHER]), (PRIMARY, [BACKUP]), (PRIMARY, []), (BACKUP, [])])
def test_only_a_backup_keys_withdrawal_passes_the_sequence(signer: str, revoked: list[str]) -> None:
    data = encode(fields(revoked_keys=revoked))
    refused("rollback", data, sign(data, signer), state=State({"master": OUT_OF_REACH}))


@pytest.mark.parametrize("installed, goes", [("1.9.9", True), ("2.0.0", True), ("", True), ("2.0.0-dev.3", False),
                                             ("2.0.1", False)])
def test_a_withdrawal_passes_the_remembered_version_but_never_the_installed_one(installed: str, goes: bool) -> None:
    """The thief had a false 99.0.0 remembered, which every real release would be older than."""
    state = State({"master": Seen(10 ** 18, "99.0.0")})
    refused("rollback", encode(fields()), state=state, installed=installed)
    data = encode(fields(revoked_keys=[PRIMARY]))
    if not goes:
        refused("rollback", data, sign(data, BACKUP), state=state, installed=installed)
        return
    after = update_trust.accepted(state, verify(data, sign(data, BACKUP), state=state, installed=installed), NOW)
    assert after.channels["master"] == Seen(7, "2.0.0")


def test_a_withdrawal_still_keeps_the_manifests_own_lowest_version() -> None:
    data = encode(fields(revoked_keys=[PRIMARY], min_version="2.0.1"))
    refused("rollback", data, sign(data, BACKUP), state=State({"master": Seen(9, "2.0.0")}))


@pytest.mark.parametrize("seen", [Seen(8, "2.0.0"), Seen(7, "2.0.1"), Seen(1, "2.0.0-dev.1")])
def test_an_older_release_replayed_is_refused(seen: Seen) -> None:
    refused("rollback", encode(fields()), state=State({"master": seen}))


def test_the_same_release_again_and_another_channel_are_fine() -> None:
    assert verify(encode(fields()), state=State({"master": Seen(7, "2.0.0")}))
    assert verify(encode(fields()), state=State({"dev": Seen(900, "9.0.0-dev.1")}))


def test_a_version_below_min_version_is_refused() -> None:
    refused("rollback", encode(fields(min_version="2.0.1")))
    assert verify(encode(fields(min_version="2.0.0")))


def test_expiry_by_the_servers_clock_when_the_local_one_is_far_off() -> None:
    data = encode(fields())
    assert verify(data, local_time=NOW + 3000 * DAY, server_time=NOW)
    refused("expired", data, local_time=NOW, server_time=EXPIRES + 2 * DAY)


def test_expiry_by_the_local_clock_when_it_agrees_with_the_server() -> None:
    data = encode(fields())
    refused("expired", data, local_time=EXPIRES + 1, server_time=EXPIRES - 1)
    assert verify(data, local_time=EXPIRES - 1, server_time=EXPIRES + 1)


def test_without_the_servers_date_a_week_of_leeway() -> None:
    data = encode(fields())
    assert verify(data, local_time=EXPIRES + 6 * DAY, server_time=None)
    refused("expired", data, local_time=EXPIRES + 8 * DAY, server_time=None)


def test_a_fault_of_the_checking_is_a_refusal_not_a_crash(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object) -> bool:
        raise ZeroDivisionError

    data = encode(fields())
    signature = sign(data)
    monkeypatch.setattr(ed25519, "verify", boom)
    refused("broken", data, signature)


@pytest.mark.parametrize("size, sha256", [(len(ZIP) - 1, hashlib.sha256(ZIP).hexdigest()),
                                          (len(ZIP), hashlib.sha256(ZIP + b"x").hexdigest()), (len(ZIP), "")])
def test_another_zip_is_refused(size: int, sha256: str) -> None:
    manifest = verify(encode(fields())).manifest
    with pytest.raises(TrustError) as caught:
        update_trust.check_download(manifest, size, sha256)
    assert caught.value.reason == "zip"


def test_the_modes() -> None:
    mode = update_trust.effective_mode
    assert mode("off", KEYS, State(), NOW) == "off"
    assert mode("something", KEYS, State(), NOW) == "off"
    assert mode("warn", [], State(), NOW) == "warn"
    assert mode("require", KEYS, State(), NOW) == "require"
    # with nothing usable in the app, require never blocks
    assert mode("require", [], State(), NOW) == "warn"
    assert mode("require", [{**trusted(), "public_key": "?"}], State(), NOW) == "warn"
    assert mode("require", [trusted(valid_until="2020-01-01T00:00:00Z")], State(), NOW) == "warn"
    assert mode("require", [trusted()], State(revoked_keys=frozenset({PRIMARY})), NOW) == "warn"
    # a key of one channel makes require act on that one only, and the backup alone on none
    dev: list[TrustedKey] = [{**trusted(), "channel": "dev"}, trusted(BACKUP, "backup")]
    assert mode("require", dev, State(), NOW, "dev") == "require"
    assert mode("require", dev, State(), NOW, "master") == "warn"
    assert mode("require", [trusted(BACKUP, "backup")], State(), NOW) == "warn"
    # once the listed primary key is withdrawn, the backup key keeps require on
    assert mode("require", dev, State(revoked_keys=frozenset({PRIMARY})), NOW, "dev") == "require"


def test_a_missing_manifest_is_refused_only_once_the_channel_was_signed() -> None:
    signed = State({"master": Seen(1, "2.0.0")})
    assert update_trust.missing_is_refused("require", signed, "master")
    assert not update_trust.missing_is_refused("require", signed, "dev")
    assert not update_trust.missing_is_refused("require", State(), "master")
    assert not update_trust.missing_is_refused("warn", signed, "master")


def tree(folder: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[dict[str, update_trust.SignedFile], list[float]]:
    """Two unpacked files as signed, and the waits made while checking them."""
    files: dict[str, update_trust.SignedFile] = {}
    for name in ("a.dll", "b.dll"):
        (folder / name).write_bytes(name.encode())
        files[name] = update_trust.SignedFile(size=5, sha256=hashlib.sha256(name.encode()).hexdigest())
    waited: list[float] = []
    monkeypatch.setattr(update_trust.time, "sleep", waited.append)
    return files, waited


def held(monkeypatch: pytest.MonkeyPatch, times: int, error: OSError) -> None:
    """Reading b.dll fails that many times."""
    real, left = update_trust._measured, [error] * times

    def measured(path: str) -> tuple[int, str]:
        if path.endswith("b.dll") and left:
            raise left.pop()
        return real(path)
    monkeypatch.setattr(update_trust, "_measured", measured)


@pytest.mark.parametrize("times, goes", [(1, True), (4, True), (5, False)])
def test_a_file_an_antivirus_holds_is_tried_again_for_a_few_seconds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                    times: int, goes: bool) -> None:
    files, waited = tree(tmp_path, monkeypatch)
    held(monkeypatch, times, PermissionError("in use"))
    if goes:
        update_trust.check_files(files, str(tmp_path), update_trust.HELD_WAITS)
    else:
        with pytest.raises(PermissionError):
            update_trust.check_files(files, str(tmp_path), update_trust.HELD_WAITS)
    assert waited == list(update_trust.HELD_WAITS)[:times] and sum(update_trust.HELD_WAITS) < 10


def test_without_waits_a_held_file_is_asked_for_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files, waited = tree(tmp_path, monkeypatch)
    held(monkeypatch, 1, PermissionError("in use"))
    with pytest.raises(PermissionError):
        update_trust.check_files(files, str(tmp_path))
    assert waited == []


@pytest.mark.parametrize("case, altered", [("missing", True), ("changed", True), ("gone meanwhile", True),
                                           ("not signed", False)])
def test_what_an_antivirus_can_have_done_is_told_apart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
                                                       altered: bool) -> None:
    files, waited = tree(tmp_path, monkeypatch)
    if case == "missing":
        (tmp_path / "b.dll").unlink()
    elif case == "changed":
        (tmp_path / "b.dll").write_bytes(b"other")
    elif case == "gone meanwhile":
        held(monkeypatch, 1, FileNotFoundError("gone"))
    else:
        (tmp_path / "c.dll").write_bytes(b"")
    with pytest.raises(TrustError) as caught:
        update_trust.check_files(files, str(tmp_path), update_trust.HELD_WAITS)
    assert (caught.value.reason, caught.value.altered, waited) == ("tree", altered, [])


def test_the_state_round_trip_never_goes_down(tmp_path: Path) -> None:
    path = str(tmp_path / "logs" / update_trust.STATE_NAME)
    assert update_trust.load_state(path) == State()
    before = State({"master": Seen(9, "3.0.0"), "dev": Seen(2, "1.0.0")}, frozenset({"old"}))
    assert update_trust.accepted(before, verify(encode(fields())), NOW) == State(before.channels,
                                                                                 frozenset({"old"}), NOW)
    # but for a withdrawal, which adds its keys and sets back that channel's sequence and version
    data = encode(fields(revoked_keys=[PRIMARY]))
    state = update_trust.accepted(before, verify(data, sign(data, BACKUP)), NOW)
    assert state == State({"master": Seen(7, "2.0.0"), "dev": Seen(2, "1.0.0")}, frozenset({"old", PRIMARY}), NOW)
    update_trust.save_state(path, state)
    assert update_trust.load_state(path) == state


def test_accepting_raises_the_marks() -> None:
    state = update_trust.accepted(State({"master": Seen(3, "1.0.0")}), verify(encode(fields())), NOW)
    assert state.channels["master"] == Seen(7, "2.0.0")


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b"\xff", b'{"channels": 3, "revoked_keys": "x"}',
                                     b'{"channels": {"master": {"sequence": "9", "version": 1}}, "last_ok": "x"}',
                                     b'{"last_ok": 1' + b"0" * 400 + b"}"])
def test_a_broken_state_file_is_an_empty_state(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / update_trust.STATE_NAME
    path.write_bytes(content)
    assert update_trust.load_state(str(path)) == State()


def test_versions_are_ordered_as_the_updater_orders_them() -> None:
    ordered = ["1.0.1", "1.0.1-dev.5", "1.0.1-dev.40", "1.0.2", "1.10.0"]
    assert sorted(reversed(ordered), key=update_trust.version_numbers) == ordered
    assert all(update_trust.version_numbers(v) == updater.version_tuple(v) for v in ordered)


def test_the_setting_is_off_and_a_wrong_value_falls_back_to_off() -> None:
    assert settings.APP_DEFAULTS["update_signature"] == "off"
    for value in ("off", "warn", "require"):
        assert settings.AppSettings.model_validate({"update_signature": value}).update_signature == value
    for value in ("yes", "mandatory", "skip-stable-check"):
        with pytest.raises(ValueError):
            settings.AppSettings.model_validate({"update_signature": value})


def test_the_test_keys_are_not_in_the_app() -> None:
    text = Path(update_keys.__file__).read_text(encoding="utf-8")
    assert "TEST-ONLY" not in text
    embedded = [k["public_key"] for k in update_keys._ENTRIES]
    for key_id in (PRIMARY, BACKUP, OTHER):
        assert base64.b64encode(public_bytes(key_id)).decode() not in embedded


def test_require_is_never_shipped_as_the_default_without_a_key() -> None:
    assert settings.APP_DEFAULTS["update_signature"] != "require" or update_keys.KEYS
