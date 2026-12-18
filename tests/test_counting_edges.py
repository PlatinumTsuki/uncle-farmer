# pyright: reportPrivateUsage=false
"""Edges of the results' counting: which map a reading's gains go to, a run saved once, what a window
adds to the saved runs, odd records, and the kills read on the way into a pause."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest
from conftest import Clock, as_parts
from test_stats import FakeBot

from unclefarmer import stats
from unclefarmer.engine.botparts.reading import ReadingMixin
from unclefarmer.engine.botparts.travel import TravelMixin

FARM, AWAY, TOWN = 5281, 7000, 1001


@pytest.fixture(autouse=True)
def results_here(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(stats, "RESULTS", str(tmp_path / "results"))
    return tmp_path / "results"


class Game(FakeBot):
    """A bot that counts kills when asked (count_kills), like the real one, from a list to deliver."""

    def __init__(self, mid: int = FARM) -> None:
        super().__init__(rows=[{"name": "Arnebia", "count": 0}], me={}, mid=mid)
        self.coming = 0
        self.asked = 0

    def count_kills(self, snap: dict[str, Any] | None = None) -> list[int]:
        self.asked += 1
        self.kills += self.coming
        self.coming = 0
        return []


def farm_tally(clock: Clock, game: Game) -> stats.Tally:
    t = stats.Tally("Hero", "Wolves", clock=clock)
    t.update(as_parts(game), force=True)
    t.on_map(FARM)
    return t


def by_map(t: stats.Tally) -> dict[str, dict[str, Any]]:
    return t.result()["by_map"]


# ---------------------------------------------------------------- which map a reading counts for
def test_a_trip_leaving_counts_what_the_map_made_first(clock: Clock) -> None:
    g = Game()
    t = farm_tally(clock, g)
    clock.advance(15)
    g.coming = 12                                   # kills made since the last reading
    g.rows = [{"name": "Arnebia", "count": 300}]

    class Walker(Game):
        tally = t
        p: dict[str, Any] = {}

        def _travel(self, *a: Any) -> None:
            self.mid = TOWN                         # the trip: in town

    walker = Walker()
    walker.coming = g.coming
    walker.rows = g.rows
    TravelMixin.travel(walker, TOWN)  # type: ignore[arg-type]
    clock.advance(5)
    t.update(as_parts(walker), force=True)          # the first reading in town
    r = t.result()
    assert r["kills"] == 12 and r["arnebia"] == 300
    assert by_map(t)[str(FARM)]["kills"] == 12 and by_map(t)[str(FARM)]["arnebia"] == 300


def test_the_wait_on_another_map_keeps_its_own_kills(clock: Clock) -> None:
    g = Game()
    t = farm_tally(clock, g)
    t.on_map(AWAY)                                  # farm_away: the farm of the wait
    g.mid = AWAY
    clock.advance(30)
    g.coming = 5
    t.settle(as_parts(g), quiet=True)               # farm_away's end, then home again
    t.on_map(FARM)
    g.mid = FARM
    clock.advance(1)
    t.update(as_parts(g), force=True)
    maps = by_map(t)
    assert maps[str(AWAY)]["kills"] == 5 and maps.get(str(FARM), {}).get("kills", 0) == 0


def test_a_death_read_in_town_is_the_farmed_maps(clock: Clock) -> None:
    g = Game()
    t = farm_tally(clock, g)
    clock.advance(30)
    t.update(as_parts(g), force=True)               # a reading on the farm: its time counts
    clock.advance(30)
    g.deaths = 1
    g.mid = TOWN                                    # the respawn: the next reading is made in town
    t.update(as_parts(g), force=True)
    assert t.result()["deaths"] == 1 and by_map(t)[str(FARM)]["deaths"] == 1
    clock.advance(30)
    g.deaths = 2                                    # a later one in town is no farm's
    t.update(as_parts(g), force=True)
    assert t.result()["deaths"] == 2 and by_map(t)[str(FARM)]["deaths"] == 1


def test_nothing_made_on_a_trip_goes_to_the_map(clock: Clock) -> None:
    g = Game()
    t = farm_tally(clock, g)
    clock.advance(30)
    t.update(as_parts(g), force=True)
    t.leave_map(FARM)
    g.mid = TOWN
    g.rows = [{"name": "Arnebia", "count": 50}]
    clock.advance(30)
    t.update(as_parts(g), force=True)
    assert t.result()["arnebia"] == 50 and by_map(t)[str(FARM)]["arnebia"] == 0


def test_settle_reads_the_kills_first_and_a_quiet_one_never_raises(clock: Clock) -> None:
    g = Game()
    t = farm_tally(clock, g)
    g.coming = 3
    t.settle(as_parts(g))
    assert g.asked == 1 and t.result()["kills"] == 3

    class Gone(Game):
        def bag_rows(self) -> list[dict[str, Any]]:
            raise OSError("the game closed")

    gone = Gone()
    gone.__dict__["_once"] = "pause"
    t.settle(as_parts(gone), quiet=True)
    assert gone.__dict__["_once"] == "pause"        # put back as it was
    gone.coming = 1

    class Lost(Game):
        def count_kills(self, snap: dict[str, Any] | None = None) -> list[int]:
            raise OSError("closed")

    with pytest.raises(OSError):
        t.settle(as_parts(Lost()))


# ---------------------------------------------------------------- saved once, counted once
def test_two_saves_at_once_write_one_run(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game()
    t = farm_tally(clock, g)
    g.coming = 4
    t.update(as_parts(g), force=True)
    g.count_kills()
    clock.advance(600)
    t.finish()
    slow = threading.Event()
    real = stats._append_whole

    def append(path: str, text: str) -> None:
        slow.wait(0.3)                              # a slow disk: the other save comes in meanwhile
        real(path, text)

    monkeypatch.setattr(stats, "_append_whole", append)
    threads = [threading.Thread(target=t.save) for _ in range(2)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert len(Path(stats.file_of("Hero")).read_text(encoding="utf-8").splitlines()) == 1


def test_a_failed_save_can_be_tried_again(clock: Clock, monkeypatch: pytest.MonkeyPatch) -> None:
    g = Game()
    t = farm_tally(clock, g)
    g.kills = 2
    t.update(as_parts(g), force=True)
    clock.advance(600)
    t.finish()
    real = stats._append_whole
    def full(path: str, text: str) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(stats, "_append_whole", full)
    with pytest.raises(OSError):
        t.save()
    assert not t.saved and not t.saving
    monkeypatch.setattr(stats, "_append_whole", real)
    t.save()
    assert t.saved and len(stats.runs("Hero")) == 1


def test_a_saved_run_is_not_added_to_itself(clock: Clock) -> None:
    g = Game()
    t = farm_tally(clock, g)
    g.kills = 9
    t.update(as_parts(g), force=True)
    clock.advance(600)
    t.finish()
    assert [r["kills"] for r in t.live_results()] == [9]
    t.save()
    assert t.live_results() == []                   # its records are in the file: a window adds those
    assert stats.add_up(stats.runs("Hero") + t.live_results())["kills"] == 9


# ---------------------------------------------------------------- a record worth keeping
def test_a_run_with_only_merit_or_chests_is_kept(clock: Clock) -> None:
    keep = [{"minutes": 60.0, "merit": 50}, {"minutes": 60.0, "chests": 2}, {"minutes": 0.1, "levels": 1}]
    for r in keep:
        assert stats._worth([r, {"minutes": 5.0, "kills": 1}]) == [r, {"minutes": 5.0, "kills": 1}]
    assert stats._worth([{"minutes": 0.1}]) == []


# ---------------------------------------------------------------- damage totals
def test_a_negative_amount_counts_the_way_the_skill_rows_do() -> None:
    c = stats.CombatStats()
    c.observe([{"caster": 1, "t": 1, "skill": "Level 2 Slash", "hits": [[-5, 3, -120], [-5, 5, 80]]}], 1)
    assert c.given.damage == 200 and c.given.best is not None and c.given.best["damage"] == 120
    assert c.skills["Slash"]["damage"] == 200


# ---------------------------------------------------------------- odd records
def odd(**fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"character": "Hero", "run": "Plan", "kind": "farming", "start": "2026-12-01 10:00:00",
                            "minutes": 30.0, "kills": 100, "arnebia": 5, "shards": {}, "items": {}, "picked": {},
                            "used": {}, "moved": {}, "arnebia_in": 5, "arnebia_out": 0, "level": 90, "xp_needed": 1000}
    base.update(fields)
    return base


@pytest.mark.parametrize("bad", [
    {"contribution": "12"}, {"combat": []}, {"combat": "x"}, {"combat": {"given": []}},
    {"combat": {"given": {"best": {"kind": "x"}}}}, {"combat": {"skills": {"A": "x"}}},
    {"combat": {"given": {"damage": "5"}}}, {"combat": {"heals": {"self": []}}}, {"combat": {"last_kill": "x"}},
    {"paused_minutes": "x"}, {"shard_value": "x"}, {"run": 5}, {"combat": {"given": {"damage": None}}},
    {"combat": {"given": {"best": {"damage": 1, "target": "x"}}}}, {"combat": {"received": {"by_monster": {"Wolf": None}}}},
    {"combat": {"skills": {"Fire": {"uses": None}}}}, {"combat": {"skills": {"Fire": {"misses": "x"}}}},
])
def test_a_damaged_line_costs_only_itself(results_here: Path, bad: dict[str, Any]) -> None:
    results_here.mkdir(parents=True)
    good = odd(start="2026-12-01 09:00:00")
    (results_here / "Hero.jsonl").write_text(json.dumps(good) + "\n" + json.dumps(odd(**bad)) + "\n", encoding="utf-8")
    found = stats.runs("Hero")
    assert [r["start"] for r in found] == ["2026-12-01 09:00:00"]
    stats.report(stats.add_up(found), "Hero")


def test_a_null_next_level_is_no_reason_to_fail() -> None:
    r = stats.upgrade(odd(xp_needed=None))
    assert "Next level needs" not in stats.report(r, "Hero")


def test_a_sheet_with_a_null_field_is_read_as_far_as_it_goes(clock: Clock) -> None:
    t = stats.Tally("Hero", "Wolves", clock=clock)
    t.note_sheet({"level": None, "contribution": 5})
    assert t.sheet is None
    t.note_sheet({"level": 10, "contribution": None, "xp_needed": 100, "merit": 1})
    t.note_sheet({"level": 10, "contribution": 40, "xp_needed": 90, "merit": 1})
    assert t.result()["experience"] == 10 and t.result()["contribution"] == 0


# ---------------------------------------------------------------- the way into a pause
def test_a_pause_reads_the_last_kill_before_the_game_is_the_players() -> None:
    order: list[str] = []

    class Tally(stats.Tally):
        def pause(self, bot: Any) -> None:
            order.append("tally")

    class Bot(ReadingMixin):
        def __init__(self) -> None:
            self.tally = Tally("Hero", "Wolves")

        def count_kills(self, snap: dict[str, Any] | None = None) -> list[int]:
            order.append("kills")
            return []

    Bot()._count_pause(True)
    assert order == ["kills", "tally"]


def test_a_run_reads_the_kill_clock_when_it_begins(monkeypatch: pytest.MonkeyPatch) -> None:
    import types
    from unclefarmer.engine import runner

    class Tracker:
        def __init__(self) -> None:
            self.started: list[int] = []

        def start(self, me_id: int) -> None:
            self.started.append(me_id)

    def nothing(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(runner.phrases, "arrange", nothing)
    monkeypatch.setattr(runner.keyslots, "arrange", nothing)
    bot = Game()
    bot.kill_tracker = Tracker()                    # type: ignore[attr-defined]
    bot.agent_sheet = False                         # type: ignore[attr-defined]
    run = types.SimpleNamespace(walk=False, profile="", character="Hero", title="Wolves", _tool=lambda: None,
                                _keyboard_errand=lambda: False, game_folder=lambda: "")
    runner.Run._set_up(run, bot, {"self": {"id": 7}, "map": {"id": FARM}}, {"mp_use": False},   # type: ignore[arg-type]
                       {}, 1, {})
    assert bot.kill_tracker.started == [7]          # type: ignore[attr-defined]


def test_a_failed_kill_reading_does_not_keep_the_pause_from_the_results(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("UNCLEFARMER_TESTING", raising=False)      # carry_on only logs, as in the real program
    order: list[str] = []

    class Tally(stats.Tally):
        def pause(self, bot: Any) -> None:
            order.append("pause")

        def switch(self, *args: Any, **kwargs: Any) -> None:
            order.append("switch")

    class Bot(ReadingMixin):
        def __init__(self) -> None:
            self.tally = Tally("Hero", "Wolves")

        def count_kills(self, snap: dict[str, Any] | None = None) -> list[int]:
            raise KeyError("t")                 # a cast the agent sent with no time

    Bot()._count_pause(True)
    assert order == ["pause"]                   # the pause is still counted, not given up for a convenience
