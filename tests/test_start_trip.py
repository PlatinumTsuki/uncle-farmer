# pyright: reportPrivateUsage=false, reportUnusedImport=false
"""No trip to town and back when a run starts where it farms.

  - "Skip this list when the run starts on its first farming map, or next to it" is ticked by
    default, and ticked once for profiles saved before (they all held the old default, unticked). A
    player who unticks it afterwards keeps it unticked. Next to it: a farming map one door away, not
    a town, where the list has its shops.
  - Updating shard prices in a Before or After farming list doesn't walk to the Shard Broker again
    while the prices are less than town.SHARD_PRICES_FRESH (8 hours) old: it was the job that sent a
    run started on its farming map to town and back. The Tools menu and a script still read them."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import Clock, as_bot

from test_shard_prices import data, market, update  # noqa: F401 (data: a fixture)
from test_triggers import FarmElsewhereRunner, FarmHereRunner, said, ticks, triggered
from unclefarmer import atlas, paths, settings
from unclefarmer.engine import town, triggers
from unclefarmer.engine.runner import Run
from unclefarmer.engine.script import Node

HOUR = 3600.0


# ---------------------------------------------------------------- the skip, ticked by default
def test_a_new_profile_skips_the_before_list_on_the_farm() -> None:
    assert settings.load_profile("Nobody Yet")["skip_before_on_farm"] is True


@pytest.mark.parametrize("saved", [False, None])
def test_an_older_profile_gets_the_skip_ticked_once(saved: bool | None) -> None:
    p: dict[str, Any] = {} if saved is None else {"skip_before_on_farm": saved}
    settings._upgrade(p)
    assert p["skip_before_on_farm"] is True and p["skip_before_ticked"] is True


def test_a_skip_unticked_after_the_upgrade_stays_unticked() -> None:
    p: dict[str, Any] = {"skip_before_on_farm": False, "skip_before_ticked": True}
    settings._upgrade(p)
    assert p["skip_before_on_farm"] is False


def test_a_run_on_its_farming_map_skips_the_list_without_any_setting(monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path: Path) -> None:
    profile = ticks(before=["update_shard_prices"])
    del profile["skip_before_on_farm"]                 # never saved: the default
    run, logs, jobs = triggered(monkeypatch, tmp_path, profile, runner=FarmHereRunner)
    run.run()
    assert jobs.ran == ["FARMING"]
    assert said(logs, "the Before farming list is skipped") == 1


# ---------------------------------------------------------------- the skip, one door from the farm
WASTELAND, CASTLE = 5381, 5382          # a field map, and the farm its door opens on


class Starting:
    """A bot standing somewhere when a run starts."""

    def __init__(self, mid: int, cell: tuple[float, float] = (200, 200), **options: Any) -> None:
        self.mid, self.cell, self.p = mid, cell, options
        self.lines: list[str] = []

    def map_id(self) -> int:
        return self.mid

    def me(self) -> dict[str, Any]:
        return {"x": self.cell[0], "y": self.cell[1]}

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)


def skips(bot: Starting, *farms: int | None) -> bool:
    nodes: list[Node] = []
    for line, mid in enumerate(farms, 1):
        node = Node("farm", line)
        if mid is not None:
            node.opts["map"] = mid
        nodes.append(node)
    script: Any = SimpleNamespace(main=nodes, subs={})
    return Run._on_the_farm(as_bot(bot), script)


def test_one_door_from_the_farm_the_before_list_is_skipped() -> None:
    bot = Starting(WASTELAND)
    assert skips(bot, CASTLE) is True
    assert bot.lines == ["right next to %s, where this run farms first - the Before farming list is skipped"
                         % atlas.label(CASTLE)]


def test_one_door_away_but_unticked_the_before_list_runs() -> None:
    bot = Starting(WASTELAND, skip_before_on_farm=False)
    assert skips(bot, CASTLE) is False and not bot.lines


def test_only_the_first_farm_counts_one_door_away() -> None:
    assert skips(Starting(WASTELAND), 5281, CASTLE) is False


def test_two_doors_from_the_farm_the_before_list_runs() -> None:
    beyond = next(e["dest"] for e in atlas.maps()[WASTELAND]["exits"] if e["dest"] != CASTLE)
    assert not atlas.leads_to(beyond, CASTLE)
    assert skips(Starting(beyond), CASTLE) is False


def test_in_a_town_beside_the_farm_the_before_list_runs() -> None:
    # the game's towns are zones of field maps: inside one the shops are right there, one door from
    # the farm or not; outside it, among the monsters, the list is a trip back
    seen = 0
    for mid in [m for m in atlas.maps() if atlas.kind(m) == "field"]:
        for farm in {e["dest"] for e in atlas.maps()[mid].get("exits", []) if e.get("dest") in atlas.farms()}:
            for x1, y1, x2, y2, *_kind in [r for r in atlas.safe_zone_rows(mid) if len(r) >= 5 and r[4] == "town"]:
                seen += 1
                assert skips(Starting(mid, ((x1 + x2) // 2, (y1 + y2) // 2)), farm) is False, (mid, farm)
    assert seen > 10


def test_in_the_town_of_the_farm_s_own_map_the_before_list_runs() -> None:
    # the nine cities stand on farming maps: a run farming that very map skipped the list among the shops
    mid = 1061
    x1, y1, x2, y2 = next(r[:4] for r in atlas.safe_zone_rows(mid) if len(r) >= 5 and r[4] == "town")
    town_square = ((x1 + x2) // 2, (y1 + y2) // 2)
    assert skips(Starting(mid, town_square), mid) is False
    assert skips(Starting(mid, town_square), None) is False              # a farm line without a map
    assert skips(Starting(mid, (x2 + 60, y2 + 60)), mid) is True


def test_a_spot_used_up_is_passed_over_for_the_next_one_next_door() -> None:
    used, second = Node("farm", 1), Node("farm", 2)
    used.opts.update(map=5281, until="done_with_it")
    second.opts["map"] = CASTLE

    def value(_until: Any, _line: int) -> bool:
        return True
    script: Any = SimpleNamespace(main=[used, second], subs={}, value=value)
    assert Run._on_the_farm(as_bot(Starting(WASTELAND)), script) is True


class NextDoorRunner(FarmElsewhereRunner):
    """A plan that farms the castle, one door from where the character stands."""
    node = Node("farm", 1)
    node.opts["map"] = CASTLE
    main = [node]


def standing(monkeypatch: pytest.MonkeyPatch, mid: int) -> None:
    from test_runner import FakeBot

    def map_id(_self: Any) -> int:
        return mid
    monkeypatch.setattr(FakeBot, "map_id", map_id)


@pytest.mark.parametrize(("row", "jobs_run"), [
    (None, ["FARMING"]),                                                    # skipped
    ({"before_done": True}, ["FARMING"]),                                   # done before the cut
    ({"before_places": {"lose_xp": {"left": 5}}}, ["sell_shards", "FARMING"]),      # cut in the middle of it
])
def test_a_whole_run_from_next_door(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, row: dict[str, Any] | None,
                                    jobs_run: list[str]) -> None:
    standing(monkeypatch, WASTELAND)
    profile = dict(ticks(before=["sell_shards"]), skip_before_on_farm=True)
    run, logs, jobs = triggered(monkeypatch, tmp_path, profile, runner=NextDoorRunner)
    run.resume_row = row
    run.run()
    assert jobs.ran == jobs_run
    assert said(logs, "the Before farming list is skipped") == (1 if row is None else 0)
    assert run.before_farming_done                   # settled: a run carried on from this one leaves it too


@pytest.mark.parametrize("own_lists", [False, True])
def test_no_word_of_a_skip_when_there_is_nothing_to_skip(monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
                                                         own_lists: bool) -> None:
    # an empty list, or `triggers off`: a script with the list's steps written into it
    standing(monkeypatch, WASTELAND)
    monkeypatch.setattr(NextDoorRunner, "own_lists", own_lists, raising=False)
    profile = dict(ticks(before=["sell_shards"] if own_lists else []), skip_before_on_farm=True)
    run, logs, jobs = triggered(monkeypatch, tmp_path, profile, runner=NextDoorRunner)
    run.run()
    assert jobs.ran == ["FARMING"] and said(logs, "is skipped") == 0


def test_out_of_the_town_of_the_same_map_the_before_list_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    def one_village(_mid: int) -> list[list[Any]]:
        return [[10, 10, 30, 30, "town", "Village"]]

    monkeypatch.setattr(atlas, "safe_zone_rows", one_village)
    assert skips(Starting(WASTELAND, (20, 20)), CASTLE) is False
    assert skips(Starting(WASTELAND, (60, 60)), CASTLE) is True


def test_inside_a_house_beside_the_farm_the_before_list_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    def a_house(_mid: int) -> str:
        return "instance"

    monkeypatch.setattr(atlas, "kind", a_house)
    assert skips(Starting(WASTELAND), CASTLE) is False


def test_a_map_the_atlas_does_not_know_leads_nowhere() -> None:
    assert atlas.leads_to(999999, CASTLE) is False
    assert skips(Starting(999999), CASTLE) is False


# ---------------------------------------------------------------- shard prices: once in 8 hours
class Stage:
    def __init__(self) -> None:
        self.clock = Clock()
        self.lines: list[str] = []

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)


def shards_sig() -> str:
    """The fingerprint the note is to carry: SHA-256 of data/shards.json."""
    with open(os.path.join(paths.DATA, "shards.json"), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_at(at: float, sig: str | None | bool = True) -> None:
    """The note of a reading at that time, for the data/shards.json there is now (sig True), another
    one (a text) or one from a version that didn't say (False)."""
    note: dict[str, Any] = {"at": at}
    if sig is not False:
        note["sig"] = shards_sig() if sig is True else sig
    with open(os.path.join(paths.PROFILES, town.SHARD_PRICES_READ), "w", encoding="utf-8") as f:
        json.dump(note, f)


def test_prices_read_minutes_ago_are_not_read_again_by_a_list() -> None:
    b = Stage()
    read_at(b.clock.time() - 20 * 60)
    assert triggers._prices_fresh(as_bot(b), "update_shard_prices", b.log) is True
    assert any("read 20 min ago - not going to the Shard Broker" in line for line in b.lines)


@pytest.mark.parametrize("age", [8 * HOUR, 9 * HOUR])
def test_prices_8_hours_old_are_read_again(age: float) -> None:
    b = Stage()
    read_at(b.clock.time() - age)
    assert triggers._prices_fresh(as_bot(b), "update_shard_prices", b.log) is False


def test_prices_never_read_or_from_the_future_are_read() -> None:
    b = Stage()
    assert triggers._prices_fresh(as_bot(b), "update_shard_prices", b.log) is False
    read_at(b.clock.time() + HOUR)                    # a clock set back since
    assert triggers._prices_fresh(as_bot(b), "update_shard_prices", b.log) is False
    with open(os.path.join(paths.PROFILES, town.SHARD_PRICES_READ), "w", encoding="utf-8") as f:
        f.write("not json")
    assert town.shard_prices_age(as_bot(b)) is None


@pytest.mark.usefixtures("data")
def test_prices_read_before_an_update_put_its_own_prices_back_are_read_again() -> None:
    shards = Path(paths.DATA) / "shards.json"
    b = Stage()
    read_at(b.clock.time() - 20 * 60)
    assert triggers._prices_fresh(as_bot(b), "update_shard_prices", b.log) is True
    shards.write_text(shards.read_text(encoding="utf-8").replace('"price"', '"price" ', 1), encoding="utf-8")   # the release's file
    assert town.shard_prices_age(as_bot(b)) is None
    assert triggers._prices_fresh(as_bot(b), "update_shard_prices", b.log) is False


@pytest.mark.usefixtures("data")
def test_a_note_from_a_version_that_did_not_say_which_file_it_was_for_is_read_again() -> None:
    b = Stage()
    read_at(b.clock.time() - 20 * 60, sig=False)
    assert town.shard_prices_age(as_bot(b)) is None
    read_at(b.clock.time() - 20 * 60, sig="not a fingerprint of this file")
    assert town.shard_prices_age(as_bot(b)) is None
    read_at(b.clock.time() - 20 * 60, sig=None)               # (a number where the text should be)
    assert town.shard_prices_age(as_bot(b)) is None


@pytest.mark.usefixtures("data")
def test_prices_with_no_price_file_to_compare_are_read_again() -> None:
    b = Stage()
    read_at(b.clock.time() - 20 * 60)
    (Path(paths.DATA) / "shards.json").unlink()
    assert town.shard_prices_age(as_bot(b)) is None


def test_other_jobs_are_never_held_back() -> None:
    b = Stage()
    read_at(b.clock.time())
    assert triggers._prices_fresh(as_bot(b), "sell_shards", b.log) is False


def test_a_list_leaves_fresh_prices_and_goes_on(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    run, logs, jobs = triggered(monkeypatch, tmp_path, ticks(before=["update_shard_prices", "sell_shards"]))
    read_at(town.clock_for(None).time() - HOUR)
    run.run()
    assert jobs.ran == ["sell_shards", "FARMING"]
    assert said(logs, "not going to the Shard Broker") == 1
    assert said(logs, "before farming: done selling shards, updating shard prices") == 1


@pytest.mark.usefixtures("data")
def test_reading_the_market_notes_the_time() -> None:
    update(market([("Level 1 Ruby Shard", 2550, 2550)]))
    age = town.shard_prices_age(as_bot(object()))   # no clock: the system one, as update()
    assert age is not None and age < 60


@pytest.mark.usefixtures("data")
def test_the_note_is_saved_whole_and_names_the_file_it_is_for() -> None:
    update(market([("Level 1 Ruby Shard", 2550, 2550)]))
    with open(os.path.join(paths.PROFILES, town.SHARD_PRICES_READ), encoding="utf-8") as f:
        note = json.load(f)
    assert set(note) == {"at", "sig"} and note["sig"] == shards_sig()


@pytest.mark.usefixtures("data")
def test_a_market_that_shows_no_price_notes_nothing() -> None:
    update(market([]))
    assert town.shard_prices_age(as_bot(object())) is None
