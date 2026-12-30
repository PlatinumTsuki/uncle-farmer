"""Turret firing (engine/turretfire.py) against the menus the game showed a turret keeper on 2026-11-28:
a pretend game serves the turret's Fire menus, and each shot tells of itself in chat as the game does."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from conftest import as_bot, stand_in
from test_chores import INNER, HIGHLAND, TURRET, Entry, Game, Page, Pages, cfg, npc
from test_chores import world as world     # the pretend world's fixture

from unclefarmer.engine import chores, crafting, turretfire as tf

OWN_GANG = "Sunfield"
ROW = "highland %d, the completeness of crystal turret is %.1f%%; the completeness of Wall barricade is %.1f%%"


class Agent:
    """The agent's `said` and `chat`, as the game fills them."""

    def __init__(self, g: Game) -> None:
        self.g = g

    def json(self, cmd: str) -> dict[str, Any]:
        word, _sp, rest = cmd.partition(" ")
        since = int(rest.split()[0] or 0) if rest else 0
        if word == "said":
            return {"now": self.g.tick, "said": [{"t": t, "text": x} for t, x in self.g.heard if t > since]}
        if word == "chat":
            lines: list[dict[str, Any]] = getattr(self.g, "chat", [])
            return {"last": len(lines), "chat": lines[since:]}
        return {}


class Turrets:
    """Our gang's highlands, the turrets this character keeps, the other gangs' highlands and who is
    in our gang's area; records each shot."""

    def __init__(self, world: type[Game], ours: list[int], keeps: list[int],
                 gangs: dict[str, dict[int, tuple[float, float]]] | None = None,
                 area: list[str] | None = None, per_page: int = 20, occupied: dict[int, str] | None = None,
                 held: list[int] | None = None) -> None:
        taken = occupied or {}                    # highland -> the gang occupying it
        self.keeps, self.gangs = keeps, gangs if gangs is not None else {"Northwind": {7: (99.0, 100.0)}}
        self.area = area if area is not None else []
        self.per_page = per_page
        self.here = 0
        self.fired: dict[int, str] = {}           # turret -> what it hit
        # the Action menu (who is spared in our area): the game's friends, and our team's members
        # ([]: in no team)
        self.friends: list[tuple[str, int]] = [("Pal", 44)]
        self.team: list[tuple[str, int]] = []
        self.opened = 0                           # times the Action menu was opened
        pages: Pages = {TURRET: self.turret, "aim": [("Aim at %s gang area" % OWN_GANG, "own"),
                                                    ("Aim at other highlands", "gangs1")],
                        "own": [("Aim at the main mansion", "area"), ("Aim at the mining area", "area"),
                                ("Aim at the lake", "area"), ("Aim at the herb garden", "area")],
                        "area": self.area_page,
                        "action": self.action_page, "friends": self.friends_page, "members": self.members_page,
                        "Highland Entrance": [("Occupied Highlands", "occupied"), ("Gang Highlands", None)],
                        "occupied": [("the own Gang's Highland %d" % n, self.into(n)) for n in ours]
                        + [("Sunfield Gang's Highland %d" % n, self.into(n)) for n in held or []],
                        "Teleportation circle": [("Return to Main mansion", self.home)]}
        names = list(self.gangs)
        pages_of = [names[i:i + per_page] for i in range(0, len(names), per_page)] or [[]]
        for i, chunk in enumerate(pages_of, 1):
            rows: list[Entry] = [("%d; %s; leader: Someone; has 4 Gang Highlands and 3 occupied Highlands"
                                  % ((i - 1) * per_page + j + 1, gang), "gang:" + gang) for j, gang in enumerate(chunk)]
            if i < len(pages_of):
                rows.append(("Next page: %d" % (i + 1), "gangs%d" % (i + 1)))
            pages["gangs%d" % i] = rows
        for gang, highlands in self.gangs.items():
            listed: list[Entry] = [("Gang Highlands", None)]
            listed += [(ROW % (n, t, w) + ("; Occupied by the %s gang" % taken[n] if n in taken else ""),
                        "pick:%d" % n) for n, (t, w) in highlands.items()]
            pages["gang:" + gang] = listed
            for n in highlands:
                pages["pick:%d" % n] = [("Please select", None), ("Hit Crystal Turret", self.hit(n, "crystal turret")),
                                        ("Hit Wall barricade", self.hit(n, "Wall barricade"))]
        self.g = world(pages, {"gang_entrance": "gate"}, arnebia=0, map_id=INNER)
        self.g.a = Agent(self.g)       # type: ignore[assignment]
        self.g.chat = []               # type: ignore[attr-defined]
        self.g.key = self.key          # type: ignore[attr-defined]
        self.plain_dialog = self.g.dialog
        self.g.dialog = self.dialog    # type: ignore[method-assign]

    def key(self, k: str, ms: int = 60) -> None:
        self.opened += 1
        self.g.page = "action"

    def action_page(self, g: Game) -> list[Entry]:
        return [("Action menu; lag 120", None),
                ("Wolves team", "members") if self.team else ("Create a team", None), ("friends", "friends")]

    def friends_page(self, g: Game) -> list[Entry]:
        return [("%s; Elf; female ; level 69" % name, None) for name, _pid in self.friends] \
            or [("No friends yet", None)]

    def members_page(self, g: Game) -> list[Entry]:
        return [("%s;%d" % member, None) for member in self.team]

    def dialog(self) -> dict[str, Any]:
        d = self.plain_dialog()
        if self.g.page == "friends":          # a friend's row carries their id in its cmd
            for row, (_name, pid) in zip(d["top"]["rows"], self.friends):
                row[0]["cmd"] = [32, 10, pid, 0]
        return d

    def into(self, number: int) -> Any:
        def act(g: Game) -> None:
            self.here = number
            g.mid = HIGHLAND
            g.view = [npc("Teleportation circle", 30, 2), npc(TURRET, 30, 28)]
        return act

    def home(self, g: Game) -> None:
        g.mid = INNER

    def turret(self, g: Game) -> list[Entry]:
        return [("the completeness is 95.0%", None), ("repair", None), ("Fire", self.fire)]

    def fire(self, g: Game) -> str | None:
        if self.here not in self.keeps:
            g.say("You are not the turret administer")
            return None
        return "aim"

    def tell(self, line: str) -> None:
        self.g.chat.append({"channel": 10, "name": "", "text": line})    # type: ignore[attr-defined]

    def hit(self, n: int, part: str) -> Any:
        def act(g: Game) -> None:
            if self.here in self.fired:
                g.say("already fired today")
                return None
            self.fired[self.here] = "%d %s" % (n, part)
            self.tell("Hero shelled the %s of Highland %d" % (part, n))
        return act

    def area_page(self, g: Game) -> list[Entry]:
        rows: list[Entry] = [("%s lake; currently %d people online" % (OWN_GANG, len(self.area)), None)]
        for i, text in enumerate(self.area):
            rows.append((text, self.confirm(text.split(";")[0])) if ";" in text else (text, None))
            del i
        return rows

    def confirm(self, player: str) -> Any:
        def ask(g: Game) -> str:
            def shoot(g: Game) -> None:
                if self.here in self.fired:
                    g.say("already fired today")
                    return None
                self.fired[self.here] = player
                self.tell("%s was killed by a shell from highland %d" % (player, self.here))
            g.pages["confirm"] = [("Are you sure you want to shoot?", None), ("Confirm", shoot), ("cancel", None)]
            return "confirm"
        return ask


def fire_cfg(**over: Any) -> dict[str, Any]:
    return cfg(**{"fire": True, "fire_turrets": [80], "fire_targets": [{"gang": "Northwind", "highland": 7}], **over})


FOREIGN = "Visitor;22; can be bombarded; Priest;male ; level 16; Foreign player"
SHELTERED = "Stranger;33; in non-shelled areas; Mage;female ; level 40; Foreign player"
OUR_OWN = "Friend;11; in non-shelled areas; Mage;female ; level 89; own gang player"
FIRST_TRY = " - tried 1 of 3 times today; the next chores run tries again"


# ---------------------------------------------------------------------------------------- settings
def test_bad_settings_fall_back_to_safe_values() -> None:
    s = tf.settings_of({"fire_turrets": [80, "67", 80, -1, "x"], "fire_aim": "everyone", "fire_part": 3,
                        "fire_limit": 500, "fire_targets": [{"gang": " North  wind ", "highland": "7"},
                                                            {"gang": "", "highland": 8}, "junk"],
                        "fire_spare": ["Ally", "ally", ""]})
    assert s.turrets == [80, 67] and s.aim == "other" and s.part == "turret" and s.limit == 100
    assert s.targets == [tf.Target("North wind", 7)] and s.spare == ["Ally"] and s.area == "lake"
    assert tf.settings_of({}).limit == tf.DEFAULT_LIMIT


def test_firing_is_due_only_with_a_turret_and_something_to_aim_at() -> None:
    assert not chores.wanted(cfg(fire=True, fire_turrets=[80]), "firing")            # no target listed
    assert chores.wanted(cfg(fire=True, fire_turrets=[80], fire_aim="own"), "firing")
    assert chores.wanted(fire_cfg(), "firing")
    assert not chores.wanted(fire_cfg(fire=False), "firing")
    assert not chores.wanted(cfg(fire=True, fire_aim="own"), "firing")               # no turret listed
    assert "firing" not in chores.due("Nobody", cfg())


# ---------------------------------------------------------------------------------------- deciding
def test_a_gangs_highlands_are_read_from_its_list() -> None:
    text = " | ".join(["Gang Highlands", ROW % (7, 99.0, 100.0), "Hit Crystal Turret", ROW % (171, 95.0, 92.5)])
    assert tf.parse_highlands(text) == {7: (99.0, 100.0, None), 171: (95.0, 92.5, None)}


def test_a_highland_another_gang_occupies_is_read_with_its_occupier() -> None:
    text = " | ".join([ROW % (11, 95.0, 85.0) + "; Occupied by the Sunfield gang", "Hit Crystal Turret",
                       ROW % (109, 96.0, 100.0)])
    assert tf.parse_highlands(text) == {11: (95.0, 85.0, "Sunfield"), 109: (96.0, 100.0, None)}


def test_an_occupied_highland_is_skipped_unless_its_entry_says_fire(world: type[Game]) -> None:
    gangs = {"Northwind": {11: (95.0, 85.0), 109: (96.0, 100.0)}}
    t = Turrets(world, ours=[80], keeps=[80], gangs=gangs, occupied={11: "Sunfield"})
    two = [{"gang": "Northwind", "highland": 11}, {"gang": "Northwind", "highland": 109}]
    out = chores.run(as_bot(t.g), fire_cfg(fire_targets=two))
    assert t.fired == {80: "109 crystal turret"}, out
    assert any("occupied by the Sunfield gang: its owner has changed" in ln for ln in t.g.lines)


def test_an_occupied_highland_is_fired_at_when_its_entry_says_so(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], gangs={"Northwind": {11: (95.0, 85.0)}}, occupied={11: "Sunfield"})
    out = chores.run(as_bot(t.g), fire_cfg(fire_fallback=[{"gang": "Northwind", "highland": 11, "occupied": True}],
                                           fire_targets=[]))
    assert t.fired == {80: "11 crystal turret"}, out


def test_fire_when_occupied_is_saved_and_shown() -> None:
    got = tf.targets([{"gang": "A", "highland": 1, "occupied": True}, {"gang": "A", "highland": 2, "occupied": "yes"}])
    assert [t.occupied for t in got] == [True, False]
    assert tf.saved_targets(got) == [{"gang": "A", "highland": 1, "occupied": True}, {"gang": "A", "highland": 2}]
    assert tf.target_line(tf.Target("A", 1, 80, True)) == "A, highland 1 - paired with our turret in highland 80 - fires even if occupied"


@pytest.mark.parametrize("part, turret, wall, limit, want", [
    ("turret", 60.0, 100.0, 50.0, "turret"),
    ("turret", 50.0, 100.0, 50.0, None),          # at the limit: left alone
    ("wall", 100.0, 40.0, 50.0, None),
    ("wall", 100.0, 40.0, None, "wall"),          # the random gangs: no limit
    ("highest", 60.0, 80.0, 50.0, "wall"),
    ("highest", 80.0, 80.0, 50.0, "wall"),        # the same: the wall
    ("highest", 30.0, 45.0, 50.0, None),          # the higher one is at the limit too
    ("highest", 0.0, 0.0, None, "wall"),          # both at 0 (a random gang): the wall
    ("highest", 0.0, 0.0, 50.0, None),            # both at 0 (a target): below the limit
])
def test_the_part_to_hit(part: str, turret: float, wall: float, limit: float | None, want: str | None) -> None:
    assert tf.choose_part(part, turret, wall, limit) == want


def test_only_a_foreign_player_who_can_be_shot_is_picked() -> None:
    players = tf.parse_players(["%s lake; currently 3 people online" % OWN_GANG, "Are you sure you want to shoot?",
                                OUR_OWN, SHELTERED, FOREIGN])
    assert [p.name for p in players] == ["Friend", "Stranger", "Visitor"]
    assert tf.pick_player(players, []) == players[2]
    assert tf.pick_player(players, ["visitor"]) is None           # spared, whatever the case
    assert tf.pick_player(players[:2], []) is None


def test_the_games_words() -> None:
    assert tf.answer(["You are not the turret administer"]) == tf.NOT_KEEPER_
    assert tf.answer(["already fired today"]) == tf.ALREADY
    assert tf.answer(["sent"]) is None
    assert tf.shelled("Hero", "turret", 7).search("Hero shelled the crystal turret of Highland 7")
    assert not tf.shelled("Hero", "turret", 7).search("Other shelled the crystal turret of Highland 7")
    assert not tf.shelled("Hero", "turret", 7).search("Hero shelled the crystal turret of Highland 71")
    assert tf.shelled("Hero", "wall", 7).search("Hero shelled the Wall barricade of Highland 7")
    assert tf.killed("Visitor", 67).search("Visitor was killed by a shell from highland 67")


# ---------------------------------------------------------------------------------------- in the game
def test_a_kept_turret_fires_at_the_target_and_is_written_down(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80])
    out = chores.run(as_bot(t.g), fire_cfg())
    assert t.fired == {80: "7 crystal turret"}
    assert out == [("firing", "turret 80: fired at Northwind, highland 7 (Crystal Turret)")]
    assert tf.fired_today("Hero") == {"80": out[0][1]}
    assert t.g.mid == INNER                                       # back through the Teleportation circle
    assert chores.run(as_bot(t.g), fire_cfg())[0][1] == "every turret has fired today"


def test_a_turret_this_character_doesnt_keep_is_said_and_not_tried_again(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80])
    out = chores.run(as_bot(t.g), fire_cfg(fire_turrets=[67, 80]))
    assert "turret 67: this character isn't its keeper" in out[0][1] and t.fired == {80: "7 crystal turret"}
    assert set(tf.fired_today("Hero")) == {"67", "80"}


def test_a_turret_that_already_fired_is_written_down(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.fired[80] = "by hand"
    out = chores.run(as_bot(t.g), fire_cfg())
    assert out[0][1] == "turret 80: already fired today" and "80" in tf.fired_today("Hero")


def test_a_target_at_the_limit_goes_to_the_next_target(world: type[Game]) -> None:
    gangs = {"Northwind": {7: (40.0, 100.0), 57: (90.0, 90.0)}}
    t = Turrets(world, ours=[80], keeps=[80], gangs=gangs)
    c = fire_cfg(fire_targets=[{"gang": "Northwind", "highland": 7}, {"gang": "Northwind", "highland": 57}])
    chores.run(as_bot(t.g), c)
    assert t.fired == {80: "57 crystal turret"}


def test_every_target_at_the_limit_goes_to_the_random_gangs(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], gangs={"Northwind": {7: (40.0, 100.0)}, "Riverfolk": {12: (10.0, 10.0)}})
    c = fire_cfg(fire_fallback=[{"gang": "Riverfolk", "highland": 12}])
    out = chores.run(as_bot(t.g), c)
    assert t.fired == {80: "12 crystal turret"}, out                 # the random gang: no limit
    assert any("at or below 50%" in ln for ln in t.g.lines)


def test_a_highland_with_another_owner_is_skipped_and_said(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], gangs={"Northwind": {57: (90.0, 90.0)}})
    out = chores.run(as_bot(t.g), fire_cfg())
    assert t.fired == {} and out[0][1] == (
        "turret 80: no highland in the lists can be hit today (highland 7 isn't in Northwind's list - skipped)"
        + FIRST_TRY)
    assert any("highland 7 isn't in Northwind's list" in ln for ln in t.g.lines)
    assert tf.fired_today("Hero") == {}                           # tried again on the next run


def test_the_gang_name_must_match_its_capitals(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    out = chores.run(as_bot(t.g), fire_cfg(fire_targets=[{"gang": "northwind", "highland": 7}]))
    assert t.fired == {} and out[0][1].startswith("turret 80: no highland in the lists can be hit today (")
    assert "no gang named northwind" in out[0][1]
    assert any("no gang named northwind" in ln for ln in t.g.lines)


def test_a_gang_on_a_later_page_is_found(world: type[Game]) -> None:
    gangs: dict[str, dict[int, tuple[float, float]]] = {"Gang%d" % i: {} for i in range(25)}
    gangs["Riverfolk"] = {12: (80.0, 70.0)}
    t = Turrets(world, ours=[80], keeps=[80], gangs=gangs)
    chores.run(as_bot(t.g), fire_cfg(fire_targets=[{"gang": "Riverfolk", "highland": 12}], fire_part="highest"))
    assert t.fired == {80: "12 crystal turret"} and "Next page: 2" in t.g.chosen


def test_the_wall_is_hit_when_chosen(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    chores.run(as_bot(t.g), fire_cfg(fire_part="wall", fire_limit=99))
    assert t.fired == {80: "7 Wall barricade"}


def test_our_area_shoots_the_foreign_player_who_can_be_shot(world: type[Game]) -> None:
    t = Turrets(world, ours=[67], keeps=[67], area=[OUR_OWN, SHELTERED, FOREIGN])
    out = chores.run(as_bot(t.g), cfg(fire=True, fire_turrets=[67], fire_aim="own", fire_area="lake"))
    assert t.fired == {67: "Visitor"} and "Aim at the lake" in t.g.chosen
    assert out[0][1] == "turret 67: fired at Visitor at the lake"


def test_the_herbal_garden_is_aimed_at_as_the_game_words_it(world: type[Game]) -> None:
    t = Turrets(world, ours=[67], keeps=[67], area=[FOREIGN])
    out = chores.run(as_bot(t.g), cfg(fire=True, fire_turrets=[67], fire_aim="own", fire_area="herbal garden"))
    assert t.fired == {67: "Visitor"} and "Aim at the herb garden" in t.g.chosen, out


def test_an_area_our_gang_doesnt_have_is_said(world: type[Game]) -> None:
    t = Turrets(world, ours=[67], keeps=[67], area=[FOREIGN])
    t.g.pages["own"] = [("Aim at the main mansion", "area"), ("Aim at the lake", "area")]
    out = chores.run(as_bot(t.g), cfg(fire=True, fire_turrets=[67], fire_aim="own", fire_area="mining area"))
    assert t.fired == {} and "our gang may not have that area" in out[0][1], out


def test_nobody_to_shoot_fires_nothing_and_tries_again_later(world: type[Game]) -> None:
    t = Turrets(world, ours=[67], keeps=[67], area=[OUR_OWN, FOREIGN])
    out = chores.run(as_bot(t.g), cfg(fire=True, fire_turrets=[67], fire_aim="own", fire_spare=["Visitor"]))
    assert t.fired == {} and out[0][1] == "turret 67: nobody at the lake can be shot now" + FIRST_TRY
    assert tf.fired_today("Hero") == {} and chores.due("Hero", cfg(fire=True, fire_turrets=[67], fire_aim="own"))


def test_check_only_fires_nothing(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80, 67], area=[FOREIGN])
    out = chores.run(as_bot(t.g), fire_cfg(fire_turrets=[80]), check_only=True)
    assert t.fired == {} and out[0][1] == "turret 80: would hit Northwind, highland 7 (Crystal Turret)"
    out = chores.run(as_bot(t.g), cfg(fire=True, fire_turrets=[67], fire_aim="own"), check_only=True)
    assert t.fired == {} and out[0][1] == "turret 67: would shoot Visitor at the lake"
    assert tf.fired_today("Hero") == {}


def test_a_shot_the_game_doesnt_confirm_is_tried_again(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.tell = lambda line: None                                    # no chat line comes
    out = chores.run(as_bot(t.g), fire_cfg())
    assert "didn't confirm it" in out[0][1] and tf.fired_today("Hero") == {}
    out = chores.run(as_bot(t.g), fire_cfg())                     # the next run: the game refuses
    assert out[0][1] == "turret 80: already fired today" and "80" in tf.fired_today("Hero")


def test_construction_fires_in_the_highlands_it_visits(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.g.pages[TURRET] = repairable(t)
    out = chores.run(as_bot(t.g), fire_cfg(construction=1))
    assert t.fired == {80: "7 crystal turret"}
    assert [c for c, _n in out] == ["construction", "firing"]
    assert out[1][1] == "turret 80: fired at Northwind, highland 7 (Crystal Turret)"
    assert t.g.chosen.count("the own Gang's Highland 80") == 1      # one trip for both


def test_construction_doesnt_fire_when_only_construction_is_run(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.g.pages[TURRET] = repairable(t)
    chores.run(as_bot(t.g), fire_cfg(construction=1), only=["construction"])
    assert t.fired == {}


def test_a_typed_highland_number() -> None:
    assert tf.highland_number(" 80 ") == 80
    assert tf.highland_number("0") is None and tf.highland_number("eighty") is None


def test_a_turret_not_in_our_gangs_list_is_said(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    out = chores.run(as_bot(t.g), fire_cfg(fire_turrets=[55]))
    assert out[0][1] == "turret 55: highland 55 isn't in our gang's list" + FIRST_TRY
    assert tf.fired_today("Hero") == {}


def test_no_way_into_the_highlands_is_said_and_tried_again(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    del t.g.pages["Highland Entrance"]
    out = chores.run(as_bot(t.g), fire_cfg())
    assert out[0][1].startswith("turret 80: couldn't talk to") and tf.fired_today("Hero") == {}


def test_a_gang_not_in_the_list_is_skipped_and_said(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    out = chores.run(as_bot(t.g), fire_cfg(fire_targets=[{"gang": "Nobody", "highland": 7}]))
    assert t.fired == {} and "no highland in the lists" in out[0][1]
    assert any("no gang named Nobody" in ln for ln in t.g.lines)


def test_a_gang_already_read_is_not_opened_again_to_skip(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], gangs={"Northwind": {7: (40.0, 100.0)}})
    c = fire_cfg(fire_targets=[{"gang": "Northwind", "highland": 7}, {"gang": "Northwind", "highland": 8}])
    chores.run(as_bot(t.g), c)
    assert t.g.chosen.count("Aim at other highlands") == 1 and t.fired == {}
    assert any("highland 8 isn't in Northwind's list" in ln for ln in t.g.lines)


def test_fire_that_opens_nothing_and_says_nothing_is_trouble(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.g.pages["aim"] = []
    out = chores.run(as_bot(t.g), fire_cfg())
    assert out[0][1] == ("turret 80: the turret's menu didn't show what was expected and the game said nothing"
                         + FIRST_TRY)
    assert tf.fired_today("Hero") == {} and "firing" not in chores.done_today("Hero")


def test_a_shot_without_the_agents_chat_is_unknown(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])

    class NoChat(Agent):
        def json(self, cmd: str) -> dict[str, Any]:
            if cmd.startswith("chat"):
                raise RuntimeError("unknown command")
            return super().json(cmd)
    t.g.a = NoChat(t.g)       # type: ignore[assignment]
    out = chores.run(as_bot(t.g), fire_cfg())
    assert t.fired == {80: "7 crystal turret"} and "didn't confirm it" in out[0][1]


def test_the_chore_with_every_turret_fired_today_is_finished(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    chores.put("Hero", "_fired", {"80": "turret 80: fired"})
    chores.put("Hero", "_fire_how", {"80": tf.FIRED})
    assert tf.firing(as_bot(t.g), fire_cfg(), False) == ("every turret has fired today", True)
    assert t.g.talked == []


def test_each_turret_tries_its_pair_then_the_unpaired_targets_then_the_random_gangs() -> None:
    s = tf.settings_of(fire_cfg(fire_turrets=[80, 67], fire_targets=[
        {"gang": "Northwind", "highland": 7, "turret": 67}, {"gang": "Northwind", "highland": 57},
        {"gang": "Riverfolk", "highland": 12, "turret": 80}], fire_fallback=[{"gang": "Riverfolk", "highland": 3}]))
    assert [(t.highland, limited) for t, limited in tf.order_for(s, 80)] == [(12, True), (57, True), (3, False)]
    assert [(t.highland, limited) for t, limited in tf.order_for(s, 67)] == [(7, True), (57, True), (3, False)]
    assert [t.highland for t, _l in tf.order_for(s, 99)] == [57, 3]       # no pair: never another's


def test_a_turret_can_have_several_pairs_but_only_a_listed_turret() -> None:
    got = tf.targets([{"gang": "A", "highland": 1, "turret": 80}, {"gang": "A", "highland": 2, "turret": 80},
                      {"gang": "A", "highland": 3, "turret": 55}], turrets=[80])
    assert [t.turret for t in got] == [80, 80, None]
    entries = [tf.Target("A", 1, 80), tf.Target("A", 2)]
    assert [t.turret for t in tf.pair(entries, 1, 80)] == [80, 80]
    assert [t.turret for t in tf.pair(entries, 0, None)] == [None, None]
    assert tf.saved_targets([tf.Target("A", 1, 80), tf.Target("A", 2)]) == [
        {"gang": "A", "highland": 1, "turret": 80}, {"gang": "A", "highland": 2}]
    assert tf.target_line(tf.Target("A", 1, 80)) == "A, highland 1 - paired with our turret in highland 80"
    pairs = [tf.Target("A", 1, 80), tf.Target("B", 2), tf.Target("C", 3, 80)]
    assert tf.turret_line(80, pairs) == "Highland 80 - paired with: A highland 1, C highland 3"
    assert tf.turret_line(67, pairs) == "Highland 67"


def test_two_turrets_fire_at_their_own_pairs(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80, 67], gangs={"Northwind": {7: (90.0, 90.0), 57: (90.0, 90.0)}})
    out = chores.run(as_bot(t.g), fire_cfg(fire_turrets=[80, 67], fire_targets=[
        {"gang": "Northwind", "highland": 7, "turret": 67}, {"gang": "Northwind", "highland": 57, "turret": 80}]))
    assert t.fired == {80: "57 crystal turret", 67: "7 crystal turret"}, out


def test_a_turret_tries_its_pairs_in_list_order(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], gangs={"Northwind": {7: (20.0, 90.0), 55: (90.0, 90.0), 8: (90.0, 90.0)}})
    chores.run(as_bot(t.g), fire_cfg(fire_targets=[
        {"gang": "Northwind", "highland": 8}, {"gang": "Northwind", "highland": 7, "turret": 80},
        {"gang": "Northwind", "highland": 55, "turret": 80}]))
    assert t.fired[80] == "55 crystal turret"                               # 7 at the limit; its pairs before 8


def test_a_pair_at_the_limit_goes_to_the_unpaired_target(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], gangs={"Northwind": {7: (90.0, 90.0), 57: (20.0, 90.0), 8: (90.0, 90.0)}})
    chores.run(as_bot(t.g), fire_cfg(fire_turrets=[80, 67], fire_targets=[
        {"gang": "Northwind", "highland": 7, "turret": 67}, {"gang": "Northwind", "highland": 57, "turret": 80},
        {"gang": "Northwind", "highland": 8}]))
    assert t.fired[80] == "8 crystal turret"                                # never 67's pair, highland 7


def test_a_turret_added_later_the_same_day_still_fires(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80, 67])
    chores.run(as_bot(t.g), fire_cfg())
    out = chores.run(as_bot(t.g), fire_cfg(fire_turrets=[80, 67]))
    assert t.fired == {80: "7 crystal turret", 67: "7 crystal turret"}, out


def test_an_old_refusal_isnt_taken_for_a_new_one(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.g.say("already fired today")                                 # said before this run
    chores.run(as_bot(t.g), fire_cfg())
    assert t.fired == {80: "7 crystal turret"}


def test_a_refusal_when_the_player_is_chosen_is_written_down(world: type[Game]) -> None:
    t = Turrets(world, ours=[67], keeps=[67], area=[FOREIGN])

    def refuse(g: Game) -> None:
        g.say("already fired today")
    t.confirm = lambda player: refuse                             # type: ignore[method-assign]
    t.g.pages["area"] = t.area_page
    out = chores.run(as_bot(t.g), cfg(fire=True, fire_turrets=[67], fire_aim="own"))
    assert out[0][1] == "turret 67: already fired today" and "67" in tf.fired_today("Hero")


def test_a_failed_try_on_constructions_visit_is_tried_again_by_the_chore(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.g.pages[TURRET] = repairable(t)
    tries: list[int] = []
    real = t.fire

    def flaky(g: Game) -> str | None:
        tries.append(1)
        return None if len(tries) == 1 else real(g)                # the first Fire opens nothing
    t.fire = flaky                                                  # type: ignore[method-assign]
    t.g.pages[TURRET] = repairable(t)
    out = chores.run(as_bot(t.g), fire_cfg(construction=1))
    assert t.fired == {80: "7 crystal turret"} and len(tries) == 2, out


def repairable(t: Turrets) -> Page:
    repaired: list[int] = []

    def repair(g: Game) -> None:
        repaired.append(t.here)

    def page(g: Game) -> list[Entry]:
        if repaired:
            return [("You've repaired the crystal turret today", None), ("Fire", t.fire)]
        return [("the completeness is 95.0%", None), ("repair", repair), ("Fire", t.fire)]
    return page


# ---------------------------------------------------------------------------------------- the window
def quiet(*_args: object, **_kw: object) -> None:
    """A message box nobody needs to see in a test."""


def test_the_gang_turrets_page_saves_what_was_set(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer import settings
    from unclefarmer.gui.chores import ChoresDialog

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    dlg = ChoresDialog(frame, "Hero")
    try:
        assert not dlg.fire.GetValue() and dlg.aim.GetSelection() == 1    # other gangs' highlands
        assert not dlg.aim.IsEnabled() and not dlg.limit.IsEnabled()      # greyed until firing is ticked
        answers = iter([80, tf.Target("Northwind", 7), tf.Target("Northwind", 7)])
        monkeypatch.setattr(dlg, "ask_turret", lambda: next(answers))
        monkeypatch.setattr(dlg, "ask_target", lambda: next(answers))
        dlg.turrets.ask, dlg.targets.ask = dlg.ask_turret, dlg.ask_target
        monkeypatch.setattr("unclefarmer.gui.chores.info", quiet)
        ticked(dlg, True)
        assert not dlg.area.IsEnabled() and dlg.limit.IsEnabled()
        dlg.turrets.on_add(wx.CommandEvent())
        dlg.targets.on_add(wx.CommandEvent())
        dlg.targets.on_add(wx.CommandEvent())                       # the same one again: not added twice
        assert dlg.targets.list.GetStrings() == ["Northwind, highland 7"]
        dlg.part.SetSelection(2)
        dlg.limit.SetValue(30)
        done: list[int] = []
        monkeypatch.setattr(dlg, "EndModal", done.append)
        dlg.done(wx.ID_OK)
        assert done == [wx.ID_OK]
        saved = chores.config(settings.load_profile("Hero"))
        assert saved["fire"] and saved["fire_turrets"] == [80] and saved["fire_part"] == "highest"
        assert saved["fire_limit"] == 30 and saved["fire_targets"] == [{"gang": "Northwind", "highland": 7}]
        assert chores.wanted(saved, "firing")
        more = iter([tf.Target("Riverfolk", 12)])
        dlg.targets.ask = lambda: next(more)
        dlg.targets.on_add(wx.CommandEvent())
        dlg.targets.move(-1)                                         # Riverfolk first now
        assert [x.gang for x in dlg.targets.items] == ["Riverfolk", "Northwind"]

        class Choice:
            def __init__(self, *_a: object) -> None:
                self.chosen = 1

            def SetSelection(self, i: int) -> None:  # noqa: N802 (wx's name)
                pass

            def ShowModal(self) -> int:  # noqa: N802 (wx's name)
                return wx.ID_OK

            def GetSelection(self) -> int:  # noqa: N802 (wx's name)
                return self.chosen

            def Destroy(self) -> None:  # noqa: N802 (wx's name)
                pass
        monkeypatch.setattr("unclefarmer.gui.chores.wx.SingleChoiceDialog", Choice)
        dlg.on_pair(wx.CommandEvent())                               # Riverfolk 12 with turret 80
        assert dlg.targets.list.GetStrings()[0] == "Riverfolk, highland 12 - paired with our turret in highland 80"
        assert dlg.turrets.list.GetStrings() == ["Highland 80 - paired with: Riverfolk highland 12"]
        dlg.done(wx.ID_OK)
        saved = chores.config(settings.load_profile("Hero"))
        assert saved["fire_targets"][0] == {"gang": "Riverfolk", "highland": 12, "turret": 80}
        dlg.aim.SetSelection(0)
        dlg.sync_aim()
        assert dlg.area.IsEnabled() and not dlg.limit.IsEnabled() and not dlg.targets.list.IsEnabled()
    finally:
        dlg.Destroy()
        frame.Destroy()
        app.Yield()


def ticked(dlg: Any, on: bool) -> None:
    """The box pressed, as the player does it (SetValue alone tells nobody)."""
    import wx
    dlg.fire.SetValue(on)
    event = wx.CommandEvent(wx.wxEVT_CHECKBOX, dlg.fire.GetId())
    event.SetInt(int(on))
    dlg.fire.GetEventHandler().ProcessEvent(event)


def test_the_turret_settings_are_greyed_while_firing_is_unticked_and_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer import settings
    from unclefarmer.gui.chores import ChoresDialog

    p = settings.load_profile("Hero")
    p["chores"] = fire_cfg(fire=False, fire_turrets=[80], fire_part="highest", fire_limit=30, fire_area="herbal garden",
                           fire_spare=["typed"], fire_spare_who="friends",
                           fire_targets=[{"gang": "Northwind", "highland": 7}],
                           fire_fallback=[{"gang": "Wild", "highland": 3}])
    settings.save_profile("Hero", p)
    before = chores.config(settings.load_profile("Hero"))
    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    dlg = ChoresDialog(frame, "Hero")

    def fields() -> list[bool]:
        lists = (dlg.turrets, dlg.targets, dlg.fallback, dlg.spare)
        return [w.IsEnabled() for w in (dlg.aim, dlg.area, dlg.who, dlg.part, dlg.limit)] + [
            w.IsEnabled() for each in lists for w in (each.list, *each.buttons)]
    try:
        assert dlg.fire.IsEnabled() and not any(fields())
        ticked(dlg, True)                                # aimed at other gangs: all but the area's own
        assert dlg.aim.IsEnabled() and dlg.part.IsEnabled() and dlg.targets.list.IsEnabled()
        assert dlg.turrets.list.IsEnabled() and not dlg.area.IsEnabled() and not dlg.spare.list.IsEnabled()
        dlg.aim.SetSelection(0)
        dlg.sync_aim()
        assert dlg.area.IsEnabled() and dlg.who.IsEnabled() and dlg.spare.list.IsEnabled()
        assert not dlg.part.IsEnabled() and not dlg.targets.list.IsEnabled()
        ticked(dlg, False)
        assert not any(fields())
        dlg.aim.SetSelection(1)
        done: list[int] = []
        monkeypatch.setattr(dlg, "EndModal", done.append)
        dlg.done(wx.ID_OK)
        assert done == [wx.ID_OK]
        saved = chores.config(settings.load_profile("Hero"))
        for key in ("fire", "fire_turrets", "fire_aim", "fire_part", "fire_limit", "fire_area", "fire_spare",
                    "fire_spare_who", "fire_targets", "fire_fallback"):
            assert saved[key] == before[key], key
    finally:
        dlg.Destroy()
        frame.Destroy()
        app.Yield()


def test_firing_ticked_without_a_turret_isnt_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui.chores import ChoresDialog

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    dlg = ChoresDialog(frame, "Hero")
    try:
        said: list[str] = []
        def error(parent: object, message: str, title: str | None = None) -> None:
            said.append(message)

        def end(code: int) -> None:
            said.append("closed")
        monkeypatch.setattr("unclefarmer.gui.chores.error", error)
        monkeypatch.setattr(dlg, "EndModal", end)
        dlg.fire.SetValue(True)
        dlg.done(wx.ID_OK)
        assert said == ["Add a turret this character keeps, or untick firing."]
    finally:
        dlg.Destroy()
        frame.Destroy()
        app.Yield()


def test_the_add_window_asks_whether_to_fire_when_occupied(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui.chores import ChoresDialog, TargetDialog

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None)
    errors: list[object] = []
    def said(*a: object, **_k: object) -> None:
        errors.append(a)
    monkeypatch.setattr("unclefarmer.gui.chores.error", said)
    d = TargetDialog(frame)
    try:
        monkeypatch.setattr(d, "EndModal", quiet)
        d.gang.SetValue("  Northwind ")
        d.number.SetValue("eleven")
        d.on_ok(wx.CommandEvent())
        assert d.target is None and len(errors) == 1                  # not a number: said, kept open
        d.number.SetValue("11")
        d.occupied.SetValue(True)
        d.on_ok(wx.CommandEvent())
        assert d.target is not None and d.target == tf.Target("Northwind", 11) and d.target.occupied
    finally:
        d.Destroy()
    dlg = ChoresDialog(frame, "Hero")
    try:
        dlg.fallback.items = [tf.Target("Northwind", 11)]
        dlg.fallback.fill(0)
        dlg.toggle(dlg.fallback)
        assert dlg.fallback.items[0].occupied
        assert dlg.fallback.list.GetStrings() == ["Northwind, highland 11 - fires even if occupied"]
        dlg.toggle(dlg.fallback)
        assert not dlg.fallback.items[0].occupied
    finally:
        dlg.Destroy()
        frame.Destroy()
        del app


def test_a_turret_in_a_highland_our_gang_occupies_fires_too(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[95], held=[95])          # listed as "Sunfield Gang's Highland 95"
    out = chores.run(as_bot(t.g), fire_cfg(fire_turrets=[95]))
    assert t.fired == {95: "7 crystal turret"}, out


# ---------------------------------------------------------------------------------------- after the review
def test_a_target_that_is_one_of_our_turrets_highlands_is_never_fired_at(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 7], keeps=[80])
    c = fire_cfg(fire_turrets=[80, 7], fire_targets=[{"gang": "Northwind", "highland": 7, "occupied": True}])
    chores.run(as_bot(t.g), c)
    assert 7 not in {int(v.split()[0]) for v in t.fired.values()}
    assert any("one our gang holds - never fired at" in ln for ln in t.g.lines)


def test_a_target_our_gang_now_holds_is_never_fired_at_even_when_set_to_fire_when_occupied(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], held=[7])          # we took highland 7 since the entry was made
    out = chores.run(as_bot(t.g), fire_cfg(fire_targets=[{"gang": "Northwind", "highland": 7, "occupied": True}]))
    assert t.fired == {}, out
    assert any("highland 7 is one our gang holds" in ln for ln in t.g.lines)


def test_a_turret_that_keeps_failing_is_left_for_the_day_after_three_runs(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    c = fire_cfg(fire_turrets=[55])                               # a mistyped number: never in our list
    for _ in range(tf.MOST_TRIES - 1):
        chores.run(as_bot(t.g), c)
        assert tf.fired_today("Hero") == {}                       # tried again on the next run
    out = chores.run(as_bot(t.g), c)
    assert "left until the next game day" in out[0][1] and "55" in tf.fired_today("Hero")
    talked = len(t.g.talked)
    assert chores.run(as_bot(t.g), c)[0][1] == out[0][1]          # never "every turret has fired": it didn't
    assert len(t.g.talked) == talked                              # and no more trips today


def test_check_only_never_counts_a_try(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    for _ in range(tf.MOST_TRIES + 1):
        chores.run(as_bot(t.g), fire_cfg(fire_turrets=[55]), check_only=True)
    assert tf.tries_today("Hero") == {} and tf.fired_today("Hero") == {}


def test_a_turret_taken_off_frees_its_pairs() -> None:
    entries = [tf.Target("Northwind", 7, turret=80), tf.Target("Riverfolk", 12, turret=67), tf.Target("Sunfield", 3)]
    got = tf.unpaired(entries, [67])
    assert [x.turret for x in got] == [None, 67, None]
    assert [x.turret for x in tf.unpaired(entries, [80, 67])] == [80, 67, None]


def test_a_target_on_the_second_page_of_its_gang_s_highlands_is_hit(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], gangs={"Northwind": {57: (90.0, 90.0), 7: (99.0, 100.0)}})
    first = listed_rows(t, "gang:Northwind")
    t.g.pages["gang:Northwind"] = [e for e in first if "highland 7," not in e[0]] + [("Next page: 2", "gang:Northwind:2")]
    t.g.pages["gang:Northwind:2"] = [first[0]] + [e for e in first if "highland 7," in e[0]]
    out = chores.run(as_bot(t.g), fire_cfg())
    assert t.fired == {80: "7 crystal turret"}, out


def test_a_highland_our_gang_holds_on_a_later_page_of_our_list_is_never_fired_at(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], held=[7])
    rows = listed_rows(t, "occupied")
    t.g.pages["occupied"] = [r for r in rows if "Highland 7" not in r[0]] + [("Next page: 2", "occupied2")]
    t.g.pages["occupied2"] = [r for r in rows if "Highland 7" in r[0]]
    out = chores.run(as_bot(t.g), fire_cfg(fire_targets=[{"gang": "Northwind", "highland": 7, "occupied": True}]))
    assert t.fired == {}, out
    assert any("highland 7 is one our gang holds" in ln for ln in t.g.lines)


def test_an_area_s_player_list_that_never_shows_is_trouble_not_nobody(world: type[Game]) -> None:
    t = Turrets(world, ours=[67], keeps=[67])
    t.g.pages["area"] = [("Please wait", None)]
    out = chores.run(as_bot(t.g), cfg(fire=True, fire_turrets=[67], fire_aim="own"))
    assert "didn't show" in out[0][1] and t.fired == {}
    assert tf.tries_today("Hero") == {"67": 1}


def test_firing_stays_due_while_a_listed_turret_hasn_t_fired_today(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80, 67])
    chores.run(as_bot(t.g), fire_cfg())
    assert "firing" not in chores.due("Hero", fire_cfg())
    assert "firing" in chores.due("Hero", fire_cfg(fire_turrets=[80, 67]))     # 67 added later that day


def listed_rows(t: Turrets, key: str) -> list[Entry]:
    """A page of the pretend game that is a plain list of entries (not one made when it opens)."""
    got = t.g.pages[key]
    assert not callable(got)
    return got


# ---------------------------------------------------------------------------------------- written off
def test_a_turret_written_off_says_what_happened_not_that_it_fired(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    c = fire_cfg(fire_targets=[{"gang": "northwind", "highland": 7}])     # wrong capitals
    for _ in range(tf.MOST_TRIES):
        chores.run(as_bot(t.g), c)
    note = chores.run(as_bot(t.g), c)[0][1]
    assert "no gang named northwind" in note and "left until the next game day" in note
    assert "every turret" not in note
    assert chores.done_today("Hero")["firing"]["note"] == note


def test_a_turret_that_isnt_ours_is_never_called_fired(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80])
    c = fire_cfg(fire_turrets=[67, 80])
    first = chores.run(as_bot(t.g), c)[0][1]
    again = chores.run(as_bot(t.g), c)[0][1]
    assert again == first and "isn't its keeper" in again and "every turret" not in again


def test_an_older_list_without_why_is_told_as_it_was(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    chores.put("Hero", "_fired", {"80": "turret 80: written by an older version"})
    assert tf.firing(as_bot(t.g), fire_cfg(), False) == ("turret 80: written by an older version", True)
    assert t.g.talked == []


def written_off(t: Turrets, cfg_: dict[str, Any]) -> None:
    for _ in range(tf.MOST_TRIES):
        chores.run(as_bot(t.g), cfg_)


def test_check_only_looks_again_at_a_turret_written_off(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    written_off(t, fire_cfg(fire_targets=[{"gang": "northwind", "highland": 7}]))
    before = tf.fired_today("Hero")
    out = chores.run(as_bot(t.g), fire_cfg(), check_only=True)        # the name corrected
    assert out[0][1] == "turret 80: would hit Northwind, highland 7 (Crystal Turret)" and t.fired == {}
    assert tf.fired_today("Hero") == before


def test_check_only_doesnt_go_back_to_a_turret_that_fired(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    chores.run(as_bot(t.g), fire_cfg())
    talked = len(t.g.talked)
    out = chores.run(as_bot(t.g), fire_cfg(), check_only=True)
    assert out[0][1].startswith("every turret has fired today") and len(t.g.talked) == talked


def test_new_settings_make_written_off_turrets_due_again_but_not_fired_ones(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80])
    c = fire_cfg(fire_turrets=[67, 80, 55])                          # 67 isn't ours to fire, 55 isn't listed
    chores.run(as_bot(t.g), c)
    assert set(tf.fired_today("Hero")) == {"67", "80"} and tf.tries_today("Hero") == {"55": 1}
    tf.forget_tries("Hero")
    assert set(tf.fired_today("Hero")) == {"80"} and set(tf.how_today("Hero")) == {"80"}
    assert tf.tries_today("Hero") == {} and "firing" in chores.due("Hero", c)


def test_the_firing_settings_tell_when_they_change() -> None:
    base = fire_cfg()
    assert tf.firing_settings(base) == tf.firing_settings(dict(base, bank=True))
    for change in ({"fire_targets": [{"gang": "Northwind", "highland": 7, "occupied": True}]},
                   {"fire_limit": 20}, {"fire": False}, {"fire_turrets": [80, 67]}, {"fire_spare": ["Bob"]},
                   {"fire_targets": [{"gang": "Northwind", "highland": 7, "turret": 80}]}):
        assert tf.firing_settings(base) != tf.firing_settings(dict(base, **change)), change


# ---------------------------------------------------------------------------------------- menus that don't come
def lose(t: Turrets, page: str, prefix: str, lost: int) -> list[int]:
    """The entry of page that starts with prefix answers with nothing the first lost times."""
    asked: list[int] = []

    def wrap(nxt: Any) -> Any:
        def act(g: Game) -> Any:
            asked.append(1)
            if len(asked) <= lost:
                return None
            return nxt(g) if callable(nxt) else nxt
        return act
    t.g.pages[page] = [(text, wrap(nxt) if text.startswith(prefix) else nxt) for text, nxt in listed_rows(t, page)]
    return asked


def lose_fire(t: Turrets, lost: int) -> list[int]:
    asked: list[int] = []
    real = t.fire

    def fire(g: Game) -> str | None:
        asked.append(1)
        return None if len(asked) <= lost else real(g)
    t.fire = fire                                                   # type: ignore[method-assign]
    return asked


def lose_confirm(t: Turrets, lost: int) -> list[int]:
    asked: list[int] = []
    real = t.confirm

    def confirm(player: str) -> Any:
        ask = real(player)

        def act(g: Game) -> Any:
            asked.append(1)
            return None if len(asked) <= lost else ask(g)
        return act
    t.confirm = confirm                                             # type: ignore[method-assign]
    return asked


LOSERS: dict[str, Callable[[Turrets, int], list[int]]] = {
    "aim": lose_fire,
    "gangs": lambda t, lost: lose(t, "aim", "Aim at other", lost),
    "highlands": lambda t, lost: lose(t, "gangs1", "1;", lost),
    "popup": lambda t, lost: lose(t, "gang:Northwind", "highland 7", lost),
    "areas": lambda t, lost: lose(t, "aim", "Aim at Sunfield", lost),
    "players": lambda t, lost: lose(t, "own", "Aim at the lake", lost),
    "confirm": lose_confirm,
}


@pytest.mark.parametrize("menu", list(LOSERS))
@pytest.mark.parametrize("lost, comes", [(2, True), (3, False)])
def test_a_turret_menu_that_doesnt_come_is_asked_for_three_times(world: type[Game], menu: str, lost: int,
                                                                 comes: bool) -> None:
    own = menu in ("areas", "players", "confirm")
    t = Turrets(world, ours=[80], keeps=[80], area=[FOREIGN])
    asked = LOSERS[menu](t, lost)
    c = cfg(fire=True, fire_turrets=[80], fire_aim="own") if own else fire_cfg()
    out = chores.run(as_bot(t.g), c)
    assert len(asked) == tf.ASKS == 3, out
    pressed = t.g.chosen.count("Confirm" if own else "Hit Crystal Turret")
    if comes:
        assert t.fired and pressed == 1 and "fired at" in out[0][1], out
        assert tf.tries_today("Hero") == {}
    else:
        assert not t.fired and pressed == 0 and tf.tries_today("Hero") == {"80": 1}, out   # one try, not three
    assert any("menu didn't come - asking once more" in ln for ln in t.g.lines)


def test_a_turret_is_not_asked_again_from_another_map(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    asked: list[int] = []

    def moved(g: Game) -> None:
        asked.append(1)
        g.mid = INNER                                              # out of the highland meanwhile
    t.fire = moved                                                 # type: ignore[method-assign]
    out = chores.run(as_bot(t.g), fire_cfg())
    assert len(asked) == 1 and t.fired == {}, out


def test_a_refusal_is_never_asked_about_again(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[])
    out = chores.run(as_bot(t.g), fire_cfg())
    assert "isn't its keeper" in out[0][1] and t.g.chosen.count("Fire") == 1


def test_stop_while_a_turret_menu_is_awaited_stops(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    asked = lose_fire(t, 99)

    def sleep(s: float) -> None:
        if asked:
            t.g.stop_event.set()
            raise chores.Stopped("stopped by you")
        t.g.clock.now += s
    t.g.sleep = sleep                                              # type: ignore[method-assign]
    with pytest.raises(chores.Stopped, match="stopped by you"):
        chores.run(as_bot(t.g), fire_cfg())
    assert len(asked) == 1 and t.fired == {} and tf.tries_today("Hero") == {}


def test_a_next_page_of_highlands_that_comes_late_is_not_the_end_of_the_list(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], gangs={"Northwind": {57: (90.0, 90.0), 7: (99.0, 100.0)}})
    first = listed_rows(t, "gang:Northwind")
    due: list[float] = []

    def late(g: Game) -> None:
        due.append(g.clock.now + 2.5)
    t.g.pages["gang:Northwind"] = [e for e in first if "highland 7," not in e[0]] + [("Next page: 2", late)]
    t.g.pages["gang:Northwind:2"] = [first[0]] + [e for e in first if "highland 7," in e[0]]

    def sleep(s: float) -> None:
        t.g.clock.now += s
        if due and t.g.page is None and t.g.clock.now >= due[0]:
            t.g.page = "gang:Northwind:2"
            due.clear()
    t.g.sleep = sleep                                              # type: ignore[method-assign]
    out = chores.run(as_bot(t.g), fire_cfg())
    assert t.fired == {80: "7 crystal turret"}, out


def test_a_next_page_of_highlands_that_never_comes_is_not_a_changed_owner(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80], gangs={"Northwind": {57: (90.0, 90.0)}})
    first = listed_rows(t, "gang:Northwind")
    t.g.pages["gang:Northwind"] = first + [("Next page: 2", None)]
    out = chores.run(as_bot(t.g), fire_cfg())
    assert "the next page of Northwind's highlands didn't show" in out[0][1] and t.fired == {}
    assert not any("isn't in Northwind's list" in ln for ln in t.g.lines)


def test_a_list_of_areas_that_doesnt_come_is_said_as_such(world: type[Game]) -> None:
    t = Turrets(world, ours=[67], keeps=[67], area=[FOREIGN])
    t.g.pages["own"] = []
    out = chores.run(as_bot(t.g), cfg(fire=True, fire_turrets=[67], fire_aim="own"))
    assert "the list of areas didn't show" in out[0][1] and "may not have" not in out[0][1], out


def test_an_unconfirmed_shot_on_the_third_try_doesnt_promise_another(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.g.pages["pick:7"] = [("Please select", None), ("Hit Crystal Turret", None)]     # nothing tells of it
    out: list[tuple[str, str]] = []
    for _ in range(tf.MOST_TRIES):
        out = chores.run(as_bot(t.g), fire_cfg())
    assert out[0][1] == ("turret 80: shot at Northwind, highland 7 (Crystal Turret), but the game didn't "
                         "confirm it - tried 3 times today, left until the next game day")


def test_a_turret_written_off_on_constructions_visit_is_not_tried_again(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    chores.put("Hero", "_fire_tries", {"80": tf.MOST_TRIES - 1})
    t.g.pages[TURRET] = repairable(t)
    t.g.pages["aim"] = []                                          # "Fire" opens a menu with nothing in it
    out = chores.run(as_bot(t.g), fire_cfg(construction=1))
    assert t.g.chosen.count("Fire") == tf.ASKS and t.g.chosen.count("the own Gang's Highland 80") == 1
    assert "tried 3 times today" in out[1][1] and tf.tries_today("Hero") == {"80": 3}


# ---------------------------------------------------------------------------------------- the rest
def test_a_shot_made_just_before_the_reset_is_not_written_for_the_new_day(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    chores.put("Hero", "_shares", 1)                               # the new day's list is there
    tf.Day().record(as_bot(t.g), 80, tf.FIRED, "turret 80: fired", False, began="2000-01-01")
    assert tf.fired_today("Hero") == {} and tf.how_today("Hero") == {}


def test_our_own_new_highland_is_never_shelled_on_a_second_run(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80, 67])
    c = fire_cfg(fire_targets=[{"gang": "Northwind", "highland": 7, "occupied": True}])
    chores.run(as_bot(t.g), c)
    assert t.fired == {80: "7 crystal turret"}
    ours = listed_rows(t, "occupied")
    t.g.pages["occupied"] = ours + [("Next page: 2", "occupied2")]          # we took highland 7 since
    t.g.pages["occupied2"] = [("Sunfield Gang's Highland 7", t.into(7))]
    out = chores.run(as_bot(t.g), dict(c, fire_turrets=[80, 67]))
    assert 67 not in t.fired, out
    assert any("highland 7 is one our gang holds" in ln for ln in t.g.lines)


def test_construction_fires_on_its_visit_with_fire_even_when_occupied(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.g.pages[TURRET] = repairable(t)
    out = chores.run(as_bot(t.g), fire_cfg(construction=1,
                                           fire_targets=[{"gang": "Northwind", "highland": 7, "occupied": True}]))
    assert t.fired == {80: "7 crystal turret"} and t.g.chosen.count("the own Gang's Highland 80") == 1, out


def test_a_way_out_that_fails_keeps_the_shot_and_the_other_turrets(world: type[Game],
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80, 67])
    t.g.pages["Teleportation circle"] = []                          # the circle offers no way back
    t.g.pages["gate"] = [("enter the inner hall", t.home)]          # ... but the Gang Entrance does
    monkeypatch.setattr(crafting, "reachable_cell", stand_in(crafting.reachable_cell,
                                                             lambda b, cell: b.map_id() != HIGHLAND))
    out = chores.run(as_bot(t.g), fire_cfg(fire_turrets=[80, 67]))
    assert set(t.fired) == {80, 67}, out
    assert "turret 80: fired at" in out[0][1] and "turret 67: fired at" in out[0][1]
    assert "couldn't get back from the highland" in out[0][1] and set(tf.fired_today("Hero")) == {"80", "67"}


def test_a_turret_with_every_target_paired_elsewhere_is_not_visited(world: type[Game]) -> None:
    t = Turrets(world, ours=[80, 67], keeps=[80, 67])
    c = fire_cfg(fire_turrets=[80, 67], fire_targets=[{"gang": "Northwind", "highland": 7, "turret": 80}],
                 construction=1)
    t.g.pages[TURRET] = repairable(t)
    out = chores.run(as_bot(t.g), c)
    assert "turret 67: nothing to fire at" in out[1][1], out
    assert t.g.chosen.count("the own Gang's Highland 67") == 0 and tf.tries_today("Hero") == {}
    assert "firing" not in chores.due("Hero", c)


# ---------------------------------------------------------------------------------------- the window, reviewed
APPS: list[Any] = []


def window(monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any, list[str]]:
    wx = pytest.importorskip("wx")
    from unclefarmer.gui import chores as gui

    APPS.append(wx.GetApp() or wx.App(False))      # (kept: an App no one holds is destroyed)
    frame = wx.Frame(None)
    told: list[str] = []

    def into_told(parent: object, message: str, *_a: object) -> None:
        told.append(message)
    monkeypatch.setattr(gui, "info", into_told)
    return gui, frame, told


def test_adding_a_listed_highland_with_fire_when_occupied_says_how(monkeypatch: pytest.MonkeyPatch) -> None:
    gui, frame, told = window(monkeypatch)
    dlg = gui.ChoresDialog(frame, "Hero")
    try:
        dlg.targets.items = [tf.Target("Northwind", 7), tf.Target("Riverfolk", 12)]
        dlg.targets.fill(1)
        dlg.targets.ask = lambda: tf.Target("Northwind", 7, occupied=True)
        dlg.targets.on_add()
        assert told == ["Northwind, highland 7 is in the list already. To fire at it even when another gang "
                        "occupies it, press Ctrl+Space on it in the list."]
        assert dlg.targets.list.GetSelection() == 0 and not dlg.targets.items[0].occupied
    finally:
        dlg.Destroy()
        frame.Destroy()


def test_the_window_says_which_turret_has_nothing_to_fire_at(monkeypatch: pytest.MonkeyPatch) -> None:
    wx = pytest.importorskip("wx")
    gui, frame, told = window(monkeypatch)
    dlg = gui.ChoresDialog(frame, "Hero")
    try:
        dlg.turrets.items = [80, 67]
        dlg.turrets.fill(0)
        dlg.targets.items = [tf.Target("Northwind", 7, turret=80)]
        dlg.targets.fill(0)
        idle = "Highland 67 - nothing to fire at: every target is paired with another turret"
        assert dlg.turrets.list.GetStrings()[1] == idle
        dlg.fire.SetValue(True)
        monkeypatch.setattr(dlg, "EndModal", quiet)
        dlg.done(wx.ID_OK)
        assert told == [idle]                                        # said, and saved all the same
        dlg.fallback.items = [tf.Target("Riverfolk", 12)]
        dlg.fallback.fill(0)
        assert dlg.turrets.list.GetStrings()[1] == "Highland 67"
    finally:
        dlg.Destroy()
        frame.Destroy()


def test_saving_new_firing_settings_tries_the_written_off_turrets_again(monkeypatch: pytest.MonkeyPatch,
                                                                        world: type[Game]) -> None:
    wx = pytest.importorskip("wx")
    t = Turrets(world, ours=[80], keeps=[80])
    gui, frame, _told = window(monkeypatch)
    written_off(t, fire_cfg(fire_targets=[{"gang": "northwind", "highland": 7}]))
    from unclefarmer import settings
    p = settings.load_profile("Hero")
    p["chores"] = fire_cfg(fire_targets=[{"gang": "northwind", "highland": 7}])
    settings.save_profile("Hero", p)
    for change, kept in ((False, True), (True, False)):
        dlg = gui.ChoresDialog(frame, "Hero")
        try:
            if change:
                dlg.targets.items = [tf.Target("Northwind", 7)]
            monkeypatch.setattr(dlg, "EndModal", quiet)
            dlg.done(wx.ID_OK)
            assert bool(tf.fired_today("Hero")) is kept
        finally:
            dlg.Destroy()
    frame.Destroy()


def done_box(dlg: Any) -> str:
    """The When page's list of what is done this game day."""
    import wx

    def walk(win: Any) -> list[str]:
        here = [win.GetValue()] if isinstance(win, wx.TextCtrl) and win.HasFlag(wx.TE_READONLY) else []
        return here + [text for child in win.GetChildren() for text in walk(child)]
    return "\n".join(walk(dlg))


def test_the_when_page_has_every_listed_turret_after_a_setting_is_corrected(
        monkeypatch: pytest.MonkeyPatch, world: type[Game]) -> None:
    from unclefarmer import settings
    pytest.importorskip("wx")
    t = Turrets(world, ours=[80, 67], keeps=[80, 67])
    wrong = fire_cfg(fire_turrets=[80, 67], fire_targets=[{"gang": "northwind", "highland": 7, "turret": 80},
                                                          {"gang": "Northwind", "highland": 7, "turret": 67}])
    written_off(t, wrong)                                  # 67 fires, 80 is given up: the chore is marked done
    assert "firing" in chores.done_today("Hero") and set(t.fired) == {67}
    tf.forget_tries("Hero")                                # (the window's Save, the name corrected)
    gui, frame, _told = window(monkeypatch)
    for cfg_, want in ((fire_cfg(fire_turrets=[80, 67, 12]), ["turret 80: not fired yet", "turret 67: fired at",
                                                             "turret 12: not fired yet"]),
                       (fire_cfg(fire=False), ["turret 67: fired at"])):
        p = settings.load_profile("Hero")
        p["chores"] = cfg_
        settings.save_profile("Hero", p)
        dlg = gui.ChoresDialog(frame, "Hero")
        try:
            shown = done_box(dlg)
            assert [line for line in want if line in shown] == want, shown
            assert "turret firing:" not in shown and ("turret 80" in shown) is cfg_["fire"], shown
        finally:
            dlg.Destroy()
    frame.Destroy()


def test_the_day_s_turret_lines(world: type[Game]) -> None:
    assert tf.day_lines("Hero", fire_cfg()) == ["turret 80: not fired yet"]          # no run yet
    assert tf.day_lines("Hero", fire_cfg(fire=False)) == tf.day_lines("Hero", fire_cfg(fire_targets=[])) == []
    paired = fire_cfg(fire_turrets=[80, 67], fire_targets=[{"gang": "Northwind", "highland": 7, "turret": 80}])
    assert tf.day_lines("Hero", paired) == ["turret 80: not fired yet", tf.nothing_to_fire(67)]


def test_construction_s_visit_and_the_chore_s_are_one_try_a_run(world: type[Game]) -> None:
    t = Turrets(world, ours=[80], keeps=[80])
    t.g.pages[TURRET] = repairable(t)
    t.g.pages["aim"] = []                                          # "Fire" opens a menu with nothing in it
    out = chores.run(as_bot(t.g), fire_cfg(construction=1))
    assert t.g.chosen.count("Fire") == 2 * tf.ASKS and tf.tries_today("Hero") == {"80": 1}, out
    assert "tried 1 of 3 times today" in out[1][1] and tf.fired_today("Hero") == {}
    chores.run(as_bot(t.g), fire_cfg(construction=1))
    out = chores.run(as_bot(t.g), fire_cfg(construction=1))
    assert tf.tries_today("Hero") == {"80": 3} and "tried 3 times today" in out[-1][1], out


def test_a_try_after_the_reset_is_the_new_day_s_own(world: type[Game], monkeypatch: pytest.MonkeyPatch) -> None:
    today = ["2026-11-01"]
    monkeypatch.setattr(chores.daily, "game_day", lambda: today[0])
    t = Turrets(world, ours=[80], keeps=[80])
    day = tf.Day()
    day.record(as_bot(t.g), 80, tf.TROUBLE, "turret 80: x", False)
    day.record(as_bot(t.g), 80, tf.TROUBLE, "turret 80: x", False)
    assert tf.tries_today("Hero") == {"80": 1}
    today[0] = "2026-11-02"
    day.record(as_bot(t.g), 80, tf.TROUBLE, "turret 80: x", False)
    assert tf.tries_today("Hero") == {"80": 1} and "tried 1 of 3" in day.notes[80]


def test_the_when_page_lists_each_turret_once(monkeypatch: pytest.MonkeyPatch, world: type[Game]) -> None:
    wx = pytest.importorskip("wx")
    t = Turrets(world, ours=[80], keeps=[80])
    gui, frame, _told = window(monkeypatch)
    chores.run(as_bot(t.g), fire_cfg(fire_turrets=[80, 55]))
    dlg = gui.ChoresDialog(frame, "Hero")
    try:
        texts: list[str] = []

        def walk(win: Any) -> None:
            if isinstance(win, wx.TextCtrl) and win.HasFlag(wx.TE_READONLY):
                texts.append(win.GetValue())
            for child in win.GetChildren():
                walk(child)
        walk(dlg)
        done = next(x for x in texts if "turret 80" in x)
        assert done.count("turret 80: fired at") == 1 and "turret firing:" not in done, done
        assert "turret 55: not fired yet - tried 1 of 3 times today" in done, done
    finally:
        dlg.Destroy()
        frame.Destroy()
