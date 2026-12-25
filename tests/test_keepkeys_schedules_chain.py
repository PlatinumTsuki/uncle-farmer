"""The schedules and the character chain keep what this version doesn't know: a key of the file, a key of an
entry or a row, an entry or a row it can't use - when it saves, whatever the player did in the window - and
write the same bytes as ever when there is nothing of the kind."""

from __future__ import annotations

import copy
import datetime as dt
import os
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from freeze_support import BOM, parsed, put, raw
from unclefarmer import applog, jsonio, lostmark, paths, schedule, settings
from unclefarmer.engine import chain

NOW = dt.datetime(2026, 12, 21, 12, 0)
LATER = dt.datetime(2026, 12, 21, 22, 31)


@pytest.fixture
def said(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    lines: list[tuple[str, str]] = []

    def write(line: str, level: str = "INFO") -> None:
        lines.append((level, line))
    monkeypatch.setattr(applog, "write", write)
    return lines


# ---------------------------------------------------------------- schedules
def entry(sid: str, **more: Any) -> dict[str, Any]:
    """A schedule as the app writes it (key by key in its order), with `more` after the keys it knows."""
    return {"id": sid, "item": "plan:Night", "character": "Hero", "repeat": "daily", "time": "22:30", "date": "",
            "days": [], "enabled": True, "handled": "2026-12-20 22:30", "history": [], **more}


MONTHLY: dict[str, Any] = {"id": "m", "item": "plan:Night", "character": "Hero", "repeat": "monthly", "time": "06:00",
                           "zz_every": 3}
LATE_TIME: dict[str, Any] = dict(entry("late", zz=1), time="25:99")
NEWER: dict[str, Any] = {"format": 2, "zz_top": {"a": [1, 2]}, "schedules": [
    entry("a", zz_row={"deep": [1, {"x": None}]}), MONTHLY, entry("b", zz_b=2), "not an object", {"item": "plan:Night"},
    LATE_TIME]}


@pytest.fixture
def path(tmp_path: Path) -> str:
    return str(tmp_path / "schedules.json")


def test_a_file_a_newer_version_wrote_comes_back_whole(path: str) -> None:
    put(path, NEWER)
    schedule.Scheduler(path).save()
    assert parsed(path) == NEWER
    assert list(parsed(path)) == ["format", "schedules", "zz_top"]


def test_only_what_this_version_can_use_is_loaded_and_the_rest_is_never_run(path: str) -> None:
    put(path, NEWER)
    sch = schedule.Scheduler(path)
    assert [s["id"] for s in sch.items] == ["a", "b"]
    assert sch.items[0]["zz_row"] == {"deep": [1, {"x": None}]}      # the key rides on the entry
    assert [s["id"] for s in schedule.read(path)] == ["a", "b"] and [s["id"] for s in schedule.load(path)] == ["a", "b"]

    def start(s: schedule.Schedule, due: dt.datetime) -> tuple[str, str]:
        assert s["id"] in ("a", "b"), "an entry this version can't use was started"
        return schedule.STARTED, ""
    got = sch.tick(LATER, start)
    assert [s["id"] for s, _text in got] == ["a", "b"]
    assert parsed(path)["schedules"][1] == MONTHLY and parsed(path)["schedules"][-1] == LATE_TIME


def test_a_key_that_is_not_known_never_makes_an_entry_usable(path: str) -> None:
    put(path, {"schedules": [dict(entry("x", zz_every=3), repeat="monthly"), dict(entry("y", zz_ok=True), item="no colon")]})
    assert schedule.read(path) == []


def test_the_keys_of_an_entry_come_out_after_the_ones_this_version_writes_and_stay_that_way(path: str) -> None:
    put(path, {"zz_first": 1, "schedules": [{"zz_a": 1, **entry("a"), "zz_b": 2}], "format": 3})
    schedule.Scheduler(path).save()
    first = raw(path)
    assert list(parsed(path)) == ["format", "schedules", "zz_first"] and parsed(path)["format"] == 3
    assert list(parsed(path)["schedules"][0]) == list(entry("a")) + ["zz_a", "zz_b"]
    schedule.Scheduler(path).save()
    assert raw(path) == first


def test_a_mark_that_goes_with_a_schedule_turned_on_does_not_come_back_from_the_file(path: str) -> None:
    off = dict(entry("a", zz=1), enabled=False, **{lostmark.KEY: "plan:Night"})
    put(path, {"format": 1, "schedules": [off]})
    sch = schedule.Scheduler(path)
    sch.set_enabled("a", True, NOW)
    got = parsed(path)["schedules"][0]
    assert lostmark.KEY not in got and got["zz"] == 1 and got["enabled"] is True


def test_the_marks_of_an_entry_that_is_on_is_still_not_kept_and_its_neighbour_key_stays(path: str) -> None:
    put(path, {"schedules": [dict(entry("a", zz=1), **{lostmark.KEY: "plan:Night"})]})
    schedule.Scheduler(path).save()
    assert parsed(path)["schedules"][0] == entry("a", zz=1)


def test_an_older_file_with_optional_keys_missing_gains_only_the_keys_it_has_always_gained(path: str) -> None:
    old = {"id": "a", "item": "plan:Night", "character": "Hero", "repeat": "daily", "time": "06:00"}
    put(path, {"schedules": [old]})
    schedule.Scheduler(path).save()
    assert parsed(path) == {"format": 1, "schedules": [{**old, "date": "", "days": [], "enabled": True, "handled": None,
                                                         "history": []}]}


def test_a_value_a_known_key_cant_take_is_set_right_and_the_unknown_key_beside_it_stays(path: str) -> None:
    messy = dict(entry("a", zz=1), enabled="yes", days=[9, "x", 2, True], time=" 06:00 ", handled="garbage",
                 history=[{"due": "d", "zz_h": 5}, "text", 7])
    put(path, {"schedules": [dict(messy, repeat="weekly")]})
    sch = schedule.Scheduler(path)
    got = sch.items[0]
    assert got["enabled"] is True and got["days"] == [2] and got["time"] == "06:00" and got["handled"] is None
    assert got["history"] == [{"due": "d", "zz_h": 5}] and got["zz"] == 1


def test_the_history_keeps_its_last_fifty_entries_with_every_key_they_have(path: str) -> None:
    history = [{"due": "2026-12-01 06:00", "at": "x", "outcome": "started", "detail": str(i), "zz_h": i} for i in range(60)]
    put(path, {"schedules": [entry("a", history=history)]})
    schedule.Scheduler(path).save()
    assert parsed(path)["schedules"][0]["history"] == history[-schedule.HISTORY_KEEP:]


def lost(sch: schedule.Scheduler) -> None:
    sch.turn_off_lost(["a"], NOW)


OPS: dict[str, Callable[[schedule.Scheduler], object]] = {
    "add": lambda s: s.add({"item": "plan:Day", "character": "Hero", "repeat": "daily", "time": "05:00", "date": "",
                            "days": [], "enabled": True}, NOW),
    "update": lambda s: s.update("a", {"item": "plan:Day", "character": "Hero", "repeat": "daily", "time": "07:00",
                                        "date": "", "days": [], "enabled": True}, NOW),
    "turn off": lambda s: s.set_enabled("a", False, NOW),
    "turn on": lambda s: (s.set_enabled("a", False, NOW), s.set_enabled("a", True, NOW)),
    "remove": lambda s: s.remove("b"),
    "turn off lost": lost,
    "turn on found": lambda s: (lost(s), s.turn_on_found(["a"], NOW)),
    "keep off": lambda s: (lost(s), s.keep_off(["a"])),
    "retarget": lambda s: s.retarget({"a": "plan:Day"}, NOW, enable=False),
    "ended": lambda s: s.ended("a", "2026-12-21 06:00", "finished", "ok", NOW),
    "tick": lambda s: s.tick(LATER, lambda sch, due: (schedule.STARTED, "")),
    "cancel waiting": lambda s: (s.waiting.update({"a": "busy"}), s.cancel_waiting(dt.datetime(2026, 12, 21, 22, 35), "stopped")),
}


@pytest.mark.parametrize("name", list(OPS))
def test_every_change_the_scheduler_makes_leaves_what_it_doesnt_know_as_it_was(path: str, name: str) -> None:
    put(path, NEWER)
    OPS[name](schedule.Scheduler(path))
    got = parsed(path)
    assert got["format"] == 2 and got["zz_top"] == {"a": [1, 2]}
    rows = got["schedules"]
    assert MONTHLY in rows and "not an object" in rows and {"item": "plan:Night"} in rows and LATE_TIME in rows
    by_id: dict[str, dict[str, Any]] = {r["id"]: r for r in rows if jsonio.is_object(r) and r.get("id")
                                        and r["id"] not in ("m", "late")}
    assert by_id["a"]["zz_row"] == NEWER["schedules"][0]["zz_row"]
    if name == "remove":
        assert "b" not in by_id
    else:
        assert by_id["b"]["zz_b"] == 2


def test_taking_a_schedule_away_takes_its_keys_and_leaves_its_neighbours_where_they_were(path: str) -> None:
    put(path, {"zz": 1, "schedules": [entry("a"), {"id": "n1", "repeat": "monthly"}, entry("b", zz_b=1), "n2",
                                      entry("c", zz_c=1), {"id": "n3", "repeat": "monthly"}]})
    sch = schedule.Scheduler(path)
    sch.remove("b")
    assert [r["id"] if isinstance(r, dict) else r for r in parsed(path)["schedules"]] == ["a", "n1", "n2", "c", "n3"]
    sch.remove("a")
    assert [r["id"] if isinstance(r, dict) else r for r in parsed(path)["schedules"]] == ["n1", "n2", "c", "n3"]
    sch.remove("b")                                                  # (gone: nothing comes back)
    assert "zz_b" not in raw(path).decode() and parsed(path)["zz"] == 1


def test_a_new_schedule_has_its_keys_in_the_order_they_always_had(path: str) -> None:
    sch = schedule.Scheduler(path)
    s = sch.add({"item": "plan:Night", "character": "Hero", "repeat": "daily", "time": "06:00", "date": "", "days": [],
                 "enabled": True}, NOW)
    assert list(parsed(path)["schedules"][0]) == list(entry("x")) and s["history"] == []
    assert list(parsed(path)) == ["format", "schedules"]


def test_what_another_writer_put_in_the_file_since_it_was_read_is_kept(path: str) -> None:
    put(path, NEWER)
    sch = schedule.Scheduler(path)
    newer = copy.deepcopy(NEWER)
    newer["format"] = 3
    newer["zz_added"] = "since"
    newer["schedules"][0]["zz_row"] = "changed by the other writer"
    newer["schedules"].append({"id": "q", "repeat": "never"})
    put(path, newer)
    sch.set_enabled("a", False, NOW)                                  # the scheduler still holds what it read first
    got = parsed(path)
    assert got["format"] == 3 and got["zz_added"] == "since" and got["zz_top"] == {"a": [1, 2]}
    assert got["schedules"][0]["zz_row"] == "changed by the other writer" and got["schedules"][0]["enabled"] is False
    assert {"id": "q", "repeat": "never"} in got["schedules"]


def test_a_file_that_could_not_be_read_at_the_start_is_read_again_and_keeps_what_it_holds(
        path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    put(path, NEWER)
    real = schedule.read
    calls = [0]

    def busy_once(p: str = schedule.SCHEDULES) -> list[schedule.Schedule]:
        calls[0] += 1
        if calls[0] == 1:
            raise PermissionError(13, "in use")
        return real(p)
    monkeypatch.setattr(schedule, "read", busy_once)
    sch = schedule.Scheduler(path)
    assert sch.unread is not None and sch.items == []
    sch.save()
    assert parsed(path) == NEWER and sch.unread is None


def test_a_file_that_still_cant_be_read_is_not_written_over(path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    data = put(path, NEWER)

    def busy(p: str = schedule.SCHEDULES) -> list[schedule.Schedule]:
        raise PermissionError(13, "in use")
    monkeypatch.setattr(schedule, "read", busy)
    sch = schedule.Scheduler(path)
    with pytest.raises(OSError):
        sch.save()
    assert raw(path) == data


def test_a_file_that_cant_be_read_just_before_the_write_is_written_from_what_is_held(
        path: str, monkeypatch: pytest.MonkeyPatch, said: list[tuple[str, str]]) -> None:
    put(path, NEWER)
    sch = schedule.Scheduler(path)

    def busy(*_a: Any, **_k: Any) -> Any:
        raise PermissionError(13, "in use")
    with monkeypatch.context() as m:
        m.setattr(jsonio, "read", busy)
        sch.set_enabled("a", False, NOW)                              # no refusal: the change is written
    got = parsed(path)
    assert got["schedules"][0]["enabled"] is False and "zz_top" not in got
    assert [level for level, line in said if "can't be read to keep" in line] == ["WARNING"]


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_a_file_edited_in_notepad_is_written_clean_with_its_keys(path: str, bom: bool, crlf: bool) -> None:
    put(path, NEWER, bom=bom, crlf=crlf)
    schedule.Scheduler(path).save()
    assert not raw(path).startswith(BOM) and parsed(path) == NEWER


def test_a_broken_file_is_copied_aside_once_and_written_again(path: str) -> None:
    data = put(path, "{\"schedules\": [")
    sch = schedule.Scheduler(path)                                   # (the start copies it)
    sch.add({"item": "plan:Night", "character": "Hero", "repeat": "daily", "time": "06:00", "date": "", "days": [],
             "enabled": True}, NOW)
    assert [n for n in os.listdir(os.path.dirname(path)) if "corrupt" in n] == ["schedules.json.corrupt"]
    assert raw(path + ".corrupt") == data and len(parsed(path)["schedules"]) == 1


@pytest.mark.parametrize("content", ["[1, 2]", "{\"format\": 2, \"schedules\": {\"a\": 1}, \"zz\": 1}"])
def test_a_file_of_another_shape_is_copied_aside_before_it_is_written_again(path: str, content: str) -> None:
    data = put(path, content)
    sch = schedule.Scheduler(path)
    assert sch.items == []
    sch.add({"item": "plan:Night", "character": "Hero", "repeat": "daily", "time": "06:00", "date": "", "days": [],
             "enabled": True}, NOW)
    assert raw(path + ".corrupt") == data
    assert parsed(path)["format"] == 1 and len(parsed(path)["schedules"]) == 1


def test_a_file_whose_list_is_null_is_read_as_empty_and_keeps_its_other_keys(path: str) -> None:
    put(path, {"format": 2, "schedules": None, "zz": 1})
    sch = schedule.Scheduler(path)
    assert sch.items == []
    sch.save()
    assert parsed(path) == {"format": 2, "schedules": [], "zz": 1}
    assert [n for n in os.listdir(os.path.dirname(path)) if "corrupt" in n] == []


def test_saved_twice_it_is_the_same_bytes_and_a_row_held_that_cant_be_used_is_not_copied_again(path: str) -> None:
    put(path, NEWER)
    sch = schedule.Scheduler(path)
    sch.save()
    first = raw(path)
    sch.save()
    assert raw(path) == first
    by_hand = path + ".by-hand.json"
    schedule.save([{"item": "plan:Night"}], by_hand)                    # (rows held by hand, one that can't be used)
    schedule.save([{"item": "plan:Night"}], by_hand)
    assert parsed(by_hand) == {"format": 1, "schedules": [{"item": "plan:Night"}]}


def test_a_text_utf8_cant_write_in_a_kept_value_does_not_stop_the_saves(path: str) -> None:
    put(path, "{\"schedules\": [{\"id\": \"a\", \"item\": \"plan:N\", \"character\": \"Hero\", \"repeat\": \"daily\", "
              "\"time\": \"06:00\", \"zz\": \"a\\ud800b\"}]}")
    sch = schedule.Scheduler(path)
    sch.set_enabled("a", False, NOW)
    assert parsed(path)["schedules"][0]["zz"] == "a?b"
    sch.set_enabled("a", True, NOW)
    assert parsed(path)["schedules"][0]["enabled"] is True


def test_two_schedulers_saving_in_turn_leave_a_good_file_with_every_key(path: str) -> None:
    put(path, NEWER)
    first, second = schedule.Scheduler(path), schedule.Scheduler(path)
    problems: list[BaseException] = []

    def work(sch: schedule.Scheduler, sid: str) -> None:
        try:
            for i in range(30):
                sch.set_enabled(sid, i % 2 == 1, NOW)
        except BaseException as e:      # noqa: BLE001
            problems.append(e)
    threads = [threading.Thread(target=work, args=(first, "a")), threading.Thread(target=work, args=(second, "b"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert problems == []
    got = parsed(path)
    assert got["zz_top"] == {"a": [1, 2]} and MONTHLY in got["schedules"] and "not an object" in got["schedules"]
    assert [r["zz_row"] for r in got["schedules"] if isinstance(r, dict) and "zz_row" in r] == [NEWER["schedules"][0]["zz_row"]]


def test_an_entry_the_caller_gives_a_key_for_wins_over_the_one_the_entry_kept(path: str) -> None:
    put(path, {"schedules": [entry("a", zz=1)]})
    sch = schedule.Scheduler(path)
    sch.update("a", {"zz": 2, "item": "plan:Night", "character": "Hero", "repeat": "daily", "time": "05:00", "date": "",
                    "days": [], "enabled": True}, NOW)
    assert sch.items[0]["zz"] == 2 and parsed(path)["schedules"][0]["time"] == "05:00"


def test_a_save_that_fails_puts_the_entry_back_with_its_keys(path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    put(path, NEWER)
    sch = schedule.Scheduler(path)
    before = copy.deepcopy(sch.items)

    def refuse(items: list[schedule.Schedule], p: str = schedule.SCHEDULES) -> None:
        raise PermissionError(13, "in use")
    monkeypatch.setattr(schedule, "save", refuse)
    with pytest.raises(OSError):
        sch.turn_off_lost(["a"], NOW)
    assert sch.items == before and sch.items[0]["zz_row"] == NEWER["schedules"][0]["zz_row"]


# ---------------------------------------------------------------- the character chain
@pytest.fixture
def chain_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> str:
    target = str(tmp_path / "chain.json")
    monkeypatch.setattr(chain, "CHAIN_FILE", target)
    return target


HERO = "Hero\x1fS1\x1f7"
BOB = "Bob\x1fS1\x1f8"
ANN = "Ann\x1fS1\x1f9"
OTHER_DO: dict[str, Any] = {"profile": "Cy", "do": "market", "zz_row": "a kind of row from a newer version"}
CHAIN_NEWER: dict[str, Any] = {"format": 2, "end": "close", "zz": {"a": 1}, "rows": [
    {"profile": HERO, "do": "plan", "plan": "Night", "zz_row": [1, 2]}, OTHER_DO,
    {"profile": BOB, "do": "autopilot", "zz_bob": 1}, "text", {"do": "autopilot"},
    {"profile": ANN, "do": "gather", "zz_ann": {"k": 1}}]}


def test_a_chain_a_newer_version_wrote_comes_back_whole(chain_file: str) -> None:
    put(chain_file, CHAIN_NEWER)
    chain.save(*chain.load())
    assert parsed(chain_file) == CHAIN_NEWER and list(parsed(chain_file)) == ["format", "end", "rows", "zz"]
    assert list(parsed(chain_file)["rows"][0]) == ["profile", "do", "plan", "zz_row"]


def test_only_the_rows_this_version_can_run_are_loaded(chain_file: str) -> None:
    put(chain_file, CHAIN_NEWER)
    rows, end = chain.load()
    assert [r.profile for r in rows] == [HERO, BOB, ANN] and end == "close"
    assert chain.next_row(rows, {}, {}).profile == HERO                     # type: ignore[union-attr]
    assert chain.next_row(rows, {HERO: {}, BOB: {}}, {}).profile == ANN      # type: ignore[union-attr]


def test_a_row_taken_off_the_chain_takes_its_keys_and_the_row_after_it_goes_behind_the_one_before(chain_file: str) -> None:
    put(chain_file, CHAIN_NEWER)
    rows, end = chain.load()
    chain.save([r for r in rows if r.profile != HERO], end)
    assert parsed(chain_file)["rows"] == [OTHER_DO, {"profile": BOB, "do": "autopilot", "zz_bob": 1}, "text",
                                          {"do": "autopilot"}, {"profile": ANN, "do": "gather", "zz_ann": {"k": 1}}]
    chain.save([r for r in rows if r.profile == ANN], end)                  # (BOB goes too: the rows after it stay)
    assert parsed(chain_file)["rows"] == [OTHER_DO, "text", {"do": "autopilot"},
                                          {"profile": ANN, "do": "gather", "zz_ann": {"k": 1}}]


def test_rows_moved_up_or_down_keep_their_keys_and_the_unusable_rows_follow_the_row_they_came_after(chain_file: str) -> None:
    put(chain_file, CHAIN_NEWER)
    rows, end = chain.load()
    chain.save([rows[2], rows[1], rows[0]], end)                              # ANN, BOB, HERO
    assert parsed(chain_file)["rows"] == [
        {"profile": ANN, "do": "gather", "zz_ann": {"k": 1}}, {"profile": BOB, "do": "autopilot", "zz_bob": 1},
        "text", {"do": "autopilot"}, {"profile": HERO, "do": "plan", "plan": "Night", "zz_row": [1, 2]}, OTHER_DO]


def test_changing_what_a_character_does_keeps_its_keys_and_drops_the_mark_of_the_plan_it_had(chain_file: str) -> None:
    put(chain_file, {"rows": [{"profile": HERO, "do": "plan", "plan": "Night", lostmark.KEY: "plan:Night", "zz_row": 1}]})
    rows, end = chain.load()
    assert rows[0].lost == "plan:Night"
    chain.save([chain.Row(HERO, "plan", "Day")], end)                          # (the window's Change: a Row without the mark)
    assert parsed(chain_file)["rows"] == [{"profile": HERO, "do": "plan", "plan": "Day", "zz_row": 1}]
    chain.save([chain.Row(HERO, "autopilot")], end)
    assert parsed(chain_file)["rows"] == [{"profile": HERO, "do": "autopilot", "zz_row": 1}]


def test_a_character_changed_for_another_starts_a_row_of_its_own(chain_file: str) -> None:
    put(chain_file, {"rows": [{"profile": HERO, "do": "autopilot", "zz_row": 1}]})
    chain.save([chain.Row(BOB, "autopilot")], "stay")
    assert parsed(chain_file)["rows"] == [{"profile": BOB, "do": "autopilot"}]


def test_a_character_the_file_names_the_older_way_keeps_its_keys_when_the_window_names_it_the_new_way(chain_file: str) -> None:
    old_key = "Hero\x1f7"                                                       # (the key before servers were part of it)
    assert settings.same_character(HERO, old_key)
    put(chain_file, {"rows": [{"profile": old_key, "do": "autopilot", "zz_row": 1}]})
    chain.save([chain.Row(HERO, "autopilot")], "stay")
    assert parsed(chain_file)["rows"] == [{"profile": HERO, "do": "autopilot", "zz_row": 1}]


def test_two_rows_of_one_character_each_take_the_keys_of_the_next_row_of_the_file_that_is_left(chain_file: str) -> None:
    put(chain_file, {"rows": [{"profile": HERO, "do": "autopilot", "zz": 1}, {"profile": HERO, "do": "gather", "zz": 2}]})
    chain.save([chain.Row(HERO, "autopilot"), chain.Row(HERO, "gather")], "stay")
    assert [r["zz"] for r in parsed(chain_file)["rows"]] == [1, 2]
    chain.save([chain.Row(HERO, "gather")], "stay")
    assert [r["zz"] for r in parsed(chain_file)["rows"]] == [1]               # (one row fewer: the first one's keys)


def test_a_plan_and_a_mark_on_a_row_that_does_not_use_them_stay_and_a_mark_the_window_cleared_does_not_come_back(
        chain_file: str) -> None:
    put(chain_file, {"rows": [{"profile": HERO, "do": "autopilot", "plan": "Old", lostmark.KEY: "plan:Old"},
                              {"profile": BOB, "do": "plan", "plan": "Night", lostmark.KEY: "plan:Night"}]})
    rows, end = chain.load()
    chain.save([rows[0], chain.Row(BOB, "plan", "Night")], end)
    assert parsed(chain_file)["rows"] == [{"profile": HERO, "do": "autopilot", "plan": "Old", lostmark.KEY: "plan:Old"},
                                          {"profile": BOB, "do": "plan", "plan": "Night"}]


@pytest.mark.parametrize("raw_end, shown, written", [
    ("close", "close", "close"), ("close", "stay", "stay"), ("stay", "stay", "stay"), ("stay", "close", "close"),
    ("shutdown", "stay", "shutdown"), ("shutdown", "close", "close"), (5, "stay", 5), ("", "stay", "stay"),
    (None, "stay", "stay"), ("garbage", "nonsense", "garbage")])
def test_the_end_of_the_chain_keeps_a_value_this_version_does_not_know_until_the_player_chooses(
        chain_file: str, raw_end: object, shown: str, written: object) -> None:
    put(chain_file, {"end": raw_end, "rows": [{"profile": HERO, "do": "autopilot"}]})
    rows, end = chain.load()
    assert end == ("close" if raw_end == "close" else "stay")
    chain.save(rows, shown)
    assert parsed(chain_file)["end"] == written


def test_a_chain_written_without_an_end_or_a_format_gets_them(chain_file: str) -> None:
    put(chain_file, {"rows": [{"profile": HERO, "do": "autopilot"}]})
    chain.save(*chain.load())
    assert parsed(chain_file) == {"format": 1, "end": "stay", "rows": [{"profile": HERO, "do": "autopilot"}]}


def test_the_edit_of_a_row_and_the_save_of_the_chain_agree(chain_file: str) -> None:
    put(chain_file, CHAIN_NEWER)

    def tag(row: dict[str, Any]) -> bool:
        if row.get("profile") != HERO:
            return False
        row["note"] = "x"
        return True
    assert chain.edit_rows(tag) == 1
    edited = parsed(chain_file)
    assert edited["rows"][0] == {"profile": HERO, "do": "plan", "plan": "Night", "zz_row": [1, 2], "note": "x"}
    chain.save(*chain.load())
    assert parsed(chain_file) == edited


def test_what_another_writer_put_in_the_chain_since_the_window_opened_is_kept(chain_file: str) -> None:
    put(chain_file, CHAIN_NEWER)
    rows, end = chain.load()
    newer = copy.deepcopy(CHAIN_NEWER)
    newer["zz_added"] = 1
    newer["rows"][0]["zz_row"] = "changed"
    newer["rows"].append({"profile": "Dee", "do": "teleport"})
    put(chain_file, newer)
    chain.save(rows, end)
    got = parsed(chain_file)
    assert got["zz_added"] == 1 and got["rows"][0]["zz_row"] == "changed" and {"profile": "Dee", "do": "teleport"} in got["rows"]


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_a_chain_edited_in_notepad_is_written_clean_with_its_keys(chain_file: str, bom: bool, crlf: bool) -> None:
    put(chain_file, CHAIN_NEWER, bom=bom, crlf=crlf)
    chain.save(*chain.load())
    assert not raw(chain_file).startswith(BOM) and parsed(chain_file) == CHAIN_NEWER


@pytest.mark.parametrize("content", ["{\"rows\": [", "[1]", "{\"format\": 2, \"rows\": {\"a\": 1}, \"zz\": 1}"])
def test_a_chain_that_is_broken_or_of_another_shape_is_copied_aside_and_written_again(chain_file: str, content: str) -> None:
    data = put(chain_file, content)
    chain.save([chain.Row(HERO, "autopilot")], "close")
    assert raw(chain_file + ".corrupt") == data
    assert parsed(chain_file) == {"format": 1, "end": "close", "rows": [{"profile": HERO, "do": "autopilot"}]}


def test_a_chain_that_cant_be_read_just_before_the_write_is_written_from_what_the_window_holds(
        chain_file: str, monkeypatch: pytest.MonkeyPatch) -> None:
    put(chain_file, CHAIN_NEWER)
    rows, end = chain.load()

    def busy(*_a: Any, **_k: Any) -> Any:
        raise PermissionError(13, "in use")
    with monkeypatch.context() as m:
        m.setattr(jsonio, "read", busy)
        chain.save(rows, end)                                                 # no refusal
    assert parsed(chain_file) == {"format": 1, "end": "close", "rows": [
        {"profile": HERO, "do": "plan", "plan": "Night"}, {"profile": BOB, "do": "autopilot"},
        {"profile": ANN, "do": "gather"}]}


def test_the_rows_kept_are_said_in_the_log_and_the_same_bytes_come_out_twice(
        chain_file: str, said: list[tuple[str, str]]) -> None:
    put(chain_file, CHAIN_NEWER)
    chain.save(*chain.load())
    first = raw(chain_file)
    chain.save(*chain.load())
    assert raw(chain_file) == first
    assert len([line for _level, line in said if "can't use were kept" in line]) == 2
    assert "3 row(s)" in [line for _level, line in said if "can't use were kept" in line][0]


def test_a_chain_without_anything_unknown_is_written_the_way_it_always_was(chain_file: str) -> None:
    rows = [chain.Row("Hero", "plan", "Night"), chain.Row("Bob", "autopilot"), chain.Row("Ann", "gather")]
    chain.save(rows, "close")
    text = raw(chain_file).decode().replace("\r\n", "\n")
    assert text.startswith('{\n  "format": 1,\n  "end": "close",\n  "rows": [\n    {\n      "profile": "Hero",\n'
                           '      "do": "plan",\n      "plan": "Night"\n    },')
    chain.save(*chain.load())
    assert raw(chain_file).decode().replace("\r\n", "\n") == text and chain.load() == (rows, "close")


def test_a_lone_surrogate_in_a_kept_key_of_a_row_does_not_stop_the_chain_from_saving(chain_file: str) -> None:
    put(chain_file, "{\"rows\": [{\"profile\": \"Hero\", \"do\": \"autopilot\", \"zz\": \"a\\ud800\"}]}")
    chain.save(*chain.load())
    assert parsed(chain_file)["rows"][0]["zz"] == "a?"


def test_the_marks_of_the_day_still_follow_the_chain_file_not_at_all(chain_file: str) -> None:
    """The marks (profiles/_chain_done.json) are a file of their own: saving the chain never touches them."""
    chain.mark(HERO, 10.0)
    before = raw(os.path.join(paths.PROFILES, chain.DONE_FILE))
    put(chain_file, CHAIN_NEWER)
    chain.save(*chain.load())
    assert raw(os.path.join(paths.PROFILES, chain.DONE_FILE)) == before
