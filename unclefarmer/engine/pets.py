"""Pets: keep one out while farming, and keep it alive.

What the game showed in testing:
  - The pet panel is bag panel 3 (world.t, game.af: a id, b state, c "Kind name"). The use key
    on a pet sends OUT op=18 `03 <pet id> <0 summon | 1 recall>`; the client picks recall when b < 0.
  - b < 0: the pet is out. b > 0: the epoch second it can be summoned again (recalling the Frog
    put it on a ~2 minute cooldown). b = 0: ready.
  - IN op=29 is the pet list; IN op=30 `<pet id> <state>` a change (-1 = out).
  - Out in the world the pet is an entity with the pet's own (positive) id, named
    "<Kind> <name> belongs to <owner>", with its own HP. A positive id means the bot's monster
    filter never takes it for a target.
  - Pet potions (Pet Small/Medium/Large Red and Blue Potion, sold by the apothecary) sit in hotkey
    slots like ours; the game's help pages say Shift+R reads the pet's HP, and that adventure and
    level dungeons and competitions don't allow pets (the game puts them away there).
  - The pet HP key (W_PET_HP, Shift + the own-HP key) asks the server about id 0 and gets the out
    pet's HP and MP back, no window (agent v31 `pet_vitals`). The pet's maximum MP is only in its
    description, which the server sends when the pet panel's cursor lands on it (`pet_info`, with
    the amiability and HP too).
  - Amiability: the points key (T) answers it after the points and fusion power, while a pet is
    out. The game's item text for Pet Rice Roll is "Increase 30% Amiability"; the other pet foods
    and juices heal the pet's HP or MP over a few minutes.
  - The pet list has no level (game.af has only id, state and name): a pet's level is only in its
    description ("Kind name, level 63, ..., amiability 72.0, ..."), which is what the profile's
    pet_best reads, once per pet, to take out the highest one when none is ticked.
"""

from __future__ import annotations

import math
import re
from typing import Any, TYPE_CHECKING

from .. import jsonio
from ..clock import CLOCK, Clock, clock_for
from ..i18n import _
from . import beasts, combat, potions, teamheal

if TYPE_CHECKING:
    from .bot import Bot

REFUSED_FOR = 90    # a summon the game didn't take (dungeon, cooldown we didn't see) - try later
CHECK_EVERY = 5     # seconds between looks at the pet list
VITALS_EVERY = 10   # seconds between presses of the pet HP key while a pet is out (MP comes from it)
VITALS_FRESH = 30   # a pet HP key answer older than this isn't trusted for MP
AMIABILITY_EVERY = 60    # seconds between readings of the amiability (the points key)
FOOD_GAP = 90       # seconds after feeding before feeding again (the next reading must show it)
# Healing the pet with a skill: one heal at most this often, and a heal that landed shows in the
# pet's HP this soon. A heal that raised nothing this many times running went elsewhere.
HEAL_GAP = 3.0
HEAL_CHECK = 2.5
HEAL_MISSES = 3
HEAL_REST = 300.0   # seconds of pet potions only after HEAL_MISSES misses, before the heal is tried again
# While the heal can go off within a press or two, the pet's red potion waits for it - unless the pet
# is below HEAL_DANGER (a heal may not be enough), or the game refused the heal lately (HEAL_REFUSED).
HEAL_DANGER = 40.0
HEAL_REFUSED = 20.0
MP_EMPTY = 10.0     # our MP percent under which no heal can be cast
# A pet under attack. A monster's cast that names the pet makes it an attacker (Bot.attackers), but
# not every hit is reported that way (an older agent, a hit the reports leave out). So the pet's HP
# is watched too: falling this fast, the pet is taken to be under attack, and the monsters right
# next to it are fought first (suspects), until its HP has stopped falling for THREAT_HOLD.
THREAT_WINDOW = 3.0     # seconds of the pet's HP readings looked at
THREAT_DROP = 2.0       # percent of its maximum HP lost within the window that is an attack (about
                        # one hit: at 8 the pet had to lose a lot before the bot turned on its attackers)
THREAT_HOLD = 6.0       # it stays under attack this long after the last fast fall
THREAT_NEAR = 3.0       # monsters this close to the pet (tiles) are taken for its attackers
READING_GAP = 5.0       # readings further apart than this start afresh: the old ones say nothing now
DESCRIBE_RETRY = 300     # seconds before trying again to read a description that didn't come
LEVEL_WAIT = 0.5         # seconds the game gets to answer a pet's description once the cursor is on it
# A pet's description: its name, then its level, then (among the rest) its amiability.
DESCRIPTION = re.compile(r"^(.*?), level (\d+).*?amiability", re.S)


Pet = dict[str, Any]       # a row of the pet list: id, name ("Kind>><< name"), usable_at


def owned(b: Bot) -> list[Pet]:
    rows = b.a.json("mem pets")
    return rows if jsonio.is_array(rows) else []


def same_pet(a: str | None, b: str | None) -> bool:
    """Pet names from different places ("Shorthair Cat>><< Mittens", "Shorthair Cat Mittens")."""
    def norm(s: str | None) -> str:
        return " ".join((s or "").replace(">><<", " ").replace("|||", " ").lower().split())
    return norm(a) == norm(b)


def state(r: Pet, clock: Clock = CLOCK) -> str:
    now = clock.time()
    if r["usable_at"] < 0:
        return "out"
    if r["usable_at"] > now:
        return "cooldown"
    return "ready"


def entity(b: Bot, snap: dict[str, Any]) -> dict[str, Any] | None:
    """Our pet out in the world, or None. Found by id: the pet list's id is the id the pet has out
    in the world. The name ("... belongs to <owner>") is only the fallback, for a pet list not read
    yet."""
    out = getattr(b, "pet_out", None)
    if out:
        hit = next((e for e in snap["entities"] if e.get("id") == out["id"]), None)
        if hit is not None:
            return hit
    me = snap["self"].get("name") or ""
    tail = "belongs to " + me
    return next((e for e in snap["entities"] if me and e.get("kind") == "player"
                 and " ".join(e.get("name", "").split()).endswith(tail)), None)


def ours(b: Bot, snap: dict[str, Any]) -> set[int]:
    """The ids of our pets out in the world: the one the pet list says is out (its id is its
    world id), and every entity named "... belongs to <us>" - the name evened out first, since the
    game builds it from parts and may space it oddly. A monster striking one of these is attacking
    us as much as one striking us (Bot.attackers), and the pet's own strikes are ours (kills)."""
    found: set[int] = set()
    out: dict[str, Any] | None = getattr(b, "pet_out", None)
    if out and isinstance(out.get("id"), int):
        found.add(out["id"])
    me_row: dict[str, Any] = snap.get("self") or {}
    me = " ".join(str(me_row.get("name") or "").split())
    if me:
        tail = "belongs to " + me
        entities: list[dict[str, Any]] = snap.get("entities") or []
        for e in entities:
            if e.get("kind") == "player" and isinstance(e.get("id"), int)                     and " ".join(str(e.get("name") or "").split()).endswith(tail):
                found.add(e["id"])
    owner: Any = me_row.get("id") if isinstance(me_row.get("id"), int) else me
    known: dict[Any, set[int]] = b.__dict__.setdefault("_known_pets", {})
    saved: set[int] = known.get(owner) or set()
    if found and owner:
        known[owner] = saved | found
    return found | saved


def _ticked(b: Bot) -> list[str]:
    ticked: list[dict[str, Any]] = b.p.get("pets", [])
    return [x["name"] for x in ticked if x.get("use")]


def by_level(b: Bot) -> bool:
    """The highest pet is the one to take out: the player asked for it (pet_best), ticked none, and no
    dungeon run made its own choice."""
    return getattr(b, "pets_for_run", None) is None and bool(b.p.get("pet_best", False)) and not _ticked(b)


def chosen(b: Bot) -> list[str]:
    """The pets the player ticked, in their order (profile "pets": [{"name", "use"}]); with none
    ticked, the highest ones (pet_best, rank_by_level), else the one a dungeon run took on for itself
    (adopt). A dungeon run's own choice in Tools, Dungeons (b.pets_for_run: one pet, or [] for none)
    goes before all of them."""
    only: list[str] | None = getattr(b, "pets_for_run", None)
    if only is not None:
        return list(only)
    best: list[str] = (getattr(b, "best_pets", None) or []) if by_level(b) else []
    run_pets: list[str] = getattr(b, "run_pets", None) or []
    return _ticked(b) or list(best or run_pets)


def wants_one(b: Bot) -> bool:
    """There is a pet to look after: a chosen one, or the highest one is asked for and we own pets."""
    return bool(chosen(b)) or by_level(b) and bool(owned(b))


def rank_by_level(b: Bot, rows: list[Pet] | None = None) -> None:
    """With pet_best and no pet ticked: read each pet's level from its description, once, and put the
    pets in order, the highest first (a tie: the pet list's order). Nothing is chosen until every pet
    has been looked at; one whose description never came isn't taken until it does. The order is
    kept for the run only: the player's ticks are left as they are."""
    if not by_level(b):
        return
    rows = owned(b) if rows is None else rows
    rows = [r for r in rows if r.get("name")]
    if len(rows) > 1:                     # the only pet there is needs no reading
        _read_levels(b, rows)
    levels: dict[int, int] = b.__dict__.get("pet_levels", {})
    tried: dict[int, float] = b.__dict__.get("pet_level_tried", {})
    if len(rows) > 1:
        if any(r["id"] not in levels and r["id"] not in tried for r in rows):
            return
        rows = sorted((r for r in rows if r["id"] in levels), key=lambda r: -levels[r["id"]])
    b.best_ids = [r["id"] for r in rows]
    b.best_pets = [r["name"] for r in rows]


def _busy(b: Bot) -> bool:
    """Not the moment to move the bag's cursor: the arrow keys walk us in a fight and browse a menu."""
    return bool(b.in_fight or b.attackers() or b.dialog().get("open"))


def _read_levels(b: Bot, rows: list[Pet]) -> None:
    """The pet panel's cursor onto each pet whose level isn't known (one that gave none: again after
    DESCRIBE_RETRY), and its level from what the game says. A fight stops it; the rest comes later."""
    levels: dict[int, int] = b.__dict__.setdefault("pet_levels", {})
    tried: dict[int, float] = b.__dict__.setdefault("pet_level_tried", {})
    clock = clock_for(b)
    todo = [i for i, r in enumerate(rows)
            if r["id"] not in levels and clock.time() - tried.get(r["id"], -math.inf) >= DESCRIBE_RETRY]
    if not todo or _busy(b):
        return
    from . import chores           # chores uses the town errands, which use the whole Bot
    missed: list[str] = []
    for i in todo:
        if _busy(b):
            break
        r = rows[i]
        since = chores.said_mark(b)
        if not _land(b, i, len(rows)):
            tried.update({rows[j]["id"]: clock.time() for j in todo})   # no panel: not at every look
            break
        b.sleep(LEVEL_WAIT)
        tried[r["id"]] = clock.time()
        b.pet_cursor_on = r["id"]
        # (the last answer: rows passed on the way are answered too)
        found = [int(m.group(2)) for m in map(DESCRIPTION.match, chores.said_since(b, since))
                 if m and same_pet(m.group(1), r["name"])]
        if found:
            levels[r["id"]] = found[-1]
        else:
            missed.append(r["name"])
    b.goto_panel(0)
    if missed:
        told = getattr(b, "told_pet_level", False)
        b.told_pet_level = True
        b.log(_("couldn't read the level of {pet} - trying again in 5 minutes", pet=", ".join(missed)),
              speak=not told)


def _land(b: Bot, i: int, size: int) -> bool:
    """The pet panel's cursor onto row i so that the game sends that pet's description, which it only
    does when the cursor lands: already on it, it steps off first."""
    u = b.goto_panel(3)
    if u is not None and u.get("cursor") == i and size > 1:
        b.key(b.p["bag_down"])
        b.sleep(0.12)
    return b.panel_cursor(3, i, size)


def adopt(b: Bot) -> str | None:
    """No pet ticked, but one is out: look after that one for this run (b.run_pets, never saved).
    In a dungeon the pet is a good part of the kills - the game counts its kills as ours - and it
    needs its potions and Rice Rolls whether or not the player ticked it. Its name, or None."""
    if chosen(b):
        return None
    out = next((r for r in owned(b) if r.get("name") and state(r, clock_for(b)) == "out"), None)
    if out is None:
        return None
    b.run_pets = [out["name"]]
    return out["name"]


def _in_order(b: Bot, rows: list[Pet]) -> list[Pet]:
    """The chosen pets the game lists, best first. The highest ones go by their id: two pets may share
    a name."""
    if by_level(b) and getattr(b, "best_ids", None):
        by_id = {r["id"]: r for r in rows}
        return [by_id[i] for i in b.best_ids if i in by_id]
    by_name = {r["name"]: r for r in rows}
    return [by_name[name] for name in chosen(b) if name in by_name]


def wanted(b: Bot, rows: list[Pet]) -> Pet | None:
    """The first pet in the player's order that is ready now: when the first is dead or cooling
    down, the second comes out, and so on."""
    now = clock_for(b).time()
    return next((r for r in _in_order(b, rows)
                 if state(r, clock_for(b)) == "ready" and b.pets_refused.get(r["id"], 0) < now), None)


def _rank(b: Bot, r: Pet) -> int:
    """A pet's place in the player's order (lower is better); unticked pets rank last."""
    if by_level(b) and getattr(b, "best_ids", None):
        return b.best_ids.index(r["id"]) if r["id"] in b.best_ids else len(b.best_ids)
    order = chosen(b)
    return order.index(r["name"]) if r["name"] in order else len(order)


def _unranked(b: Bot, r: Pet) -> bool:
    """A pet whose level isn't known (its description never came) isn't put away on a guess."""
    return by_level(b) and bool(getattr(b, "best_ids", None)) and r["id"] not in b.best_ids


def _press(b: Bot, rows: list[Pet], pet: Pet, want_state: str) -> bool:
    """The pet panel cursor onto pet, the use key, and wait for the game to show want_state."""
    if not b.panel_cursor(3, rows.index(pet), len(rows)):
        return False
    b.key(b.p["use_key"])
    for _i in range(12):
        b.sleep(0.25)
        r = next((x for x in owned(b) if x["id"] == pet["id"]), None)
        if r and (state(r, clock_for(b)) == "out") == (want_state == "out"):
            return True
    return False


def keep_out(b: Bot) -> None:
    """Keep the best pet out, by the player's order. How the game works:
    every pet has its own cooldown after dying (paid pets 10 minutes, free ones 30), and the pet
    list tells us when each one is ready. So the moment a pet higher in the order is ready again,
    it replaces whatever is out - even if that one is still alive."""
    if not (chosen(b) or by_level(b)):
        return
    now = clock_for(b).time()
    if now - getattr(b, "pet_checked", 0) < CHECK_EVERY:
        return
    b.pet_checked = now
    rows = owned(b)
    if not rows:
        return
    b.pet_cursor_on = None
    rank_by_level(b, rows)
    if not chosen(b):
        return
    out = next((r for r in rows if state(r, clock_for(b)) == "out"), None)
    b.pet_out = out
    best = wanted(b, rows)            # the first ticked pet that is ready right now
    if out and (best is None or _rank(b, out) <= _rank(b, best) or _unranked(b, out)):
        return                        # what is out is already the best we can have
    if best is None:
        if not getattr(b, "pet_said_waiting", False):
            b.pet_said_waiting = True
            b.log(_("no pet ready to summon yet (cooldown); farming on without one"))
        return
    b.pet_said_waiting = False
    # The fight's beast first, the pet after it. The server ignores a fusion change pressed right
    # after a pet came out (0.6 s after one: ignored, both times recorded; 9 s after: taken), while
    # a pet called half a second after a fusion change comes out. Summoning first, on the Swift
    # beast the trip ended on, had the first fight's "get off" ignored: 8.5 s standing at the start
    # of every farm, and of every cave's 15 minutes (the ignored press, then the gap before the
    # next one).
    beasts.ensure(b, beasts.FIGHT)
    if out:
        b.log(_("{better} is ready again - putting {pet} away for it", better=best["name"], pet=out["name"]))
        if not _press(b, rows, out, "away"):
            b.log(_("couldn't put {pet} away; keeping it out", pet=out["name"]))
            return
        b.pet_out = None
        rows = owned(b)
        best = next((r for r in rows if r["id"] == best["id"]), best)
    if _press(b, rows, best, "out"):
        b.log(_("summoned {pet}", pet=best["name"]))
        b.pet_out = dict(best, usable_at=-1)
        b.pet_described = {best["id"]: clock_for(b).time()}   # the cursor landed on it: its description came
        if getattr(b, "pet_cursor_on", None) == best["id"]:   # it was on it already (a level read): none came
            b.pet_described = {}
        return
    b.pets_refused[best["id"]] = clock_for(b).time() + REFUSED_FOR
    b.log(_("{pet} didn't come out (no pets allowed here?) - trying again later", pet=best["name"]))


def pet_key(b: Bot) -> str | None:
    """The pet HP key: the profile's, else Shift + the own-HP key (the game's default binding)."""
    k = b.p.get("pet_vitals_key")
    if k:
        return k
    own = b.p.get("vitals_key")
    return "shift+" + own if own else None


def numbers(b: Bot, snap: dict[str, Any], pet: dict[str, Any]) -> dict[str, Any]:
    """{"hp", "maxhp", "mp", "maxmp", "amiability", "amiability_age" (seconds)} of the pet out, each
    None when unknown, and "described" (its maximum MP came from its description). HP comes
    from the pet out in the world (live), MP from the pet HP key's answer, the maximum MP from its
    description (else the most seen), amiability from the points key or the description, whichever
    is newer."""
    me = snap["self"]
    out = {"hp": pet.get("hp"), "maxhp": pet.get("maxhp"), "mp": None, "maxmp": None, "amiability": None,
           "described": False}
    v: dict[str, Any] = me.get("pet_vitals") or {}
    info: dict[str, Any] = me.get("pet_info") or {}
    out_row = getattr(b, "pet_out", None)
    mine = bool(info) and (out_row is None or same_pet(info.get("name"), out_row["name"]))
    if mine and info.get("maxmp"):
        out["maxmp"] = info["maxmp"]
        out["described"] = True
    if v.get("mp", -1) >= 0 and v.get("age_ms", 1e9) < VITALS_FRESH * 1000:
        out["mp"] = v["mp"]
        peak = getattr(b, "pet_mp_peak", {})
        key = out_row["id"] if out_row else None
        peak[key] = max(peak.get(key, 0), v["mp"])
        b.pet_mp_peak = peak
        out["maxmp"] = out["maxmp"] or peak[key]
    best = None                        # (age ms, amiability)
    pts: dict[str, Any] = me.get("points") or {}
    if "pet" in pts:
        best = (pts.get("age_ms", 1e9), pts["pet"])
    if mine and info.get("amiability", -1) >= 0 and (best is None or info["age_ms"] < best[0]):
        best = (info["age_ms"], info["amiability"])
    if best is not None:
        out["amiability"] = best[1]
    out["amiability_age"] = best[0] / 1000.0 if best is not None else None
    return out


def _below(b: Bot, kind: str, inf: dict[str, Any] | None, top: float) -> float:
    """The percent under which a pet potion of this kind ("pet_hp", "pet_mp") is drunk: the
    profile's number, else - as for our own potions - the moment one potion's worth is missing."""
    v = b.p.get(kind + "_below", "auto")
    if not potions.auto(v):
        return float(v)
    return potions.mark(inf, top) or potions.FALLBACK_MARK


def _drink(b: Bot, kind: str, share: float, top: float, label: str) -> bool:
    """A pet potion of this kind when the pet is below the mark. True when one was used."""
    key, name = b.potion(kind)
    if not (key or name):
        if not getattr(b, "_told_no_pet_potion", {}).get(kind):
            b.__dict__.setdefault("_told_no_pet_potion", {})[kind] = True
            b.log(_("no {what} potion for the pet on a hotkey or in the bag", what=label), speak=True)
        return False
    inf = potions.info(name)
    gap = b.p.get(kind + "_cooldown", "auto")
    gap = potions.FALLBACK_GAP if potions.auto(gap) else float(gap)
    if inf:
        gap = max(gap, inf["cd"] + potions.CD_MARGIN)     # the game's own cooldown (Pet Large Red: 22 s)
    last = getattr(b, "pet_potion_at", {})
    now = clock_for(b).time()
    if share >= _below(b, kind, inf, top) or now - last.get(kind, 0) < gap:
        return False
    if not key and b.in_fight and not getattr(b, "agent_act", False):
        return False      # the bag needs the arrow keys, which walk us in a fight: after it (as drink() does)
    last[kind] = now
    b.pet_potion_at = last
    b.log(_("pet {what} {pct}% - {item}", what=label, pct=int(share), item=key or name))
    if key:
        b.key(key)
    elif name:
        b.use_item(name)
    return True


def _read(b: Bot, me: dict[str, Any], now: float, *, read_vitals: bool = True) -> None:
    """Ask for the pet's HP and MP now and then (no window): without a key from agent 39, else
    with the pet HP key. And the points key for the amiability when no fight is pressing it."""
    k = pet_key(b)
    asking = getattr(b, "agent_ask", False)
    if read_vitals and (asking or k) and now - getattr(b, "pet_vitals_at", 0) >= VITALS_EVERY:
        asked = b.ask_vitals("petvitals") if asking else False
        if asked is not None:              # None: our own request's answer is due, ask next tick
            b.pet_vitals_at = now
            if not asked and k:
                b.key(k, 30)
    pk = b.p.get("points_key")
    if pk and b.p.get("pet_food_below", 70) and now - getattr(b, "pet_points_at", 0) >= AMIABILITY_EVERY:
        points: dict[str, Any] = me.get("points") or {}
        if points.get("age_ms", 1e9) > AMIABILITY_EVERY * 1000:
            b.pet_points_at = now
            b.key(pk, 30)


def describe(b: Bot) -> None:
    """Between fights, once per pet: the pet panel's cursor onto the pet, so the game sends its
    description (the maximum MP is nowhere else). A summon does this by itself."""
    out = getattr(b, "pet_out", None)
    if not out or b.in_fight or b.attackers():
        return
    done = b.__dict__.setdefault("pet_described", {})
    if clock_for(b).time() - done.get(out["id"], 0) < DESCRIBE_RETRY:
        return
    done[out["id"]] = clock_for(b).time()
    rows = owned(b)
    i = next((n for n, r in enumerate(rows) if r["id"] == out["id"]), None)
    if i is None:
        return
    if _land(b, i, len(rows)):
        b.sleep(0.5)
    b.goto_panel(0)


def feed(b: Bot, amiability: float | None) -> bool:
    """A Pet Rice Roll ("Increase 30% Amiability") when the amiability is under pet_food_below:
    from a hotkey if one holds it, else from the bag between fights."""
    below = b.p.get("pet_food_below", 70)
    if not below or amiability is None or amiability >= below:
        return False
    now = clock_for(b).time()
    if now - getattr(b, "pet_fed_at", 0) < FOOD_GAP:
        return False
    food = (b.p.get("pet_food") or "Pet Rice Roll").strip()
    key = b.hotkey_of(food)
    if not key:
        if b.in_fight and not getattr(b, "agent_act", False):
            return False
        have = any((r.get("name") or "").strip().lower() == food.lower() and r.get("count") for r in b.bag_rows())
        if not have:
            if not getattr(b, "told_no_pet_food", False):
                b.told_no_pet_food = True
                b.log(_("the pet's amiability is {n} but there's no {item} in the bag", n="%g" % amiability,
                        item=food), speak=True)
            b.pet_fed_at = now
            return False
    b.pet_fed_at = now
    b.log(_("pet amiability {n} - {item}", n="%g" % amiability, item=key or food))
    if key:
        b.key(key)
    else:
        b.use_item(food)
    return True


def _heal_problem(b: Bot, why: str) -> None:
    """Why the pet's heal didn't go off, said once per run for each reason (the first one aloud):
    the run goes on with pet potions, and the heal is tried again."""
    told: set[str] = b.__dict__.setdefault("_told_pet_heal_problems", set())
    if why in told:
        return
    b.log(why, speak=not told)
    told.add(why)


def heal(b: Bot, pet: dict[str, Any], share: float, now: float) -> bool:
    """The class's quick heal on the pet (Priest Heal or Recover, Sorceress Healing Wave): the
    pet selected, the heal pressed, our target selected again. The game heals the ally that is
    selected (with a monster selected the same heal lands on us), and it costs no potion. Before
    any pet potion; only with the agent's `select` (agent 40), which picks the pet by its id.
    Whatever keeps the heal from going off is said plainly, and the run goes on with pet potions:
    a heal that hasn't raised the pet's HP HEAL_MISSES times running (between fights) is likely
    landing elsewhere, so it rests HEAL_REST seconds and is tried again - never given up for the
    run. True when a heal was pressed."""
    if not b.p.get("pet_heal_with_skill", True) or getattr(b, "walk_only", False):
        return False
    sb = getattr(b, "skillbook", None)
    if sb is None or not getattr(sb, "ok", False):
        return False
    h = sb.healer()
    if not h:
        return False
    name = (pet.get("name") or "").split(" belongs to ")[0].strip() or _("the pet")
    if not getattr(b, "agent_act", False):
        _heal_problem(b, _("can't heal {pet} with {skill}: the bot can't select the pet in this game "
                           "(restart the game so Uncle Farmer's agent loads) - pet potions meanwhile",
                           pet=name, skill=h["name"]))
        return False
    if now < getattr(b, "pet_heal_rest_until", 0.0):
        return False
    tried = getattr(b, "pet_heal_try", None)
    if tried:
        if now - tried[0] < HEAL_CHECK:
            return False                  # the last heal's effect isn't in yet
        b.pet_heal_try = None
        if pet["hp"] > tried[1]:
            b.pet_heal_misses = 0
        elif tried[2]:
            pass      # healed in a fight: the monsters may take more than it gave - nothing learned
        else:
            b.pet_heal_misses = getattr(b, "pet_heal_misses", 0) + 1
            if b.pet_heal_misses >= HEAL_MISSES:
                b.pet_heal_misses = 0
                b.pet_heal_rest_until = now + HEAL_REST
                told = getattr(b, "told_pet_heal_rest", False)
                b.told_pet_heal_rest = True
                b.log(_("{skill} didn't raise {pet}'s HP {n} times running - it may be landing on you instead. "
                        "Pet potions for {minutes} minutes, then {skill} again",
                        skill=h["name"], pet=name, n=HEAL_MISSES, minutes=int(HEAL_REST / 60)), speak=not told)
                return False
    below = b.p.get("pet_heal_below", 85)
    below = 85.0 if potions.auto(below) else float(below)
    if share >= below or now - getattr(b, "pet_healed_at", 0.0) < HEAL_GAP:
        return False
    if not sb.ready(h, now) or teamheal.not_yet(b, sb, now):
        return False
    now = clock_for(b).time()           # (the end of the cooldown may have been waited for)
    refused: list[str] = []
    if not teamheal.cast_on(b, sb, h, pet["id"], now, refused):
        b.pet_healed_at = now             # not again at once: the next try after the heal's gap
        b.pet_heal_refused_at = now       # potions meanwhile (heal_coming)
        why = refused[0] if refused else _("no answer")
        _heal_problem(b, _("can't heal {pet} with {skill}: {why} - pet potions meanwhile, and the heal is tried again",
                           pet=name, skill=h["name"], why=why))
        return False
    b.pet_healed_at = now
    b.pet_heal_try = (now, pet["hp"], bool(getattr(b, "in_fight", False)))
    if not getattr(b, "told_pet_heal", False):
        b.told_pet_heal = True
        b.log(_("heals the pet with {skill} below {pct}% of its HP", skill=h["name"], pct="%g" % below))
    return True


def heal_waited(b: Bot, snap: dict[str, Any]) -> None:
    """The heal that waited for a walk's keys to be let go (teamheal.not_yet), cast now: a teammate's
    first, as in a look between presses, else the pet's."""
    if teamheal.look_after(b, snap):
        return
    pet = entity(b, snap)
    if pet and pet.get("maxhp"):
        heal(b, pet, 100.0 * pet["hp"] / pet["maxhp"], clock_for(b).time())


def heal_coming(b: Bot, share: float, now: float) -> bool:
    """The pet's heal will go off within a press or two, so its red potion can wait: the class has a
    quick heal the bot may cast on the pet, it is not resting after misses, the game hasn't refused
    it lately, our MP can pay for it, and the pet isn't in danger. A fight looks at the world while
    the global cooldown runs, when no heal can go off (heal() waits for the press due next): without
    this the same look drank a pet potion every time, and a Priest's or Sorceress' pet lived on
    potions with the heal on a key."""
    if share < HEAL_DANGER or not b.p.get("pet_heal_with_skill", True) or getattr(b, "walk_only", False):
        return False
    sb = getattr(b, "skillbook", None)
    if sb is None or not getattr(sb, "ok", False) or not sb.healer() or not getattr(b, "agent_act", False):
        return False
    if now < getattr(b, "pet_heal_rest_until", 0.0) or now - getattr(b, "pet_heal_refused_at", -1e9) < HEAL_REFUSED:
        return False
    if getattr(b, "heal_lacks_mp", False) is True:
        return False       # not pressed without the magic for it ("Use MP potions" unticked gives no mp_share)
    mp = getattr(b, "mp_share", None)
    return mp is None or mp >= MP_EMPTY


def heal_in_fight(b: Bot, snap: dict[str, Any]) -> bool:
    """In a fight, at the moment our next press is due: the pet's heal instead of an attack. The
    fight looks at the world (look_after) only while the global cooldown still runs - the look is
    timed to fit before the next press - so a heal tried there never went off in a fight, and a
    Priest's or Sorceress' pet lived on potions. Not while our own HP needs the heal (the skill
    picker heals us first). True when the heal was pressed."""
    mine = combat.hp_pct(snap["self"])
    if not chosen(b) or mine < max(b.p.get("emergency_below", 50), 50):
        return False
    pet = entity(b, snap)
    if not pet or not pet.get("maxhp"):
        return False
    share = 100.0 * pet["hp"] / pet["maxhp"]
    if teamheal.own_heal_due(b, mine) and share >= mine:
        return False                # our own heal is due and the pet is better off: ours first
    return heal(b, pet, share, clock_for(b).time())


def watch(b: Bot, snap: dict[str, Any], pet: dict[str, Any] | None, now: float) -> None:
    """Follow the pet's HP and tell when it is falling fast (see THREAT_*). A pet out of sight, a
    reading without HP or a new pet starts the readings afresh, and an old threat simply runs out:
    missing or late readings never make one up."""
    if pet is None or pet.get("hp") is None or not pet.get("maxhp"):
        b.pet_hp_log = []
        return
    log: list[tuple[float, float]] = getattr(b, "pet_hp_log", [])
    if getattr(b, "pet_hp_id", None) != pet.get("id") or (log and now - log[-1][0] > READING_GAP):
        log = []
    b.pet_hp_id = pet.get("id")
    hp, top = float(pet["hp"]), float(pet["maxhp"])
    log = [(t, h) for t, h in log if now - t <= THREAT_WINDOW] + [(now, hp)]
    b.pet_hp_log = log
    lost = max(h for _t, h in log) - hp
    name = (pet.get("name") or "").split(" belongs to ")[0] or _("our pet")
    if hp > 0 and lost >= THREAT_DROP / 100.0 * top:
        b.pet_threat_until = now + THREAT_HOLD
        if not getattr(b, "told_pet_threat", False):
            b.told_pet_threat = True
            b.log(_("{pet} is losing HP fast ({pct}% in {secs} s) - fighting what is next to it",
                    pet=name, pct=int(100 * lost / top), secs=round(now - log[0][0], 1)))
    if now >= getattr(b, "pet_threat_until", 0.0):
        b.pet_suspects = set()
        if getattr(b, "told_pet_threat", False):
            b.told_pet_threat = False
            b.log(_("{pet} is no longer losing HP", pet=name))
        return
    px, py = pet.get("x"), pet.get("y")
    if px is None or py is None:
        b.pet_suspects = set()
        return
    b.pet_suspects = {int(e["id"]) for e in snap.get("entities", ())
                      if (e.get("id") or 0) < 0 and (e.get("hp") or 0) > 0 and e.get("x") is not None
                      and ((e["x"] - px) ** 2 + (e["y"] - py) ** 2) ** 0.5 <= THREAT_NEAR}


def suspects(b: Bot) -> set[int]:
    """The monsters taken for the pet's attackers while its HP falls fast (watch), else none."""
    if clock_for(b).time() >= getattr(b, "pet_threat_until", 0.0):
        return set()
    return set(getattr(b, "pet_suspects", set()))


def _pet_vitals_gate(b: Bot, pet: dict[str, Any], now: float) -> tuple[bool, bool]:
    """(may the pet's HP and MP be asked for now, is the start's reading still under way). Always, unless
    health_only_in_combat: then once for each pet that comes out, in fights, when it was just hit,
    and while its MP is below its potion's mark. Its HP is in the game's memory: nothing to ask."""
    pet_id: int | None = pet.get("id")
    cur_hp = pet.get("hp")
    if cur_hp is not None:
        prev = getattr(b, "pet_seen_hp", None)
        if prev is not None and prev[0] == pet_id and float(cur_hp) < prev[1]:
            b.pet_attack_until = now + 4.0
        b.pet_seen_hp = (int(pet_id or 0), float(cur_hp))
    only_combat = bool(b.p.get("health_only_in_combat", False))
    if pet_id != getattr(b, "init_pet_id", None):
        b.init_pet_id = pet_id
        b.init_pet_done = False
        b.init_pet_started_at = None
        b.pet_mp_low = False
    combat_active = combat.vitals_active(b, now) or now < float(getattr(b, "pet_attack_until", -1e9))
    mp_low = bool(getattr(b, "pet_mp_low", False))
    init_done = bool(getattr(b, "init_pet_done", False))
    return (not only_combat or not init_done or combat_active or mp_low), (only_combat and not init_done)


def _finish_pet_startup(b: Bot, n: dict[str, Any], now: float) -> None:
    waiting_async = bool(getattr(b, "agent_ask", False)) and n["mp"] is None
    started = getattr(b, "init_pet_started_at", None)
    if not waiting_async:
        b.init_pet_done = True
        b.init_pet_started_at = None
        return
    if started is None:
        b.init_pet_started_at = now
    elif now - started >= 3.0:
        b.init_pet_done = True


def look_after(b: Bot, snap: dict[str, Any]) -> None:
    """Keep the pet out alive and willing: its red potion by its HP, its blue potion by its MP,
    and a Rice Roll when its amiability is low. Its HP is watched for an attack too (watch)."""
    if not chosen(b):
        return
    pet = entity(b, snap)
    now = clock_for(b).time()
    watch(b, snap, pet, now)
    if not pet or not pet.get("maxhp"):
        out: dict[str, Any] | None = getattr(b, "pet_out", None)
        if out and not getattr(b, "told_pet_unseen", False):
            b.told_pet_unseen = True
            b.log(_("{pet} is out, but not in sight - its potions wait until it is", pet=out["name"]))
        return
    read_vitals, in_startup = _pet_vitals_gate(b, pet, now)
    _read(b, snap["self"], now, read_vitals=read_vitals)
    n = numbers(b, snap, pet)
    if n["mp"] is not None and n["maxmp"]:
        mp_key, mp_name = b.potion("pet_mp")
        mp_share = 100.0 * n["mp"] / n["maxmp"]
        b.pet_mp_low = bool(mp_key or mp_name) and mp_share < _below(b, "pet_mp", potions.info(mp_name), n["maxmp"])
    if in_startup:
        _finish_pet_startup(b, n, now)
    if not getattr(b, "told_pet_seen", None) == pet["id"]:
        b.told_pet_seen = pet["id"]
        b.log(_("looking after {pet}: HP {hp}/{max}", pet=pet.get("name", "").split(" belongs to ")[0],
                hp=pet["hp"], max=pet["maxhp"]))
    share = 100.0 * n["hp"] / n["maxhp"]
    if heal(b, pet, share, now):
        return
    if not heal_coming(b, share, now) and _drink(b, "pet_hp", share, n["maxhp"], _("HP")):
        return
    if n["mp"] is not None and n["maxmp"]:
        if _drink(b, "pet_mp", 100.0 * n["mp"] / n["maxmp"], n["maxmp"], _("MP")):
            b.pet_vitals_at = 0.0       # read the MP again soon after
            return
    feed(b, n["amiability"])
    # The points key keeps the amiability fresh. Where its answer never comes (a Priest's before
    # agent 52), the pet's description is the only reading: read it again now and then, or the
    # amiability stays what it was at the summon and no Rice Roll is ever fed.
    stale = b.p.get("pet_food_below", 70) and (n["amiability_age"] is None or n["amiability_age"] > DESCRIBE_RETRY)
    if not n["described"] or stale:
        describe(b)


def recall(b: Bot) -> None:
    """Put the pet away (used only when the profile asks for it at the end of a run)."""
    rows = owned(b)
    out = next((r for r in rows if state(r, clock_for(b)) == "out"), None)
    if out and b.panel_cursor(3, rows.index(out), len(rows)):
        b.key(b.p["use_key"])
        b.log(_("put {pet} away", pet=out["name"]))
