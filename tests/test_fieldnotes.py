# pyright: reportPrivateUsage=false
"""The field log's "struck" lines (each monster cast on us or our pet, once) and "stuck" lines (a
stuck walk with the last cast that landed on us), and their hooks in the attackers' read and the
stuck walk."""

from __future__ import annotations

from typing import Any

import pytest

from unclefarmer import applog
from unclefarmer.engine import fieldnotes
from unclefarmer.engine.fieldnotes import Struck

ME = 500
PET = 900


@pytest.fixture
def lines(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    def keep(rec: dict[str, Any]) -> None:
        out.append(dict(rec))
    monkeypatch.setattr(applog, "field", keep)
    return out


def me(x: float = 10.0, y: float = 10.0) -> dict[str, Any]:
    return {"id": ME, "x": x, "y": y}


def cast(caster: int, t: int, skill: str = "Pester", hits: list[list[Any]] | None = None,
         targets: list[list[Any]] | None = None) -> dict[str, Any]:
    c: dict[str, Any] = {"caster": caster, "t": t, "skill": skill}
    if hits is not None:
        c["hits"] = hits
    if targets is not None:
        c["targets"] = targets
    return c


ENTS = [{"id": -5, "name": "Wraith", "x": 13.0, "y": 14.0}]


def test_a_cast_on_us_is_written_with_its_monster(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    s.note([cast(-5, 1_000_000, "Level 3 Pester", hits=[[ME, 3, 32]])], me(), set(), ENTS, "Hero", 5342)
    assert lines == [{"kind": "struck", "who": "Hero", "map": 5342, "ms": 1_000_000, "by": -5, "name": "Wraith",
                      "skill": "Pester", "on": "me", "dist": 5.0, "res": [3], "dmg": 32}]
    assert s.last == (1000.0, "Pester", "Wraith")


def test_overlapping_reads_write_a_cast_once(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    c = cast(-5, 1_000_000, hits=[[ME, 3, 26]])
    s.note([c], me(), set(), ENTS, "Hero", 1)
    s.note([c, cast(-5, 1_002_000, hits=[[ME, 3, 26]])], me(), set(), ENTS, "Hero", 1)
    assert [r["ms"] for r in lines] == [1_000_000, 1_002_000]


def test_players_and_casts_on_others_are_left_out(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    s.note([cast(77, 1, hits=[[ME, 3, 5]]),               # a player
            cast(-5, 2, hits=[[-9, 3, 5]]),               # a monster on someone else
            {"caster": "x", "t": 3}],                     # junk
           me(), set(), ENTS, "Hero", 1)
    assert lines == [] and s.last is None


def test_a_cast_on_our_pet_is_written_but_holds_nothing(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    s.note([cast(-5, 1_000, hits=[[PET, 3, 900]])], me(), {PET}, ENTS, "Hero", 1)
    assert lines[0]["on"] == "pet" and lines[0]["dmg"] == 900
    assert s.last is None


def test_a_dodged_swing_holds_nothing_but_a_target_only_cast_does(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    s.note([cast(-5, 1_000, hits=[[ME, 2, 0]])], me(), set(), ENTS, "Hero", 1)
    assert lines[0]["res"] == [2] and lines[0]["dmg"] == 0 and s.last is None
    s.note([cast(-6, 2_000, "Sigh of Death", targets=[[ME, 1000]])], me(), set(), [], "Hero", 1)
    assert lines[1]["res"] is None and lines[1]["name"] is None and lines[1]["dist"] is None
    assert s.last == (2.0, "Sigh of Death", None)


def test_an_older_cast_read_late_doesnt_replace_the_last(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    s.note([cast(-5, 5_000, "Scare", hits=[[ME, 3, 25]])], me(), set(), ENTS, "Hero", 1)
    s.note([cast(-6, 4_000, "Pester", hits=[[ME, 3, 25]])], me(), set(), ENTS, "Hero", 1)
    assert s.last is not None and s.last[1] == "Scare"


def test_without_our_id_nothing_is_written(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    s.note([cast(-5, 1, hits=[[ME, 3, 5]])], {}, set(), ENTS, "Hero", 1)
    s.note([cast(-5, 1, hits=[[ME, 3, 5]])], None, set(), ENTS, "Hero", 1)
    assert lines == []


def test_odd_entities_and_hit_rows_dont_break_a_line(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    s.note([cast(-5, 1, hits=[[ME], [ME, "x", 3], [ME, 3, "many"]])], me(),
           set(), [{"id": -5, "name": "Wraith"}], "Hero", None)     # no position for the monster
    assert lines[0]["dist"] is None and lines[0]["res"] == [3] and lines[0]["dmg"] == 0


def test_the_seen_casts_are_pruned(lines: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fieldnotes, "SEEN_MOST", 10)
    s = Struck()
    s.note([cast(-5, t, hits=[[ME, 3, 1]]) for t in range(25)], me(), set(), ENTS, "Hero", 1)
    assert len(lines) == 25 and len(s.seen) <= 10


def test_a_stuck_walk_names_the_last_cast_on_us(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    s.note([cast(-5, 1_000_000, hits=[[ME, 3, 26]])], me(), set(), ENTS, "Hero", 5342)
    s.stuck(1001.25, "Hero", 5342, me(11, 12), (40, 50), 2, False)
    assert lines[-1] == {"kind": "stuck", "who": "Hero", "map": 5342, "ms": 1_001_250, "at": [11, 12],
                         "to": [40, 50], "n": 2, "fight": False,
                         "struck_ago": 1.2, "struck_skill": "Pester", "struck_by": "Wraith",
                         "speed": None, "moves": None}                  # an agent before 85
    s.stuck(1001.5, "Hero", 5342, {**me(11, 12), "speed": 0, "moves": 2}, (40, 50), 3, False)
    assert lines[-1]["speed"] == 0 and lines[-1]["moves"] == 2


def test_a_stuck_walk_with_nothing_on_us(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    s.stuck(5.0, None, None, {}, (1, 2), 1, True)
    assert lines[-1]["struck_ago"] is None and lines[-1]["at"] == [None, None] and lines[-1]["fight"] is True


def test_another_map_forgets(lines: list[dict[str, Any]]) -> None:
    s = Struck()
    c = cast(-5, 1_000, hits=[[ME, 3, 26]])
    s.note([c], me(), set(), ENTS, "Hero", 1)
    s.forget()
    assert s.last is None
    # the next read asks for the last 4 s again: the same cast is not a new one on the new map
    s.note([c], me(), set(), ENTS, "Hero", 2)
    assert len(lines) == 1 and lines[0]["map"] == 1
    # a cast of the new map is written, with the new map's number
    s.note([c, cast(-5, 3_000, hits=[[ME, 3, 26]])], me(), set(), ENTS, "Hero", 2)
    assert [(r["ms"], r["map"]) for r in lines] == [(1_000, 1), (3_000, 2)]


# ------------------------------------------------------------------ the hooks in the bot
def test_the_real_bot_has_its_notes() -> None:
    import inspect
    from unclefarmer.engine.bot import Bot
    assert "self.struck_notes = fieldnotes.Struck()" in inspect.getsource(Bot.__init__)


def test_the_attackers_read_writes_the_casts(lines: list[dict[str, Any]]) -> None:
    from test_fighting import Bot, Link   # the stand-in bot of the fighting tests
    b = Bot(link=Link(json=lambda line: {"casts": [cast(-5, 7_000, hits=[[ME, 3, 26]])]}))
    b._attackers_at = 0
    vars(b).update(_snap_self=me(), _snap_seen=ENTS, _snap_map_id=5342, struck_notes=Struck())
    b.attackers()
    assert [r["kind"] for r in lines] == ["struck"] and lines[0]["map"] == 5342


def test_the_stuck_walk_writes_a_line(lines: list[dict[str, Any]]) -> None:
    from test_fighting import Bot
    b = Bot()
    vars(b).update(struck_notes=Struck())
    b.me = lambda: me(3, 4)                 # type: ignore[method-assign]
    b.check_game = lambda force=False: None  # type: ignore[method-assign]
    b.attackers = lambda: set()             # type: ignore[method-assign]
    b.fight_back = lambda: None             # type: ignore[method-assign]
    b.in_fight = False
    b.walk_only = False
    b.stuck_in_a_row = 0
    b.p = {"stuck_limit": 5}
    b.key = lambda *a, **k: None            # type: ignore[method-assign]
    b.move_key = lambda d: "up"             # type: ignore[method-assign]
    b._walk_stuck((7, 8))
    assert lines[-1]["kind"] == "stuck" and lines[-1]["to"] == [7, 8] and lines[-1]["n"] == 1
