# pyright: reportPrivateUsage=false
"""Tools, Craft equipment (engine/craftgear.py), against a pretend artisan that follows the recorded
game (2026-12-01, a city blacksmith and a gang's Equipment Maker): every menu entry carries a command,
[1, level] [2, level, class] [3, item type x 10 + quality] [4, recipe, fee]; confirm takes the fee and
the materials and the piece comes into the bag (a new uid, its grade in "o"); the game says "not
enough materials", "Not enough Arnebia" or "overweight" when it makes nothing."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from typing import Any

import pytest

from conftest import Clock
from unclefarmer import settings
from unclefarmer.engine import bagrules, crafting, craftgear as cg, gearthrow, potionmaker, repair, town
from unclefarmer.engine.bot import Stopped

CAMEL, CLAW, SCALES, HORN, SAC = ("Bactrian camel's metatarsal", "Vulture's Claw", "Sand Snake's Scales",
                                  "Death Worm's Horn", "Death Worm's Venom Sac")
COURAGE = cg.Recipe(30, "Warrior", "fighter's Courage", "normal", {CAMEL: 10, CLAW: 10}, 84040, 15, True)
COURAGE_RARE = cg.Recipe(30, "Warrior", "fighter's Courage", "rare", {HORN: 1, SAC: 1, CAMEL: 10, CLAW: 10},
                         84045, 15, True)
UNSEEN = cg.Recipe(30, "Orc", "Brute's might", "normal", {CAMEL: 10, "Alpaca's Pelt": 10}, None, 15, False)
BERSERKER = cg.Recipe(30, "Orc", "Berserker's power", "normal", {CAMEL: 10, "Alpaca's Pelt": 10}, 84140, 15, True)


def server_name(piece: str) -> str:
    return piece.replace("'", " '")          # the menu's own spelling: "fighter 's Courage"


def recipe_row(r: cg.Recipe, rid: int) -> dict[str, Any]:
    q = "" if r.quality == "normal" else "%s  quality 's " % r.quality
    needs = ["%d %s" % (k, m) for m, k in r.needs.items()]
    needs[0] = "needs" + needs[0]
    return {"cmd": [3, rid], "flags": 264, "options": ["Crafting " + q + server_name(r.piece)] + needs +
            ["%s  level %d can use" % (r.cls.lower(), r.level)]}


class Game:
    """The pretend game: the artisan's and the storehouse's menus by commands, the bag, the
    equipment and what the game says."""

    def __init__(self, at: str = "city", fee: int = 1800) -> None:
        self.at = at
        self.fee = fee
        self.bag: dict[str, int] = {"Arnebia": 10 ** 7}
        self.gear: dict[int, dict[str, Any]] = {}
        self.next_uid = 1000
        self.said: list[tuple[int, str]] = []
        self.now = 1
        self.top: dict[str, Any] | None = None
        self.depth = 0
        self.sig = 0
        self.recipes: dict[tuple[int, int], list[tuple[cg.Recipe, int]]] = {
            (3, 0): [(COURAGE, 84040), (COURAGE_RARE, 84045)], (3, 1): [(BERSERKER, 84140)]}
        self.grades: list[int] = []           # the grades the next pieces come in (default common)
        self.bonus: dict[int, str] = {}       # n-th piece made (from 0) -> its bonus
        self.made = 0
        self.confirmed: list[int] = []
        self.refuse: str = ""                 # what the game says on the next confirm instead of making
        self.refuse_always = ""               # ... on every confirm
        self.silent = False                   # confirm takes the fee and materials but no piece comes
        self.no_menu: int = 0                 # this many menus after a choice don't come
        self.store: list[int] = []
        self.store_full = False
        self.store_visits = 0
        self.info_answers = True
        self.discarded: list[int] = []

    # ---------------------------------------------------------------- menus
    def show(self, entries: list[dict[str, Any]], depth: int = 1) -> None:
        if self.no_menu:
            self.no_menu -= 1
            self.top = None
            return
        self.sig += 1
        self.top = {"row": 0, "col": 0, "sig": self.sig, "rows": [[e] for e in entries]}
        self.depth = depth

    def greet(self) -> None:
        if self.at == "city":
            self.show([cmd([1], "Repair equipment"), cmd([2], "Craft Equipment"), cmd([3], "Breakdown Equipment")])
        else:
            self.show([cmd([1], "Craft equipment"), cmd([2], "breakdown equipment")])

    def storehouse(self) -> None:
        self.show([cmd([1], "item storage"), cmd([2], "deposit item"), cmd([3], "equipment storage"),
                   cmd([4], "deposit equipment")])

    def choose(self, c: tuple[int, ...]) -> None:
        if self.at_store:
            self._store(c)
            return
        craft = (2,) if self.at == "city" else (1,)
        if c == craft:
            self.show([cmd([1, n], "level %d equipment" % lv) for lv, n in cg.LEVEL_CODES.items()])
        elif len(c) == 2 and c[0] == 1:
            self.show([cmd([2, c[1], k], "%s equipment" % name) for k, name in enumerate(cg.CLASSES)])
        elif len(c) == 3 and c[0] == 2:
            self.show([recipe_row(r, rid) for r, rid in self.recipes.get((c[1], c[2]), [])])
        elif len(c) == 2 and c[0] == 3:
            self.show([{"cmd": None, "options": ["Are you sure you want to Craft ..., it will costs %d arnebia?"
                                                 % self.fee]}, cmd([4, c[1], self.fee], "confirm"),
                       {"cmd": None, "options": ["cancel"]}], depth=2)
        elif len(c) == 3 and c[0] == 4:
            self.top = None
            self.confirm(c[1], c[2])
        else:
            self.top = None

    def _store(self, c: tuple[int, ...]) -> None:
        if c == (4,):
            self.show([cmd([4, u], "%s; common" % g["name"]) for u, g in self.gear.items() if not g["equipped"]])
        elif len(c) == 2 and c[0] == 4:
            self.top = None
            if self.store_full:
                self.say("equipment storage is full")
                return
            self.store.append(c[1])
            del self.gear[c[1]]
            self.say("deposited")

    def confirm(self, rid: int, fee: int) -> None:
        self.confirmed.append(rid)
        r = next(x for rows in self.recipes.values() for x, i in rows if i == rid)
        if self.refuse or self.refuse_always:
            self.say(self.refuse or self.refuse_always)
            self.refuse = ""
            return
        if any(self.bag.get(m, 0) < k for m, k in r.needs.items()):
            self.say("not enough materials")
            return
        if self.bag["Arnebia"] < fee:
            self.say("Not enough Arnebia")
            return
        for m, k in r.needs.items():
            self.bag[m] -= k
        self.bag["Arnebia"] -= fee
        if self.silent:
            return
        grade = self.grades.pop(0) if self.grades else 1
        uid = self.next_uid
        self.next_uid += 1
        self.gear[uid] = {"uid": uid, "type": rid // 10, "name": r.piece, "o": grade, "equipped": 0, "n": 0, "p": 0}
        self.gear[uid]["bonus"] = self.bonus.get(self.made, "")
        self.made += 1

    at_store = False

    def say(self, text: str) -> None:
        self.now += 1
        self.said.append((self.now, text))


def cmd(c: list[int], text: str) -> dict[str, Any]:
    return {"cmd": c, "flags": 264, "options": [text]}


class Link:
    def __init__(self, g: Game) -> None:
        self.g = g

    def json(self, line: str) -> Any:
        g = self.g
        if line == "mem equipment":
            return [dict(r) for r in g.gear.values()]
        if line.startswith("said "):
            since = int(line.split()[1])
            return {"now": g.now, "said": [{"t": t, "text": s} for t, s in g.said if t > since]}
        raise AssertionError(line)

    def send(self, line: str) -> str:
        g = self.g
        words = line.split()
        if words[0] == "choose":
            r, c, sig = (int(x) for x in words[1:4])
            if g.top is None or g.top["sig"] != sig:
                return "refused: changed"
            e = g.top["rows"][r][c]
            g.choose(tuple(e["cmd"]))
            return "chosen %d %d" % (r, c)
        if words[0] == "gearinfo":
            uid = int(words[1])
            if not g.info_answers:
                return "asked"
            row = g.gear[uid]
            plus = ">||<plus: %s>||<; " % row["bonus"] if row.get("bonus") else ""
            g.say("%s; durability 15.0 of 15.0; quality %s ; strengthen HP 748; %savailable for warrior ; level 30; "
                  "weight 15; A pendant" % (row["name"], gearthrow.RARITIES[row["o"]], plus))
            return "asked"
        if words[0] == "discardgear":
            for u in words[1:]:
                g.discarded.append(int(u))
                g.gear.pop(int(u), None)
            return "sent all %d" % (len(words) - 1)
        raise AssertionError(line)


class Bot:
    agent_version = 82

    def __init__(self, g: Game, profile: dict[str, Any] | None = None) -> None:
        self.g = g
        self.a = Link(g)
        self.p = dict(settings.PROFILE_DEFAULTS)
        self.p.update({"gem_keep_arnebia": 0, **(profile or {})})
        self.clock = Clock()
        self.stop_event = threading.Event()
        self.lines: list[str] = []
        self.talks = 0
        self.sheet: dict[str, Any] | None = None
        self.notes: list[str] = []

    def bag_rows(self) -> list[dict[str, Any]]:
        return [{"name": n, "count": k} for n, k in self.g.bag.items() if k]

    def dialog(self) -> dict[str, Any]:
        return {"open": self.g.depth if self.g.top else 0, "top": self.g.top}

    @staticmethod
    def entry_texts(e: dict[str, Any]) -> list[str]:
        return [t for t in [e.get("text"), e.get("raw")] + list(e.get("options") or []) if t]

    def close_dialogs(self) -> None:
        self.g.top = None
        self.g.at_store = False

    def talk(self, name: str, at: Any = None, stand: Any = None) -> bool:
        self.talks += 1
        self.g.at_store = False
        self.g.greet()
        return True

    def note_dialog(self, d: Any, why: str) -> None:
        self.notes.append(why)

    def log(self, line: str, speak: bool = False) -> None:
        self.lines.append(line)

    def sleep(self, seconds: float) -> None:
        self.clock.advance(seconds)

    def refresh_sheet(self, force: bool = False) -> dict[str, Any] | None:
        return self.sheet

    def map_id(self) -> int:
        return 1081


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> Callable[..., tuple[Bot, Game]]:
    monkeypatch.setattr(cg, "LEARNED", str(tmp_path / "_learned_craft_recipes.json"))
    cg.reset_catalogue()
    monkeypatch.setattr(cg, "catalogue", lambda: cg._merge([COURAGE, COURAGE_RARE, UNSEEN], cg._read_learned()))
    def no_weights() -> dict[str, float]:
        return {}
    monkeypatch.setattr(bagrules, "weights", no_weights)

    def make(at: str = "city", profile: dict[str, Any] | None = None, **bag: int) -> tuple[Bot, Game]:
        g = Game(at)
        g.bag.update({{"camel": CAMEL, "claw": CLAW, "horn": HORN, "sac": SAC}.get(k, k): v for k, v in bag.items()})
        b = Bot(g, profile)

        def enter_gang(bot: Any, gang: str | None = None, role: str = "") -> bool:
            return at == "gang"
        monkeypatch.setattr(crafting, "enter_gang", enter_gang)

        def visit(bot: Any, role: str | None, name: str | None = None, candidates: Any = None,
                  back_to: Any = None) -> str:
            b.talks += 1
            if role == "storehouse":
                g.at_store = True
                g.store_visits += 1
                g.storehouse()
            else:
                g.at_store = False
                g.greet()
            return str(role)
        monkeypatch.setattr(town, "visit", visit)
        deposits: list[tuple[str, int]] = []

        def deposit(bot: Any, item: str, n: int | None = None) -> int:
            k = int(n or 0)
            g.bag[item] = g.bag.get(item, 0) - k
            deposits.append((item, k))
            return k
        monkeypatch.setattr(town, "deposit", deposit)
        g.deposits = deposits                                  # type: ignore[attr-defined]
        return b, g
    return make


def cfg(**over: Any) -> dict[str, Any]:
    c = cg.config({})
    c["lines"] = [{"level": 30, "class": "Warrior", "piece": "fighter's Courage", "quality": "normal", "count": 1,
                   "id": 84040}]
    c["storage"] = False
    c.update(over)
    return c


# ---------------------------------------------------------------------------------------- the game's rows
@pytest.mark.parametrize("texts,want", [
    (["Crafting fighter 's Courage", "needs10 Bactrian camel's metatarsal", "10 Vulture's Claw",
      "warrior  level 30 can use"], ("fighter's Courage", "normal", {CAMEL: 10, CLAW: 10})),
    (["Crafting rare  quality 's fighter 's Courage | needs1 Death Worm's Horn | 1 Death Worm's Venom Sac | "
      "10 Bactrian camel's metatarsal | 10 Vulture's Claw | warrior  level 30 can use"],
     ("fighter's Courage", "rare", {HORN: 1, SAC: 1, CAMEL: 10, CLAW: 10})),
    (["Crafting perfect  quality 's Fencer boots", "needs1 Handmaiden's bracelet", "2 Handmaiden's hairpin",
      "25 Ring Seal's Paws", "15 Sea Lion's Whiskers", "warrior  level 45 can use"],
     ("Fencer boots", "perfect", {"Handmaiden's bracelet": 1, "Handmaiden's hairpin": 2, "Ring Seal's Paws": 25,
                                  "Sea Lion's Whiskers": 15})),
    (["Repair equipment"], None),
    (["Crafting x", "needs some"], None),
    ([], None),
])
def test_recipe_rows_are_read(texts: list[str], want: Any) -> None:
    assert cg.parse_row(texts) == want


def test_the_shipped_list_holds_together() -> None:
    cg.reset_catalogue()
    book = cg.catalogue()
    assert len(book) > 1000
    ids = [r.id for r in book if r.id is not None]
    assert len(ids) == len(set(ids))
    for r in book:
        assert r.level in cg.LEVELS and r.cls in cg.CLASSES and r.quality in cg.QUALITIES and r.needs
        if r.seen:
            assert r.id is not None and r.id % 10 == cg.QUALITY_CODES[r.quality]
    assert not any(r.level == 30 and r.quality == "perfect" for r in book)
    courage = cg.find(book, {"id": 84040})
    assert courage is not None and courage.needs == {CAMEL: 10, CLAW: 10} and courage.weight == 15


def test_a_row_is_matched_by_id_then_by_its_materials() -> None:
    rows = [cg.Live(84040, "fighter's Courage", "normal", {CAMEL: 10, CLAW: 10}),
            cg.Live(84140, "Berserker's power", "normal", {CAMEL: 10, "Alpaca's Pelt": 10})]
    assert cg.match(COURAGE, rows) == rows[0]
    assert cg.match(UNSEEN, rows) == rows[1]                     # another name in the notes: the materials say
    twin = cg.Live(84150, "Other", "normal", {CAMEL: 10, "Alpaca's Pelt": 10})
    assert cg.match(UNSEEN, rows + [twin]) is None               # two alike: never a guess
    assert cg.match(cg.Recipe(30, "Orc", "Other", "normal", {CAMEL: 10, "Alpaca's Pelt": 10}), rows + [twin]) == twin


def test_what_the_menu_showed_is_learned(world: Any) -> None:
    b, g = world()
    g.bag.update({CAMEL: 10, "Alpaca's Pelt": 10})
    offer, why, at = cg.open_offer(b, "city", UNSEEN)
    assert offer is not None and offer.live.id == 84140 and offer.fee == 1800 and why == "" and at == "city"
    got = cg.find(cg.catalogue(), {"id": 84140})
    assert got is not None and got.piece == "Berserker's power" and got.seen
    # a line the window saved with the notes' name, and no id, still finds it
    old = cg.find(cg.catalogue(), {"level": 30, "class": "Orc", "piece": "Brute's might", "quality": "normal"})
    assert old is not None and old == got and old.aka == "Brute's might"
    assert g.confirmed == []                                     # reading the fee spends nothing


def test_a_broken_learned_file_is_put_aside(world: Any) -> None:
    with open(cg.LEARNED, "w", encoding="utf-8") as f:
        f.write("{broken")
    assert cg._read_learned() == []
    cg.learn(COURAGE)
    with open(cg.LEARNED, encoding="utf-8") as f:
        assert json.load(f)["recipes"][0]["id"] == 84040


# ---------------------------------------------------------------------------------------- one piece
def test_a_piece_at_the_city_blacksmith(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    made = cg.craft_one(b, "city", COURAGE, 0)
    assert made.outcome == "made" and made.fee == 1800 and made.uid in g.gear
    assert g.confirmed == [84040] and g.bag[CAMEL] == 0 and g.bag["Arnebia"] == 10 ** 7 - 1800


def test_the_gang_equipment_maker_has_its_own_first_menu(world: Any) -> None:
    b, g = world("gang", camel=10, claw=10)
    g.fee = 857
    made = cg.craft_one(b, "gang", COURAGE, 0)
    assert made.outcome == "made" and made.fee == 857


def test_a_menu_that_does_not_come_is_asked_for_again(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    g.no_menu = 1
    assert cg.craft_one(b, "city", COURAGE, 0).outcome == "made"
    assert b.talks == 2


def test_three_asks_then_nothing_is_spent(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    g.no_menu = 99
    made = cg.craft_one(b, "city", COURAGE, 0)
    assert made.outcome == "failed" and b.talks == cg.ASKS and g.confirmed == []


def test_a_recipe_the_artisan_does_not_list(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    g.recipes[(3, 0)] = [(COURAGE_RARE, 84045)]
    made = cg.craft_one(b, "city", COURAGE, 0)
    assert made.outcome == "failed" and "doesn't list" in made.why and g.confirmed == []


def test_the_fee_is_checked_against_the_arnebia_kept_back(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    made = cg.craft_one(b, "city", COURAGE, 10 ** 7 - 1000)
    assert made.outcome == "arnebia" and made.fee == 1800 and g.confirmed == []


def test_short_materials_are_seen_before_confirming(world: Any) -> None:
    b, g = world(camel=10, claw=9)
    made = cg.craft_one(b, "city", COURAGE, 0)
    assert made.outcome == "materials" and g.confirmed == []


@pytest.mark.parametrize("said,outcome", [("not enough materials", "materials"), ("Not enough Arnebia", "arnebia"),
                                          ("overweight", "heavy")])
def test_the_games_refusals(world: Any, said: str, outcome: str) -> None:
    b, g = world(camel=10, claw=10)
    g.refuse = said
    assert cg.craft_one(b, "city", COURAGE, 0).outcome == outcome


def test_fee_taken_and_no_piece_is_unsure(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    g.silent = True
    assert cg.craft_one(b, "city", COURAGE, 0).outcome == "unsure"
    b, g = world(camel=10, claw=10)
    g.silent = True
    with pytest.raises(Stopped):
        cg.run(b, cfg())


def test_nothing_taken_and_no_piece_is_a_plain_failure(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    g.refuse = "something else"
    assert cg.craft_one(b, "city", COURAGE, 0).outcome == "failed"


# ---------------------------------------------------------------------------------------- a run
def test_a_line_of_three_with_the_crude_ones_thrown(world: Any) -> None:
    b, g = world(camel=30, claw=30)
    g.grades = [0, 1, 0]
    cg.run(b, cfg(lines=[dict(cfg()["lines"][0], count=3)], throw=["crude"]))
    assert len(g.confirmed) == 3 and len(g.discarded) == 2
    assert [r["o"] for r in g.gear.values()] == [1]
    assert any("3 pieces made" in line for line in b.lines)


def test_as_many_as_it_can_stops_when_the_materials_end(world: Any) -> None:
    b, g = world(camel=25, claw=25)
    cg.run(b, cfg(lines=[dict(cfg()["lines"][0], count=0)]))
    assert len(g.confirmed) == 2 and any("no materials left" in line for line in b.lines)


def test_a_grade_hunted_for_ends_its_line(world: Any) -> None:
    b, g = world(camel=100, claw=100)
    g.grades = [0, 1, 5, 1]
    cg.run(b, cfg(lines=[dict(cfg()["lines"][0], count=0)], stop_grades=["legendary"]))
    assert len(g.confirmed) == 3


def test_a_piece_with_a_bonus_is_never_thrown(world: Any) -> None:
    b, g = world(camel=20, claw=20)
    g.grades = [0, 0]
    g.bonus = {1: "When attacked critical hit resistance increase 3"}
    cg.run(b, cfg(lines=[dict(cfg()["lines"][0], count=2)], throw=["crude"]))
    assert len(g.discarded) == 1 and len(g.gear) == 1
    assert any("kept for its bonus" in line and "resistance" in line for line in b.lines)


def test_an_unreadable_bonus_keeps_the_piece_unless_bonuses_dont_matter(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    g.grades, g.info_answers = [0], False
    cg.run(b, cfg(throw=["crude"]))
    assert g.discarded == []
    b, g = world(camel=10, claw=10)
    g.grades, g.info_answers = [0], False
    cg.run(b, cfg(throw=["crude"], keep_bonus=False))
    assert len(g.discarded) == 1


def test_a_bonus_stops_the_run_only_when_asked(world: Any) -> None:
    lines = [dict(cfg()["lines"][0], count=3), dict(cfg()["lines"][0], count=1)]
    b, g = world(camel=100, claw=100)
    g.bonus = {0: "Disable Skill"}
    cg.run(b, cfg(lines=lines))
    assert len(g.confirmed) == 4
    b, g = world(camel=100, claw=100)
    g.bonus = {0: "Disable Skill"}
    cg.run(b, cfg(lines=lines, stop_bonus=True))
    assert len(g.confirmed) == 1 and any("stopping as asked" in line for line in b.lines)


def test_pieces_from_before_the_run_are_never_touched(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    g.gear[1] = {"uid": 1, "type": 8404, "name": "fighter's Courage", "o": 0, "equipped": 0}
    g.grades = [0]
    cg.run(b, cfg(throw=["crude"], store=True))
    assert 1 in g.gear and 1 not in g.store and g.discarded != [1]


def test_kept_pieces_go_into_the_storehouse(world: Any) -> None:
    b, g = world(camel=20, claw=20)
    cg.run(b, cfg(lines=[dict(cfg()["lines"][0], count=2)], store=True))
    assert len(g.store) == 2 and not g.gear


def test_a_full_storehouse_leaves_them_in_the_bag(world: Any) -> None:
    b, g = world(camel=20, claw=20)
    g.store_full = True
    cg.run(b, cfg(lines=[dict(cfg()["lines"][0], count=2)], store=True))
    assert len(g.gear) == 2 and any("full" in line for line in b.lines)


def test_too_heavy_stores_and_goes_on_then_stops(world: Any) -> None:
    b, g = world(camel=30, claw=30)
    g.refuse = "overweight"
    cg.run(b, cfg(lines=[dict(cfg()["lines"][0], count=2)]))
    assert any("too heavy" in line for line in b.lines) and len(g.gear) == 0


def test_the_list_must_be_set_up(world: Any) -> None:
    b, _g = world()
    with pytest.raises(Stopped):
        cg.run(b, cfg(lines=[]))


def test_check_only_reads_the_fee_and_spends_nothing(world: Any) -> None:
    b, g = world(camel=25, claw=30)
    cg.run(b, cfg(), check_only=True)
    assert g.confirmed == [] and any("1800 arnebia" in line and "makes 2" in line for line in b.lines)


def test_an_unknown_line_is_skipped(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    cg.run(b, cfg(lines=[{"level": 30, "class": "Mage", "piece": "nothing", "quality": "normal", "count": 1},
                         cfg()["lines"][0]]))
    assert g.confirmed == [84040] and any("no such recipe" in line for line in b.lines)


# ---------------------------------------------------------------------------------------- materials
def test_materials_are_fetched_then_the_leftovers_go_back(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, g = world()
    asked: list[dict[str, int]] = []

    def fetch(bot: Any, missing: dict[str, int], settings_: dict[str, Any], spent: int = 0,
              st: Any = None) -> tuple[dict[str, int], int]:
        asked.append(dict(missing))
        assert settings_["supply"] == "storage"
        for m in missing:
            g.bag[m] = g.bag.get(m, 0) + missing[m] + 3      # the storehouse gave a few more
        none: dict[str, int] = {}
        return none, spent
    monkeypatch.setattr(potionmaker, "fetch_materials", fetch)
    cg.run(b, cfg(storage=True))
    assert asked == [{CAMEL: 10, CLAW: 10}] and len(g.confirmed) == 1
    assert sorted(g.deposits) == [(CAMEL, 3), (CLAW, 3)]       # what came this run and wasn't used


def test_nothing_goes_back_without_the_storehouse(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, g = world(camel=13, claw=13)
    cg.run(b, cfg())
    assert g.deposits == []


def test_without_a_known_weight_only_a_few_pieces_are_fetched(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, g = world()
    asked: list[dict[str, int]] = []

    def fetch(bot: Any, missing: dict[str, int], settings_: dict[str, Any], spent: int = 0,
              st: Any = None) -> tuple[dict[str, int], int]:
        asked.append(dict(missing))
        return dict(missing), spent                          # nothing found
    monkeypatch.setattr(potionmaker, "fetch_materials", fetch)
    cg.run(b, cfg(storage=True, buy=True, lines=[dict(cfg()["lines"][0], count=0)]))
    assert asked == [{CAMEL: 10 * cg.FIRST_FETCH, CLAW: 10 * cg.FIRST_FETCH}]
    assert g.confirmed == []


def test_with_known_weights_the_bags_room_sets_the_amount(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, _g = world()
    monkeypatch.setattr(bagrules, "weights", lambda: {CAMEL.lower(): 1.0, CLAW.lower(): 1.0})
    b.sheet = {"load": 1000, "maxload": 1200}
    st = cg.Run("city", 0, {})
    asked: list[dict[str, int]] = []

    def fetch(bot: Any, missing: dict[str, int], settings_: dict[str, Any], spent: int = 0,
              st: Any = None) -> tuple[dict[str, int], int]:
        asked.append(dict(missing))
        none: dict[str, int] = {}
        return none, spent
    monkeypatch.setattr(potionmaker, "fetch_materials", fetch)
    light = cg.Recipe(30, "Warrior", "fighter's Courage", "normal", COURAGE.needs, 84040, 15, True)
    cg.fetch_for(b, light, COURAGE.needs, 50, {"storage": True}, st)
    assert asked == [{CAMEL: 100, CLAW: 100}]                  # 200 free, 20 a piece: 10 pieces
    heavy = cg.Recipe(30, "Warrior", "fighter's Courage", "normal", COURAGE.needs, 84040, 40, True)
    asked.clear()
    cg.fetch_for(b, heavy, COURAGE.needs, 50, {"storage": True}, st)
    assert asked == [{CAMEL: 50, CLAW: 50}]                    # a piece weighs 40: the bag peaks at 40 a piece
    st.fee[84040] = 1800
    b.g.bag["Arnebia"] = 3 * 1800 + 500
    asked.clear()
    cg.fetch_for(b, light, COURAGE.needs, 50, {"storage": True}, st)
    assert asked == [{CAMEL: 30, CLAW: 30}]                    # the fees of 3 are all the arnebia pays


def test_too_heavy_with_storing_puts_the_pieces_away_and_goes_on(world: Any) -> None:
    b, g = world(camel=30, claw=30)
    g.grades = [1, 1]
    cg.run(b, cfg(lines=[dict(cfg()["lines"][0], count=1)], store=True))     # one in the bag to store
    assert len(g.store) == 1
    b2, g2 = world(camel=30, claw=30)
    first = cg.craft_one(b2, "city", COURAGE, 0)
    assert first.outcome == "made"
    st = cg.Run("city", 0, {})
    st.to_store.append(first.uid or 0)
    g2.refuse = "overweight"
    assert cg._outcome(b2, cfg(store=True), st, cg.craft_one(b2, "city", COURAGE, 0)) == ""
    assert st.stored == 1 and not g2.gear                                   # stored, then it goes on


@pytest.mark.parametrize("text", ["craft_equipment", "craft_equipment check"])
def test_the_script_command(text: str) -> None:
    from unclefarmer.engine import script
    main, _subs, _stop = script.parse(text)
    assert main[0].kind == "craft_equipment" and main[0].opts["check"] is (text != "craft_equipment")


@pytest.mark.parametrize("count,want", [(3, 3), (0, 0), (None, 0), ("x", 1), (-2, 1)])
def test_a_lines_count(count: Any, want: int) -> None:
    assert cg.count_of({"count": count}) == want


def test_a_known_recipe_is_not_written_again(world: Any) -> None:
    import os
    cg.learn(COURAGE)
    first = os.stat(cg.LEARNED).st_mtime_ns
    with open(cg.LEARNED, "rb") as f:
        before = f.read()
    cg.learn(COURAGE)
    with open(cg.LEARNED, "rb") as f:
        assert f.read() == before
    assert os.stat(cg.LEARNED).st_mtime_ns == first


def test_a_price_reaches_the_purchase_whatever_the_spelling(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, _g = world()
    seen: list[dict[str, Any]] = []

    def fetch(bot: Any, missing: dict[str, int], settings_: dict[str, Any], spent: int = 0,
              st: Any = None) -> tuple[dict[str, int], int]:
        seen.append(dict(settings_["prices"]))
        return dict(missing), spent
    monkeypatch.setattr(potionmaker, "fetch_materials", fetch)
    cg.fetch_for(b, COURAGE, COURAGE.needs, 1, {"buy": True, "prices": {"bactrian camel 's metatarsal": 30}},
                 cg.Run("city", 0, {}))
    assert seen == [{CAMEL: 30}]


def test_the_game_refusing_materials_the_bag_has_never_loops(world: Any) -> None:
    b, g = world(camel=50, claw=50)
    g.refuse_always = "not enough materials"
    cg.run(b, cfg(lines=[dict(cfg()["lines"][0], count=0)]))
    assert len(g.confirmed) == 1 and any("though the bag has them" in line for line in b.lines)


def test_an_unread_starting_bag_gives_nothing_back(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, g = world(camel=13, claw=13)
    def unread(bot: Any) -> dict[str, int] | None:
        return None
    monkeypatch.setattr(town, "start_counts", unread)
    cg.run(b, cfg(storage=True))
    assert len(g.confirmed) == 1 and g.deposits == []


def test_materials_the_game_asked_for_instead_go_back_too(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, g = world(camel=10, claw=10)
    g.recipes[(3, 0)] = [(cg.Recipe(30, "Warrior", "fighter's Courage", "normal", {CAMEL: 10, SCALES: 5}, 84040),
                          84040)]

    def fetch(bot: Any, missing: dict[str, int], settings_: dict[str, Any], spent: int = 0,
              st: Any = None) -> tuple[dict[str, int], int]:
        for m, n in missing.items():
            g.bag[m] = g.bag.get(m, 0) + n + 2
        none: dict[str, int] = {}
        return none, spent
    monkeypatch.setattr(potionmaker, "fetch_materials", fetch)
    cg.run(b, cfg(storage=True))
    assert len(g.confirmed) == 1 and (SCALES, 2) in g.deposits


def test_a_gang_that_cannot_be_reached_is_tried_once(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, g = world(camel=20, claw=20)
    tries: list[int] = []

    def enter_gang(bot: Any, gang: str | None = None, role: str = "") -> bool:
        tries.append(1)
        return False
    monkeypatch.setattr(crafting, "enter_gang", enter_gang)
    cg.run(b, cfg(where="gang", lines=[dict(cfg()["lines"][0], count=2)]))
    assert len(g.confirmed) == 2 and len(tries) == 1


def test_a_slow_storehouse_is_asked_again(world: Any) -> None:
    b, g = world(camel=10, claw=10)
    made = cg.craft_one(b, "city", COURAGE, 0)
    assert made.uid is not None
    g.no_menu = 1                                   # the first storehouse menu doesn't come
    went, full = cg.store_pieces(b, [made.uid])
    assert went == [made.uid] and not full and g.store_visits == 2


def test_after_an_unsure_piece_nothing_is_tidied(world: Any) -> None:
    b, g = world(camel=30, claw=30)
    g.grades = [1]
    lines = [dict(cfg()["lines"][0], count=2)]
    g.silent = False

    first = {"done": False}
    real = g.confirm

    def confirm(rid: int, fee: int) -> None:
        g.silent = first["done"]
        first["done"] = True
        real(rid, fee)
    g.confirm = confirm                              # type: ignore[method-assign]
    with pytest.raises(cg.Unsure):
        cg.run(b, cfg(lines=lines, store=True, storage=True))
    assert g.store_visits == 0 and g.deposits == []
    assert any("1 pieces made" in line for line in b.lines)


def test_gear_beyond_repair_still_puts_the_pieces_away(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, _g = world(camel=30, claw=30)
    real = cg.craft_line

    def then_the_gear_breaks(*a: Any) -> Any:
        real(*a)
        raise repair.gear_stop("gear broken, can't be repaired")
    monkeypatch.setattr(cg, "craft_line", then_the_gear_breaks)
    tidied: list[bool] = []

    def tidy(*a: Any) -> None:
        tidied.append(True)
    monkeypatch.setattr(cg, "_tidy", tidy)
    with pytest.raises(Stopped) as raised:
        cg.run(b, cfg(store=True, storage=True))
    assert raised.value.gear_broken and tidied == [True]


def test_a_failure_while_tidying_does_not_hide_the_run(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    b, g = world()

    def fetch(bot: Any, missing: dict[str, int], settings_: dict[str, Any], spent: int = 0,
              st: Any = None) -> tuple[dict[str, int], int]:
        for m, n in missing.items():
            g.bag[m] = g.bag.get(m, 0) + n + 3        # some left over: given back at the end
        none: dict[str, int] = {}
        return none, spent
    monkeypatch.setattr(potionmaker, "fetch_materials", fetch)

    def broken(bot: Any, item: str, n: int | None = None) -> int:
        raise Stopped("the storehouse can't be reached")
    monkeypatch.setattr(town, "deposit", broken)
    cg.run(b, cfg(storage=True))
    assert len(g.confirmed) == 1 and any("tidying up" in line for line in b.lines)
