"""Ordered per-character Before/After farming sequences of Tools jobs and saved scripts.

Each stage has independent ordered steps with enabled, delay-after-success and deterministic
fields. A failed deterministic step stops the sequence; other ordinary failures are logged and
allow the next step. Legacy checkbox profiles retain JOBS order until edited. Tools use their
existing result contracts: counts (including zero), summaries and 'a trip was made' booleans
are not failure flags; failure is an exception. Scripts use the existing interpreter and isolate
their stop conditions. No new thread or timer is created for an individual step.

When (engine/runner.py):
  before  a plan or a script that farms, just before its first line - after the scan and the
          results' start, before the day's chores. Never for a Tools job, the walking assistant,
          `come`/`follow`, or a script without a farm or dungeon command.
  after   a farming run that ended by itself (the plan done, a stop rule, the daily stop), before
          the results close and before the game is closed or the PC shut down. Never after Stop, a
          lost or frozen game, `come`/`follow`, a tool or the walking assistant.
Each stage runs at most once a run, however often it is asked.

A deterministic preparation failure also prevents farming from starting. The player's Stop,
a frozen game or a lost connection always ends the sequence. Scheduled stages use the same
executor independently of the farming cycle.

A step whose script or keyboard profile was deleted is turned off (not removed) and keeps a "lost_item"
mark saying what it named (engine/lost.py): it is an ordinary step that isn't enabled, so the run goes on
without it - even a deterministic one, which no longer stops the run.

A step of an action this version doesn't have (one a newer version added) stays in the list as it is, with the
keys it has: it is shown in the lists, and when it is enabled and the run reaches it, it fails like any step
(run_action says why): the list goes on, unless the step must succeed. Nothing is lost by saving the list."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import math
from typing import TYPE_CHECKING, Any

from .. import jsonio, keepkeys, lostmark
from ..errors import carry_on
from ..i18n import N_, _
from ..link import AgentError
from . import activities, dungeonday, dungeonhold, keyboard, town
from .botparts.base import DayOver, GameBroken, GameLost, Stopped, WrongCharacter, expected_stop

if TYPE_CHECKING:
    from .bot import Bot

STAGES = ("before", "after")
# (job = its script command and results part, what the log calls it), in the order they run: the
# jobs a trigger runs straight, then those it runs through their script command (engine/activities.py)
JOBS: tuple[tuple[str, str], ...] = tuple((a.key, a.label) for a in activities.ACTIVITIES if a.direct)
# the town function each town job is (looked up when it runs)
TOWN_JOBS = {a.key: a.town for a in activities.ACTIVITIES if a.town}
FARMING_COMMANDS = ("farm",) + tuple(a.key for a in activities.ACTIVITIES if a.farms)
TOOLS = tuple((a.key, a.label) for a in activities.ACTIVITIES if a.listed) + (
    ("construction_scan auto=announcement", N_("scanning the constructions, then a gang announcement")),
    ("construction_scan auto=broadcast", N_("scanning the constructions, then a broadcast")),
    ("construction_scan auto=system", N_("scanning the constructions, then a system message")))


MAX_DELAY = 3600.0       # seconds: a longer wait is a typo, not a plan (a schedule does long gaps)
# The keys of a step this version reads and writes. A step read from a profile keeps any other key it holds (one a
# newer version added), after these, so that editing and saving the list never loses it (keepkeys.py).
STEP_KEYS = ("action", "delay", "enabled", "deterministic", lostmark.KEY)


class TriggerFailed(Stopped):
    """A deterministic dependency failed; farming must not start after failed preparation."""


def check_action(action: str) -> None:
    """ValueError (said) when this version has no such action: a tool, a saved script or a keyboard profile."""
    if action.startswith(keyboard.ACTION_PREFIX):
        keyboard.profile_name(action.removeprefix(keyboard.ACTION_PREFIX))
    elif action not in dict(TOOLS) and not (action.startswith("script:") and action[7:].strip()):
        raise ValueError(_("Choose a tool or a saved script."))


def known(action: str) -> bool:
    """This version has the action (it can run it, or say that the script it names is gone). A step of any other
    action - one a newer version has - is kept in the list as it is, and not run (see sequence() and run_action())."""
    try:
        check_action(action)
    except ValueError:
        return False
    return True


def step(action: str, delay: object = 0, enabled: object = True, deterministic: object = False,
         lost: object = "", foreign: bool = False) -> dict[str, Any]:
    """One step as it is saved. lost: the step was turned off because the script or keyboard profile it
    names was deleted (engine/lost.py): that "script:Name" or "keyboard:Name", kept only on a step that is
    off. A value that isn't a usable mark (a hand-edited file) is no mark, never an error. foreign: the
    action is one this version doesn't have (known() says so): the step is kept as it is, for the version
    that has it; the rest of it is checked all the same."""
    if not foreign:
        check_action(action)
    if (isinstance(delay, bool) or not isinstance(delay, (int, float)) or not math.isfinite(delay) or delay < 0
            or delay > MAX_DELAY):
        raise ValueError(_("The delay must be between 0 and {most} seconds.", most=int(MAX_DELAY)))
    if not isinstance(enabled, bool) or not isinstance(deterministic, bool):
        raise ValueError(_("The trigger's enabled setting must be true or false."))
    row: dict[str, Any] = {"action": action, "delay": float(delay), "enabled": enabled, "deterministic": deterministic}
    if not enabled and lostmark.valid(lost):
        row[lostmark.KEY] = lost
    return row


def sequence(p: dict[str, Any], stage: str) -> dict[str, Any]:
    """Read a stage without mutating the profile. Missing stages retain legacy checkbox settings."""
    if stage not in STAGES:
        raise ValueError(_("Choose Before farming or After farming."))
    raw = p.get("trigger_sequences", {})
    if not jsonio.is_object(raw):
        raise ValueError(_("The trigger sequence settings are invalid."))
    if stage not in raw:
        return {"steps": [step(job, enabled=p.get(setting(job, stage)) is True) for job, _w in JOBS]}
    cfg = raw[stage]
    if not jsonio.is_object(cfg) or not jsonio.is_array(cfg.get("steps")):
        raise ValueError(_("The trigger sequence settings are invalid."))
    rows: list[dict[str, Any]] = []
    for row in cfg["steps"]:
        if not jsonio.is_object(row) or not isinstance(row.get("action"), str):
            raise ValueError(_("The trigger sequence settings are invalid."))
        # (a step of an action this version doesn't have stays in the list, shown and not run: a newer version
        # added it. Its other keys are checked as any step's are)
        got = step(row["action"], row.get("delay", 0), row.get("enabled", True), row.get("deterministic", False),
                   row.get(lostmark.KEY, ""), foreign=not known(row["action"]))
        got.update(keepkeys.unknown(row, STEP_KEYS))        # (after the keys it knows: they keep their checks)
        rows.append(got)
    return {"steps": rows, **keepkeys.unknown(cfg, ("steps",))}     # (a key of the list itself a newer version added)


def lists(p: dict[str, Any], stages: Mapping[str, dict[str, Any]]) -> dict[str, Any]:
    """The profile's trigger_sequences with these stages in it (the lists as a window holds them: sequence() and
    the window give them back with the keys they had), and what else the profile has there kept as it is: a key of
    the container, or a stage, that a newer version added."""
    return {**stages, **keepkeys.unknown(p.get("trigger_sequences"), STAGES)}


def setting(job: str, stage: str) -> str:
    """The profile key of a job's tick at a stage: "sell_shards_before_farming"."""
    return "%s_%s_farming" % (job, stage)


SETTINGS: tuple[str, ...] = tuple(setting(job, stage) for stage in STAGES for job, _w in JOBS)


def steps(p: dict[str, Any], stage: str) -> list[dict[str, Any]]:
    """The stage's saved steps for a run. A list that can't be read (a hand-edited profile) ends
    the stage with a line saying where to fix it, not an 'unexpected error'."""
    try:
        rows: list[dict[str, Any]] = sequence(p, stage)["steps"]
    except ValueError as e:
        raise TriggerFailed(_("Character settings, Triggers: the {stage} list can't be read ({err}) - open "
                              "Character settings and save it again",
                              stage=_("Before farming") if stage == "before" else _("After farming"), err=e)) from e
    return rows


def ticked(p: dict[str, Any], stage: str) -> list[str]:
    """The jobs ticked for that stage, in the order they run. Only a real True counts."""
    return [row["action"] for row in steps(p, stage) if row["enabled"]]


def what(job: str) -> str:
    """What the log calls the job ("selling shards")."""
    if job.startswith("script:"):
        return _("script {name}", name=job[7:])
    if job.startswith(keyboard.ACTION_PREFIX):
        return _("Apply keyboard profile {name}", name=job.removeprefix(keyboard.ACTION_PREFIX))
    return _(dict(TOOLS).get(job, job))


def action_text(b: Bot, action: str) -> str:
    """The script a step that isn't one of JOBS runs: a saved script's text, or the tool's own
    command (Dungeons with the ending place saved in Tools, Dungeons, as the Tools menu runs it)."""
    from .plan import script_path
    if action.startswith(keyboard.ACTION_PREFIX):
        return keyboard.command(action.removeprefix(keyboard.ACTION_PREFIX)) + "\n"
    if action.startswith("script:"):
        try:
            with open(script_path(action[7:]), encoding="utf-8-sig") as source:
                return source.read()
        except OSError as e:
            raise Stopped(_("Couldn't open it: {err}", err=e)) from e
    if action == "dungeon":
        from . import dungeon
        return dungeon.script(dungeon.config(b.p))
    if action in dict(TOOLS):
        return action + "\n"
    raise ValueError(_("Choose a tool or a saved script."))


def step_farms(b: Bot, action: str) -> bool:
    """Does the step farm on public maps (a saved script with a farm line)? Such a step is held to the
    day's farming window like any farming run; a dungeon isn't (it spends no drop time). A script that
    can't be read or parsed farms nothing: running it fails on its own."""
    if action in dict(JOBS) or action == "dungeon":
        return False
    from .script import ScriptError, parse
    try:
        main, subs, _on_stop = parse(action_text(b, action))
    except (Stopped, ScriptError, ValueError):
        return False
    return farms_public(main, subs)


def run_action(b: Bot, action: str) -> None:
    if not known(action):
        # a step a newer version put in the list: it stays there, and this version says it can't run it - an
        # ordinary failure of that step, which stops the list only when the step must succeed
        raise Stopped(_("this version doesn't have the action {action} (a newer version added it): turn the step off "
                        "in Character settings, Triggers, or run it with the version that has it", action=action))
    if action in dict(JOBS):
        # Existing returns are counts, summaries or 'a trip was made', not success booleans.
        run_job(b, action)
        return
    from .script import Runner, ScriptError
    text = action_text(b, action)
    watches = b.watches
    b.watches = []
    try:
        try:
            Runner(b, text).run()
        except ScriptError as e:
            raise Stopped(str(e)) from e
    finally:
        b.watches = watches


def run_job(b: Bot, job: str, check_only: bool = False) -> object:
    """One job, the same whoever asks for it: the Tools menu (its script command), a trigger, or a
    player's script. Inside the job's own results part."""
    return activities.run(b, job, check_only)


def farms(nodes: list[Any], subs: dict[str, list[Any]] | None = None) -> bool:
    """Does a parsed script (its main lines and subs) farm somewhere: a farm or dungeon command,
    however deep in its blocks? A plan always does."""
    todo: list[Any] = list(nodes) + [n for body in (subs or {}).values() for n in body]
    while todo:
        node = todo.pop()
        if getattr(node, "kind", "") in FARMING_COMMANDS:
            return True
        todo.extend(getattr(node, "body", []) or [])
        for _cond, body in getattr(node, "branches", []) or []:
            todo.extend(body)
    return False


def only_checks(main: list[Any], subs: dict[str, list[Any]], on_stop: list[Any]) -> bool:
    """A parsed script that does nothing but check: every line a job's "check" (a login line, and an
    end_at line saying where to end, aside). Such a run changes nothing, so its end doesn't either."""
    jobs = [n for n in main if getattr(n, "kind", "") not in ("end_at", "login")]
    return bool(jobs) and not subs and not on_stop and all(getattr(n, "opts", {}).get("check") for n in jobs)


def public_line(node: Any, here: int | None = None) -> bool:
    """A line that spends drop time, or may: a follow, or a farm line but on a map that is surely a dungeon
    (dungeonhold.spends_no_drop). A farm line without a map farms the map stood on: here (None: not known, so
    taken as public); map=best picks a field."""
    kind = getattr(node, "kind", "")
    if kind != "farm":
        return kind == "follow"
    opts: dict[str, Any] = getattr(node, "opts", None) or {}
    mid: Any = opts.get("map") or here
    return not isinstance(mid, int) or not dungeonhold.spends_no_drop(mid)


def farms_public(nodes: list[Any], subs: dict[str, list[Any]] | None = None, here: int | None = None) -> bool:
    """Does a parsed script have a farm or follow line that spends drop time (public_line), however deep? Only
    killing monsters on public maps does (a dungeon, gathering or a tool doesn't; following a leader does), so
    only such a script is held to the daily stop and to the drop time left."""
    todo: list[Any] = list(nodes) + [n for body in (subs or {}).values() for n in body]
    while todo:
        node = todo.pop()
        if public_line(node, here):
            return True
        todo.extend(getattr(node, "body", []) or [])
        for _cond, body in getattr(node, "branches", []) or []:
            todo.extend(body)
    return False


def follow_roles(nodes: list[Any], subs: dict[str, list[Any]] | None, default: str) -> set[str]:
    """The roles of a parsed script's follow lines, however deep: each line's own role=, else default."""
    todo: list[Any] = list(nodes) + [n for body in (subs or {}).values() for n in body]
    roles: set[str] = set()
    while todo:
        node = todo.pop()
        if getattr(node, "kind", "") == "follow":
            chosen: dict[str, Any] = getattr(node, "opts", {}).get("follow") or {}
            roles.add(str(chosen.get("role", default)))
        todo.extend(getattr(node, "body", []) or [])
        for _cond, body in getattr(node, "branches", []) or []:
            todo.extend(body)
    return roles


def called_from(nodes: list[Any], subs: dict[str, list[Any]]) -> list[Any]:
    """Lines and every sub they call (a `call` line, however deep in its blocks, and the calls those
    subs make in turn): a sub no line reaches isn't in it, and a sub that calls itself is read once."""
    out: list[Any] = list(nodes)
    seen: set[str] = set()
    todo: list[Any] = list(nodes)
    while todo:
        node = todo.pop()
        if getattr(node, "kind", "") == "call":
            name = getattr(node, "args", None)
            if isinstance(name, str) and name in subs and name not in seen:
                seen.add(name)
                out.extend(subs[name])
                todo.extend(subs[name])
        todo.extend(getattr(node, "body", []) or [])
        for _cond, body in getattr(node, "branches", []) or []:
            todo.extend(body)
    return out


HERE = 0                 # first_farm_map: the first farm line names no map, so it farms where it stands


def first_farm_map(nodes: list[Any], subs: dict[str, list[Any]] | None = None,
                   done: Callable[[Any], bool] | None = None) -> int | None:
    """The map a parsed script farms on first: its first farm line, in reading order and however
    deep in its blocks (a plan's spots sit inside a repeat), then its subs'. HERE when that line
    names no map; None when the script first goes into a dungeon, or doesn't farm. done(node): a
    farm line the run will skip at once (its until= already true - a spot whose share of the drop
    time is used up), passed over as the run passes over it."""
    def walk(body: list[Any]) -> tuple[bool, int | None]:
        for node in body:
            kind = getattr(node, "kind", "")
            if kind == "farm" and done is not None and done(node):
                continue
            if kind == "farm":
                mid = (getattr(node, "opts", {}) or {}).get("map")
                if isinstance(mid, str):
                    return True, None     # map=best: known only when the line runs
                return True, int(mid) if mid else HERE
            if kind == "dungeon":
                return True, None
            inner = list(getattr(node, "body", []) or [])
            for _cond, branch in getattr(node, "branches", []) or []:
                inner += branch
            found, mid = walk(inner)
            if found:
                return found, mid
        return False, None

    for body in [nodes] + list((subs or {}).values()):
        found, mid = walk(body)
        if found:
            return mid
    return None


def run_step(b: Bot, action: str, farming_window: Callable[[], None] | None,
             log: Callable[..., None] = lambda *_a: None) -> None:
    """One step: a step that farms first asks farming_window (the day's farming window), then it
    runs - unless it would read shard prices that are still fresh (_prices_fresh)."""
    if _prices_fresh(b, action, log):
        return
    if farming_window is not None and step_farms(b, action):
        farming_window()
        # in a run with dungeons whose public farming is over, a step of public farming alone is left out
        # (one with a dungeon runs: its script skips its own farm lines)
        if dungeonday.on(b) and b.public_off and not dungeonday.step_work(b.p, action, b.map_id())[0]:
            log(_("{job} skipped: public farming is over for today", job=what(action)))
            return
    run_action(b, action)


def wait(b: Bot, seconds: float) -> None:
    """The wait after a step. It farms nothing, so the daily stop may pass during it (a step that
    farms after it is held to the window by run_stage's farming_window); Stop and a lost game
    still end it, and end the enclosing Run - the next step never starts."""
    deadline: float = getattr(b, "daily_stop_at", 0.0)     # (a stand-in bot may have none)
    b.daily_stop_at = 0.0
    try:
        b.sleep(seconds)
    finally:
        b.daily_stop_at = deadline


def _prices_fresh(b: Bot, job: str, log: Callable[..., None]) -> bool:
    """Updating shard prices in a Before or After farming list is a walk to the Shard Broker every
    time: a run started on its farming map went to town and back for prices read minutes before.
    Prices read less than town.SHARD_PRICES_FRESH ago are kept (True, and said)."""
    if job != "update_shard_prices":
        return False
    age = town.shard_prices_age(b)
    if age is None or age >= town.SHARD_PRICES_FRESH:
        return False
    log(_("the shard prices were read {hours} ago - not going to the Shard Broker for them again "
          "before {most} hours", hours=_hours(age), most=int(town.SHARD_PRICES_FRESH // 3600)))
    return True


def _hours(seconds: float) -> str:
    minutes = int(seconds // 60)
    return "%d h %02d min" % (minutes // 60, minutes % 60) if minutes >= 60 else "%d min" % minutes


def _ends_stage(b: Bot, e: Stopped, stage: str, stopped: Callable[[], bool]) -> bool:
    """Does this stop end the whole list? Stop, and a final one. But the daily stop, outside the
    Before farming list, ends only the step it cut: those that farm nothing still run
    (farming_window holds back one that farms)."""
    day_over = isinstance(e, DayOver) and stage != "before"
    if stopped() or (getattr(e, "final", False) and not day_over):
        return True
    if day_over:
        b.day_pending = False
    return False


def _run_listed(b: Bot, job: str, places: dict[str, Any] | None, index: int,
                farming_window: Callable[[], None] | None, log: Callable[..., None], after: bool = False) -> None:
    """run_step for a step of a list: in the Before farming one, with the step's own place
    (b.step_place), kept by its number for a run whose game is lost in the middle of the list. In
    the After list (after), the daily stop is spent again once the step is over: farming_window
    armed it for a step that farms, and it must not cut the next one."""
    try:
        if places is None:
            run_step(b, job, farming_window, log)
            return
        b.step_place = places.setdefault("%d:%s" % (index, job), {})     # the step, not only its number
        try:
            run_step(b, job, farming_window, log)
        finally:
            b.step_place = None
    finally:
        if after:
            b.daily_done = True


def _chores_went_well(b: Bot, job: str, must: bool) -> None:
    """The chores run goes on past a chore that fails, so a chores step that must succeed is told
    afterwards: Stopped when something went wrong with one (a menu that didn't come, a refusal, what
    couldn't be confirmed). Nothing to do is no failure."""
    wrong: list[str] = getattr(b, "chore_problems", [])
    if job == "chores" and must and wrong:
        raise Stopped(_("something went wrong with: {chores}", chores=", ".join(wrong)))


def _done_before(leading: list[str], job: str, head: str, log: Callable[..., None]) -> bool:
    """A step that a run cut off in the middle of the list had finished (leading: those still to be
    found at the head of the list, in order): left out, and said. The first step that isn't one of
    them - a list changed meanwhile - ends the skipping: every step from there on runs."""
    if leading and leading[0] == job:
        leading.pop(0)
        log(_("{stage}, carrying on: {job} was done before the interruption", stage=head, job=what(job)))
        return True
    leading.clear()
    return False


def _note_failure(e: BaseException, trouble: Callable[[], None]) -> bool:
    """A step didn't finish: was it cut as meant (the day's stop, a player's call)? trouble() else."""
    meant = isinstance(e, Stopped) and expected_stop(e)
    if not meant:
        trouble()
    return meant


def run_stage(b: Bot, stage: str, log: Callable[..., None], stopped: Callable[[], bool],
              farming_window: Callable[[], None] | None = None, skip: Sequence[str] = (),
              progress: Callable[[str], None] = lambda _job: None,
              trouble: Callable[[], None] = lambda: None) -> list[tuple[str, bool]]:
    """Execute enabled steps in saved order, returning [(action, finished)] for attempted actions.
    A failed deterministic action raises TriggerFailed; unchecked ordinary failures continue.
    Stop/fatal connection errors end the stage. An interrupted delay propagates to the enclosing
    Run, so no subsequent action starts and cleanup plus scheduled history still run.
    farming_window (the runner's): called before a step that farms (step_farms); it raises
    Stopped when the day's farming is over and otherwise arms the daily stop for the step, so no
    step farms across the drop-time reset. A delay alone may run past the daily stop.
    A game lost, a broken one or another character in it ends either stage by raising: the run must
    know its game was lost (after the list too, so it is opened again and the list taken up).
    skip: the steps a run cut off in the middle of the list had finished (they are in this order at
    its start, and left out); progress(job) is told after each step that is over, to keep the place.
    trouble() is told of each step that failed for a reason of its own, not cut as meant."""
    rows: list[dict[str, Any]] = [row for row in steps(b.p, stage) if row["enabled"]]
    jobs = [row["action"] for row in rows]
    done: list[tuple[str, bool]] = []
    if not jobs:
        return done
    head = _("before farming") if stage == "before" else _("after farming")
    places: dict[str, Any] | None = getattr(b, "before_places", None) if stage == "before" else None
    leading = list(skip)
    for index, job in enumerate(jobs):
        if stopped():
            break
        if _done_before(leading, job, head, log):
            continue
        log(_("{stage}, automatically: {job}", stage=head, job=what(job)))
        meant = False       # the step was cut as meant: the day's stop, a player's call
        try:
            _run_listed(b, job, places, index, farming_window, log, stage == "after")
            _chores_went_well(b, job, rows[index]["deterministic"])
            done.append((job, True))
        except (GameBroken, WrongCharacter, GameLost):
            done.append((job, False))
            raise
        except Stopped as e:
            done.append((job, False))
            meant = _note_failure(e, trouble)
            if _ends_stage(b, e, stage, stopped):
                if stage == "before" or getattr(e, "stuck_in_zone", False):    # (the player takes over)
                    raise
                break
            log(_("{job} didn't finish: {why}", job=what(job), why=e), True)
        except (AgentError, OSError) as e:
            done.append((job, False))
            _note_failure(e, trouble)
            log(_("{job} didn't finish: {why}", job=what(job), why=e), True)
            if isinstance(e, AgentError) or stage == "before":
                raise                # the game is gone: nothing else can be done in it
            break
        except Exception as e:       # a bug in one job must not keep the others from running
            carry_on(e, "the %s-farming job %s" % (stage, job))
            done.append((job, False))
            _note_failure(e, trouble)
            log(_("{job} didn't finish: {why}", job=what(job), why=repr(e)), True)
        if not done[-1][1] and rows[index]["deterministic"]:
            failed = TriggerFailed(_("{stage}: sequence stopped because {job} failed", stage=head, job=what(job)))
            failed.normal_end = meant
            raise failed
        progress(job)
        if done[-1][1] and index + 1 < len(rows) and rows[index]["delay"]:
            delay = rows[index]["delay"]
            log(_("Waiting {seconds} seconds after {job}", seconds=delay, job=what(job)))
            wait(b, delay)
    ok = [what(j) for j, fine in done if fine]
    bad = [what(j) for j, fine in done if not fine]
    if bad:
        log(_("{stage}: done {ok}; didn't finish {bad}", stage=head, ok=", ".join(ok) or _("nothing"),
              bad=", ".join(bad)))
    else:
        log(_("{stage}: done {ok}", stage=head, ok=", ".join(ok) or _("nothing")))
    return done
