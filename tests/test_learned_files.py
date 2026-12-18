# pyright: reportPrivateUsage=false
"""What the bot learns on a PC (profiles/_learned_*.json) is never lost to a bad moment.

A file another program holds for an instant (an antivirus, a backup) or one cut short by a power
cut must not be taken for an empty file and written over with the one new note: an unreadable file
is left alone, a broken one is kept as .corrupt first, and a note is saved all at once."""

from __future__ import annotations

import builtins
import json as stdlib_json
import os
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, NamedTuple

import pytest

from unclefarmer import jsonio, paths, travel
from unclefarmer.engine import medals, teleskill, town, xploss


class Kind(NamedTuple):
    file: str
    add: Callable[[int], None]        # learns the n-th thing
    key: Callable[[int], str]         # where it ends up in the file


def _shop(n: int) -> None:
    town.note_shop((n, "Bob", 1.0, 2.0), "potion", True)


def _shop_key(n: int) -> str:
    return "%d|bob" % n


def _hero(n: int) -> str:
    return "Hero%d" % n


def _medal(n: int) -> None:
    medals._keep_bonuses({str(n): "bonus"})


def _top(n: int) -> None:
    xploss._save_top("Hero|%d" % n, {"top": n})


def _top_key(n: int) -> str:
    return "Hero|%d" % n


def _guard(n: int) -> None:
    xploss.note(n, [{"x": 1.5 * n, "y": 2.0}])


def _number(n: int) -> str:
    return str(n)


def _teleport(n: int) -> None:
    place = next(iter(travel.SPELLS["Teleportation"]))
    teleskill.learn(SimpleNamespace(profile_key="Hero%d" % n), "Teleportation", [place])    # type: ignore[arg-type]


KINDS = {
    "shops": Kind(town.SHOPS_SEEN, _shop, _shop_key),
    "teleports": Kind(teleskill.LEARNED, _teleport, _hero),
    "medal bonuses": Kind(medals.BONUS_FILE, _medal, _number),
    "level tops": Kind(xploss.LEVEL_TOPS, _top, _top_key),
    "guards": Kind(xploss.GUARDS_SEEN, _guard, _number),
}


def path_of(kind: Kind) -> str:
    return os.path.join(paths.PROFILES, kind.file)


def keys(kind: Kind) -> set[str]:
    return set(jsonio.read(path_of(kind), {}))


@pytest.mark.parametrize("name", KINDS)
def test_each_new_note_is_added_to_the_ones_before(name: str) -> None:
    kind = KINDS[name]
    for n in (1, 2, 3):
        kind.add(n)
    assert keys(kind) == {kind.key(n) for n in (1, 2, 3)}


@pytest.mark.parametrize("name", KINDS)
def test_a_file_cut_short_is_kept_as_corrupt_before_it_is_started_again(name: str) -> None:
    kind = KINDS[name]
    kind.add(1)
    kind.add(2)
    with open(path_of(kind), "rb") as f:
        whole = f.read()
    cut = whole[:len(whole) // 2]
    with open(path_of(kind), "wb") as f:
        f.write(cut)
    kind.add(3)
    assert keys(kind) == {kind.key(3)}
    with open(path_of(kind) + ".corrupt", "rb") as f:
        assert f.read() == cut                  # what was left of it can still be looked at


def held(monkeypatch: pytest.MonkeyPatch, kind: Kind) -> None:
    """Reading the file is refused, as while an antivirus has it open."""
    target = os.path.normcase(path_of(kind))
    real_open: Any = builtins.open

    def busy(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if os.path.normcase(str(file)) == target and "w" not in mode and "b" not in mode:
            raise PermissionError(13, "held by another program")
        return real_open(file, mode, *args, **kwargs)
    monkeypatch.setattr(builtins, "open", busy)


@pytest.mark.parametrize("name", KINDS)
def test_a_file_that_cannot_be_read_just_now_is_not_written_over(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    kind = KINDS[name]
    kind.add(1)
    kind.add(2)
    with monkeypatch.context() as m:
        held(m, kind)
        kind.add(3)                             # said in the log, not saved
    assert keys(kind) == {kind.key(1), kind.key(2)}
    assert not os.path.exists(path_of(kind) + ".corrupt")


@pytest.mark.parametrize("name", KINDS)
def test_a_file_with_a_byte_order_mark_is_read(name: str) -> None:
    kind = KINDS[name]
    kind.add(1)
    with open(path_of(kind), "rb") as f:
        whole = f.read()
    with open(path_of(kind), "wb") as f:
        f.write(b"\xef\xbb\xbf" + whole)
    kind.add(2)
    assert keys(kind) == {kind.key(1), kind.key(2)}
    assert not os.path.exists(path_of(kind) + ".corrupt")


def test_a_file_that_is_not_an_object_is_kept_as_corrupt_too() -> None:
    kind = KINDS["level tops"]
    with open(path_of(kind), "w", encoding="utf-8") as f:
        f.write("[1, 2]")
    kind.add(1)
    assert keys(kind) == {kind.key(1)}
    assert os.path.exists(path_of(kind) + ".corrupt")


def test_a_teleport_row_that_is_not_an_object_is_replaced_not_crashed_on() -> None:
    kind = KINDS["teleports"]
    with open(path_of(kind), "w", encoding="utf-8") as f:
        f.write('{"Hero1": ["a"]}')
    kind.add(1)
    assert jsonio.read(path_of(kind), {})["Hero1"] == {"Teleportation": [next(iter(travel.SPELLS["Teleportation"]))]}


def test_guard_spots_of_a_map_written_as_something_else_start_again() -> None:
    kind = KINDS["guards"]
    with open(path_of(kind), "w", encoding="utf-8") as f:
        f.write('{"7": "oops", "8": [[1.0, 2.0], "x", [3]]}')
    xploss.note(7, [{"x": 1.0, "y": 2.0}])
    xploss.note(8, [{"x": 9.0, "y": 9.0}])
    got = jsonio.read(path_of(kind), {})
    assert got["7"] == [[1.0, 2.0]]
    assert got["8"] == [[1.0, 2.0], [9.0, 9.0]]


def test_a_missed_shop_is_counted_and_written_off_in_a_file_cut_short() -> None:
    kind = KINDS["shops"]
    kind.add(1)
    with open(path_of(kind), "w", encoding="utf-8") as f:
        f.write('{"1|bob": {"sells": ["po')
    assert town.note_miss((1, "Bob", 1.0, 2.0), "potion") == 1
    assert town.note_miss((1, "Bob", 1.0, 2.0), "potion") == town.MISSES_TO_LACK
    assert os.path.exists(path_of(kind) + ".corrupt")


def test_a_missed_shop_still_answers_when_its_file_is_held(monkeypatch: pytest.MonkeyPatch) -> None:
    kind = KINDS["shops"]
    kind.add(1)
    with monkeypatch.context() as m:
        held(m, kind)
        assert town.note_miss((1, "Bob", 1.0, 2.0), "potion") == 1
    assert keys(kind) == {kind.key(1)}
    assert "missed" not in jsonio.read(path_of(kind), {})["1|bob"]


# ---------------------------------------------------------------- a row of another shape is no note
def put(kind: Kind, whole: object) -> None:
    with open(path_of(kind), "w", encoding="utf-8") as f:
        stdlib_json.dump(whole, f)


def test_a_shop_row_that_is_not_an_object_is_no_note() -> None:
    npc = (1121, "Potion merchant Magnus", 1.0, 2.0)
    before = town.shops_for("large red potion")
    put(KINDS["shops"], {town._shop_key(npc): [], "7|bob": "x", "8|bob": None})
    assert town.shops_for("large red potion") == before
    assert town._shops_seen() == {}


@pytest.mark.parametrize("row", [[], "Teleportation", 5, {"Teleportation": "Castle"}, {"Teleportation": {}}])
def test_a_teleport_note_of_another_shape_gives_the_places_travel_knows(row: object) -> None:
    b: Any = SimpleNamespace(profile_key="Hero")
    put(KINDS["teleports"], {"Hero": row})
    assert teleskill.places(b, "Teleportation") == list(travel.SPELLS["Teleportation"])


@pytest.mark.parametrize("rows", [5, "x", {"a": 1}, [1, 2], [["a", "b"]], [[1]], [[True, False]], [None]])
def test_guard_spots_of_another_shape_are_left_out(rows: object) -> None:
    put(KINDS["guards"], {"5242": rows})
    assert xploss.spots() == []


def test_a_level_measure_that_is_not_an_object_is_no_measure() -> None:
    put(KINDS["level tops"], {"Hero|5": [1, 2]})
    b: Any = SimpleNamespace(me=lambda: {"name": "Hero"}, refresh_sheet=lambda: {"level": 5},
                             profile_key="Hero", deaths=0)
    run = xploss._Run(b, {})
    run.know(100)
    assert run.top is None and run.rate is None
