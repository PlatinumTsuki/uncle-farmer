"""The way a trip is planned, once - for the walk itself and for the preview of it.

The bot plans every trip from what the game says (the bag, the Arnebia in it, the class's teleport
skill, the rides that turned the character away) and from the profile's travel settings
(travel.plan_for_profile reads those). The walking window's "Show the route" has to show the route
the walk will take, so it asks the very same function with the very same inputs, taken from a
reading of the game it holds: `trip` is that function, and `Reading` the inputs from the game.

Also here, because the preview must not differ from the trip in them: the rides a trip starts
without (start_avoid), the rides above the character's level (above_level), the cell a `go` plans
to (go_goal, entrance_goal), and what a route counted from the game and what the settings left out
(account), for the window to say under the route.

Nothing here writes a file or presses a key, and nothing needs the Bot or wx.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from .. import atlas, dangerzones, jsonio, travel
from ..errors import carry_on
from ..link import AgentError, AgentLink, server_name
from . import beasts, combos, teleskill

Cell = tuple[float, float]
How = Literal["planned", "walked", "gang_exit"]
# planned: the rides, stones and skills the settings allow were weighed; walked: "Walk whenever the maps
# connect on foot" found a way and took none of them; gang_exit: the first part of the way is the
# walk out of a gang base, planned from outside afterwards.


@dataclass(frozen=True)
class Reading:
    """What a plan reads besides the settings and where we stand. rows: the bag rows ({name, count}),
    None when the bag couldn't be read; spells: the (teleport skill, place) pairs the character may
    cast to; vip: plan the rides as free (a VIP whose free entry was refused plans as one who pays);
    too_high: the rides that turned the character away for its level; cast_barred: no skill can be
    cast from the map we stand on (a poisoned map without its talent), so the spells are for the way
    once off it; cast_from: None, or the only maps the skill is to be cast from, further on
    (travel.plan's: given up among monsters, engine/teleshield.py); can_cross: asked only when the way
    found steps into a poisoned map to get past it - can it be crossed (its talent, or a fusion beast
    to get on)? None: not asked, the way is taken as it is."""

    rows: Sequence[travel.Row] | None = None
    spells: tuple[travel.Spell, ...] = ()
    vip: bool = False
    too_high: frozenset[Hashable] = frozenset()
    cast_barred: bool = False
    cast_from: frozenset[int] | None = None
    can_cross: Callable[[], bool] | None = None

    @property
    def purse(self) -> int | None:
        """The Arnebia in the bag, None when the reading has no Arnebia row (no ride is left out then)."""
        return travel.arnebia_in(self.rows)


@dataclass(frozen=True)
class Gaps:
    """What a reading could not get, to say so: the bag, or the character's teleport skills."""

    bag: bool = False
    skills: bool = False


@dataclass(frozen=True)
class Trip:
    """The way found (None: no way) and which part of the calculation found it (How). skills_weighed:
    False when no part of the way could cast a skill (cast_barred, and the way found doesn't go on
    from another map)."""

    legs: travel.Plan
    how: How = "planned"
    skills_weighed: bool = True


def start_avoid(p: Mapping[str, Any]) -> set[Hashable]:
    """The rides a trip starts without: the ones the profile's two ride switches turn off."""
    off: set[Hashable] = set(travel.kept_off(p))
    return off


def above_level(legs: Sequence[travel.Leg], level: int) -> list[travel.Leg]:
    """The ride legs of a way that take only a higher level than ours (level 0: not known: none)."""
    if level <= 0:
        return []
    needs = {t["id"]: travel.ride_level(t) for t in travel.transports()}
    return [leg for leg in legs if leg["do"] == "npc" and needs.get(leg["id"], 0) > level]


def into_poison(legs: Sequence[travel.Leg]) -> bool:
    """A leg steps through a door into a poisoned map."""
    return any(leg["do"] == "exit" and dangerzones.poisoned(leg.get("dest")) is not None for leg in legs)


def poisoned_doors() -> set[Hashable]:
    """Every door into a poisoned map, as a plan's avoid takes them."""
    return {("exit", mid, i) for mid, info in atlas.maps().items()
            for i, e in enumerate(info.get("exits", [])) if dangerzones.poisoned(e.get("dest")) is not None}


def round_wanted(legs: travel.Plan, here_map: int, goal_map: int, can_cross: Callable[[], bool] | None) -> bool:
    """The way steps into a poisoned map only to get past it, and the character can't cross it: a way
    round is to be looked for. Taken because it is the shortest, it would end at that door, a fare
    already spent."""
    return (legs is not None and can_cross is not None and dangerzones.poisoned(here_map) is None
            and dangerzones.poisoned(goal_map) is None and into_poison(legs) and not can_cross())


def trip(p: Mapping[str, Any], here_map: int, me: Mapping[str, Any], goal_map: int, goal_cell: Sequence[float] | None,
         avoid: set[Hashable], read: Callable[[], Reading],
         above: Callable[[list[travel.Leg], int], set[Hashable]] | None = None) -> Trip:
    """THE way from where `me` stands, as a trip plans it. Out of a gang base on foot first: its exit
    has no destination in the map data (the game puts us back where we came in), so a plan from inside
    could only teleport away, however near the goal is; the next leg is planned from outside. Else the
    profile's settings (travel.plan_for_profile) over what read() gives, the rides above our level left
    out and the plan made again. read() is called after the gang-base step, as the trip always did.
    With no skill to be cast from here (Reading.cast_barred), the first leg is planned without one and
    what follows it on another map with them, as the trip does: it plans again after each leg.
    above: the caller's own check of the rides above the level (the bot says each once a run); it
    returns their ids. Default: silent."""
    here = (me["x"], me["y"])
    if goal_map != here_map and travel.gang_exit(here_map) is not None:
        out, _cost = travel.way_out(here_map, here, avoid)
        if out:
            return Trip(out, "gang_exit")
    reading = read()
    level, too_high = travel.own_level(me), set(reading.too_high)

    def silent(legs: list[travel.Leg], lvl: int) -> set[Hashable]:
        return {leg["id"] for leg in above_level(legs, lvl)}
    check = above or silent

    def plan_from(mid: int, cell: Sequence[float], spells: tuple[travel.Spell, ...],
                  out: set[Hashable]) -> travel.Plan:
        while True:
            legs = travel.plan_for_profile(p, mid, cell, goal_map, goal_cell, avoid=out, too_high=too_high,
                                           bag=reading.rows, arnebia=reading.purse, spells=spells, vip=reading.vip,
                                           cast_from=reading.cast_from)
            over = check(legs or [], level)
            if over <= too_high:     # none, or a plan that takes them all the same
                return legs
            too_high.update(over)    # each time round leaves out one more ride at least

    def way(out: set[Hashable]) -> tuple[travel.Plan, bool]:
        legs = plan_from(here_map, here, () if reading.cast_barred else reading.spells, out)
        if reading.cast_barred and reading.spells and legs:
            land = travel.arrival_of(legs[0])
            if land is not None and land[0] != here_map:
                rest = plan_from(land[0], land[1], reading.spells, out)
                if rest is not None:
                    return [legs[0], *rest], True
        return legs, not reading.cast_barred

    out = avoid
    legs, weighed = way(out)
    if round_wanted(legs, here_map, goal_map, reading.can_cross):
        shut = avoid | poisoned_doors()
        other, other_weighed = way(shut)
        if other is not None and not into_poison(other):     # (no way round: it stops at the door, saying why)
            out, legs, weighed = shut, other, other_weighed
    shut = travel.shunned_exits(p)     # (the plan left them out, unless it had to take one: plan_for_profile)
    if shut and legs and not travel.goes_through(legs, shut):
        out = out | shut
    walked = legs is not None and travel.walking_first(p, here_map, here, goal_map, goal_cell, avoid=out) is not None
    return Trip(legs, "walked" if walked else "planned", weighed)


def go_goal(cell: Cell | None, npc: str | None) -> Cell | None:
    """The cell a `go` travels to: none when it goes up to an NPC (approach does the last steps)."""
    return None if npc else cell


def entrance_goal(entry: Mapping[str, Any]) -> tuple[int, Cell | None]:
    """(map, cell) the walk to a dungeon's entrance plans its trip to: with the entrance's cell known, go()'s
    goal for its NPC; where the game only marks several entrances on the map, the map alone."""
    at = entry.get("at")
    return entry["map"], go_goal(tuple(at), entry.get("npc")) if at else None


def leaves_blind(legs: Sequence[object]) -> bool:
    """A plan that starts by leaving a map whose way out isn't known: the Action menu's "leave", or a
    gang base's own exit (no destination in the map data)."""
    first = legs[0] if legs else None
    if not isinstance(first, Mapping):
        return False
    leg: Mapping[str, Any] = first      # type: ignore[assignment]
    return leg.get("do") == "leave" or (leg.get("do") == "exit" and leg.get("dest") is None)


# ---------------------------------------------------------------------------------- reading the game
def read_skills(link: Any) -> list[str] | None:
    """The teleport skills a game lists (`mem skills`); None when the reply isn't a skills list (an
    error, an agent without the section) or the link breaks."""
    try:
        return teleskill.listed(link.json("mem skills"))
    except (AgentError, OSError, ValueError):
        return None


def game_skills(pid: int, timeout: float = 1.5) -> list[str] | None:
    """read_skills on a short connection of its own to game pid; None for no game, a timeout (it
    counts for each step - connect, sign in, ask - so the longest wait is three of them), a refused or
    a broken link. Never raises."""
    try:
        with AgentLink(pid=pid, timeout=timeout) as link:
            return read_skills(link)
    except (AgentError, OSError, ValueError):
        return None


def game_talents(pid: int, timeout: float = 1.5) -> set[str] | None:
    """The activated talents of game pid (`mem skills`), on a short connection of its own as game_skills;
    None when they can't be read. Never raises."""
    try:
        with AgentLink(pid=pid, timeout=timeout) as link:
            reply: Any = link.json("mem skills")
    except (AgentError, OSError, ValueError):
        return None
    if not jsonio.is_object(reply) or "error" in reply:
        return None
    return combos.active_talents(reply)


def game_beasts(pid: int, timeout: float = 1.5) -> list[dict[str, Any]] | None:
    """The fusion beasts of game pid (`mem beasts`), on a short connection of its own as game_skills;
    None when they can't be read. Never raises."""
    try:
        with AgentLink(pid=pid, timeout=timeout) as link:
            reply: Any = link.json("mem beasts")
    except (AgentError, OSError, ValueError):
        return None
    return [r for r in reply if jsonio.is_object(r) and "name" in r] if jsonio.is_array(reply) else None


def game_state(pid: int, timeout: float = 1.5) -> dict[str, Any] | None:
    """The lean reading of a game (`mem state`: map, self, entities; no bag) on a short connection of
    its own, with its server. For when the full reading fails: it fails whole when only the bag can't be
    read, and the way can still be planned from where the character stands. None when that fails too."""
    try:
        with AgentLink(pid=pid, timeout=timeout) as link:
            s: Any = link.json("mem state")
            if not (jsonio.is_object(s) and s.get("ok") and jsonio.is_object(s.get("self"))
                    and jsonio.is_object(s.get("map"))):
                return None
            s["_server"] = server_name(link)
            return s
    except (AgentError, OSError, ValueError):
        return None


def from_game(p: Mapping[str, Any], snap: Mapping[str, Any], *, who: str,
              skills: Callable[[], list[str] | None] | None,
              talents: Callable[[], set[str] | None] | None = None,
              rides: Callable[[], list[dict[str, Any]] | None] | None = None) -> tuple[Reading, Gaps]:
    """The Reading for a game's snapshot (`mem`: the bag is in it) and the profile p of the character
    in it, with what couldn't be got. who: that character's profile key (the places its teleport skill
    learned are kept under it). skills: reads the teleport skills of the game (None: no way to), asked
    only when the settings let a trip use them and the class could have one; when it fails the skills
    of the profile's last scan stand in, and only without those are they said to be unread. talents:
    reads the game's activated talents, asked on a map poisoned all over (_casting_barred) and for a
    way that would cross one. rides: reads the fusion beasts (`mem beasts`), for such a way only
    (None: no way to, so the way is taken as it is)."""
    bag: object = snap.get("bag")
    rows: list[travel.Row] | None = [r for r in bag if jsonio.is_object(r)] if jsonio.is_array(bag) else None
    vip = bool(p.get("vip", False))
    spells: tuple[travel.Spell, ...] = ()
    unread = barred = False
    if teleskill.skills_allowed(p) and teleskill.could_teleport(p):
        barred = _casting_barred(snap, talents)
        have = skills() if skills is not None else None
        if have is None:
            have = _scanned_skills(p)
        if have is None:
            unread = True
        else:
            try:
                spells = tuple(teleskill.options_for(p, who, have))
            except Exception as e:      # a learned-places file that can't be read: plan without them
                carry_on(e, "reading the teleport places")
                unread = True
    def can_cross() -> bool:      # as the trip asks it (botparts/travel.can_cross_poison)
        active = talents() if talents is not None else None
        if active is not None and dangerzones.POLSON.talent in active:
            return True
        have = rides() if rides is not None else None
        return have is None or beasts.carries(beasts.described(have), {})    # (unread: as planned)

    reading = Reading(rows, spells, vip, cast_barred=barred, can_cross=None if rides is None else can_cross)
    return reading, Gaps(bag=rows is None, skills=unread)


def _casting_barred(snap: Mapping[str, Any], talents: Callable[[], set[str] | None] | None) -> bool:
    """On a map poisoned all over without its talent the trip casts no teleport skill (it casts off the
    fusion beast that protects, standing: engine/poisonmap.no_spells). Unread talents count as off, as
    the trip counts them."""
    where: object = snap.get("map")
    mid: object = where.get("id") if jsonio.is_object(where) else None
    info = dangerzones.poisoned(mid) if isinstance(mid, int) else None
    if info is None:
        return False
    active = talents() if talents is not None else None
    return active is None or info.talent not in active


def _scanned_skills(p: Mapping[str, Any]) -> list[str] | None:
    """The teleport skills the profile's last scan found, None when there is no scan to say. A scan that
    lists no skill at all and names no class is one whose own reading of the game failed (scan.scan stores
    an empty list then): it says nothing, so it is not taken for a character with no teleport skill."""
    scan: object = p.get("scan")
    known: object = scan.get("skills") if jsonio.is_object(scan) else None
    if not jsonio.is_array(known):
        return None
    if not known and not (jsonio.is_object(scan) and scan.get("class")):
        return None
    return teleskill.listed({"combat": [{"name": n} for n in known]})


# ---------------------------------------------------------------------------- what a route counted
@dataclass(frozen=True)
class Account:
    """What a route counted from the game, and what the settings left out of it, for the window to say.
    Everything is told by what the calculation did (Trip.how): a way found on foot first, or the walk out
    of a gang base, weighed no ride, stone or skill, so it counts none of them."""

    how: How
    stones: tuple[tuple[str, int], ...] = ()          # (stone, how many) a plan could use
    hearthstone: tuple[str, int] | None = None        # (its name, how many; 0 on a key) a plan could use
    skills: tuple[str, ...] = ()                      # the class's teleport skills a plan could cast
    purse: int | None = None                          # the Arnebia the rides were checked against
    left_stones: tuple[tuple[str, int], ...] = ()     # in the bag, left out because the box says no
    left_hearthstone: tuple[str, int] | None = None
    skills_off: bool = False                          # the skills' box is unticked, for a class that could cast
    hearth_unknown: bool = False                      # a hearthstone is held but where it leads isn't known
    cable_cars_off: bool = False                      # the rides the two ride switches leave out
    airships_off: bool = False


def account(p: Mapping[str, Any], reading: Reading, how: How, skills_weighed: bool = True) -> Account:
    """What the trip found with `how` counted from `reading` under the settings p: the same boxes and
    the same item list the plan itself reads (travel.stones_allowed, travel.items_usable,
    teleskill.skills_allowed, travel.ride_rules). skills_weighed: the Trip's own."""
    if how != "planned":
        return Account(how)
    rides_on, _off = travel.ride_rules(p)
    cable_off, airships_off = not p.get("use_transport", True), not p.get("use_airships", True)
    key = bool(p.get("hearthstone_key"))
    home = p.get("hearth_home") or None
    hearth = travel.hearth_name(p)
    usable = travel.items_usable(reading.rows, home, key, hearth)
    stones = tuple((item, n) for item, n in usable if item != hearth)
    stone = next(((item, n) for item, n in usable if item == hearth), None)
    allowed = travel.stones_allowed(p)
    held_hearth = key or travel.held(reading.rows).get(hearth.lower(), 0) > 0
    return Account(
        how,
        stones=stones if allowed else (),
        hearthstone=stone if allowed else None,
        skills=tuple(dict.fromkeys(skill for skill, _place in reading.spells)) if skills_weighed else (),
        purse=reading.purse if rides_on else None,
        left_stones=() if allowed else stones,
        left_hearthstone=None if allowed else stone,
        skills_off=not teleskill.skills_allowed(p) and teleskill.could_teleport(p),
        hearth_unknown=allowed and held_hearth and stone is None,
        cable_cars_off=cable_off,
        airships_off=airships_off,
    )
