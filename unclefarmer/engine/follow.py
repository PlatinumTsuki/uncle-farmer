"""Coming to a player and following one around (the trusted-player commands `come` and `follow`).

Where the player is comes from two places:
  - the game itself: another player in view is an entity of kind "player" with their name;
  - `locate`, when the player is one of the characters Uncle Farmer runs on this PC: their own game
    knows their map and cell, wherever they are (bot.locate(name) -> (map id, x, y) or None);
  - `last_seen`, for anyone else: where any of our games last had them in view, a few minutes at
    most (bot.last_seen(name) -> (map id, x, y, seconds ago) or None).
  - the game, for a teammate on our map: the quick phrase "/6" targets the next teammate here and
    the server answers with where they stand (agent v27 `team`), out of sight or not.
A player out of view and not ours is looked for where they were last seen, on their map, or
beyond the exit they were last seen beside.

The team leader is reached faster: Shift+P (W_AMOVE) teleports to them. The server allows it only
on the same map, from further than 20 yards, not for the leader themself, and once per ~50 s; it
answers each refusal with a spoken line, which is how we learn who leads (taken to someone else, or
told the leader isn't here while our player is, means our player isn't the leader).

A healer heals the player and the rest of the team in sight on the way (teamheal). With "Keep my
distance while fighting a boss" ticked, a boss the team is on is kept off, a healer only too, and
the walks go round it (engine/bossrange).

Following fights what attacks us (the walking code's fight-back) and helps the player: a monster
near them that is casting or already wounded is one they are fighting. The agent reports who casts,
not at whom, so that is the best sign there is.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .. import atlas, gamekeys
from .. import phrases as phrase_book
from ..clock import clock_for
from ..i18n import N_, _
from . import bossrange, followopts, hazards, pets, poisonmap, smith, teamheal, xpcard
from .botparts.base import STOPPING, NoWay, note_failure, snap_map
from .botparts.parts import Sighting

if TYPE_CHECKING:
    from .bot import Bot

NEAR = 3          # tiles: close enough to stand beside them
GAP = 4           # tiles: further than this and we catch up
HELP = 10         # tiles from the player: monsters this close are theirs to fight, so ours to help with
EXIT_NEAR = 6     # tiles: last seen this close to an exit and gone = they took it
LOST = 60.0       # seconds without any sign of them before we wait for a teleport to the leader
TELEPORT_FROM = 25    # tiles: further than this, Shift+P to them when they lead the team
TELEPORT_GAP = 51.0   # seconds: the game's teleport cooldown, measured 50.4 s
LEADER_NEAR = 22      # tiles: after a teleport, this close to our player means they are the leader
ASK_EVERY = 3.0       # seconds between two "/6" rounds when they are out of sight
ASK_PRESSES = 5       # "/6" presses per round: each names the next teammate on the map
WAIT_LOOK = 2.0       # seconds between two looks while waiting for a way to the player
WAIT_SAY_AGAIN = 60.0 # seconds: the "waiting here" line is said aloud at most this often
ROLE_SAID = {"heal": N_("healing only"), "attack": N_("attacking only"), "both": N_("helping and healing")}


def find_player(snap: dict[str, Any], name: str):
    want = name.strip().lower()
    for e in snap.get("entities", []):
        if e.get("kind") == "player" and (e.get("name") or "").strip().lower() == want:
            return e
    return None


def _dist(a: dict[str, Any], b: dict[str, Any]) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def _locate(bot: Bot, name: str):
    fn = getattr(bot, "locate", None)
    if not fn:
        return None
    try:
        return fn(name)
    except STOPPING:
        raise                       # a stop, a death or a lost agent is not "player not found"
    except Exception as e:
        note_failure(bot, "finding the player", e)
        return None


def _last_seen(bot: Bot, name: str):
    fn = getattr(bot, "last_seen", None)
    if not fn:
        return None
    try:
        return fn(name)
    except STOPPING:
        raise
    except Exception as e:
        note_failure(bot, "the player's last sighting", e)
        return None


def _beside(bot: Bot, p: dict[str, Any]):
    """A walkable cell next to the player (their own cell may be taken by them, or a wall edge)."""
    m = atlas.model(bot.map_id())
    x, y = int(round(p["x"])), int(round(p["y"]))
    return m.nearest_walkable(x, y, 4) or (x, y)


def _walk_up(bot: Bot, name: str, cell: tuple[int, int], near: int = NEAR) -> str:
    """Walk towards cell, stopping as soon as the player is within near (NEAR, or the distance the
    player chose), or has moved on more than GAP from the cell (walking on to where they were left
    us trailing behind; the caller aims again at where they are now). In a danger zone, only up to
    its edge, aimed again only when that edge spot moves. By a boss we keep off (bossrange.held_off),
    only up to the steps kept."""
    spot = hazards.safe_spot(bot, *cell)
    if bossrange.held_off(bot, spot):
        bot.sleep(0.3)        # (as close as we go: a look again in a moment, never a busy loop)
        return "near"

    def close(me: dict[str, Any]):
        if bossrange.held_off(bot, spot, me):
            return True
        p = find_player(bot.snap(), name)
        if p is None:
            return False
        if _dist(me, p) <= near:
            return True
        if hazards.zone_of(bot, p["x"], p["y"]):
            now = hazards.safe_spot(bot, *_beside(bot, p))
            return math.hypot(now[0] - spot[0], now[1] - spot[1]) > GAP
        return math.hypot(p["x"] - cell[0], p["y"] - cell[1]) > GAP
    return bot.walk_to(spot, near=close)


def _agent(bot: Bot):
    return getattr(bot, "agent_version", 0)


def teammate_position(bot: Bot, name: str):
    """(x, y) of a teammate on our map, from the game's answer to the "/6" quick phrase, or None
    (no such phrase, no team, they're on another map, or a fight is on: the phrase changes our
    target)."""
    now = clock_for(bot).time()
    if _agent(bot) < 27 or bot.in_fight or now < getattr(bot, "team_ask_at", 0.0):
        return None
    bot.team_ask_at = now + ASK_EVERY
    slot = phrase_book.slot_of(getattr(bot, "phrases", None) or {}, "/6")
    if not slot:
        return None
    key = gamekeys.phrase_key_list()[slot - 1]
    want = name.strip().lower()
    t0 = bot.a.json("team").get("now", 0)
    for _press in range(ASK_PRESSES):
        bot.key(key)
        bot.sleep(0.35)
        for m in bot.a.json("team").get("members", []):
            if (m.get("name") or "").strip().lower() == want and m.get("age_ms", 1e9) < 1500:
                return m["x"], m["y"]
        if any("no team" in (s.get("text") or "").lower() for s in bot.a.json("said %d" % t0).get("said", [])):
            bot.team_ask_at = now + 60
            return None
    return None


def teleport(bot: Bot, name: str, them: dict[str, Any] | None = None, *, verified_leader: bool = False) -> bool:
    """Shift+P to the team leader, when that may be our player. True when it put us within
    LEADER_NEAR of them. them: where they are, when known (decides who leads from a refusal)."""
    tp = bot.__dict__.setdefault("_teleport", {"off": None, "next": 0.0, "not_leader": set()})
    who = name.strip().lower()
    now = clock_for(bot).time()
    if verified_leader:
        tp["off"] = None
        tp["not_leader"].discard(who)
        tp["server_cooldown"] = False
    if _agent(bot) < 25 or tp["off"] or now < tp["next"] or who in tp["not_leader"] or bot.in_fight:
        return False
    if them is not None and "x" in them and hazards.zone_of(bot, them["x"], them["y"]):
        return False             # never a teleport into a danger zone
    if poisonmap.leader_inside(bot, name):
        return False             # ... nor onto a poisoned map they were last known on
    key = bot.p.get("teleport_key") or "shift+p"
    before = bot.me()
    t0 = bot.a.json("said 0").get("now", 0)
    bot.key(key)
    text, moved = "", False
    for _i in range(8):
        bot.sleep(0.25)
        text = " ".join(s.get("text") or "" for s in bot.a.json("said %d" % t0).get("said", [])).lower()
        moved = _dist(bot.me(), before) > 5
        if text or moved:
            break
    far = them is not None and _dist(before, them) > LEADER_NEAR
    if "leader cannot teleport" in text:
        tp["off"] = "leader"              # we lead: nobody to teleport to
        return False
    if "no team" in text:
        tp["off"] = "no team"
        return False
    wait = re.search(r"(\d+) seconds?;? teleport cooldown", text)
    if wait:
        tp["next"] = now + int(wait.group(1)) + 0.5
        if verified_leader:
            tp["server_cooldown"] = True
        return False
    if "not on this map" in text or "within 20 yards" in text:
        if far or ("not on this map" in text and them is not None):
            tp["not_leader"].add(who)       # the leader is elsewhere, and our player is here
        tp["next"] = now + 10
        return False
    if not moved:
        tp["next"] = now + 10
        return False
    tp["next"] = now + TELEPORT_GAP
    p = find_player(bot.snap(), name)
    if p is not None and _dist(bot.me(), p) <= LEADER_NEAR:
        bot.log(_("teleported to {name}, the team leader", name=name))
        return True
    tp["not_leader"].add(who)
    bot.log(_("teleported to the team leader - {name} isn't the leader, walking from here", name=name))
    return False


def _look_for(bot: Bot, name: str, where: Sighting) -> bool:
    """Go to where the player was last seen (map id, x, y, ...), stopping once they are in view.
    True when the walk there gave up."""
    mid, x, y = where[0], int(where[1]), int(where[2])
    if poisonmap.stays_out(bot, mid):
        poisonmap.wait_before(bot, name)
        return False
    bot.log(_("{name} was last seen on {map} at {x}, {y} - looking there", name=name, map=atlas.label(mid),
              x=x, y=y))
    if bot.map_id() != mid:
        return bool(bot.travel(mid, hazards.safe_spot(bot, x, y, mid)))
    spot = hazards.safe_spot(bot, x, y, mid)
    if bossrange.held_off(bot, spot):       # (by a boss we keep off, and as close as we go)
        bot.sleep(0.3)
        return False
    return bot.walk_to(
        spot, near=lambda me: find_player(bot.snap(), name) is not None or bossrange.held_off(bot, spot, me)) == "stuck"


def parse_location(text: str):
    """(map id or None, (x, y) or None) from what a player sends after `come`: a map name or number,
    or what the game says for the location key E, copied with Shift+C - "<name>;<name>;<x>;<y>;<name>"
    (the client joins the parts with ";" and rounds x and y to whole tiles; the LAST part is the map's
    name, set on every map change - the first two describe the character's spot and can happen to
    match some other map's name). So the parts are tried as a map from the last one back; the first
    two whole numbers are the cell."""
    text = (text or "").strip()
    if not text:
        return None, None
    mid = atlas.resolve(text)
    if mid is not None:
        return mid, None
    parts = [p.strip() for p in re.split(r"[;\n]", text) if p.strip()]
    if len(parts) == 1:
        parts = [p.strip() for p in parts[0].split(",") if p.strip()]
    numbers = [int(p) for p in parts if re.fullmatch(r"-?\d+", p)]
    cell = (numbers[0], numbers[1]) if len(numbers) >= 2 else None
    for part in reversed(parts):
        if not re.fullmatch(r"-?\d+", part):
            mid = atlas.resolve(part)
            if mid is not None:
                return mid, cell
    # a name inside a longer part ("you are on Wolf Prairie"): the longest map name found, if only one
    low = text.lower()
    found = [(len(m["name"]), i) for i, m in atlas.maps().items()
             if len(m["name"].strip()) > 3 and m["name"].strip().lower() in low]
    if found:
        top = max(found)[0]
        best = {atlas.resolve(atlas.maps()[i]["name"]) for n, i in found if n == top} - {None}
        if len(best) == 1:
            return best.pop(), cell
    return None, cell


def next_to(bot: Bot, name: str) -> bool:
    """The player is in sight and within a few steps: we are beside them."""
    if not name:
        return False
    snap = bot.snap()
    p = find_player(snap, name)
    return p is not None and _dist(snap["self"], p) <= 2 * NEAR


def come_to(bot: Bot, name: str, map_id: int | None = None, cell: tuple[int, int] | None = None) -> str:
    """Walk up to the player. map_id / cell: where they said they are (`come <map>`, or the
    location key E's text). Returns a short answer for them."""
    was = getattr(bot, "coming", False)
    bot.coming = True            # they called: a dungeon we stand in may be left (dungeonhold.applies)
    bot.__dict__["come_short"] = False      # True once our walk to them gave up (_come_stuck)
    try:
        return _come_to(bot, name, map_id, cell)
    finally:
        bot.coming = was


def _come_to(bot: Bot, name: str, map_id: int | None, cell: tuple[int, int] | None) -> str:
    looked: Sighting | None = None
    went_to_cell = False
    short = False              # our last walk after them gave up before it got there

    def in_view(_me: dict[str, Any]) -> bool:
        return find_player(bot.snap(), name) is not None

    for _try in range(4):
        bot.check()
        snap = bot.snap()
        p = find_player(snap, name)
        answer = _come_poisoned(bot, name, snap, p, map_id)
        if answer:
            return answer
        if p:
            answer, gave_up = _come_to_them(bot, name, snap, p)
            if answer:
                return answer
            short = short if gave_up is None else gave_up
            continue                       # they left the zone, or went out of view: look the other ways
        where = _come_where_known(bot, name, in_view)
        if where:
            short = where == "stuck"
            continue
        if map_id is not None and bot.map_id() != map_id:
            bot.log(_("going to {map} to find {name}", map=atlas.label(map_id), name=name))
            short = bool(bot.travel(map_id, hazards.safe_spot(bot, cell[0], cell[1], map_id) if cell else None))
            continue
        if cell and not went_to_cell and (map_id is None or bot.map_id() == map_id):
            went_to_cell = True
            bot.log(_("going to {x}, {y}, where {name} said they are", x=cell[0], y=cell[1], name=name))
            short = bot.walk_to(hazards.safe_spot(bot, cell[0], cell[1]), near=in_view) == "stuck"
            continue
        seen = _last_seen(bot, name)
        if seen and looked is None and (map_id is None or seen[0] == map_id):
            looked = seen
            short = _look_for(bot, name, seen)
            continue
        break
    return _come_stuck(bot) if short else _come_answer(bot, went_to_cell, looked, map_id)


def _come_stuck(bot: Bot) -> str:
    """The answer when our walk to them gave up: where we are, never "Here" nor "where you said"."""
    bot.__dict__["come_short"] = True
    me = bot.me()
    return _("I couldn't get to you: I'm stuck at {x}, {y} on {map}. Press E in the game, copy it with Shift+C "
             "and send: come <what you copied>", x=int(me["x"]), y=int(me["y"]), map=atlas.label(bot.map_id()))


def _come_poisoned(bot: Bot, name: str, snap: dict[str, Any], p: dict[str, Any] | None,
                   map_id: int | None) -> str | None:
    """They stand on a map poisoned all over, and we have no talent for it: never into it. Out first
    if we are on it, else up to its door; the answer for them, or None when they aren't on one."""
    if hazards.state_of(bot) is None:
        return None
    if p is not None:
        if not poisonmap.follow_round(bot, snap_map(snap), name):
            return None
        return poisonmap.come_answer()
    where = _locate(bot, name)                  # where they are now, else where they said...
    mid = where[0] if where else map_id
    if mid is None:
        seen = _last_seen(bot, name)            # ... else where they were last seen
        mid = seen[0] if seen else None
    if mid is None or not poisonmap.stays_out(bot, mid):
        return None
    poisonmap.wait_before(bot, name)
    return poisonmap.come_answer()


def _come_to_them(bot: Bot, name: str, snap: dict[str, Any], p: dict[str, Any]) -> tuple[str | None, bool | None]:
    """The player is in view: the answer for them, or None when they went out of view again (or left
    the danger zone they stood in); and whether our last walk toward them gave up (None: we didn't
    move)."""
    if hazards.zone_of(bot, p["x"], p["y"], snap_map(snap)):
        return _wait_by_zone(bot, name)
    came, gave_up = _come_up(bot, name, snap, p)
    if came == "there":
        return _("Here, next to you."), gave_up
    return (_come_stuck(bot) if came == "stuck" else None), gave_up


def _come_up(bot: Bot, name: str, snap: dict[str, Any], p: dict[str, Any]) -> tuple[str, bool | None]:
    """There by the teleport phrase if far, then walking up, aiming again where they are now. "there"
    when we are next to them; "stuck" when our walk gave up short of them; "" when they went out of
    view. With it, whether our last walk gave up (None: we didn't move)."""
    them: dict[str, Any] | None = p
    gave_up: bool | None = None
    if _dist(snap["self"], p) > TELEPORT_FROM:
        before = bot.me()
        teleport(bot, name, p)
        if _dist(bot.me(), before) > 5:    # (it moved us: what a walk did before says nothing any more)
            gave_up = False
        them = find_player(bot.snap(), name)
    for _aim in range(8):          # a walking player: aim again where they are now
        if them is None or _dist(bot.me(), them) <= NEAR:
            break
        if hazards.zone_of(bot, them["x"], them["y"]):
            return "", gave_up             # into a danger zone: waited for at its edge (_come_to)
        gave_up = _walk_up(bot, name, _beside(bot, them)) == "stuck"
        them = find_player(bot.snap(), name)
    if them is None:
        return "", gave_up
    return ("stuck" if gave_up and _dist(bot.me(), them) > 2 * NEAR else "there"), gave_up


def _wait_by_zone(bot: Bot, name: str) -> tuple[str | None, bool | None]:
    """They stand in a danger zone: walk up to its edge beside them, then say we can't come closer -
    or that we are stuck, when our walk gave up far short of it. None when they left it or are out of
    view (the caller looks again). With it, whether our last walk gave up (None: we didn't walk)."""
    best, stalls = math.inf, 0
    gave_up: bool | None = None
    while True:
        bot.check()
        snap = bot.snap()
        p = find_player(snap, name)
        zone = hazards.zone_of(bot, p["x"], p["y"], snap_map(snap)) if p is not None else None
        if p is None or zone is None:
            return None, gave_up
        spot = hazards.safe_spot(bot, *_beside(bot, p), mid=snap_map(snap))
        me = bot.me()
        left = math.hypot(me["x"] - spot[0], me["y"] - spot[1])
        if left <= 1.5 or stalls >= 3:
            if gave_up and left > 2 * NEAR:
                return _come_stuck(bot), gave_up      # never reached: the zone isn't what keeps us
            return _("I can't come any closer: you are in {zone}.", zone=zone), gave_up
        stalls = stalls + 1 if left >= best - 1.0 else 0
        best = min(best, left)
        gave_up = _walk_up(bot, name, _beside(bot, p)) == "stuck"


def _come_where_known(bot: Bot, name: str, in_view: Callable[[dict[str, Any]], bool]) -> str:
    """Where one of our games plays them, or where the team phrase says they are: go there. "went"
    or "stuck" (the walk there gave up) when there was such a place, else ""."""
    where = _locate(bot, name)
    if where:
        mid, x, y = where
        if bot.map_id() != mid:
            bot.log(_("going to {name} on {map}", name=name, map=atlas.label(mid)))
            return "stuck" if bot.travel(mid, hazards.safe_spot(bot, x, y, mid)) else "went"
        if (_dist(bot.me(), {"x": x, "y": y}) > TELEPORT_FROM
                and teleport(bot, name, {"x": x, "y": y})):
            return "went"
        return "stuck" if _walk_up(bot, name, (x, y)) == "stuck" else "went"
    spot = teammate_position(bot, name)
    if spot:
        them = {"x": spot[0], "y": spot[1]}
        if not (_dist(bot.me(), them) > TELEPORT_FROM and teleport(bot, name, them)):
            bot.log(_("{name} is on this map at {x}, {y} - going there", name=name, x=int(spot[0]),
                      y=int(spot[1])))
            if bot.walk_to(hazards.safe_spot(bot, int(spot[0]), int(spot[1])), near=in_view) == "stuck":
                return "stuck"
        return "went"
    return ""


def _come_answer(bot: Bot, went_to_cell: bool, looked: Sighting | None, map_id: int | None) -> str:
    """What to tell a player we couldn't find, and how they can help."""
    me = bot.me()
    if went_to_cell:
        return _("I'm at {x}, {y} on {map}, where you said, but can't see you. Press E again and send it.",
                 x=int(me["x"]), y=int(me["y"]), map=atlas.label(bot.map_id()))
    if looked:
        return _("I went to where I last saw you ({map} at {x}, {y}) but can't see you. Press E in the game, "
                 "copy it with Shift+C and send: come <what you copied>",
                 map=atlas.label(looked[0]), x=int(looked[1]), y=int(looked[2]))
    if map_id is not None and bot.map_id() == map_id:
        return _("I'm on {map} at {x}, {y} but can't see you. Press E in the game, copy it with Shift+C and "
                 "send: come <what you copied>", map=atlas.label(map_id), x=int(me["x"]), y=int(me["y"]))
    return _("I can't see you. Press E in the game, copy it with Shift+C and send: come <what you copied>")


def _struck(bot: Bot, mid: int) -> bool:
    """Another player (a teammate, most likely) struck this monster lately (agent 44 casts)."""
    tracker = getattr(bot, "kill_tracker", None)
    claimed = getattr(tracker, "claimed", None)
    return bool(claimed and claimed(mid))


def help_target(bot: Bot, snap: dict[str, Any], p: dict[str, Any]):
    """A monster the team is fighting: within HELP of the player or of a teammate in view, and
    struck by a player, wounded, or attacking us; nearest to the player first. It used to be only
    the player's own wounded monsters, so a follower stood by while the rest of the team fought
    (players asked why it was so slow).
    The player's choices (followopts): a follower that only heals never fights; with help off only
    what attacks us is fought; with pull, also anything within that many tiles of the player,
    before anyone hits it; the skip names never."""
    if followopts.heal_only(bot):
        return None
    hitting = bot.attackers()
    team = [p] + [m for m in teamheal.mates(bot, snap) if m.get("id") != p.get("id")]
    helps, pull = followopts.helps_team(bot), followopts.pull(bot)

    def theirs(e: dict[str, Any]) -> bool:
        if e["id"] in hitting:
            return True
        if pull is not None and _dist(e, p) <= pull:
            return True               # (a choice of its own: with the team's fights left alone too)
        if not helps:
            return False
        return (any(_dist(e, t) <= HELP for t in team)
                and (e.get("hp", 0) < e.get("maxhp", 0) or _struck(bot, e["id"])))
    mobs = [e for e in bot.targets(snap, skip=followopts.skip(bot)) if theirs(e)]
    return min(mobs, key=lambda e: _dist(e, p)) if mobs else None


def _exit_taken(mid: int, seen: tuple[float, float]) -> dict[str, Any] | None:
    """The exit whose stand is within EXIT_NEAR of where the player was last seen, or None."""
    best = None
    for e in atlas.maps().get(mid, {}).get("exits", []):
        if e.get("dest") is None or not e.get("stand"):
            continue
        d = math.hypot(e["stand"][0] - seen[0], e["stand"][1] - seen[1])
        if d <= EXIT_NEAR and (best is None or d < best[0]):
            best = (d, e)
    return best[1] if best else None


def follow(bot: Bot, name: str, opts: dict[str, Any] | None = None):
    """Stay with the player until stopped: catch up when they move off, help with their fights,
    and go along when they change map. After LOST seconds without any sign of them, or with no way
    to them, it waits and teleports to the team leader (_wait_for_leader): only the user stops it.
    opts: a script line's options for this follow (followopts), before the character's settings."""
    bot.log(_("following {name}", name=name), speak=True)
    # Buffs are held back while following (the leader may not want them, and each one costs a
    # global cooldown and mana); the `buff` message turns them on for this follow.
    try:
        bot.following = name
        bot.follow_opts = dict(opts or {})
        if followopts.role(bot) != "both":
            bot.log(_("{role} while following", role=_(ROLE_SAID[followopts.role(bot)])))
        if followopts.heal_only(bot) and teamheal.heal_reach(bot) is None:
            bot.log(_("healing only while following, but this character has no team heal on a key (or healing "
                      "teammates is off on the Team tab): it will only follow"), speak=True)
        _follow(bot, name)
    finally:
        bot.following = None
        bot.follow_opts = {}
        bot.follow_buffs = False     # a later follow waits for its own `buff` message


def _follow(bot: Bot, name: str):
    seen: tuple[int, float, float] | None = None     # (map id, x, y) where we last saw them
    lost_since = None
    searched = False            # walked to where one of our games last saw them
    dungeon: Any = None         # the dungeon we were in at the last look (None: not in one)
    while True:
        bot.check()
        try:
            snap = bot.snap()
            bot.day_gate()                     # following farms the leader's map
            me = bot.look_after(snap["self"])
            if hazards.guard(bot, snap):     # (stuck in a zone: the run ends for the player)
                continue
            here = snap_map(snap)
            if poisonmap.follow_round(bot, here, name):    # (a teleport landed us on a poisoned map: out)
                continue
            dungeon = _out_of_dungeon(bot, dungeon, here)
            if _to_the_blacksmith(bot):
                seen, lost_since, searched = None, None, False     # look for them afresh
                continue
            p = find_player(snap, name)
            # (a heal went; or, out of their view, a boss come close: off it first)
            if teamheal.look_after(bot, snap) or (p is None and bossrange.by_player(bot, snap, None, 0)):
                continue
            teamheal.learn(bot)
            _keep_its_pet(bot, snap)
            if p:
                poisonmap.seen_elsewhere(bot, name)
                lost_since = None
                seen = (here, p["x"], p["y"])
                _keep_up(bot, name, snap, me, p)
                continue
            with bossrange.round_bosses(bot, snap):
                found = _follow_where_known(bot, name, here, me)
            if found:
                lost_since = None
                if found is not True:
                    seen = found
                continue
            lost_since = lost_since or clock_for(bot).time()
            if seen is None and not searched:
                searched = True
                spot = _last_seen(bot, name)
                if spot:
                    with bossrange.round_bosses(bot, snap):
                        _look_for(bot, name, spot)
                    lost_since = clock_for(bot).time()      # the walk there doesn't count as time lost
                    continue
            if seen and seen[0] == here:
                with bossrange.round_bosses(bot, snap):
                    went = _after_them(bot, name, here, me, seen)
                if went:
                    seen = None if went == "exit" else seen
                    continue
            if clock_for(bot).time() - lost_since > LOST:
                _wait_for_leader(bot, name, _("lost sight of {name}", name=name))
                lost_since, seen, searched = None, None, False
                continue
            bot.sleep(0.5)
        except NoWay as e:
            # a map we can't plan our way to (a dungeon entered through an NPC), a door still shut:
            # never the end of the follow - wait for the game to let us teleport to the leader
            _wait_for_leader(bot, name, str(e))
            lost_since, seen, searched = None, None, False


def _keep_its_pet(bot: Bot, snap: dict[str, Any]) -> None:
    """A follower that fights has its pet out, as a farm does; one that only heals doesn't (the pet would
    pull monsters onto the group)."""
    if not followopts.heal_only(bot):
        pets.keep_out(bot)
        pets.look_after(bot, snap)


def _to_the_blacksmith(bot: Bot) -> bool:
    """A piece broke that no toolbox can mend (engine/smith.py says when a follow goes): to the
    blacksmith instead of stopping, then back to where we were, to look for the player again. True when
    we went."""
    if not smith.now(bot):
        return False
    mid, me = bot.map_id(), bot.me()
    if not smith.trip(bot):
        return False
    bot.log(_("back to {map}", map=atlas.label(mid)))
    try:
        bot.travel(mid, (float(me.get("x", 0)), float(me.get("y", 0))))
    except NoWay as e:
        # no way back there (a place entered through an NPC, a door shut meanwhile): the follow goes on
        # from here. (Raised out of the follow's own handling of a NoWay it would end it.)
        bot.log(str(e))
    bot.set_modes()
    return True


def _out_of_dungeon(bot: Bot, was: Any, here: Any) -> Any:
    """The dungeon we are in now (None: none). Just put out of one (the leader's way out, its end
    chest, a death): the experience card the game ran on the way in is paused again, with
    xp_card_pause on - following never pauses or uses a card otherwise."""
    now = here if xpcard.dungeon_map(here) else None
    if was is not None and now is None:
        xpcard.left_dungeon(bot, _("out of {map}", map=atlas.label(was)))
    return now


def _wait_for_leader(bot: Bot, name: str, why: str) -> None:
    """No way to the player we know of: stay put (fighting what attacks us) and press Shift+P to
    the team leader whenever the game allows, until it takes us there, the player comes into view,
    or something moves us to another map (a respawn, the player's own summons). Said once, aloud;
    a stop from the user still ends it. It used to stop the follow ("no way from ... - go there
    yourself"), after a death outside a dungeon and at every map the bot can't plan its way to."""
    now = clock_for(bot).time()
    loud = now - getattr(bot, "wait_said_at", -WAIT_SAY_AGAIN) >= WAIT_SAY_AGAIN
    if loud:
        bot.wait_said_at = now
    bot.log(_("{why} - waiting here, and teleporting to the team leader (Shift+P) as soon as the game "
              "allows", why=why), speak=loud)
    start_map = bot.map_id()
    # in view behind a door that is still shut: wait until they move on, not at once into the
    # same "no way" again
    was = find_player(bot.snap(), name)
    tp = bot.__dict__.setdefault("_teleport", {"off": None, "next": 0.0, "not_leader": set()})
    told_off = blind_off = False
    while True:
        bot.check()
        hazards.require_out(bot)    # waiting in a danger zone is no waiting place
        poisonmap.follow_round(bot, bot.map_id(), name)     # (nor on a poisoned map)
        if bot.attackers() and not followopts.heal_only(bot):    # (a healer only: no fight, it waits on)
            # then on to the teleport and the sleep: one it won't fight (a boss, a skip name) still
            # hitting us would otherwise make this a loop that never rests
            bot.fight_back()
        if _to_the_blacksmith(bot):
            return                  # back from him: the follow looks for them again
        if bot.map_id() != start_map:
            return
        snap = bot.snap()
        bossrange.by_player(bot, snap, None, 0)    # a boss coming close: off it while we wait
        them = find_player(snap, name)
        if them is not None and (was is None or _dist(them, was) > GAP):
            return
        tp["not_leader"].discard(name.strip().lower())      # Shift+P goes to whoever leads: try it anyway
        if them is None or not hazards.zone_of(bot, them["x"], them["y"]):
            if not blind_off and teleport(bot, name):
                return
            if hazards.inside(bot):
                # (this Shift+P landed us in a danger zone: not again while we wait)
                blind_off = blind_off or _dist(bot.me(), snap["self"]) > 5
                hazards.require_out(bot)
        if bot.map_id() != start_map:
            return                      # it took us to the leader, who isn't our player: follow on from there
        if tp["off"] and not told_off:
            told_off = True
            bot.log(_("the game won't teleport us ({why}) - waiting for {name} to come back here",
                      why=tp["off"], name=name), speak=True)
        bot.sleep(WAIT_LOOK)


def keep(bot: Bot) -> int:
    """Tiles kept from the player (followopts.distance: the player's choice, inside the heal's reach)."""
    return followopts.distance(bot, teamheal.heal_reach(bot))


def _keep_up(bot: Bot, name: str, snap: dict[str, Any], me: dict[str, Any], p: dict[str, Any]):
    """The player is in view: help with their fight, else catch up (by the teleport phrase when
    far), else wait a moment. A boss the team is on is kept off instead (bossrange.by_player), and
    walked round."""
    with bossrange.round_bosses(bot, snap):
        mob = help_target(bot, snap, p)
        if mob:
            bot.fight(mob)
            return
        near = keep(bot)
        if bossrange.by_player(bot, snap, p, near) or _waits_at_zone_edge(bot, name, snap, me, p, near):
            return
        # (never inside the distance the player chose: Shift+P lands us right beside them)
        if _dist(me, p) > max(TELEPORT_FROM, near + GAP) and teleport(bot, name, p):
            return
        if _dist(me, p) > near + (GAP - NEAR):
            _walk_up(bot, name, _beside(bot, p), near)
            return
        bot.sleep(0.3)


def _waits_at_zone_edge(bot: Bot, name: str, snap: dict[str, Any], me: dict[str, Any], p: dict[str, Any],
                        near: int) -> bool:
    """They stand in a danger zone: never followed into it nor teleported to, but waited for at its
    edge (said once while they stay in it). False when they don't."""
    mid = snap_map(snap)
    zone = hazards.zone_of(bot, p["x"], p["y"], mid)
    st = getattr(bot, "zone", None)
    if zone is None:
        if st is not None:
            st.beside = None
        return False
    if st is not None and st.beside != zone:
        st.beside = zone
        now = clock_for(bot).time()
        speak = now - st.beside_said.get(zone, -math.inf) >= hazards.SAY_AGAIN
        if speak:
            st.beside_said[zone] = now
        bot.log(_("{name} is in {zone}: waiting at its edge", name=name, zone=zone), speak=speak)
    spot = hazards.safe_spot(bot, *_beside(bot, p), mid=mid)
    # (walk only when that brings us clearly nearer to them: someone moving about the middle of a
    # zone would send us round it for nothing)
    if (math.hypot(me["x"] - spot[0], me["y"] - spot[1]) > 1.5 and _dist(me, p) > near + (GAP - NEAR)
            and math.hypot(p["x"] - spot[0], p["y"] - spot[1]) < _dist(me, p) - GAP):
        _walk_up(bot, name, _beside(bot, p), near)
    else:
        bot.sleep(0.3)
    return True


def _follow_where_known(bot: Bot, name: str, here: int, me: dict[str, Any]) -> tuple[int, float, float] | bool | None:
    """Out of view, but one of our games plays them (True: we went after them), or the team
    phrase says where they are on this map ((map, x, y): where they are seen now). None: neither."""
    where = _locate(bot, name)
    if where:
        mid, x, y = where
        if poisonmap.stays_out(bot, mid):
            poisonmap.wait_before(bot, name)
            return True
        poisonmap.seen_elsewhere(bot, name)
        if here != mid:
            bot.log(_("{name} went to {map} - going too", name=name, map=atlas.label(mid)))
            bot.travel(mid, hazards.safe_spot(bot, x, y, mid))
        elif not (_dist(me, {"x": x, "y": y}) > TELEPORT_FROM and teleport(bot, name, {"x": x, "y": y})):
            _walk_up(bot, name, (int(x), int(y)))
        return True
    spot = teammate_position(bot, name)
    if spot:
        them = {"x": spot[0], "y": spot[1]}
        if not (_dist(me, them) > TELEPORT_FROM and teleport(bot, name, them)):
            _walk_up(bot, name, (int(spot[0]), int(spot[1])))
        return (here, spot[0], spot[1])
    return None


def _after_them(bot: Bot, name: str, here: int, me: dict[str, Any], seen: tuple[int, float, float]) -> str | None:
    """They left our view on this map: through the exit they stood by ("exit"), or walk to where
    they were last seen ("walked"). None when we are there already - or, by a boss we keep off, as
    close as we go (bossrange.held_off): the wait for them starts then."""
    e = _exit_taken(here, (seen[1], seen[2]))
    if e and poisonmap.stays_out(bot, e["dest"]):
        poisonmap.wait_before(bot, name)
        return "exit"
    if e:
        bot.log(_("{name} took the exit to {map} - following", name=name, map=atlas.label(e["dest"])))
        bot.cross_exit({"map": here, "stand": e["stand"], "rect": e["rect"], "dest": e["dest"]})
        return "exit"
    cell = (int(seen[1]), int(seen[2]))
    spot = hazards.safe_spot(bot, cell[0], cell[1], here)    # (the very spot _walk_up walks to: in a zone,
    if bossrange.held_off(bot, spot, me):        # as near as its edge; by a boss we keep off, as near as
        return None                              # we go, else we went back and forth for ever)
    if math.hypot(me["x"] - spot[0], me["y"] - spot[1]) > NEAR:
        _walk_up(bot, name, cell)
        return "walked"
    return None
