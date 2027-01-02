"""The day's limits and dungeons (asked 2027-01-02): only killing monsters on public maps spends the day's drop
time, so a run with dungeons in it isn't refused, or ended, for the drop time or for the daily stop before the
reset: its public farming is skipped and its dungeons are still done.

A run with dungeons and public farming both (runner.Run._dungeon_work) has bot.dungeons_too. In it the daily stop
is held off (daily_done) and armed only around what may spend drop time (armed): a public farm, a follow, the
chores' secret room. Once the day's limit is met, bot.public_off says which ("day" or "drop") for the rest of the
run: it never farms a public map again, not even after the reset."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Generator, Iterator, Sequence
from typing import TYPE_CHECKING, Any

from .. import daily
from ..i18n import _
from . import dungeonhold, hazards, poisonmap
from .botparts.base import DayOver, DropSpent, Stopped

if TYPE_CHECKING:
    from .bot import Bot

DAY, DROP = "day", "drop"


# ---------------------------------------------------------------------------------------- the run under way
def on(b: Any) -> bool:
    """Has this run dungeons to do besides its public farming? (b may be a test's stand-in.)"""
    return bool(getattr(b, "dungeons_too", False))


def over(b: Bot) -> bool:
    """Is public farming over for this run, in a run with dungeons? The daily stop passed, or the drop time is
    down to what is kept (a fresh sheet). It stays over for the rest of the run, and is said once. Always False
    in a run without dungeons: its day ends it, as ever."""
    if not on(b):
        return False
    if not b.public_off:
        if b.daily_stop_at and b.clock.time() >= b.daily_stop_at:
            b.public_off = DAY
        elif _drop_used_up(b):
            b.public_off = DROP
        else:
            return False
    say(b)
    return True


def _drop_used_up(b: Bot) -> bool:
    """As drop_before_start: nothing of the drop time is left to farm (False without that stop, or when the
    sheet doesn't say)."""
    if b.drop_keep is None and not b.p.get("stop_on_drop_time", True):
        return False
    got = b.drop_to_farm(b.refresh_sheet(force=True) or {})
    return got is not None and got[1] <= 0


def say(b: Bot) -> None:
    """Once a run: public farming is over, the dungeons are not."""
    if b.public_said:
        return
    b.public_said = True
    b.log(_("the day's farming is over: public farming is skipped, the dungeons are still done")
          if b.public_off == DAY else
          _("drop time used up: public farming is skipped, the dungeons are still done"), speak=True)


def stop(b: Bot) -> Stopped:
    """The day's limit as a follow meets it: a follow is held to the day as before, and ends the script."""
    if b.public_off == DAY:
        return DayOver(_("it's {time} - the day's farming is over (the drop time resets at {reset})",
                         time=time.strftime("%H:%M"), reset=b.daily_reset or daily.reset_clock()))
    stopped = Stopped(_("drop time used up"))
    stopped.normal_end = True
    return stopped


@contextlib.contextmanager
def armed(b: Bot) -> Generator[None]:
    """Around something that may spend drop time: the daily stop holds it. In a run with dungeons the stop is held
    off everywhere else, so it cuts no sale, trip or dungeon. Also inside a dungeon's farm (drop_free): the secret
    room it leaves for spends drop time."""
    if not on(b) or b.public_off:
        yield
        return
    was, free = b.daily_done, bool(getattr(b, "drop_free", False))
    b.daily_done, b.drop_free = False, False
    try:
        yield
    except DayOver:
        was = True          # (raised, so spent: what is tidied up on the way out isn't cut a second time)
        raise
    finally:
        b.daily_done, b.drop_free = was, free


def cut(b: Bot, e: Stopped) -> None:
    """The day's limit met in the middle of a public farm, of the chores or of a secret room trip, in a run with
    dungeons (e: DayOver or DropSpent): public farming ends there, the run goes on."""
    b.public_off = b.public_off or (DROP if isinstance(e, DropSpent) else DAY)
    b.day_pending = False
    say(b)


def leave_farm(b: Bot) -> None:
    """Off the monsters after a cut farm, as the end of a run would: what comes next may be a wait."""
    from . import chores          # (chores imports this module)
    chores.out_if_inside(b)       # (a stop that fell in the secret room: there is no walk out of one)
    hazards.require_out(b)
    watches = b.watches               # (off a poisoned map the stop rules are put by: they are the run's again)
    poisonmap.out_after_run(b)
    b.watches = watches
    b.leave_monsters()


# ---------------------------------------------------------------------------------------- what a run has to do
def every(nodes: list[Any], subs: dict[str, list[Any]] | None) -> Iterator[Any]:
    """The script's lines and its subs', however deep in their blocks."""
    todo: list[Any] = list(nodes) + [n for body in (subs or {}).values() for n in body]
    while todo:
        node = todo.pop()
        yield node
        todo.extend(getattr(node, "body", []) or [])
        for _cond, body in getattr(node, "branches", []) or []:
            todo.extend(body)


def dungeon_line(node: Any, here: int | None = None, maybe: bool = False) -> bool:
    """A line that is a dungeon to do: `dungeon` (not its check), or a farm of a confirmed dungeon. A farm line
    without a map farms the map stood on: here; with no telling where that is, maybe says how it counts."""
    kind = getattr(node, "kind", "")
    opts: dict[str, Any] = getattr(node, "opts", None) or {}
    if kind == "dungeon":
        return not opts.get("check")
    if kind != "farm":
        return False
    mid: Any = opts.get("map")
    if mid is None:
        if here is None:
            return maybe
        mid = here
    return isinstance(mid, int) and dungeonhold.spends_no_drop(mid)


def work(nodes: list[Any], subs: dict[str, list[Any]] | None, p: dict[str, Any], stages: Sequence[str],
         here: int | None = None, maybe: bool = False) -> tuple[bool, bool]:
    """(has dungeons, farms public maps) of a run's script lines and of the Triggers lists it runs (stages)."""
    from . import triggers
    dungeons = any(dungeon_line(n, here, maybe) for n in every(nodes, subs))
    public = triggers.farms_public(nodes, subs)
    for stage in stages:
        try:
            rows = [row for row in triggers.steps(p, stage) if row["enabled"]]
        except triggers.TriggerFailed:      # (a list that can't be read: the run that gets to it says so)
            continue
        for row in rows:
            inside, outside = step_work(p, str(row["action"]), here, maybe)
            dungeons, public = dungeons or inside, public or outside
    return dungeons, public


def step_work(p: dict[str, Any], action: str, here: int | None = None, maybe: bool = False) -> tuple[bool, bool]:
    """(has dungeons, farms public maps) of one Triggers step: the dungeon step, or a saved script's lines."""
    from . import autopilot, triggers
    from .script import ScriptError, parse
    if action == "dungeon":
        return True, False
    if not action.startswith("script:"):
        return False, False
    try:
        main, subs, on_stop = parse(autopilot.step_text(p, action))
    except (OSError, ScriptError, ValueError):      # (the step says so when it runs)
        return False, False
    return (any(dungeon_line(n, here, maybe) for n in every(main + on_stop, subs)),
            triggers.farms_public(main + on_stop, subs))
