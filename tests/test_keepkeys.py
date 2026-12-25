"""keepkeys.py: what a file that is written again from the app's own model keeps of what it doesn't know. The
functions themselves here; the files that use them (schedules, the chain, the transfer, the market list, the
shortcuts) are in test_keepkeys_schedules_chain.py and test_keepkeys_other_files.py."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from freeze_support import BOM, parsed, put, raw
from unclefarmer import jsonio, keepkeys


def ident(row: Any) -> Any:
    return row["id"] if jsonio.is_object(row) else None


def usable(row: Any) -> bool:
    return jsonio.is_object(row) and "id" in row and not row.get("bad")


def ids(rows: list[Any]) -> list[Any]:
    return [r["id"] if jsonio.is_object(r) and "id" in r else r for r in rows]


# ---------------------------------------------------------------- unknown, carry, format_of
def test_unknown_gives_the_keys_that_are_not_known_in_the_objects_order() -> None:
    assert list(keepkeys.unknown({"b": 1, "a": 2, "c": 3}, ("a",)).items()) == [("b", 1), ("c", 3)]
    assert keepkeys.unknown({"a": 1}, ("a",)) == {}


@pytest.mark.parametrize("not_an_object", [None, [1], "text", 5, True])
def test_unknown_of_what_is_not_an_object_is_nothing(not_an_object: object) -> None:
    assert keepkeys.unknown(not_an_object, ("a",)) == {}


def test_unknown_leaves_the_object_alone() -> None:
    row = {"a": 1, "zz": [1]}
    keepkeys.unknown(row, ("a",))["zz"].append(2)           # (the values are shared: callers write them, never change them)
    assert row == {"a": 1, "zz": [1, 2]}
    assert list(row) == ["a", "zz"]


def test_carry_writes_the_known_keys_first_then_the_unknown_ones_and_the_files_value_wins() -> None:
    row = {"zz": 1, "name": "x", "id": 7}
    out = keepkeys.carry(row, {"name": "older", "zz": 9, "yy": 5, "id": 1}, ("id", "name"))
    assert list(out.items()) == [("name", "x"), ("id", 7), ("zz", 9), ("yy", 5)]      # (known: the row's own, in its order)
    assert list(row) == ["zz", "name", "id"]                                           # the row itself is not touched


@pytest.mark.parametrize("old", [None, "x", [1], 3])
def test_carry_with_no_row_in_the_file_is_just_the_row_known_keys_first(old: object) -> None:
    assert list(keepkeys.carry({"zz": 1, "id": 7}, old, ("id",)).items()) == [("id", 7), ("zz", 1)]


@pytest.mark.parametrize("old, expect", [
    ({"format": 1}, 1), ({"format": 2}, 2), ({"format": 7}, 7), ({}, 1), (None, 1), ([2], 1),
    ({"format": 0}, 1), ({"format": -1}, 1), ({"format": True}, 1), ({"format": "2"}, 1), ({"format": 1.5}, 1),
    ({"format": None}, 1)])
def test_the_format_number_of_a_file_is_kept_when_it_is_a_whole_number_from_one_up(old: object, expect: int) -> None:
    assert keepkeys.format_of(old) == expect


def test_a_format_of_our_own_is_what_a_file_without_one_gets() -> None:
    assert keepkeys.format_of({}, 3) == 3 and keepkeys.format_of({"format": 2}, 3) == 2


# ---------------------------------------------------------------- on_file
def test_there_is_nothing_to_take_from_a_file_that_is_not_there(tmp_path: Path) -> None:
    assert keepkeys.on_file(str(tmp_path / "none.json")) is None
    assert os.listdir(tmp_path) == []


def test_a_file_with_notepads_mark_and_windows_line_ends_is_read(tmp_path: Path) -> None:
    path = str(tmp_path / "a.json")
    put(path, {"format": 2, "zz": [1]}, bom=True, crlf=True)
    assert keepkeys.on_file(path) == {"format": 2, "zz": [1]}


def test_a_broken_file_is_copied_aside_and_gives_nothing(tmp_path: Path) -> None:
    path = str(tmp_path / "a.json")
    data = put(path, "{\"a\": ")
    assert keepkeys.on_file(path) is None
    assert raw(path + ".corrupt") == data and raw(path) == data


@pytest.mark.parametrize("text", ["[1, 2]", "\"text\"", "5", "null", "true"])
def test_a_file_that_is_not_an_object_is_copied_aside_and_gives_nothing(tmp_path: Path, text: str) -> None:
    path = str(tmp_path / "a.json")
    put(path, text)
    assert keepkeys.on_file(path) is None
    assert os.path.exists(path + ".corrupt")


def test_the_same_broken_file_is_copied_once_a_different_one_gets_its_own_copy(tmp_path: Path) -> None:
    path = str(tmp_path / "a.json")
    put(path, "{\"a\": ")
    keepkeys.on_file(path)
    keepkeys.on_file(path)                                          # the copy a start made counts: not made twice
    jsonio.copy_aside(path)                                         # (what Scheduler.__init__ does)
    keepkeys.on_file(path)
    assert sorted(n for n in os.listdir(tmp_path) if "corrupt" in n) == ["a.json.corrupt", "a.json.corrupt.2"]
    put(path, "{\"b\": ")                                           # another broken file: a copy of its own
    keepkeys.on_file(path)
    assert sorted(n for n in os.listdir(tmp_path) if "corrupt" in n) == [
        "a.json.corrupt", "a.json.corrupt.2", "a.json.corrupt.3"]


def test_a_list_that_is_not_a_list_makes_the_file_one_this_version_cant_carry(tmp_path: Path) -> None:
    path = str(tmp_path / "a.json")
    put(path, {"format": 2, "rows": {"a": 1}, "zz": 1})
    assert keepkeys.on_file(path, ("rows",)) is None
    assert os.path.exists(path + ".corrupt")
    put(path, {"format": 2, "rows": None, "zz": 1})                 # (a null is no list either, but it is no loss)
    assert keepkeys.on_file(path, ("rows",)) == {"format": 2, "rows": None, "zz": 1}
    put(path, {"format": 2, "zz": 1})                               # (a list that isn't there is nothing)
    assert keepkeys.on_file(path, ("rows",)) == {"format": 2, "zz": 1}


def test_a_file_that_cant_be_read_just_now_gives_nothing_and_is_not_copied(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = str(tmp_path / "a.json")
    data = put(path, {"a": 1})

    def busy(*_a: Any, **_k: Any) -> Any:
        raise PermissionError(13, "in use")
    monkeypatch.setattr(jsonio, "read", busy)
    assert keepkeys.on_file(path) is None
    assert os.listdir(tmp_path) == ["a.json"] and raw(path) == data


class Held(PermissionError):
    """An error that passes by itself on Windows (ERROR_ACCESS_DENIED: an antivirus or a backup has the file)."""
    winerror = 5


def test_a_file_in_use_for_a_moment_is_waited_for_longer_than_jsonio_waits_for_it(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = str(tmp_path / "a.json")
    put(path, {"a": 1, "zz": [2]})
    real = jsonio.read
    calls = [0]
    slept: list[float] = []

    def held_twice(*args: Any, **kwargs: Any) -> Any:
        calls[0] += 1
        if calls[0] <= 2:
            raise Held(13, "in use")
        return real(*args, **kwargs)
    monkeypatch.setattr(jsonio, "read", held_twice)
    monkeypatch.setattr(keepkeys.time, "sleep", slept.append)
    assert keepkeys.on_file(path) == {"a": 1, "zz": [2]}
    assert calls[0] == 3 and slept == list(keepkeys.LONGER_WAITS)


def test_a_file_that_stays_in_use_is_given_up_after_the_waits_and_the_writer_goes_on_from_what_it_holds(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = str(tmp_path / "a.json")
    data = put(path, {"a": 1})
    calls = [0]
    slept: list[float] = []

    def held(*_a: Any, **_k: Any) -> Any:
        calls[0] += 1
        raise Held(13, "in use")
    monkeypatch.setattr(jsonio, "read", held)
    monkeypatch.setattr(keepkeys.time, "sleep", slept.append)
    assert keepkeys.on_file(path) is None
    assert calls[0] == len(keepkeys.LONGER_WAITS) + 1 and slept == list(keepkeys.LONGER_WAITS)
    assert raw(path) == data and os.listdir(tmp_path) == ["a.json"]


def test_an_error_that_does_not_pass_by_itself_is_not_waited_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = [0]
    slept: list[float] = []

    def broken() -> Any:
        calls[0] += 1
        raise PermissionError(13, "no")
    monkeypatch.setattr(keepkeys.time, "sleep", slept.append)
    with pytest.raises(PermissionError):
        keepkeys.patiently(broken)
    assert calls[0] == 1 and slept == []
    assert keepkeys.patiently(lambda: 5) == 5 and slept == []
    with pytest.raises(FileNotFoundError):
        keepkeys.patiently(lambda: jsonio.read_text(str(tmp_path / "none.json")))
    assert slept == []


# ---------------------------------------------------------------- notes_kept
def is_note(line: str) -> bool:
    return not line.strip() or line.lstrip().startswith("#")


def test_the_notes_of_a_list_of_lines_stay_in_front_of_the_line_they_were_in_front_of() -> None:
    old = ["# mine", "a", "", "b", "# last"]
    assert keepkeys.notes_kept(old, ["a", "b"], is_note) == old
    assert keepkeys.notes_kept(old, ["a", "b", "c"], is_note) == ["# mine", "a", "", "b", "c", "# last"]       # (a new line goes in order)
    assert keepkeys.notes_kept(old, ["a", "x", "b"], is_note) == ["# mine", "a", "x", "", "b", "# last"]      # (a new line has no note)
    assert keepkeys.notes_kept(old, ["a", "b2"], is_note) == ["# mine", "a", "", "b2", "# last"]              # (an edited line is the same line)


def test_the_notes_of_a_line_that_is_gone_go_in_front_of_the_next_one_that_is_there_or_to_the_end() -> None:
    old = ["# mine", "a", "", "b", "# about c", "c", "# last"]
    assert keepkeys.notes_kept(old, ["b", "c"], is_note) == ["# mine", "", "b", "# about c", "c", "# last"]
    assert keepkeys.notes_kept(old, ["a", "b"], is_note) == ["# mine", "a", "", "b", "# about c", "# last"]
    assert keepkeys.notes_kept(old, [], is_note) == ["# mine", "", "# about c", "# last"]               # (every line gone: the notes stay)
    assert keepkeys.notes_kept(old, ["a"], is_note)[0] == "# mine"


def test_a_list_without_notes_is_written_as_it_is_and_a_new_file_has_none() -> None:
    assert keepkeys.notes_kept(["a", "b"], ["b", "c"], is_note) == ["b", "c"]
    assert keepkeys.notes_kept([], ["a", "b"], is_note) == ["a", "b"]
    assert keepkeys.notes_kept([], [], is_note) == [] and keepkeys.notes_kept(["# x"], [], is_note) == ["# x"]


def test_the_lines_are_compared_without_their_spaces_and_the_notes_come_out_as_they_were_typed() -> None:
    old = ["  # indented note  ", "  a  ", "\t", "b"]
    assert keepkeys.notes_kept(old, ["a", "b"], is_note) == ["  # indented note  ", "a", "\t", "b"]


def test_a_list_with_the_same_line_twice_keeps_each_ones_notes() -> None:
    old = ["# one", "a", "# two", "a", "b"]
    assert keepkeys.notes_kept(old, ["a", "a", "b"], is_note) == old
    assert keepkeys.notes_kept(old, ["a", "b"], is_note) == ["# one", "# two", "a", "b"]       # (the first of the two is the one gone)


def test_notes_kept_is_a_fixed_point_whatever_was_done() -> None:
    old = ["# a", "x", "", "y", "# b", "z", "# c"]
    for lines in (["x", "y", "z"], ["y", "z"], ["x", "q", "z"], ["z", "y", "x"], [], ["x"], ["new"]):
        once = keepkeys.notes_kept(old, lines, is_note)
        assert [line for line in once if not is_note(line)] == lines
        assert keepkeys.notes_kept(once, lines, is_note) == once


# ---------------------------------------------------------------- weave
def test_a_row_this_version_cant_use_stays_right_after_the_row_that_came_before_it() -> None:
    old = [{"id": 1}, {"id": 2, "bad": True}, {"id": 3}, "text", {"id": 4}]
    rows = [{"id": 1}, {"id": 3}, {"id": 4}]
    assert ids(keepkeys.weave(rows, old, usable, keepkeys.homes(rows, ident))) == [1, 2, 3, "text", 4]


def test_a_row_that_comes_first_in_the_file_stays_first() -> None:
    old = [{"id": 9, "bad": True}, {"id": 1}]
    rows = [{"id": 1}]
    assert ids(keepkeys.weave(rows, old, usable, keepkeys.homes(rows, ident))) == [9, 1]


def test_when_the_row_before_is_gone_the_row_goes_back_to_the_one_before_that() -> None:
    old = [{"id": 1}, {"id": 2}, {"id": 3, "bad": True}, {"id": 4}]
    rows = [{"id": 1}, {"id": 4}]                                   # the second was taken away by the window
    assert ids(keepkeys.weave(rows, old, usable, keepkeys.homes(rows, ident))) == [1, 3, 4]
    assert ids(keepkeys.weave([{"id": 4}], old, usable, keepkeys.homes([{"id": 4}], ident))) == [3, 4]


def test_a_row_follows_the_row_it_was_after_when_that_one_is_moved() -> None:
    old = [{"id": 1}, {"id": 2, "bad": True}, {"id": 3}]
    rows = [{"id": 3}, {"id": 1}]
    assert ids(keepkeys.weave(rows, old, usable, keepkeys.homes(rows, ident))) == [3, 1, 2]


def test_rows_left_one_after_the_other_keep_their_order_and_what_is_not_an_object_is_kept() -> None:
    old = [{"id": 1}, {"bad": True, "n": 1}, 5, None, "x", {"id": 2}, [1]]
    rows = [{"id": 1}, {"id": 2}]
    assert keepkeys.weave(rows, old, usable, keepkeys.homes(rows, ident)) == [
        {"id": 1}, {"bad": True, "n": 1}, 5, None, "x", {"id": 2}, [1]]


@pytest.mark.parametrize("old", [None, {"a": 1}, "x", 5])
def test_a_list_in_the_file_that_is_not_one_leaves_nothing_to_put_back(old: object) -> None:
    rows = [{"id": 1}]
    assert keepkeys.weave(rows, old, usable, keepkeys.homes(rows, ident)) == rows


def test_woven_twice_it_is_the_same_list() -> None:
    old = [{"id": 5, "bad": True}, {"id": 1}, {"id": 2, "bad": True}, "x", {"id": 3}]
    rows = [{"id": 3}, {"id": 1}]
    once = keepkeys.weave(rows, old, usable, keepkeys.homes(rows, ident))
    assert keepkeys.weave(rows, once, usable, keepkeys.homes(rows, ident)) == once


def test_two_rows_with_the_same_identity_lose_nothing_and_it_stays_a_fixed_point() -> None:
    old = [{"id": 1}, {"id": 1}, {"id": 2, "bad": True}]
    rows = [{"id": 1}, {"id": 1}]
    once = keepkeys.weave(rows, old, usable, keepkeys.homes(rows, ident))
    assert ids(once) == [1, 1, 2] and keepkeys.weave(rows, once, usable, keepkeys.homes(rows, ident)) == once


def test_a_row_the_file_cant_use_that_the_app_holds_the_same_is_not_written_twice() -> None:
    held = {"id": 1, "bad": True}
    old = [dict(held), {"id": 2}]
    rows = [held, {"id": 2}]
    got = keepkeys.weave(rows, old, usable, keepkeys.homes(rows, ident))
    assert got == rows
    assert keepkeys.weave(rows, got, usable, keepkeys.homes(rows, ident)) == rows


def test_a_row_the_identity_or_the_test_cant_make_sense_of_is_kept_as_one_that_cant_be_used() -> None:
    def odd_usable(row: Any) -> bool:
        return row["id"] > 0                                    # (a row of another shape: TypeError or KeyError)
    old = [{"id": 1}, "text", {"nope": 1}, {"id": 2}]
    rows = [{"id": 1}, {"id": 2}]
    assert keepkeys.weave(rows, old, odd_usable, keepkeys.homes(rows, ident)) == [
        {"id": 1}, "text", {"nope": 1}, {"id": 2}]


# ---------------------------------------------------------------- match
def test_a_key_is_matched_by_its_text_first_each_old_one_once() -> None:
    assert keepkeys.match(["a", "b", "a"], ["b", "a", "a"]) == [1, 0, 2]
    assert keepkeys.match(["a", "a"], ["a"]) == [0, None]
    assert keepkeys.match(["x"], ["a"]) == [None]


def test_a_key_the_text_didnt_match_is_matched_loosely_with_what_is_left() -> None:
    def alike(a: str, b: str) -> bool:
        return a[0] == b[0]
    assert keepkeys.match(["a1", "b1"], ["b2", "a1"], alike) == [1, 0]                # exact first: a1 is a1
    assert keepkeys.match(["a2", "a1"], ["a1"], alike) == [None, 0]                   # a1 took it by its text
    assert keepkeys.match(["a2"], ["a1"], alike) == [0]


def test_a_loose_test_that_cant_read_a_key_matches_nothing() -> None:
    def odd(a: str, b: str) -> bool:
        return a.partition("-")[0] == b
    assert keepkeys.match([{1, 2}], ["a"], odd) == [None]                              # type: ignore[list-item]


# ---------------------------------------------------------------- write
def test_what_is_written_reads_back_and_leaves_no_temporary_file(tmp_path: Path) -> None:
    path = str(tmp_path / "a.json")
    keepkeys.write(path, {"a": [1, {"b": "é"}], "z": None}, indent=2)
    assert parsed(path) == {"a": [1, {"b": "é"}], "z": None} and not raw(path).startswith(BOM)
    assert os.listdir(tmp_path) == ["a.json"]
    assert raw(path).decode().replace("\r\n", "\n").startswith("{\n  \"a\": [\n    1,")


def test_a_text_that_utf8_cant_write_is_written_as_a_question_mark_instead_of_stopping_the_save(tmp_path: Path) -> None:
    path = str(tmp_path / "a.json")
    put(path, "{\"zz\": \"a\\ud800b\", \"\\ud800k\": [\"\\udc00\"]}")
    got = keepkeys.on_file(path)
    assert got is not None and got["zz"] == "a\ud800b"                  # (what a file's escape reads as: a lone surrogate)
    keepkeys.write(path, got, indent=1)
    assert parsed(path) == {"zz": "a?b", "?k": ["?"]}
