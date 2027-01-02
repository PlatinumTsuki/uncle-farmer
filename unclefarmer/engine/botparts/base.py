"""What every part of the bot shares: its exceptions, the walking directions, the game's
fixed texts and a few small helpers."""

from __future__ import annotations

import math
import re
from typing import Any

from ... import atlas, jsonio
from ...errors import carry_on
from ...i18n import _
from ...link import AgentError

DIRECTIONS: dict[tuple[int, int], str] = {(1, 0): "right", (-1, 0): "left", (0, 1): "down", (0, -1): "up"}  # y grows south
MOVE_SHOT_REACH = 8.0   # shooting while walking only for a character that hits from this far
NPC_HP = 20000000   # town NPCs report exactly this much HP; never a target
AGENT_SHEET = 43    # from here `ask sheet` reads the character sheet without the key or its window
GOAL_SEARCH = 20    # cells searched for open ground round a walk's goal that is a wall (walk_to)
CONFIRM = r"(?i)^\s*(ok|yes|confirm|sure|accept|确定|是)\b"   # the only follow-up entry ride() accepts


_skill_things: set[str] | None = None


def skill_things() -> set[str]:
    """Lower-case names of every class skill. Traps and totems a player puts down (Hunter's Tar
    Trap and Vine Trap, Shaman totems) come in as monsters named after the skill, with 100 HP; live
    2026-10-04 the bot shot its own traps for 15 s each. No monster in the atlas has a skill's name."""
    global _skill_things
    if _skill_things is None:
        from .. import combat
        _skill_things = {str(s["name"]).lower() for skills in combat.knowledge().values() for s in skills if s.get("name")}
    return _skill_things


def snap_map(snap: dict[str, Any]) -> Any:
    """The map id of a world snapshot. The agent sends the map as {"id": ..., ...}; a bare
    number is accepted too. The id itself, not the dict, is what keys a lookup."""
    m = snap.get("map")
    return m.get("id") if jsonio.is_object(m) else m


def in_secret_room(bot: Any) -> bool:
    """In a secret room the character walks and harvests but cannot attack: nothing there is fought,
    no walk is broken off for a hit, and a walk that stays stuck is left, never fought out of nor got
    out of by an exit or a stone (the stay is one of the day's entries)."""
    return atlas.kind(bot.map_id()) == "secret_room"


def steps(lo: int, hi: int, most: int) -> list[int]:
    """Evenly spaced whole numbers from lo to hi, both ends included, at most `most` apart."""
    if hi <= lo:
        return [(lo + hi) // 2]
    n = int(math.ceil((hi - lo) / float(most)))
    return [int(round(lo + (hi - lo) * i / float(n))) for i in range(n + 1)]


_steps = steps


def potion_kind(name: str) -> str | None:
    """"hp" for a red potion, "mp" for a blue one, "pet_hp"/"pet_mp" for the pet's, else None."""
    name = (name or "").lower()
    if "potion" not in name:
        return None
    k = "hp" if "red" in name else "mp" if ("blue" in name or "magic" in name) else None
    if k and "pet" in name:
        k = "pet_" + k        # Pet Large Red Potion heals the pet, never us
    return k


class Stopped(Exception):
    """The run has to end: the user pressed Stop, a stop rule fired, or something went wrong.
    final: nothing more can be done this run (a stop rule, the game unreadable, keys refused), so a
    task that goes on past a failed part - a survey skipping a map it can't reach - must end too."""

    stay: bool      # a follow/come run ends beside the player, not at its end place
    asked: bool     # a player asked for it (home): not farming ending by itself, so no after-stop action
    chain_end: str  # for a character chain (Run.end_kind): "done" (nothing more today), "day_over",
    #                 "stuck" (it needs its player), "refused" (nothing of it could be farmed: not ticked)
    plan_rule: bool  # the run ended the way the plan said (its stop_when rule, the next level, every farm done): no trouble
    normal_end: bool  # an expected end though no rule of the plan (the drop time used up, a player's come): no alarm
    drop_kept: bool  # not started for the drop time the player keeps: the chores still done keep out of the secret room
    stuck_in_zone: bool  # couldn't get out of a danger zone: the player takes over, nowhere else is walked to
    gear_broken: bool  # gear nothing can mend: the run ends, also from a trip that passes over its own failures
    told: bool      # its reason was said aloud when it was decided: the run's end writes it down but doesn't say it again
    friend: str     # the player whose `come` ended the run: a secret room isn't left when we are beside them
    practise: str   # out of potions of this kind, and the player wants practice in the secret room first

    def __init__(self, *args: object, final: bool = False) -> None:
        super().__init__(*args)
        self.final = final


class DayOver(Stopped):
    """The daily stop (engine/daily.py): farming is over for the day. final, so a task that passes
    over a failed part ends too; a failure it isn't, so what was being made is still tidied up, and
    in a Triggers list the steps that farm nothing still run. check() raises it once, for the
    cleaning up on the way out to work; should something pass over it all the same, the bot raises it
    again before farming goes on (day_gate)."""

    def __init__(self, *args: object) -> None:
        super().__init__(*args, final=True)


class DropSpent(Stopped):
    """The drop time down to what is kept, during a public farm of a run that has dungeons too: that farming
    ends there and the run goes on (engine/dungeonday.py). final, as DayOver, so nothing passes over it."""

    def __init__(self, *args: object) -> None:
        super().__init__(*args, final=True)
        self.normal_end = True


def expected_stop(e: Stopped) -> bool:
    """A stop that is no trouble though no rule of the plan, so no alarm rings for it: the daily stop,
    the drop time used up, a player's call."""
    return isinstance(e, DayOver) or getattr(e, "normal_end", False) is True or getattr(e, "asked", False) is True


class NoWay(Stopped):
    """No way there that the bot knows: a map it can't plan its way to (a dungeon entered through
    an NPC), or no walk across this map. A run stops on it like any Stopped; following catches it
    and waits for a teleport to the team leader instead (follow._wait_for_leader)."""


class FarmRefused(Stopped):
    """A farm refused: a map poisoned all over with nothing protecting us there (engine/poisonmap).
    A script passes over its line (script._do_farm). started: the farm was already under way;
    went_in: it got onto the map first."""

    def __init__(self, *args: object, started: bool = False, went_in: bool = False) -> None:
        super().__init__(*args)
        self.started, self.went_in = started, went_in


class GameBroken(Stopped):
    """The game itself stopped working (it ran out of memory): nothing the bot does there works any
    more, so no guarding, no walk to the end place, and no closing the game or the PC as if farming
    had ended - the player restarts the game."""

    def __init__(self, *args: object) -> None:
        super().__init__(*args, final=True)


class GameLost(Stopped):
    """Our character left the game and didn't come back (the connection dropped and logging back
    in failed, or the player was logged out): nothing can be done in that game any more, so no
    guarding and no walk to the end place. The run's place is kept, to carry on from later.
    connection: lost through the game's connection to the server (not a frozen or closed game),
    so a game that is back on line by the time it would be opened again is carried on in.
    refused: the server's reason when no login is to be tried (takeback): opening the game again is
    no use either; 0 otherwise."""

    def __init__(self, *args: object, connection: bool = False, refused: int = 0) -> None:
        super().__init__(*args, final=True)
        self.connection = connection
        self.refused = refused


class PausedUnread(Exception):
    """A reading for the results alone found the game unreadable, on the way into a pause or once the
    farm or the run is over: it is left out. Waiting for the game there would pause again inside the
    pause, or log the character back in while the player has the game or the run has ended."""


class RestartGame(Stopped):
    """A script's restart_game line: the run ends here, without on_stop, the walk to an end place or
    anything done after farming; the window closes the game, opens it again and starts the script
    again from its first line (gui/mainparts/carryon.py)."""

    def __init__(self, *args: object) -> None:
        super().__init__(*args, final=True)


class WrongCharacter(Stopped):
    """Another character is in the run's game now (switched to by hand in the same game, an account
    holding several characters): the run ends at once, rather than farming as the wrong character,
    with nothing done in the game - no guarding, no walk to the end place, no restock - since every
    rule it holds is the other character's. Live 2026-11-24: a run
    paused, the player switched to another character, and the run went on with its own restock on
    that one. Not carried on later, and the game is not opened again."""

    def __init__(self, *args: object) -> None:
        super().__init__(*args, final=True)


class Respawned(Exception):
    """We died and came back (map respawn or the city): whatever we were doing starts over."""


class LosingFight(Exception):
    """Farming, HP stayed under panic_below for panic_after seconds with flee_on_panic: the fight
    is dropped and the farm loop flees to town with the hearthstone (FarmingMixin._flee). by: the
    player who attacked us, when that is why (leave_on_player_attack, engine/players.py)."""

    def __init__(self, by: str | None = None) -> None:
        super().__init__()
        self.by = by


# A best-effort action may ignore a failure, but never one of these: the run has to stop (Stopped),
# start over (Respawned), or report the lost agent (AgentError) - not carry on as if nothing happened.
STOPPING = (Stopped, Respawned, LosingFight, AgentError)


AGENT_PATIENCE = 3    # wrong answers in a row before an agent command is given up for the run


def agent_strike(bot: Any, what: str, ok: bool) -> bool:
    """Count one answer to an agent command (slot, use, select): a good one forgives the misses
    before it; True once AGENT_PATIENCE wrong ones came in a row - only then is the command given
    up for the rest of the run. One odd answer (the game changing the bag just as it is read)
    used to send the bot back to the keyboard and the arrow keys for the whole night."""
    misses: dict[str, int] | None = getattr(bot, "agent_misses", None)
    if misses is None:
        misses = bot.agent_misses = {}
    if ok:
        misses.pop(what, None)
        return False
    misses[what] = misses.get(what, 0) + 1
    return misses[what] >= AGENT_PATIENCE


def note_failure(bot: Any, where: str, exc: BaseException) -> None:
    """Log an ignored failure once per kind per run: a broken corner must not be silent, and must
    not fill the log either (the same failure in a 25 Hz loop would). Tests re-raise it."""
    carry_on(exc, where, log=False)         # (said below, once per run, in the bot's own log)
    seen: set[tuple[str, str]] | None = getattr(bot, "failure_notes", None)
    if seen is None:
        seen = bot.failure_notes = set[tuple[str, str]]()
    key = (where, type(exc).__name__)
    if key not in seen:
        seen.add(key)
        log = getattr(bot, "log", None)
        if log:
            log(_("{where} failed: {err} (carrying on)", where=where, err=exc))


# The respawn menu (IN op=62 after death, seen in our logs on normal maps, crystal maps and the
# pyramid): "Please select your respawn method" with some of
#   Map Respawn | Respawn back to the City (<square>) (asks "Are you sure...?")
#   Respawn On-Spot with Resurrection Crystal; Costs 2 ... | Map Respawn with Resurrection Crystal; ...
#   Purchase Resurrection Crystal in the mall (never)
RESPAWN_MENU = r"select your respawn method"
RESPAWN = {"map": r"^\s*Map Respawn\s*$", "city": r"back to the City",
           "crystal_spot": r"On-Spot with Resurrection Crystal", "crystal_map": r"Map Respawn with Resurrection Crystal"}


def is_respawn_menu(b: Any, top: dict[str, Any] | None) -> bool:
    """The game's "Please select your respawn method" menu (or one with its map or city entry):
    the death handling answers it, nothing else closes it (Escape doesn't, in the game)."""
    if not top:
        return False
    if any(re.search(RESPAWN_MENU, t, re.I) for row in top.get("rows", []) for e in row if e
           for t in b.entry_texts(e)):
        return True
    return any(b.find_entry(top, RESPAWN[k]) for k in ("map", "city"))
