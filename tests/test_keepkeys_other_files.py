"""The transfer's files, the market list and shortcuts.txt keep what this version doesn't know when they are
saved: a key of the file or of a row, a row it can't use, a comment or a line of the player's own - and are the
same bytes as ever when there is nothing of the kind."""

from __future__ import annotations

import copy
import os
import types
from pathlib import Path
from typing import Any

import pytest

from freeze_support import BOM, parsed, put, raw
from unclefarmer import applog, jsonio, paths, shortcuts
from unclefarmer.engine import market, transfer

HERO = "Hero\x1fS1\x1f7"
BOB = "Bob\x1fS1\x1f8"


@pytest.fixture
def said(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    lines: list[tuple[str, str]] = []

    def write(line: str, level: str = "INFO") -> None:
        lines.append((level, line))
    monkeypatch.setattr(applog, "write", write)
    return lines


def busy(*_a: Any, **_k: Any) -> Any:
    raise PermissionError(13, "in use")


def aside(folder: str) -> list[str]:
    return sorted(n for n in os.listdir(folder) if "corrupt" in n)


# ---------------------------------------------------------------- the transfer's settings
SETTINGS: dict[str, Any] = {"payer": HERO, "receiver": BOB, "gear": 8400, "target": 4, "reserve": 100, "per_lap": 4,
                            "payer_where": "city", "receiver_where": "gang:Disorder"}


def test_a_key_of_a_newer_version_stays_in_the_transfer_settings_after_the_keys_this_version_writes() -> None:
    put(transfer.settings_path(), {"zz_first": [1], **SETTINGS, "zz_last": {"a": None}})
    transfer.save_settings(transfer.load_settings())
    got = parsed(transfer.settings_path())
    assert got == {**SETTINGS, "zz_first": [1], "zz_last": {"a": None}}
    assert list(got) == list(transfer.DEFAULTS) + ["zz_first", "zz_last"]
    assert transfer.load_settings() == SETTINGS                          # (what the window sees is the same)


def test_partial_settings_get_the_defaults_for_the_keys_they_lack_and_the_unknown_keys_stay() -> None:
    put(transfer.settings_path(), dict(SETTINGS, zz=1))
    transfer.save_settings({"payer": "Ann"})
    got = parsed(transfer.settings_path())
    assert got == {**transfer.DEFAULTS, "payer": "Ann", "zz": 1}


def test_transfer_settings_saved_twice_are_the_same_bytes() -> None:
    put(transfer.settings_path(), dict(SETTINGS, zz=1))
    transfer.save_settings(transfer.load_settings())
    first = raw(transfer.settings_path())
    transfer.save_settings(transfer.load_settings())
    assert raw(transfer.settings_path()) == first


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_transfer_settings_edited_in_notepad_are_written_clean_with_their_keys(bom: bool, crlf: bool) -> None:
    put(transfer.settings_path(), dict(SETTINGS, zz=1), bom=bom, crlf=crlf)
    transfer.save_settings(transfer.load_settings())
    assert not raw(transfer.settings_path()).startswith(BOM)
    assert parsed(transfer.settings_path()) == dict(SETTINGS, zz=1)


def test_the_first_builds_transfer_file_is_read_once_and_its_other_keys_are_not_carried() -> None:
    old = os.path.join(os.path.dirname(paths.SETTINGS), transfer.OLD_SETTINGS)
    put(old, {"payer": "Hero", "target": 3, "zz_old": 1})
    got = transfer.load_settings()
    assert got["payer"] == "Hero" and got["target"] == 3
    transfer.save_settings(got)
    assert set(parsed(transfer.settings_path())) == set(transfer.DEFAULTS)


def test_a_broken_settings_file_is_copied_aside_before_it_is_written_again() -> None:
    data = put(transfer.settings_path(), "{\"payer\": ")
    with pytest.raises(ValueError):
        transfer.load_settings()                                         # (the window can't be opened on it, as before)
    transfer.save_settings(SETTINGS)
    assert raw(transfer.settings_path() + ".corrupt") == data and parsed(transfer.settings_path()) == SETTINGS


def test_a_settings_file_that_is_not_an_object_is_copied_aside_before_it_is_written_again() -> None:
    data = put(transfer.settings_path(), "[1, 2]")
    transfer.save_settings(SETTINGS)
    assert raw(transfer.settings_path() + ".corrupt") == data and parsed(transfer.settings_path()) == SETTINGS


def test_settings_that_cant_be_read_just_before_the_write_are_written_from_what_is_held(
        monkeypatch: pytest.MonkeyPatch, said: list[tuple[str, str]]) -> None:
    put(transfer.settings_path(), dict(SETTINGS, zz=1))
    with monkeypatch.context() as m:
        m.setattr(jsonio, "read", busy)
        transfer.save_settings(SETTINGS)                                 # no refusal
    assert parsed(transfer.settings_path()) == SETTINGS
    assert [level for level, line in said if "can't be read to keep" in line] == ["WARNING"]


def test_no_settings_file_is_written_the_way_it_always_was() -> None:
    transfer.save_settings(SETTINGS)
    by_hand = transfer.settings_path() + ".by-hand"
    jsonio.save(by_hand, {k: SETTINGS.get(k, v) for k, v in transfer.DEFAULTS.items()}, indent=1)      # (the old way)
    assert raw(transfer.settings_path()) == raw(by_hand)


# ---------------------------------------------------------------- the transfer's state
def test_a_key_of_a_newer_version_in_a_pairs_row_stays_when_the_state_is_saved() -> None:
    put(transfer.state_path(), {"Hero>Bob": {"laps": 2, "zz_row": {"a": [1]}}, "Ann>Cy": {"laps": 9, "zz_other": 1}})
    st = transfer.load_state("Hero>Bob")
    assert st.laps == 2
    transfer.save_state("Hero>Bob", st)
    got = parsed(transfer.state_path())
    assert got["Hero>Bob"]["zz_row"] == {"a": [1]} and got["Hero>Bob"]["laps"] == 2
    assert list(got["Hero>Bob"]) == list(vars(transfer.State())) + ["zz_row"]
    assert got["Ann>Cy"] == {"laps": 9, "zz_other": 1}                   # the other pair: as it was, every key


def test_a_transfer_cut_between_two_steps_has_the_key_in_the_state_written_just_before() -> None:
    put(transfer.state_path(), {"Hero>Bob": {"zz_row": 1}})
    st = transfer.load_state("Hero>Bob")
    st.bought = [5]
    transfer.save_state("Hero>Bob", st)                                  # (step 1)
    st = transfer.load_state("Hero>Bob")
    st.stored = [7]
    transfer.save_state("Hero>Bob", st)                                  # (step 2)
    got = parsed(transfer.state_path())["Hero>Bob"]
    assert got["zz_row"] == 1 and got["bought"] == [5] and got["stored"] == [7]


def test_starting_the_totals_again_keeps_what_is_in_hand_and_the_unknown_keys_of_the_row() -> None:
    put(transfer.state_path(), {"Hero>Bob": {"laps": 4, "spent": 99, "bought": [3], "zz_row": 1}})
    transfer.fresh_start("Hero>Bob")
    got = parsed(transfer.state_path())["Hero>Bob"]
    assert got["laps"] == 0 and got["spent"] == 0 and got["bought"] == [3] and got["zz_row"] == 1


def test_a_row_that_is_not_an_object_is_replaced_by_the_state_after_a_copy_and_the_other_pairs_stay() -> None:
    data = put(transfer.state_path(), {"Hero>Bob": ["oops"], "Ann>Cy": {"laps": 9}})
    transfer.save_state("Hero>Bob", transfer.State(laps=1))
    got = parsed(transfer.state_path())
    assert got["Hero>Bob"]["laps"] == 1 and got["Ann>Cy"] == {"laps": 9}
    assert raw(transfer.state_path() + ".corrupt") == data


def test_a_state_file_that_is_not_a_list_of_pairs_is_copied_aside_before_it_is_written_again() -> None:
    data = put(transfer.state_path(), "[1, 2]")
    transfer.save_state("Hero>Bob", transfer.State(laps=1))
    assert raw(transfer.state_path() + ".corrupt") == data and set(parsed(transfer.state_path())) == {"Hero>Bob"}


def test_a_broken_state_file_is_still_not_written_over() -> None:
    data = put(transfer.state_path(), "{\"Hero>Bob\": ")
    with pytest.raises(ValueError):
        transfer.save_state("Hero>Bob", transfer.State())
    assert raw(transfer.state_path()) == data


def test_what_is_inside_a_block_of_the_state_is_still_set_right_when_it_is_read() -> None:
    """The blocks that command moves in the game (the action in hand, the crystals, the pieces) are made right
    every time they are read: a value of a key this version knows that it can't read is left out, as it always was.
    What it can't read of the counts, and the keys it doesn't know on the action in hand, are kept apart."""
    put(transfer.state_path(), {"Hero>Bob": {"pending": {"kind": "buy", "uid": "x", "zz": 1, "before": [1, "a", 2]},
                                             "crystals": {"Red": 2, "zz": "x", "Old": 0}, "bought": [3, "y", 4]}})
    st = transfer.load_state("Hero>Bob")
    assert st.pending == {"kind": "buy", "zz": 1, "before": [1, 2]} and st.crystals == {"Red": 2} and st.bought == [3, 4]


def test_the_keys_of_the_action_in_hand_go_back_into_the_file_and_leave_with_it() -> None:
    put(transfer.state_path(), {"Hero>Bob": {"pending": {"kind": "buy", "before": [1], "zz_inner": {"a": 1}}}})
    st = transfer.load_state("Hero>Bob")
    transfer.save_state("Hero>Bob", st)
    assert parsed(transfer.state_path())["Hero>Bob"]["pending"] == {"kind": "buy", "before": [1], "zz_inner": {"a": 1}}
    st = transfer.load_state("Hero>Bob")
    st.pending = {}                                                          # (the action is seen through)
    transfer.save_state("Hero>Bob", st)
    assert parsed(transfer.state_path())["Hero>Bob"]["pending"] == {}
    st.pending = {"kind": "take", "number": 3, "before": []}                 # (the next one has none of the old one's keys)
    transfer.save_state("Hero>Bob", st)
    assert parsed(transfer.state_path())["Hero>Bob"]["pending"] == {"kind": "take", "number": 3, "before": []}


def test_an_action_in_hand_of_a_kind_this_version_does_not_have_stays_until_it_has_one_of_its_own() -> None:
    foreign = {"kind": "withdraw", "uid": 4, "zz": 1}
    put(transfer.state_path(), {"Hero>Bob": {"laps": 1, "pending": foreign}, "Ann>Cy": {"pending": {"zz": 2}}})
    st = transfer.load_state("Hero>Bob")
    assert st.pending == {} and transfer.next_side(st) == "give"             # (this version does not see it)
    transfer.save_state("Hero>Bob", st)
    assert parsed(transfer.state_path())["Hero>Bob"]["pending"] == foreign
    assert parsed(transfer.state_path())["Ann>Cy"] == {"pending": {"zz": 2}}
    st.pending = {"kind": "buy", "before": [1]}
    transfer.save_state("Hero>Bob", st)
    assert parsed(transfer.state_path())["Hero>Bob"]["pending"] == {"kind": "buy", "before": [1]}
    st.pending = {}
    transfer.save_state("Hero>Bob", st)
    assert parsed(transfer.state_path())["Hero>Bob"]["pending"] == {}        # (its own was seen through: nothing else was there)


def test_an_entry_of_the_counts_this_version_cant_read_stays_and_the_ones_it_can_are_its_own() -> None:
    put(transfer.state_path(), {"Hero>Bob": {
        "crystals": {"Red": 2, "zz": "x", "Gone": 0, "Half": 1.5, "Flag": True},
        "shards": {"Blue": 1, "zz2": {"n": 1}},
        "learned": {"buy": {"Wolf": 3, "zz": [1]}, "sell": {"A": 1}, "zz_kind": "text"}}})
    st = transfer.load_state("Hero>Bob")
    assert st.crystals == {"Red": 2} and st.shards == {"Blue": 1} and st.learned == {"buy": {"Wolf": 3}, "sell": {"A": 1}}
    st.crystals["Red"] = 5
    st.crystals["New"] = 1
    del st.shards["Blue"]
    transfer.save_state("Hero>Bob", st)
    row = parsed(transfer.state_path())["Hero>Bob"]
    assert row["crystals"] == {"Red": 5, "New": 1, "zz": "x", "Half": 1.5, "Flag": True}     # (0 is a count: gone, as it was)
    assert row["shards"] == {"zz2": {"n": 1}}
    assert row["learned"] == {"buy": {"Wolf": 3, "zz": [1]}, "sell": {"A": 1}, "zz_kind": "text"}
    transfer.save_state("Hero>Bob", transfer.load_state("Hero>Bob"))
    again = parsed(transfer.state_path())["Hero>Bob"]
    assert {k: again[k] for k in ("crystals", "shards", "learned")} == {k: row[k] for k in ("crystals", "shards", "learned")}


def test_starting_the_totals_again_keeps_what_it_cant_read_of_what_is_in_hand_too() -> None:
    put(transfer.state_path(), {"Hero>Bob": {"laps": 4, "crystals": {"Red": 2, "zz": "x"}, "pending": {"kind": "take", "zz": 1},
                                             "zz_row": 5}})
    transfer.fresh_start("Hero>Bob")
    got = parsed(transfer.state_path())["Hero>Bob"]
    assert got["laps"] == 0 and got["crystals"] == {"Red": 2, "zz": "x"} and got["pending"] == {"kind": "take", "zz": 1}
    assert got["zz_row"] == 5


@pytest.mark.parametrize("old", [{"crystals": "oops", "shards": 5, "learned": ["x"], "pending": "no"},
                                 {"crystals": None, "shards": [], "learned": {"buy": 7}, "pending": []},
                                 {"learned": {"buy": {"A": "z"}, "sell": None}}])
def test_a_block_of_another_shape_in_the_row_is_replaced_by_this_versions_and_nothing_stops(old: dict[str, Any]) -> None:
    put(transfer.state_path(), {"Hero>Bob": dict(old, zz_row=1)})
    st = transfer.load_state("Hero>Bob")
    st.crystals["Red"] = 1
    transfer.save_state("Hero>Bob", st)
    got = parsed(transfer.state_path())["Hero>Bob"]
    assert got["crystals"] == {"Red": 1} and got["zz_row"] == 1 and got["pending"] == {} and isinstance(got["learned"], dict)


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True)])
def test_a_state_edited_in_notepad_is_read_and_written_clean(bom: bool, crlf: bool) -> None:
    put(transfer.state_path(), {"Hero>Bob": {"laps": 3, "zz": 1}}, bom=bom, crlf=crlf)
    transfer.save_state("Hero>Bob", transfer.load_state("Hero>Bob"))
    assert not raw(transfer.state_path()).startswith(BOM) and parsed(transfer.state_path())["Hero>Bob"]["zz"] == 1


def test_a_state_saved_again_changes_nothing_but_its_clock() -> None:
    put(transfer.state_path(), {"Hero>Bob": {"laps": 3, "zz": 1}, "Ann>Cy": {"zz": 2}})
    transfer.save_state("Hero>Bob", transfer.load_state("Hero>Bob"))
    first = parsed(transfer.state_path())
    transfer.save_state("Hero>Bob", transfer.load_state("Hero>Bob"))
    again = parsed(transfer.state_path())
    first["Hero>Bob"].pop("updated")
    again["Hero>Bob"].pop("updated")
    assert first == again


# ---------------------------------------------------------------- my market list and my sellers
@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setattr(market, "folder", lambda: str(tmp_path))
    return str(tmp_path)


def saved_path(folder: str) -> str:
    return os.path.join(folder, market.SAVED_FILE)


NEWER_LIST: dict[str, Any] = {
    "items": [{"name": "Wolf Fur", "max": 15, "zz_inside": 1}, {"nameless": 1}, "text", {"name": "Herb"}, {"name": ""}],
    "sellers": [{"id": 77, "name": "Bob", "note": "n"}, {"name": "no id"}, {"id": 5}],
    "zz_newer": [1]}


def held() -> dict[str, Any]:
    """What a window holds of NEWER_LIST: the entries it can use."""
    return {"items": [NEWER_LIST["items"][0], NEWER_LIST["items"][3]],
            "sellers": [NEWER_LIST["sellers"][0], NEWER_LIST["sellers"][2]]}


def test_the_list_a_newer_version_wrote_comes_back_whole_when_the_window_writes_what_it_holds(folder: str) -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui import market as gui_market
    put(saved_path(folder), NEWER_LIST, bom=True, crlf=True)
    saved = gui_market.load_saved()
    assert saved == held()
    market.save_saved(saved)
    assert parsed(saved_path(folder)) == NEWER_LIST and list(parsed(saved_path(folder))) == ["items", "sellers", "zz_newer"]
    first = raw(saved_path(folder))
    market.save_saved(gui_market.load_saved())
    assert raw(saved_path(folder)) == first and not first.startswith(BOM)


def test_an_entry_remembered_again_keeps_its_keys_and_the_rest_goes_where_it_went(folder: str) -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui import market as gui_market
    put(saved_path(folder), NEWER_LIST)
    saved = gui_market.load_saved()
    gui_market.remember_items(saved, ["wolf fur"], 20)
    assert saved["items"][0] == {"name": "wolf fur", "max": 20, "zz_inside": 1}
    gui_market.remember_items(saved, ["Herb"])
    gui_market.remember_items(saved, ["Wolf Fur"])                       # (no price given: the one it had stays)
    assert saved["items"][0] == {"name": "Wolf Fur", "max": 20, "zz_inside": 1}
    market.save_saved(saved)
    assert [i["name"] for i in parsed(saved_path(folder))["items"] if isinstance(i, dict) and "name" in i] == [
        "Wolf Fur", "Herb", ""]
    assert {"nameless": 1} in parsed(saved_path(folder))["items"] and "text" in parsed(saved_path(folder))["items"]


def test_taking_an_entry_off_takes_its_keys_and_leaves_the_others_where_they_were(folder: str) -> None:
    put(saved_path(folder), {"items": [{"name": "A", "zz": 1}, {"x": 1}, {"name": "B"}, "y", {"name": "C"}], "sellers": []})
    market.save_saved({"items": [{"name": "A", "zz": 1}, {"name": "C"}], "sellers": []})      # B taken off
    assert parsed(saved_path(folder))["items"] == [{"name": "A", "zz": 1}, {"x": 1}, "y", {"name": "C"}]
    market.save_saved({"items": [{"name": "C"}], "sellers": []})                                # A taken off
    assert parsed(saved_path(folder))["items"] == [{"x": 1}, "y", {"name": "C"}]


def test_what_another_window_or_version_put_in_the_file_since_is_kept(folder: str) -> None:
    put(saved_path(folder), {"items": [{"name": "A", "zz": 1}], "sellers": []})
    mine = {"items": [{"name": "A", "zz": 1}], "sellers": []}                    # (read before)
    put(saved_path(folder), {"items": [{"name": "A", "zz": "newer value"}, {"junk": 1}], "sellers": [], "zz_added": 2})
    market.save_saved(mine)
    assert parsed(saved_path(folder)) == {"items": [{"name": "A", "zz": "newer value"}, {"junk": 1}], "sellers": [],
                                          "zz_added": 2}


def test_more_than_the_most_entries_are_cut_and_the_ones_this_version_cant_use_stay(folder: str) -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui import market as gui_market
    put(saved_path(folder), {"items": [{"name": "N%d" % i} for i in range(gui_market.SAVED_MOST)] + [{"junk": 1}],
                             "sellers": []})
    saved = gui_market.load_saved()
    gui_market.remember_items(saved, ["Brand new"])
    market.save_saved(saved)
    items = parsed(saved_path(folder))["items"]
    assert len([i for i in items if "name" in i]) == gui_market.SAVED_MOST and items[0] == {"name": "Brand new"}
    assert {"junk": 1} in items


def test_a_missing_file_is_written_from_what_is_held_without_a_copy(folder: str) -> None:
    market.save_saved(held())
    assert parsed(saved_path(folder)) == held() and aside(folder) == []


def test_a_list_with_nothing_unknown_is_written_the_way_it_always_was(folder: str) -> None:
    plain = {"items": [{"name": "Wolf Fur", "max": 15}, {"name": "Herb"}], "sellers": [{"id": 77, "note": "n"}]}
    market.save_saved(plain)
    market.write_file("by-hand.json", plain)                                       # (the old way: the same bytes)
    assert raw(saved_path(folder)) == raw(os.path.join(folder, "by-hand.json"))
    first = raw(saved_path(folder))
    market.save_saved(plain)
    assert raw(saved_path(folder)) == first


@pytest.mark.parametrize("content", ["{\"items\": [", "[1]", "{\"items\": {\"a\": 1}, \"zz\": 1}", "{\"sellers\": \"x\"}"])
def test_a_list_file_that_is_broken_or_of_another_shape_is_copied_aside_and_written_again(folder: str, content: str) -> None:
    data = put(saved_path(folder), content)
    market.save_saved(held())
    assert raw(saved_path(folder) + ".corrupt") == data and parsed(saved_path(folder)) == held()


def test_a_list_file_that_cant_be_read_just_before_the_write_is_written_from_what_is_held(
        folder: str, monkeypatch: pytest.MonkeyPatch, said: list[tuple[str, str]]) -> None:
    put(saved_path(folder), NEWER_LIST)
    with monkeypatch.context() as m:
        m.setattr(jsonio, "read", busy)
        market.save_saved(held())
    assert parsed(saved_path(folder)) == held()
    assert [level for level, line in said if "can't be read to keep" in line] == ["WARNING"]


def test_the_window_writes_through_the_same_door_and_a_broken_file_does_not_empty_what_it_holds(folder: str) -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui import market as gui_market
    put(saved_path(folder), "{\"items\": [")
    stand: Any = types.SimpleNamespace(saved={"items": [{"name": "Stone"}], "sellers": []})
    stand.saved_now = lambda: gui_market.MarketFrame.saved_now(stand)
    gui_market.MarketFrame.update_saved(stand, lambda s: s["items"].append({"name": "Herb"}))
    assert parsed(saved_path(folder))["items"] == [{"name": "Stone"}, {"name": "Herb"}]
    assert aside(folder) == ["saved.json.corrupt"] and stand.saved["items"] == [{"name": "Stone"}, {"name": "Herb"}]


def test_the_window_keeps_the_keys_of_the_file_it_changes(folder: str) -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui import market as gui_market
    put(saved_path(folder), NEWER_LIST)
    stand: Any = types.SimpleNamespace(saved=held())
    stand.saved_now = lambda: gui_market.MarketFrame.saved_now(stand)
    gui_market.MarketFrame.update_saved(stand, lambda s: gui_market.remember_sellers(s, [5]))
    got = parsed(saved_path(folder))
    assert got["zz_newer"] == [1] and {"nameless": 1} in got["items"] and {"name": "no id"} in got["sellers"]
    assert [s["id"] for s in got["sellers"] if "id" in s] == [5, 77]


def test_a_seller_note_and_the_keys_beside_it_survive_remembering_the_seller_again(folder: str) -> None:
    pytest.importorskip("wx")
    from unclefarmer.gui import market as gui_market
    saved = copy.deepcopy(held())
    gui_market.remember_sellers(saved, [77])
    assert saved["sellers"][0] == {"id": 77, "name": "Bob", "note": "n"}


# ---------------------------------------------------------------- shortcuts.txt
def keys_file() -> str:
    return shortcuts.file_path()


def text_of() -> list[str]:
    return raw(keys_file()).decode().split("\r\n")


def lines_of(text: str) -> list[str]:
    return text.splitlines()


MINE = ("# my own note\n\nrun_start = F7 = inapp\nqueue_next = F9 = games\nfree text here\n"
        "run_stop = Q = inapp\n")


def test_without_a_file_the_save_writes_what_render_gives_with_windows_line_ends() -> None:
    table = shortcuts.defaults()
    shortcuts.save(table)
    assert raw(keys_file()) == shortcuts.render(table).replace("\n", "\r\n").encode()


@pytest.mark.parametrize("nothing", ["", "\n\n", "   \r\n", "\ufeff", "\ufeff\n  \n"])
def test_a_file_with_nothing_in_it_is_written_as_a_new_one(nothing: str) -> None:
    put(keys_file(), nothing)
    table = shortcuts.defaults()
    shortcuts.save(table)
    assert raw(keys_file()) == shortcuts.render(table).replace("\n", "\r\n").encode()


def test_comments_blank_lines_and_the_lines_this_version_cant_use_stay_when_it_saves_and_are_said_the_same() -> None:
    put(keys_file(), MINE)
    table, problems = shortcuts.load()
    assert len(problems) == 3 and "queue_next" in problems[0] and "line 5" in problems[1] and "line 6" in problems[2]
    shortcuts.save(table)
    now = raw(keys_file()).decode().replace("\r\n", "\n")
    assert now.startswith(MINE) and now.index("\n\n# --- ") > len(MINE) - 2           # (the rest is added after, apart)
    assert shortcuts.load() == (table, problems)                                    # the same words, the same line numbers
    before = raw(keys_file())
    shortcuts.save(table)
    assert raw(keys_file()) == before                                               # and a fixed point


def test_an_action_the_player_changed_has_its_line_replaced_where_it_stands() -> None:
    put(keys_file(), MINE)
    table, _problems = shortcuts.load()
    table["run_start"] = shortcuts.Shortcut("F8", shortcuts.IN_GAMES)
    shortcuts.save(table)
    now = raw(keys_file()).decode().replace("\r\n", "\n")
    assert lines_of(now)[:6] == ["# my own note", "", "run_start = F8 = games", "queue_next = F9 = games",
                                 "free text here", "run_stop = Q = inapp"]
    assert shortcuts.load()[0]["run_start"] == shortcuts.Shortcut("F8", shortcuts.IN_GAMES)


def test_a_line_that_couldnt_be_used_is_kept_above_the_new_one_when_the_action_is_given_keys() -> None:
    put(keys_file(), MINE)
    table, _problems = shortcuts.load()
    table["run_stop"] = shortcuts.Shortcut("Ctrl+Q", shortcuts.IN_APP)
    shortcuts.save(table)
    now = lines_of(raw(keys_file()).decode())
    assert now[5:7] == ["# run_stop = Q = inapp", "run_stop = Ctrl+Q = inapp"]
    got, problems = shortcuts.load()
    assert got["run_stop"] == shortcuts.Shortcut("Ctrl+Q", shortcuts.IN_APP) and len(problems) == 2


def test_the_players_spelling_stays_when_the_action_is_not_changed() -> None:
    put(keys_file(), "RUN_START=f7=InApp\n  run_stop = shift + f5 = INAPP  \n")
    table, problems = shortcuts.load()
    assert problems == [] and table["run_start"].keys == "F7"
    shortcuts.save(table)
    assert lines_of(raw(keys_file()).decode())[:2] == ["RUN_START=f7=InApp", "  run_stop = shift + f5 = INAPP  "]


def test_an_action_named_twice_has_its_last_line_replaced_and_the_first_becomes_a_note() -> None:
    put(keys_file(), "run_start = F5 = inapp\nrun_start = F7 = inapp\n")
    table, problems = shortcuts.load()
    assert table["run_start"].keys == "F7" and len(problems) == 1
    table["run_start"] = shortcuts.Shortcut("F8", shortcuts.IN_APP)
    shortcuts.save(table)
    assert lines_of(raw(keys_file()).decode())[:2] == ["# run_start = F5 = inapp", "run_start = F8 = inapp"]
    assert shortcuts.load() == (table, [])                                           # (said no more at the next start)


def test_an_action_named_twice_is_cleared_by_a_save_that_changes_nothing_too() -> None:
    put(keys_file(), "# mine\nRUN_START = F5 = inapp\nqueue_next = F9 = games\n  run_start=F7=inapp  \n")
    table, problems = shortcuts.load()
    assert len(problems) == 2 and "queue_next" in problems[0] and "run_start is on line 2 too" in problems[1]
    shortcuts.save(table)
    now = lines_of(raw(keys_file()).decode())
    assert now[:4] == ["# mine", "# RUN_START = F5 = inapp", "queue_next = F9 = games", "  run_start=F7=inapp  "]
    got, said = shortcuts.load()
    assert got == table and len(said) == 1 and "queue_next" in said[0]               # (the newer version's line is still said)
    first = raw(keys_file())
    shortcuts.save(got)
    assert raw(keys_file()) == first                                                  # and a fixed point


def test_a_mistake_corrected_further_down_becomes_a_note_and_one_below_the_line_that_counts_stays() -> None:
    put(keys_file(), "run_stop = Q = inapp\nrun_stop = F9 = inapp\nrun_pause = F6 = inapp\nrun_pause = F99 = inapp\n")
    table, problems = shortcuts.load()
    assert len(problems) == 2 and "line 1" in problems[0] and "line 4" in problems[1]       # (a key not taken, and F99)
    shortcuts.save(table)
    now = lines_of(raw(keys_file()).decode())
    assert now[:4] == ["# run_stop = Q = inapp", "run_stop = F9 = inapp", "run_pause = F6 = inapp",
                       "run_pause = F99 = inapp"]                  # (after the line that counts: a newer version may read it)
    assert shortcuts.load() == (table, [problems[-1]])


def test_the_lines_of_an_action_this_version_does_not_have_are_never_made_notes() -> None:
    text = "queue_next = F9 = games\nqueue_next = F8 = games\nrun_start = F7 = inapp\n"
    put(keys_file(), text)
    shortcuts.save(shortcuts.load()[0])
    assert raw(keys_file()).decode().replace("\r\n", "\n").startswith(text)


def test_two_actions_on_one_key_are_settled_in_the_file_when_it_is_saved_and_the_old_line_is_kept_as_a_note() -> None:
    put(keys_file(), "run_start = F7 = inapp\nrun_pause = F7 = inapp\n")
    table, problems = shortcuts.load()
    assert len(problems) == 1 and table["run_pause"].keys == "F6"
    shortcuts.save(table)
    now = lines_of(raw(keys_file()).decode())
    assert now[:3] == ["run_start = F7 = inapp", "# run_pause = F7 = inapp", "run_pause = F6 = inapp"]
    assert shortcuts.load() == (table, [])                                          # said no more at the next start


def test_an_action_that_lost_its_key_to_a_line_of_the_file_gets_a_line_saying_so() -> None:
    put(keys_file(), "run_start = F6 = inapp\n")                                    # (F6 is run_pause's own key)
    table, problems = shortcuts.load()
    assert len(problems) == 1 and table["run_pause"].keys == ""
    shortcuts.save(table)
    assert shortcuts.load() == (table, [])
    assert "run_pause = none = inapp" in raw(keys_file()).decode()


def test_the_actions_a_file_never_names_are_added_at_the_end_under_their_menus_and_only_once() -> None:
    put(keys_file(), "# only mine\nrun_start = F7 = inapp\n")
    table, _problems = shortcuts.load()
    shortcuts.save(table)
    text = raw(keys_file()).decode().replace("\r\n", "\n")
    assert text.startswith("# only mine\nrun_start = F7 = inapp\n\n# --- ")
    named = [line.split(" = ")[0] for line in lines_of(text) if " = " in line and not line.startswith("#")]
    assert sorted(named) == sorted(a.id for a in shortcuts.ACTIONS) and len(named) == len(set(named))
    assert "# Start or stop the bot (in a game window: that game's bot)" in text
    before = raw(keys_file())
    shortcuts.save(shortcuts.load()[0])
    assert raw(keys_file()) == before


def test_a_file_the_app_wrote_is_the_same_bytes_when_saved_again() -> None:
    table = shortcuts.defaults()
    table["run_start"] = shortcuts.Shortcut("Ctrl+F8", shortcuts.IN_GAMES)
    shortcuts.save(table)
    first = raw(keys_file())
    shortcuts.save(shortcuts.load()[0])
    assert raw(keys_file()) == first
    assert shortcuts.render_over(table, first.decode()) == shortcuts.render(table)


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_a_file_edited_in_notepad_is_written_without_the_mark_with_windows_line_ends(bom: bool, crlf: bool) -> None:
    put(keys_file(), "# mine\nrun_start = F7 = inapp\nqueue_next = F9 = games\n", bom=bom, crlf=crlf)
    table, problems = shortcuts.load()
    assert len(problems) == 1
    shortcuts.save(table)
    data = raw(keys_file())
    assert not data.startswith(BOM) and b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")
    assert lines_of(data.decode())[:3] == ["# mine", "run_start = F7 = inapp", "queue_next = F9 = games"]


def test_a_file_with_no_line_end_at_the_end_or_with_only_line_feeds_is_read_and_written_whole() -> None:
    put(keys_file(), "run_start = F7 = inapp")
    table, _problems = shortcuts.load()
    shortcuts.save(table)
    assert lines_of(raw(keys_file()).decode())[0] == "run_start = F7 = inapp"
    put(keys_file(), "run_start = F7 = inapp\nrun_stop = F9 = inapp\n")
    shortcuts.save(shortcuts.load()[0])
    assert lines_of(raw(keys_file()).decode())[:2] == ["run_start = F7 = inapp", "run_stop = F9 = inapp"]


def test_a_file_of_only_comments_gets_the_actions_after_them() -> None:
    put(keys_file(), "# one\n# two\n")
    shortcuts.save(shortcuts.defaults())
    now = lines_of(raw(keys_file()).decode())
    assert now[:3] == ["# one", "# two", ""] and now[3].startswith("# --- ")


def test_a_line_end_of_another_kind_is_a_line_end_here_as_it_is_when_the_file_is_read() -> None:
    put(keys_file(), "# a\x0cb\nrun_start = F7 = inapp\n")
    table, problems = shortcuts.load()
    assert len(problems) == 1 and "line 2" in problems[0] and table["run_start"].keys == "F7"
    shortcuts.save(table)
    assert shortcuts.load() == (table, problems)                                    # (the same line numbers after the save)


def test_a_file_that_is_not_text_is_copied_aside_and_written_as_a_new_one() -> None:
    data = "run_start = F7 = inapp\r\n".encode("utf-16")
    path = keys_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    table, problems = shortcuts.load()
    assert table == shortcuts.defaults() and len(problems) == 1
    shortcuts.save(table)
    assert raw(path + ".corrupt") == data
    assert raw(path) == shortcuts.render(table).replace("\n", "\r\n").encode()


def test_a_file_that_cant_be_read_just_before_the_write_is_written_from_the_table(
        monkeypatch: pytest.MonkeyPatch, said: list[tuple[str, str]]) -> None:
    put(keys_file(), MINE)
    table = shortcuts.defaults()
    with monkeypatch.context() as m:
        m.setattr(jsonio, "read_text", busy)
        shortcuts.save(table)                                                       # no refusal
    assert raw(keys_file()) == shortcuts.render(table).replace("\n", "\r\n").encode()
    assert [level for level, line in said if "can't be read to keep" in line] == ["WARNING"]


def test_a_file_that_is_busy_for_a_moment_is_waited_for_when_it_is_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    put(keys_file(), MINE)
    real = jsonio.read_text
    calls = [0]

    def sometimes(path: str, encoding: str = "utf-8") -> str:
        calls[0] += 1
        return real(path, encoding)
    monkeypatch.setattr(jsonio, "read_text", sometimes)
    assert shortcuts.load()[0]["run_start"].keys == "F7" and calls[0] == 1


def test_the_text_a_line_is_read_with_is_what_load_and_the_save_agree_on() -> None:
    """Every kind of line the loader has a word for, put in one file: saving it and loading it again says the same."""
    put(keys_file(), "run_start\nrun_stop = a = b = c\nnope = F5 = inapp\nrun_pause = F6 = elsewhere\n"
                     "run_walk = Ctrl+C = inapp\nrun_chain = F5 = inapp\nrun_chain = F5 = games\n")
    table, problems = shortcuts.load()
    assert len(problems) >= 6
    shortcuts.save(table)
    after, said = shortcuts.load()
    assert after == table and said == [p for p in problems if "is on line" not in p]     # (the duplicate is a note now)


# ---------------------------------------------------------------- the files of the day, the landings, the keyboard layouts
@pytest.fixture
def landings(monkeypatch: pytest.MonkeyPatch) -> str:
    from unclefarmer import travel
    def unknown(mid: int, exit_i: int) -> tuple[int, int]:
        return mid, exit_i
    monkeypatch.setattr(travel, "_landings", None)
    monkeypatch.setattr(travel, "unknown_landing", unknown)
    return os.path.join(paths.PROFILES, travel.LANDINGS_FILE)


def test_a_landing_learned_keeps_the_entries_of_the_file_this_version_cant_read(landings: str) -> None:
    from unclefarmer import travel
    put(landings, {"5361|7": [10, 12], "zz-newer": {"a": [1]}, "1|x": [1, 2], "2|3": [1], "9|9": "later", "6|1": [3.5, 4]})
    assert travel.learn_landing(7, 3, 7, (20.2, 21.7))
    got = parsed(landings)
    assert got == {"5361|7": [10, 12], "6|1": [3, 4], "7|3": [20, 22], "zz-newer": {"a": [1]}, "1|x": [1, 2],
                   "2|3": [1], "9|9": "later"}
    assert list(got)[:3] == ["6|1", "7|3", "5361|7"]                         # (the landings sorted as ever, the rest after)
    assert travel.landings()[(7, 3)] == (20, 22)


def test_the_unread_landings_are_kept_when_a_landing_is_learned_again_and_when_the_file_has_a_mark(landings: str) -> None:
    from unclefarmer import travel
    put(landings, {"zz-newer": 1}, bom=True, crlf=True)
    assert travel.learn_landing(7, 3, 7, (1, 2)) and travel.learn_landing(8, 1, 8, (3, 4))
    assert parsed(landings) == {"7|3": [1, 2], "8|1": [3, 4], "zz-newer": 1} and not raw(landings).startswith(BOM)


def test_a_key_the_file_holds_as_something_else_than_a_landing_never_replaces_the_landing_learned(landings: str) -> None:
    from unclefarmer import travel
    put(landings, {"7|3": "not a cell"})
    assert travel.learn_landing(7, 3, 7, (1, 2))
    assert parsed(landings) == {"7|3": [1, 2]}


def test_a_broken_landings_file_is_copied_aside_and_started_again(landings: str) -> None:
    from unclefarmer import travel
    data = put(landings, "{\"5|1\": ")
    assert travel.learn_landing(7, 3, 7, (1, 2))
    assert raw(landings + ".corrupt") == data and parsed(landings) == {"7|3": [1, 2]}


def test_the_shared_keyboard_layouts_keep_the_keys_and_the_classes_this_version_doesnt_read() -> None:
    from unclefarmer.engine import keyboard
    layout: dict[str, Any] = {"skills": {"1": "a"}, "profession": {}, "items": {}, "phrases": {}, "prepare": {}}
    path = os.path.join(paths.PROFILES, keyboard.SHARED_FILE)
    put(path, {"format": 2, "class": {"Hunter": {"Mounts": layout}, "Odd": ["later"]}, "all": {"Base": layout},
               "zz": {"a": 1}}, bom=True)
    keyboard.store("Hero", "all", "Extra", layout)
    got = parsed(path)
    assert got == {"class": {"Hunter": {"Mounts": layout}, "Odd": ["later"]}, "all": {"Base": layout, "Extra": layout},
                   "format": 2, "zz": {"a": 1}}
    keyboard.store("Hero", "class", "Pack", layout, "Hunter")
    keyboard.store("Hero", "class", "Mounts", None, "Hunter")
    after = parsed(path)
    assert after["class"] == {"Hunter": {"Pack": layout}, "Odd": ["later"]} and after["zz"] == {"a": 1}
    keyboard.store("Hero", "class", "Pack", None, "Hunter")                          # (an empty class goes, as it did)
    assert parsed(path)["class"] == {"Odd": ["later"]}


def test_the_shared_keyboard_layouts_are_written_the_way_they_always_were_when_nothing_is_unknown() -> None:
    from unclefarmer.engine import keyboard
    layout: dict[str, Any] = {"skills": {"1": "a"}, "profession": {}, "items": {}, "phrases": {}, "prepare": {}}
    keyboard.store("Hero", "all", "Base", layout)
    path = os.path.join(paths.PROFILES, keyboard.SHARED_FILE)
    jsonio.save(path + ".by-hand", {"class": {}, "all": {"Base": layout}}, indent=1)
    assert raw(path) == raw(path + ".by-hand")


def test_the_chores_of_today_keep_the_keys_a_newer_version_added_and_the_next_day_starts_clean() -> None:
    from unclefarmer import daily
    from unclefarmer.engine import chores
    ledger = chores._ledger("Hero")                                                  # pyright: ignore[reportPrivateUsage]
    put(ledger, {"day": daily.game_day(), "done": {"donation": {"at": "x", "note": "ok", "zz_in": 1}}, "zz": [1], "format": 2})
    chores.mark("Hero", "pet_rebirth", "done")
    after = parsed(ledger)
    assert after["zz"] == [1] and after["format"] == 2 and after["done"]["donation"] == {"at": "x", "note": "ok", "zz_in": 1}
    put(ledger, {"day": "2020-01-01", "done": {"donation": {"at": "x", "note": "old"}}, "zz": [1], "format": 2})
    chores.mark("Hero", "pet_rebirth", "done")
    assert set(parsed(ledger)) == {"day", "done"} and set(parsed(ledger)["done"]) == {"pet_rebirth"}


def test_a_chores_list_that_cant_be_read_for_its_extras_still_takes_the_mark(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine import chores
    ledger = chores._ledger("Hero")                                                  # pyright: ignore[reportPrivateUsage]
    put(ledger, "{\"day\": ")
    chores.mark("Hero", "pet_rebirth", "done")
    assert set(parsed(ledger)["done"]) == {"pet_rebirth"}


def test_the_purchases_of_today_keep_every_count_and_key_in_the_file_and_the_next_day_starts_clean() -> None:
    from unclefarmer import daily
    from unclefarmer.engine import buycollection
    path = os.path.join(paths.PROFILES, buycollection.BOUGHT_FILE)
    put(path, {"day": daily.game_day(), "bought": {"Ann": 3, "Cy": {"later": 1}, "Di": 2.5}, "zz": {"a": 1}})
    buycollection.set_bought_today("Hero", 5)
    assert parsed(path) == {"day": daily.game_day(), "bought": {"Ann": 3, "Cy": {"later": 1}, "Di": 2.5, "Hero": 5},
                            "zz": {"a": 1}}
    assert buycollection.bought_today("Ann") == 3 and buycollection.bought_today("Hero") == 5
    put(path, {"day": "2020-01-01", "bought": {"Ann": 3}, "zz": {"a": 1}})
    buycollection.set_bought_today("Hero", 5)
    assert parsed(path) == {"day": daily.game_day(), "bought": {"Hero": 5}}


def test_the_chains_marks_of_today_keep_the_keys_of_the_file_and_of_each_mark() -> None:
    from unclefarmer import daily
    from unclefarmer.engine import chain
    path = os.path.join(paths.PROFILES, chain.DONE_FILE)
    put(path, {"day": daily.game_day(), "done": {HERO: {"spare": 700.0, "redone": 0, "zz_mark": [1]}, "Cy": "later"},
               "zz": {"a": 1}, "format": 2})
    chain.mark(HERO, 100.0)
    chain.mark(BOB)
    got = parsed(path)
    assert got["done"][HERO] == {"spare": 100.0, "redone": 1, "zz_mark": [1]} and got["done"]["Cy"] == "later"
    assert got["done"][BOB] == {"spare": 0.0, "redone": 0} and got["zz"] == {"a": 1} and got["format"] == 2
    assert set(chain.done_today()) == {HERO, BOB}                                  # (what isn't a mark is no mark)
    chain.clear()
    cleared = parsed(path)
    assert cleared["done"] == {} and cleared["zz"] == {"a": 1} and cleared["format"] == 2 and chain.done_today() == {}


def test_the_chains_marks_of_another_day_start_a_file_of_their_own() -> None:
    from unclefarmer.engine import chain
    path = os.path.join(paths.PROFILES, chain.DONE_FILE)
    put(path, {"day": "2020-01-01", "done": {HERO: {"spare": 1.0, "redone": 0}, "Cy": "later"}, "zz": 1})
    chain.mark(BOB, 5.0)
    assert set(parsed(path)) == {"day", "done"} and set(parsed(path)["done"]) == {BOB}


def test_marks_made_at_the_same_time_all_land_and_the_file_keeps_its_keys() -> None:
    import threading
    from unclefarmer import daily
    from unclefarmer.engine import chain
    path = os.path.join(paths.PROFILES, chain.DONE_FILE)
    put(path, {"day": daily.game_day(), "done": {}, "zz": [1]})
    names = ["Hero%d" % i for i in range(12)]
    gate = threading.Barrier(len(names))
    problems: list[BaseException] = []

    def work(name: str) -> None:
        try:
            gate.wait()
            chain.mark(name, 1.0)
        except BaseException as e:      # noqa: BLE001
            problems.append(e)
    threads = [threading.Thread(target=work, args=(n,)) for n in names]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert problems == [] and set(parsed(path)["done"]) == set(names) and parsed(path)["zz"] == [1]


# ---------------------------------------------------------------- the reply and goodbye lines
def texts(path: str) -> str:
    return raw(path).decode().replace("\r\n", "\n")


NOTES = "# my replies\nI'm away.\n\n# kind ones\nBack soon, {name}!\n  # (more later)\nBye\n"


def test_the_notes_of_a_list_of_lines_stay_when_the_window_saves_the_lines_it_shows() -> None:
    from unclefarmer import messages
    path = messages.REPLIES_FILE
    put(path, NOTES, indent=None)
    shown = messages.replies()
    assert shown == ["I'm away.", "Back soon, {name}!", "Bye"]
    messages.save_lines(path, shown)
    assert texts(path) == NOTES                                              # (nothing changed: not even a note)
    messages.save_lines(path, ["I'm away.", "Back soon, {name}!", "Bye", "New one"])
    assert texts(path) == NOTES + "New one\n"
    messages.save_lines(path, ["I'm away.", "Back soon, friend!", "Bye", "New one"])     # (the second is edited)
    assert texts(path) == NOTES.replace("{name}", "friend") + "New one\n"
    messages.save_lines(path, ["Back soon, friend!", "Bye", "New one"])      # (the first is gone: its note goes on the next)
    assert texts(path) == "# my replies\n\n# kind ones\nBack soon, friend!\n  # (more later)\nBye\nNew one\n"
    messages.save_lines(path, [])
    assert texts(path) == "# my replies\n\n# kind ones\n  # (more later)\n"


@pytest.mark.parametrize("bom, crlf", [(True, False), (False, True), (True, True)])
def test_a_list_of_lines_edited_in_notepad_is_written_clean_with_its_notes(bom: bool, crlf: bool) -> None:
    from unclefarmer import messages
    path = messages.REPLIES_FILE
    put(path, NOTES, bom=bom, crlf=crlf, indent=None)
    messages.save_lines(path, messages.replies())
    assert not raw(path).startswith(BOM) and texts(path) == NOTES
    first = raw(path)
    messages.save_lines(path, messages.replies())
    assert raw(path) == first                                                # (a fixed point)


def test_the_lines_with_no_notes_in_the_file_are_written_as_ever(tmp_path: Path) -> None:
    from unclefarmer import messages
    path = str(tmp_path / "goodbyes.txt")
    messages.save_lines(path, ["  Bye!  ", "", "See you", "   "])
    assert texts(path) == "Bye!\nSee you\n"
    put(path, "Old one\nOld two\n", indent=None)
    messages.save_lines(path, ["Old two", "New"])
    assert texts(path) == "Old two\nNew\n"


def test_a_list_of_lines_that_isnt_there_or_isnt_text_or_cant_be_read_is_still_written(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, said: list[tuple[str, str]]) -> None:
    from unclefarmer import messages
    path = str(tmp_path / "replies.txt")
    messages.save_lines(path, ["A"])                                         # (no file yet)
    assert texts(path) == "A\n"
    data = "# note\nA\n".encode("utf-16")
    with open(path, "wb") as f:
        f.write(data)
    messages.save_lines(path, ["A", "B"])                                    # (not text: a copy is kept, then it is written again)
    assert raw(path + ".corrupt") == data and texts(path) == "A\nB\n"
    put(path, NOTES, indent=None)
    with monkeypatch.context() as m:
        m.setattr(jsonio, "read_text", busy)
        messages.save_lines(path, ["A"])                                     # (no refusal: it is written from the lines given)
    assert texts(path) == "A\n"
    assert [level for level, line in said if "can't be read to keep its notes" in line] == ["WARNING"]


def test_a_line_of_the_list_with_an_unusual_line_end_is_one_line_here_as_it_is_when_the_bot_reads_it() -> None:
    from unclefarmer import messages
    path = messages.REPLIES_FILE
    put(path, "# n\nfirst\x0cstill first\nsecond\n", indent=None)
    assert messages.replies() == ["first\x0cstill first", "second"]
    messages.save_lines(path, messages.replies())
    assert texts(path) == "# n\nfirst\x0cstill first\nsecond\n"
