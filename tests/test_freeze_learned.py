# pyright: reportPrivateUsage=false
# White-box tests: they reach the modules' own file paths and caches (leading-underscore names).
"""The freeze of the files the bot keeps for itself in the profiles folder and beside it: what it
learned (profiles/_learned_*.json), the construction scan, the gangs and restarts it noted, the purchases and
chores of the day, the keyboard profiles, the lists of replies - each read and written the ways a player's file
comes: with a byte order mark and Windows line ends, with an entry this version never wrote, with a format
newer than this version knows.

For each: a note added to a file that is there leaves every entry in it as it was (an entry this version didn't
write too), the file is read with a byte order mark and written without one, and a file of a newer format is never
written over. The profiles, plans, schedules and the rest are in test_freeze_files.py."""

from __future__ import annotations

import datetime as dt
import os
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

import pytest

from freeze_support import BOM, differences, parsed, put, raw
from test_learned_files import KINDS as LEARNED_KINDS
from unclefarmer import dungeons, learnids, messages, paths, playernames, settings
from unclefarmer.engine import (
    bagrules, buycollection, chores, constructionscan, craftgear, crafting, keyboard, npccheck, restarts, xploss)


class Kind(NamedTuple):
    file: str
    add: Callable[[int], None]          # learns the n-th thing
    key: Callable[[int], str]           # the entry it leaves in the file


@pytest.fixture(autouse=True)
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The files whose paths the modules fixed when they were imported are pointed into this test's folder."""
    monkeypatch.setattr(dungeons, "LEARNED", str(tmp_path / "_learned_entrances.json"))
    monkeypatch.setattr(dungeons, "_last_learned", {}, raising=False)
    monkeypatch.setattr(bagrules, "WEIGHTS", str(tmp_path / "_learned_weights.json"))
    monkeypatch.setattr(bagrules, "_last_weights", {}, raising=False)
    monkeypatch.setattr(craftgear, "LEARNED", str(tmp_path / "_learned_craft_recipes.json"))
    return tmp_path


DAY = "2026-12-22"


@pytest.fixture
def today(monkeypatch: pytest.MonkeyPatch) -> str:
    """The day the player names are noted on, fixed: a test that ran across midnight would see two."""
    monkeypatch.setattr(playernames, "datetime", SimpleNamespace(date=SimpleNamespace(today=lambda: dt.date.fromisoformat(DAY))))
    return DAY


def _recipe(n: int) -> craftgear.Recipe:
    return craftgear.Recipe(level=10 + n, cls="Hunter", piece="Bow %d" % n, quality="Fine", needs={"Wood": 2}, id=1000 + n * 10)


def _entrance(n: int) -> None:
    dungeons.learn({"name": "Cave %d" % n, "map": 100 + n}, "Circle %d" % n, n, n)


def _weight(n: int) -> None:
    bagrules.learn_weight("Item %d" % n, 10.0, 10.0 - n, 1)


def _server_restart(n: int) -> None:
    restarts.keep("S%d" % n, n, {n: 1_800_000_000.0 + n}, set(), 1_800_000_000.0)


def _entrance_key(n: int) -> str:
    return "cave %d|%d" % (n, 100 + n)


def _weight_key(n: int) -> str:
    return "item %d" % n


def _server_key(n: int) -> str:
    return "S%d" % n


KINDS: dict[str, Kind] = {
    **{name: Kind(k.file, k.add, k.key) for name, k in LEARNED_KINDS.items()},
    "entrances": Kind("_learned_entrances.json", _entrance, _entrance_key),
    "weights": Kind("_learned_weights.json", _weight, _weight_key),
    "server restarts": Kind(restarts.FILE, _server_restart, _server_key),
}
# these files are the fixed paths above (the modules' own constants): their kinds find them there
FIXED = {"_learned_entrances.json", "_learned_weights.json"}


def where(kind: Kind, folder: Path) -> str:
    return str(folder / kind.file) if kind.file in FIXED else os.path.join(paths.PROFILES, kind.file)


@pytest.mark.parametrize("name", KINDS)
def test_a_note_added_to_a_file_leaves_every_entry_in_it_as_it_was(name: str, folders: Path) -> None:
    kind, path = KINDS[name], where(KINDS[name], folders)
    kind.add(1)
    seeded = parsed(path)
    seeded["zz-newer|entry"] = {"written": "by a newer version", "numbers": [1, 2, 3]}     # not ours
    put(path, seeded, bom=True, crlf=True)
    kind.add(2)
    after = parsed(path)
    assert differences(seeded, after) == []                    # nothing that was there is changed or gone
    assert kind.key(2) in after and kind.key(1) in after
    assert not raw(path).startswith(BOM)                       # read with the mark, written without
    assert not os.path.exists(path + ".corrupt")


@pytest.mark.parametrize("name", KINDS)
def test_the_same_note_twice_leaves_the_file_as_it_is(name: str, folders: Path) -> None:
    kind, path = KINDS[name], where(KINDS[name], folders)
    kind.add(1)
    kind.add(2)
    once = parsed(path)
    kind.add(2)
    assert differences(once, parsed(path)) == []


# ---------------------------------------------------------------- the files that keep a format number
def test_a_newer_format_of_the_player_names_is_never_written_over(folders: Path) -> None:
    store = playernames.Store()
    path = store.path()
    newer = {"format": playernames.FORMAT + 1, "servers": {"S1": {"7": ["Hero", "2026-12-01"]}}, "zz": 1}
    data = put(path, newer)
    store.note("S1", [(8, "Bob")])
    store.saved_at = 0.0
    store.save()
    assert raw(path) == data


def test_the_player_names_keep_every_name_and_read_a_file_with_a_mark(folders: Path, today: str) -> None:
    store = playernames.Store()
    put(store.path(), {"format": playernames.FORMAT, "about": "x", "servers": {
        "S1": {"7": ["Hero", "2026-12-01"], "9": ["Ann", "2026-12-02"]}, "S2": {"7": ["Cy", "2026-12-03"]}}},
        bom=True, crlf=True)
    store.note("S1", [(8, "Bob")])
    store.save()
    after = parsed(store.path())
    assert after["servers"]["S1"] == {"7": ["Hero", "2026-12-01"], "9": ["Ann", "2026-12-02"],
                                      "8": ["Bob", today]}
    assert after["servers"]["S2"] == {"7": ["Cy", "2026-12-03"]}
    assert not raw(store.path()).startswith(BOM) and not os.path.exists(store.path() + ".corrupt")


@pytest.mark.parametrize("odd_text", ["[1, 2]", '{"someone": "else\'s file"}', '"text"'])
def test_a_player_names_file_of_another_shape_is_kept_aside_and_begun_again(folders: Path, odd_text: str, today: str) -> None:
    """A file that is JSON but not our table is never written over without a copy of it (a list, an object with
    no servers in it): the same rule as for a file that isn't JSON at all."""
    store = playernames.Store()
    odd = put(store.path(), odd_text, indent=None)
    store.note("S1", [(8, "Bob")])
    store.save()
    assert raw(store.path() + ".corrupt") == odd
    assert parsed(store.path())["servers"] == {"S1": {"8": ["Bob", today]}}


def test_a_newer_format_of_the_npc_checks_is_never_written_over(folders: Path) -> None:
    store = npccheck.Store()
    data = put(store.path(), {"format": npccheck.FORMAT + 1, "npcs": {"a": {"talks": 1}}})
    store.add("b", {"talks": 1})
    store.save()
    assert raw(store.path()) == data


def test_the_npc_checks_keep_every_npc_and_read_a_file_with_a_mark(folders: Path) -> None:
    store = npccheck.Store()
    older = {"format": npccheck.FORMAT, "about": "x", "updated": "2026-12-01",
             "npcs": {"1|bob": {"talks": 2, "first": "2026-11-01", "cells": {"3,4": 2}, "zz": "kept"}}}
    put(store.path(), older, bom=True, crlf=True)
    store.add("2|ann", {"talks": 1, "first": "2026-12-22"})
    store.save()
    after = parsed(store.path())
    assert differences(older["npcs"], after["npcs"]) == []
    assert after["npcs"]["2|ann"]["talks"] == 1
    assert not raw(store.path()).startswith(BOM)


def test_a_newer_format_of_the_learned_numbers_is_never_written_over(folders: Path) -> None:
    path = learnids.path()
    data = put(path, {"format": learnids.FORMAT + 1, "items": {"5": {"names": {"english": {"Wolf Fur": 1}}}}})
    learnids._notes.new["items"]["6"] = {"names": {"english": {"Boar Tusk": 1}}}
    learnids._notes.dirty = True
    learnids.save()
    assert raw(path) == data


def test_the_learned_numbers_keep_every_number_and_read_a_file_with_a_mark(folders: Path) -> None:
    path = learnids.path()
    older = learnids._empty()
    older["items"] = {"5": {"names": {"english": {"Wolf Fur": 3}}, "price": 40}}
    older["monsters"] = {"9": {"names": {"english": {"Wolf": 1}}, "maxhp": 500, "maps": [1503]}}
    put(path, older, bom=True, crlf=True)
    learnids._notes.new["items"]["6"] = {"names": {"english": {"Boar Tusk": 1}}}
    learnids._notes.new["monsters"]["9"] = {"names": {"english": {"Wolf": 2}}, "maxhp": 700, "maps": [1503, 1504]}
    learnids._notes.dirty = True
    learnids.save()
    after = parsed(path)
    assert after["items"]["5"] == older["items"]["5"] and after["items"]["6"]["names"] == {"english": {"Boar Tusk": 1}}
    assert after["monsters"]["9"] == {"names": {"english": {"Wolf": 3}}, "maxhp": 700, "maps": [1503, 1504]}
    assert not raw(path).startswith(BOM) and not os.path.exists(path + ".corrupt")


# ---------------------------------------------------------------- the learned craft recipes
def test_a_learned_recipe_leaves_the_others_and_the_file_s_own_keys(folders: Path) -> None:
    path = craftgear.LEARNED
    craftgear.learn(_recipe(1))
    seeded = parsed(path)
    seeded["zz_newer"] = {"a": 1}
    put(path, seeded, bom=True, crlf=True)
    craftgear.learn(_recipe(2))
    after = parsed(path)
    assert after["zz_newer"] == {"a": 1}
    assert [r["id"] for r in after["recipes"]] == [1010, 1020]
    assert differences(seeded["recipes"], after["recipes"][:1]) == []
    assert not raw(path).startswith(BOM) and not os.path.exists(path + ".corrupt")
    assert craftgear.learn(_recipe(2)) is None and parsed(path) == after                  # known: no write


# ---------------------------------------------------------------- landings
def test_the_learned_landings_are_read_with_a_mark_and_what_is_not_a_landing_is_left_out() -> None:
    from unclefarmer import travel
    path = os.path.join(paths.PROFILES, travel.LANDINGS_FILE)
    put(path, {"5361|7": [10, 12], "5361|8": [3.0, 4.5], "zz-newer": {"a": 1}, "1|x": [1, 2], "2|3": [1]},
        bom=True, crlf=True)
    assert travel._read_landings(path) == {(5361, 7): (10, 12), (5361, 8): (3, 4)}


# ---------------------------------------------------------------- the construction scan
def test_the_construction_scan_is_read_whole_with_a_mark_and_with_the_keys_it_has() -> None:
    report = {"rows": [["highland 1 wall", 80.0], ["camp 2", 100.0]], "by": "Hero", "by_key": "Hero\x1fS1\x1f7",
              "at": "2026-12-20 10:00", "zz_newer": [1]}
    put(os.path.join(paths.PROFILES, constructionscan.FILE), report, bom=True, crlf=True)
    got = constructionscan.load()
    assert got is not None and got == report and constructionscan.written_by(got, "Hero\x1fS1\x1f7")


def test_a_construction_scan_without_rows_is_no_report() -> None:
    put(os.path.join(paths.PROFILES, constructionscan.FILE), {"by": "Hero"})
    assert constructionscan.load() is None


# ---------------------------------------------------------------- the gangs, the purchases, the chores
def test_an_own_gang_is_added_next_to_the_others_and_read_with_a_mark(monkeypatch: pytest.MonkeyPatch) -> None:
    path = os.path.join(paths.PROFILES, crafting.OWN_GANGS)
    put(path, {"Ann\x1fS1\x1f9": "Olympus", "zz-newer": 3}, bom=True, crlf=True)
    bot: Any = SimpleNamespace(profile_key="Hero\x1fS1\x1f7")

    def standing_in_a_base(_b: object) -> str:
        return "Disorder"
    monkeypatch.setattr(crafting, "base_gang", standing_in_a_base)
    crafting.note_own(bot)
    after = parsed(path)
    assert after == {"Ann\x1fS1\x1f9": "Olympus", "zz-newer": 3, "Hero\x1fS1\x1f7": "Disorder"}
    assert crafting.own_gang(bot) == "Disorder" and not raw(path).startswith(BOM)


def test_the_purchases_of_the_day_are_read_with_a_mark_and_other_characters_are_kept() -> None:
    from unclefarmer import daily
    path = os.path.join(paths.PROFILES, buycollection.BOUGHT_FILE)
    put(path, {"day": daily.game_day(), "bought": {"Ann": 3}}, bom=True, crlf=True)
    assert buycollection.bought_today("Ann") == 3
    buycollection.set_bought_today("Hero", 5)
    assert parsed(path) == {"day": daily.game_day(), "bought": {"Ann": 3, "Hero": 5}}


def test_the_purchases_of_another_day_start_again() -> None:
    path = os.path.join(paths.PROFILES, buycollection.BOUGHT_FILE)
    put(path, {"day": "2020-01-01", "bought": {"Ann": 3}})
    assert buycollection.bought_today("Ann") == 0
    buycollection.set_bought_today("Hero", 5)
    assert parsed(path)["bought"] == {"Hero": 5}


def test_the_chores_done_today_are_read_with_a_mark_and_each_chore_is_kept() -> None:
    from unclefarmer import daily
    ledger = chores._ledger("Hero")
    put(ledger, {"day": daily.game_day(), "done": {"donation": {"at": "2026-12-22 03:00:00", "note": "ok"}}},
        bom=True, crlf=True)
    assert "donation" in chores.done_today("Hero")
    chores.mark("Hero", "pet_rebirth", "done")
    after = parsed(ledger)
    assert set(after["done"]) == {"donation", "pet_rebirth"} and after["done"]["donation"]["note"] == "ok"
    assert not raw(ledger).startswith(BOM)


def test_the_chores_of_another_day_are_forgotten_and_the_file_starts_the_new_day() -> None:
    ledger = chores._ledger("Hero")
    put(ledger, {"day": "2020-01-01", "done": {"donation": {"at": "x", "note": "old"}}})
    assert chores.done_today("Hero") == {}
    chores.mark("Hero", "pet_rebirth", "done")
    assert set(parsed(ledger)["done"]) == {"pet_rebirth"}


def test_the_xp_loser_guards_and_level_tops_keep_what_a_newer_version_wrote(folders: Path) -> None:
    path = os.path.join(paths.PROFILES, xploss.LEVEL_TOPS)
    put(path, {"Hero|5": {"top": 5, "zz": 1}}, bom=True)
    xploss._save_top("Bob|6", {"top": 6})
    assert parsed(path) == {"Hero|5": {"top": 5, "zz": 1}, "Bob|6": {"top": 6}}


# ---------------------------------------------------------------- the keyboard profiles
LAYOUT: dict[str, Any] = {"skills": {"1": "a"}, "profession": {}, "items": {}, "phrases": {}, "prepare": {}}


def test_the_shared_keyboard_profiles_are_read_with_a_mark_and_saved_beside_the_others() -> None:
    path = os.path.join(paths.PROFILES, keyboard.SHARED_FILE)
    put(path, {"class": {"Hunter": {"Mounts": LAYOUT}}, "all": {"Base": LAYOUT}}, bom=True, crlf=True)
    p = settings.load_profile("Hero")
    assert keyboard.held(p, "Base") and keyboard.shared_readable()
    keyboard.store("Hero", "all", "Extra", LAYOUT)
    after = parsed(path)
    assert set(after["all"]) == {"Base", "Extra"} and after["class"] == {"Hunter": {"Mounts": LAYOUT}}
    assert not raw(path).startswith(BOM)


def test_a_character_s_own_keyboard_profiles_stay_in_its_profile_with_everything_else() -> None:
    keyboard.store("Hero", "character", "Mine", LAYOUT)
    own = parsed(settings.profile_path("Hero"))
    assert own["keyboard_profiles"] == {"Mine": LAYOUT}
    keyboard.store("Hero", "character", "Other", LAYOUT)
    keyboard.store("Hero", "character", "Mine", None)                   # deleted: only that one goes
    assert parsed(settings.profile_path("Hero"))["keyboard_profiles"] == {"Other": LAYOUT}
    assert parsed(settings.profile_path("Hero"))["attack_keys"] == settings.PROFILE_DEFAULTS["attack_keys"]


# ---------------------------------------------------------------- the replies
def test_the_lists_of_replies_are_plain_lines_and_a_mark_is_no_part_of_the_first(tmp_path: Path) -> None:
    path = messages.REPLIES_FILE
    put(path, "# my replies\r\nI'm away.\r\n\r\nBack soon, {name}!\r\n", bom=True, indent=None)
    assert messages.replies() == ["I'm away.", "Back soon, {name}!"]
    messages.save_lines(path, messages.replies())
    assert not raw(path).startswith(BOM)
    assert messages.replies() == ["I'm away.", "Back soon, {name}!"]
    # the player's own notes stay where they were (the window lists the replies only)
    assert raw(path).decode().replace("\r\n", "\n") == "# my replies\nI'm away.\n\nBack soon, {name}!\n"


def test_the_lists_of_replies_start_from_the_defaults_when_there_is_no_file() -> None:
    assert not os.path.exists(messages.GOODBYES_FILE)
    assert messages.goodbyes() == [line.strip() for line in messages.DEFAULT_GOODBYES.splitlines()
                                   if line.strip() and not line.lstrip().startswith("#")]
    assert os.path.exists(messages.GOODBYES_FILE)


# ---------------------------------------------------------------- the market's files
def test_the_market_list_of_a_server_comes_back_the_same_and_reads_with_a_mark() -> None:
    from unclefarmer.engine import market
    rows = [market.ListRow(cat=3, name="Wolf Fur", quality="fine", lots=4, qty=30, cheapest=10, usual=12, opening=1,
                           sellers=2, before=11), market.ListRow(cat=3, name="Boar Tusk")]
    market.save_list("S1", rows, 99, True)
    path = market.list_path("S1")
    saved = parsed(path)
    put(path, saved, bom=True, crlf=True)
    got, head = market.load_list("S1")
    assert got == rows and head["lots"] == 99 and head["sellers_counted"] is True and head["server"] == "S1"
    market.save_list("S1", got, head["lots"], head["sellers_counted"])
    again = parsed(path)
    assert {k: v for k, v in again.items() if k != "made"} == {k: v for k, v in saved.items() if k != "made"}
    assert not raw(path).startswith(BOM)


def test_the_market_seller_cache_keeps_every_seller_and_reads_with_a_mark() -> None:
    from unclefarmer.engine import market
    cache = market.SellerCache("S1")
    cache.put(11, 5)
    cache.put(12, 6)
    cache.save()
    put(cache.path, {"11": 5, "12": 6, "zz": "not a lot", "13": "x"}, bom=True, indent=None)
    again = market.SellerCache("S1")
    assert again.of == {11: 5, 12: 6}
    again.put(14, 7)
    again.save()
    assert parsed(cache.path) == {"11": 5, "12": 6, "14": 7}               # what isn't a lot -> seller isn't kept


def test_my_market_list_and_my_sellers_keep_what_is_in_them_and_what_this_version_cant_use() -> None:
    """saved.json is read as its items and its sellers (an entry that isn't one is left out of what the window holds)
    and written with everything the file has beside them: a key of a newer version, a key inside an entry, an entry
    this version can't use - the same bytes again when it is saved twice."""
    from unclefarmer.engine import market
    from unclefarmer.gui import market as gui_market
    mine = {"items": [{"name": "Wolf Fur", "max": 15, "zz_inside": 1}, {"nameless": 1}],
            "sellers": [{"id": 77, "name": "Bob"}, {"name": "no id"}], "zz_newer": [1]}
    path = os.path.join(paths.MARKET, market.SAVED_FILE)
    put(path, mine, bom=True, crlf=True)
    saved = gui_market.load_saved()
    assert saved == {"items": [{"name": "Wolf Fur", "max": 15, "zz_inside": 1}], "sellers": [{"id": 77, "name": "Bob"}]}
    market.save_saved(saved)
    assert parsed(path) == mine and not raw(path).startswith(BOM)
    first = raw(path)
    market.save_saved(gui_market.load_saved())
    assert raw(path) == first


def test_an_older_list_without_sellers_gains_them_and_loses_nothing() -> None:
    from unclefarmer.engine import market
    from unclefarmer.gui import market as gui_market
    path = os.path.join(paths.MARKET, market.SAVED_FILE)
    put(path, {"items": [{"name": "Wolf Fur"}]})
    market.save_saved(gui_market.load_saved())
    assert parsed(path) == {"items": [{"name": "Wolf Fur"}], "sellers": []}


# ---------------------------------------------------------------- the chat filters, in settings.json
def test_the_chat_filters_come_back_the_same_through_the_settings() -> None:
    from unclefarmer import chat_filters
    rows = [{"id": "a" * 32, "mode": "contains", "text": "buy", "enabled": True, "case_sensitive": False},
            {"id": "b" * 32, "mode": "wildcard", "text": "WTS *", "enabled": False, "case_sensitive": True}]
    put(paths.SETTINGS, {"chat_filters": rows, "zz_newer": 1}, bom=True)
    rules = chat_filters.load(settings.load_app())
    assert chat_filters.dump(rules) == rows
    settings.update_app({"chat_filters": chat_filters.dump(rules)})
    after = parsed(paths.SETTINGS)
    assert after["chat_filters"] == rows and after["zz_newer"] == 1


def test_a_chat_filter_that_cant_be_used_is_not_read_and_stays_in_the_list_when_the_filters_are_saved() -> None:
    """A filter row that isn't one (no mode, a mode this version has no word for) is not read - there are no rules
    of it - and dump() writes the rules; the list the chat window saves (dump_over) keeps those rows where they were."""
    from unclefarmer import chat_filters
    rows = [{"id": "a" * 32, "mode": "contains", "text": "buy", "enabled": True, "case_sensitive": True, "zz": 1},
            {"id": "c" * 32, "mode": "regex-from-a-newer-version", "text": "x"}, {"mode": 5}]
    put(paths.SETTINGS, {"chat_filters": rows})
    rules = chat_filters.load(settings.load_app())
    assert len(rules) == 1 and chat_filters.dump(rules) == rows[:1]
    assert chat_filters.dump_over(rules, settings.load_app()["chat_filters"]) == rows


def test_a_chat_filter_list_with_an_entry_that_is_no_object_goes_back_to_empty_with_a_copy_kept() -> None:
    """PINNED AS IT IS (settings._load): one entry of the wrong type puts the whole list back to its default - the
    settings' rule is "the values that do not fit go back, a copy of the file is kept aside" - so the filters are
    in the .corrupt copy and the rest of settings.json is untouched."""
    original = put(paths.SETTINGS, {"language": "fr", "chat_filters": [{"id": "a" * 32, "mode": "contains",
                                                                           "text": "buy"}, "not a filter"]})
    loaded = settings.load_app()
    assert loaded["chat_filters"] == [] and loaded["language"] == "fr"
    assert raw(paths.SETTINGS + ".corrupt") == original


# ---------------------------------------------------------------- the sound silencer and the chat, in settings.json
def test_the_sound_silencer_s_list_is_saved_into_settings_and_nothing_else_in_them_changes() -> None:
    from unclefarmer import silencer
    from unclefarmer.link import JsonLink
    before = {"language": "fr", "pm_trusted": ["Bob"], "zz_newer": {"a": 1}, "chat_filters": [{"name": "Trade"}]}
    put(paths.SETTINGS, before)

    class Link(JsonLink):
        def json(self, line: str) -> Any:
            return {"hooked": True, "reason": "", "muted": [12677]}

        def send(self, line: str) -> str:
            return "ok"
    rows = [{"id": 12677, "name": "Ignition", "muted": True}, {"id": 12678, "name": "Hit", "muted": False}]
    try:
        silencer.save(rows, Link(), pid=None)
    except Exception:                         # (applying it to the pretend game is not what is looked at here)
        pass
    after = parsed(paths.SETTINGS)
    assert after[silencer.KEY] == rows and differences(before, after) == []
    assert silencer.load() == rows
