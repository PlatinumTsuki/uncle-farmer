"""What to run (the Plans and scripts list) and running it: start, stop, pause, errands, follow."""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING, Any

import wx

from ... import gameinstall, schedule, settings, shortcuts, speech
from ...engine import logout, plan as plans, triggers
from ...engine.runner import Run, account_in, same_login
from ...engine.script import ScriptError, check as check_script, login_target
from ...i18n import _
from .. import agentfix
from ..common import ask_warning, error, literal, save_file
from ..plan import plan_text
from .base import (FrameParts, Item, LoginStart, character_of, foreground_pid, foreground_window, profile_of,
                   saved_item)
from .keys import bring_forward, menu_label
from collections.abc import Callable

if TYPE_CHECKING:
    from ...engine import pfollow

LOGIN_OPEN_RETRY = 90.0
LOGIN_START_MOST = 240.0     # seconds a game we opened has to show its agent before it is closed
LOGIN_TICK_MS = 10_000       # how often a script waiting for its character's game is tried again
LOGIN_WAIT_MOST = 300.0      # seconds one waits for that game before it is given up
# ... and for an account in use, before a run carried on, a chain's row or a transfer is given up: as a schedule does
ACCOUNT_MOST = schedule.LATE.total_seconds()
FAVORITES = (1, 2, 3)        # Run, Start favorite 1 to 3


def waiting_games(frame: FrameParts) -> dict[int, str]:
    """{pid: character} of the games logged out for a while (an MP wait), whose character logs back
    in there by itself."""
    bot_of: Callable[[int], Any] | None = getattr(frame, "waiting_bot", None)
    if bot_of is None:
        return {}
    return {g[0]: str(getattr(bot_of(g[0]), "profile_key", None) or "") for g in frame.games
            if logout.waiting(bot_of(g[0])) is not None}


def held_waits(frame: Any) -> set[int]:
    """The games whose `wait` is over and waits itself for its account to be free (logout.account_held):
    they hold no account, or two of them, or one and a chain, would wait for each other."""
    bot_of: Callable[[int], Any] | None = getattr(frame, "waiting_bot", None)
    if bot_of is None:
        return set()
    return {g[0] for g in frame.games if logout.account_held(bot_of(g[0]))}


def idle_wait(frame: Any, pid: int | None) -> Any:
    """The bot of that game's `wait` with no run going (the message thread's own): logging out, waiting or
    logging back in, which Stop ends - one with a run started in its window since too (Stop every bot).
    None when there is none, or it is ending already."""
    if pid is None:
        return None
    bot = getattr(getattr(frame, "messengers", {}).get(pid), "wait_bot", None)
    if bot is None and pid not in getattr(frame, "runs", {}):      # (a run's own wait ends with its run)
        waiting_bot: Callable[[int], Any] | None = getattr(frame, "waiting_bot", None)
        bot = waiting_bot(pid) if waiting_bot is not None else None
    stop = getattr(bot, "stop_event", None)
    return None if stop is not None and stop.is_set() else bot


def idle_waits(frame: Any) -> list[int]:
    """The games with such a wait."""
    pids = {g[0] for g in frame.games} | set(getattr(frame, "messengers", {}))
    return [pid for pid in sorted(pids) if idle_wait(frame, pid) is not None]


def end_idle_waits(frame: Any, pid: int | None = None) -> bool:
    """Stop: a `wait` with no run going ends there, the character staying logged out (or in, when it hadn't
    left yet) - that game's, or all of them. Nothing else in the window would end it. True if there was one."""
    games = [game for game in idle_waits(frame) if pid in (None, game)]
    for game in games:
        bot = idle_wait(frame, game)
        bot.__dict__["wait_cancelled"] = True      # (one still in the game doesn't log out any more)
        bot.stop_event.set()                       # (its thread says how it ended)
    return bool(games)


def starting_games(frame: FrameParts) -> list[int]:
    """The games this window opened that haven't shown their agent yet: a slow one is waited for
    (opening another beside it left two signed-out games, and no login), and one that never shows
    it in LOGIN_START_MOST seconds is closed, so a new one can be opened."""
    opened: dict[int, float] = getattr(frame, "opened_games", {})
    if not opened:
        return []
    listed = {g[0] for g in frame.games}
    alive = {pid for pid, _folder in gameinstall.running_games()}
    now = frame.clock.time()
    out: list[int] = []
    for pid, at in list(opened.items()):
        if pid in listed or pid not in alive:
            del opened[pid]
        elif now - at > LOGIN_START_MOST:
            del opened[pid]
            frame.say(_("The game opened for logging in didn't start in time, so it is closed."), event=True)
            agentfix.close_then([pid], lambda _left: None, force=True)
        else:
            out.append(pid)
    return out


def new_holders(holders: list[tuple[str, bool]], held: frozenset[tuple[str, bool]]) -> list[str]:
    """Those of the account's characters (account_holders) that have it since held was read: one held then
    whose run has only stopped since is no new one."""
    return [name for name, running in holders
            if (name, running) not in held and (running or (name, True) not in held)]


def ask_other_out(frame: Any, name: str, other: str) -> bool:
    """Yes or No, No on a bare Enter: log this character in although another of its account is in on that
    server, and would be put out of the game? The key may have been pressed in a game (Pause), so the
    window is brought in front for the question, and what had the focus gets it back."""
    back = foreground_window()
    elsewhere = foreground_pid() != os.getpid() and hasattr(frame, "GetHandle")
    if elsewhere:
        if frame.IsIconized():
            frame.Iconize(False)
        frame.Raise()
        bring_forward(frame.GetHandle())
    try:
        return ask_warning(frame, _("{other} is using the same account: logging {name} in would put {other} out "
                                    "of the game. Log {name} in anyway?", other=other, name=name))
    finally:
        if elsewhere and back is not None:
            bring_forward(back[0])


def run_text_and_profile(item: Item, profile: str | None) -> tuple[str | None, str | None, str | None]:
    """Read one item and resolve its optional ``login`` directive before a run is made.

    The returned error is already suitable for a dialog or a remote reply.
    """
    if item[0] == "tool" and item[1] in dict(triggers.TOOLS):
        return item[1] + "\n", profile, None
    if item[0] == "trigger" and item[1] in triggers.STAGES:
        return item[1], profile, None
    try:
        if item[0] == "plan":
            text = plans.to_script(plans.load(item[1]))
        else:
            with open(plans.script_path(item[1]), encoding="utf-8") as f:
                text = f.read()
    except (OSError, ValueError) as e:
        return None, None, _("Couldn't open it: {err}", err=e)
    problem = check_script(text)
    if problem:
        return None, None, problem
    target = login_target(text) if item[0] == "script" else None
    if target:
        matches = [known for known, _email in settings.automatic_login_profiles()
                   if target.casefold() in (known.casefold(), settings.profile_display(known).casefold())]
        if len(matches) != 1:
            return None, None, _("The script's login character is not a known saved character: {name}", name=target)
        target = matches[0]
    if profile and target and not settings.same_character(profile, target):
        return None, None, _("The scheduled character and the script's login character are different.")
    return text, profile or target, None


def names_login(frame: Any, item: Item | None) -> bool:
    """A script whose `login` line names its character: a start of it (F5, Start) needs no game and no
    free one, as it runs in that character's game (_start_by_login)."""
    if not item or item[0] != "script":
        return False
    try:
        return bool(login_target(frame.item_text(item)))
    except (OSError, ValueError, ScriptError):       # (one that can't be read or parsed)
        return False


def login_script(frame: Any, pid: int | None, item: Item | None) -> tuple[Item, str] | None:
    """What a start by hand would run, when that is a script naming its character in a `login` line:
    (the script, the character). None for anything else, or when something is wrong with it (the start
    itself says what)."""
    chosen: Item | None = item or frame.selected_item()
    if chosen and not item and pid is not None:
        chosen = frame._item_for_game(pid, chosen)     # the Pause key: what that game's character ran last
    if not chosen or chosen[0] != "script":
        return None
    _text, login, problem = run_text_and_profile(chosen, None)
    return (chosen, login) if login and not problem else None


def signed_out_games(frame: FrameParts, profile: str, waits: dict[int, str], ours_only: bool = False) -> list[int]:
    """The games at the login screen that this character may be logged in to: with no run, no chain's or
    transfer's, and not one logged out for a while (waits). ours_only (a run carried on after its game
    was lost): never a game the player has at its login screen - a login that failed there had that game
    closed, by force, to open it again."""
    ours: set[int] = getattr(frame, "our_games", set())
    return [g[0] for g in frame.games if not g[1] and g[0] not in frame.runs and g[0] not in waits
            and (not ours_only or g[0] in ours) and not chain_owns(frame, g[0], profile)]


def own_choice(frame: Any, signed_out: list[int]) -> list[int]:
    """With several games at the login screen and the setting on (Run, Schedules), a start nobody pressed
    takes one Uncle Farmer opened for itself, never one the player opened (they may be typing there):
    [that one], or [] to open one. Otherwise signed_out as it is."""
    if len(signed_out) < 2 or not getattr(frame, "s", {}).get("login_own_games"):
        return signed_out
    ours: set[int] = getattr(frame, "our_games", set())
    hand: set[int] = getattr(frame, "hand_games", set())
    return [pid for pid in signed_out if pid in ours and pid not in hand][:1]


def no_game_text(frame: Any) -> str:
    """A start found no game to run in: why, when a Mist World is running without the agent."""
    return agentfix.unlinked_text(getattr(frame, "opened_games", ())) or _("No game with the agent is running.")


def saved_account(profile: str | None) -> str:
    """The saved account this character was last seen on, in lower case; "" when none is known."""
    email = settings.load_profile(profile).get("login_email") if profile else None
    return email.lower() if isinstance(email, str) else ""


def account_holders(frame: Any, profile: str, *, waiting_scripts: bool = True, queue: list[Any] | None = None,
                    own_game: int | None = None) -> list[tuple[str, bool]]:
    """The other characters that have this one's account on its server, each with whether a run plays it.
    The game lets an account in once on each server: a second login puts the first one out, and the run it
    had stops there. So one in an open game counts (but not in own_game, which is logged out first), and
    one about to be logged in: logged out for a while, a run's, a run waiting to carry on (queue: those of
    them to count, all by default), the character chain's or the arnebia transfer's of the moment (unless
    that one, or a wait that is over, is itself waiting for the account), and (waiting_scripts) a script
    waiting for its game."""
    account = saved_account(profile)
    if not account:
        return []
    server = settings.profile_server(profile)
    in_games: list[tuple[str | None, bool]] = []
    for pid, name, _where in frame.games:
        if not name or pid == own_game:
            continue
        said, live = account_in(pid)       # (what the game says counts over what was saved for its character)
        if same_login(account, server, said or saved_account(name), live or settings.profile_server(name)):
            in_games.append((name, pid in frame.runs))
    held = held_waits(frame)
    coming: list[tuple[str | None, bool]] = [
        *((key, False) for pid, key in waiting_games(frame).items() if pid not in held),
        *((run.profile, True) for pid, run in frame.runs.items() if pid not in held),
        *((row[0], False) for row in (getattr(frame, "carry_queue", ()) if queue is None else queue)),
        *((key, False) for key in getattr(frame, "carry_closing", ()))]
    if waiting_scripts:
        coming += [(key, False) for key in getattr(frame, "login_starts", ())]
    chain: Any = getattr(frame, "chain_state", None)
    # (one whose row's lost game is being opened again is counted with the runs waiting to carry on; one
    # whose game's run is a wait over, waiting for the account, waits for it too)
    if (chain is not None and chain.current is not None and getattr(chain, "phase", "") != "held"
            and not getattr(chain, "waiting", 0.0) and getattr(chain, "pid", None) not in held):
        coming.append((chain.current.profile, False))
    transfer: Any = getattr(frame, "transfer_job", None)
    if (transfer is not None and getattr(transfer, "phase", "") != "held"
            and getattr(transfer, "pid", None) not in held):
        coming.append((transfer.character, False))
    holders = in_games + [(key, running) for key, running in coming
                          if key and same_login(account, server, saved_account(key), settings.profile_server(key))]
    return [(key, running) for key, running in holders if key and not settings.is_profile_of(key, profile)]


def account_user(frame: Any, profile: str, queue: list[Any] | None = None,
                 own_game: int | None = None) -> str | None:
    """Another character that has this one's account (account_holders), as the player knows it, or None."""
    other = next(iter(account_holders(frame, profile, queue=queue, own_game=own_game)), None)
    return settings.profile_display(other[0]) if other else None


def login_wait(frame: Any, profile: str, who: str, queue: list[Any] | None = None) -> str | None:
    """Why this character mustn't be logged in just now (a schedule, a run carried on), or None. Nothing
    holds back one that is already in a game, or logs back in by itself: no login comes of it then."""
    frame.refresh_games()
    there = [*(name for _pid, name, _where in frame.games), *waiting_games(frame).values()]
    if any(settings.is_profile_of(name, profile) for name in there):
        return None
    run = next((r for r in frame.runs.values() if settings.is_profile_of(r.profile, profile)), None)
    if run is not None:     # logging in right now: a second login of it would put that one out
        return _("{who}'s game is busy with {what}", who=who, what=run.title)
    other = account_user(frame, profile, queue)
    return _("{other} is using the same account", other=other) if other else None


def game_login_wait(frame: Any, pid: int, profile: str) -> str | None:
    """Why the character chain or the arnebia transfer mustn't log this character in to its own game
    (pid) just now, or None: it is in another game, or on its way into one, or another character of its
    account is. What is in the chain's or transfer's game itself is logged out first, and holds nothing;
    nor does a run that waits for the account itself to carry on (it may be waiting for this very game's
    character: the two would wait for each other until both were given up)."""
    name = settings.profile_display(profile)
    if any(game != pid and settings.is_profile_of(who, profile) for game, who, _where in frame.games):
        return _("{name} is in another game", name=name)
    if any(game != pid and settings.is_profile_of(who, profile) for game, who in waiting_games(frame).items()):
        return _("{name} is logged out for a while and logs back in by itself", name=name)
    run = next((r for game, r in frame.runs.items()
                if game != pid and settings.is_profile_of(r.profile, profile)), None)
    if run is not None:
        return _("{who}'s game is busy with {what}", who=name, what=run.title)
    held = getattr(frame, "carry_held", {})
    queue = [row for row in getattr(frame, "carry_queue", ()) if row[0] not in held]
    other = account_user(frame, profile, queue=queue, own_game=pid)
    return _("{other} is using the same account", other=other) if other else None


def wait_login_wait(frame: Any, pid: int, there: str | None, profile: str) -> str:
    """Why a `wait` that is over mustn't log *profile* back in to game *pid*, where *there* is in now; ""
    when it may. As game_login_wait, but a wait logs nothing out of its own game first: another character of
    the account there counts too."""
    why = game_login_wait(frame, pid, profile)
    account = saved_account(profile)
    if why is None and there and account:
        said, live = account_in(pid)
        if same_login(account, settings.profile_server(profile), said or saved_account(there),
                      live or settings.profile_server(there)):
            why = _("{other} is using the same account", other=settings.profile_display(there))
    return why or ""


def window_wait(frame: Any, pid: int, asking: object = None) -> str:
    """Why a `wait` with no run going mustn't log its character back in to this window yet, though no other
    character is in it: a run, a character chain or the arnebia transfer has it. "" when none does, and for
    a run's own wait (asking: the bot that asks), which has its window - also beside a wait with no run."""
    idle = getattr(getattr(frame, "messengers", {}).get(pid), "wait_bot", None)
    if idle is None or (asking is not None and asking is not idle):
        return ""
    run = frame.runs.get(pid)
    if run is not None:
        return _("this window is busy with {what}", what=run.title)
    if chain_hook(frame, "chain_active", pid) or chain_hook(frame, "transfer_active", pid):
        return _("this window is in a character chain or an arnebia transfer")
    return ""


def opening_for(frame: FrameParts, profile: str) -> bool:
    """Is a game on its way for this character (automatic_login_window opened one, or waits for one that
    was opened)? A start waits for it; whatever else that answered is a refusal."""
    waits = waiting_games(frame)
    if any(settings.is_profile_of(key, profile) for key in waits.values()) or signed_out_games(frame, profile, waits):
        return False
    return profile in getattr(frame, "pending_logins", {}) or bool(starting_games(frame))


def login_starts(frame: Any) -> dict[str, LoginStart]:
    """{character: the script started by hand that waits for a game being opened}."""
    waiting: dict[str, LoginStart] | None = getattr(frame, "login_starts", None)
    if waiting is None:
        waiting = frame.login_starts = {}
    return waiting


def window_taken(frame: Any, pid: int) -> None:
    """A run starts in that game: a script asked there that runs or waits elsewhere is no longer what the
    Pause key there stops."""
    for run in frame.runs.values():
        if getattr(run, "asked_from", None) == pid:
            run.asked_from = None
    for wait in login_starts(frame).values():
        if wait.asked_from == pid:
            wait.asked_from = 0                      # (0: no game; None is "asked with no game open")


def note_last_run(frame: FrameParts, item: Item, name: str | None) -> None:
    """A plan or script started is what its character ran last (a tool or a list isn't)."""
    if item[0] not in ("plan", "script"):
        return
    frame.s["last_run"] = "%s:%s" % item
    if name:
        frame.s.setdefault("last_runs", {})[settings.stable_key(name)] = "%s:%s" % item
    save_file(frame, settings.save_app, frame.s)      # a failed save must not stop the start


def chain_hook(frame: object, name: str, *args: Any) -> Any:
    """A method of the window that a part may not have (the character chain's, the shutdown's...: a
    stand-in window has none), called; None without one."""
    fn = getattr(frame, name, None)
    return fn(*args) if callable(fn) else None


def cancel_follow_walks(frame: object, pid: int | None = None) -> None:
    """The walks of the follow key (engine/pfollow.py) end with the player's Stop: that game's, or all
    of them; a stand-in window has none."""
    keepers: dict[int, pfollow.Keeper] = getattr(frame, "follow_keys", {})
    for game, keeper in keepers.items():
        if pid is None or game == pid:
            keeper.cancel()


def chain_owns(frame: object, pid: int | None, profile: str | None = None) -> bool:
    """The game is a going character chain's (or arnebia transfer's): no other run may start in it."""
    return bool(chain_hook(frame, "chain_owns", pid, profile)) or bool(chain_hook(frame, "transfer_owns", pid, profile))


def owner_note(frame: object, pid: int | None, remote: bool = False) -> str:
    """What says why the game can't take a run: a character chain's, or the arnebia transfer's.
    remote: the short answer to a private message."""
    if chain_hook(frame, "transfer_owns", pid, None):
        return (_("Busy - in the arnebia transfer. Send stop first.") if remote else
                _("That game is in the arnebia transfer: stop it first (Stop, Shift+F5)."))
    return _("Busy - in a character chain. Send stop first.") if remote else _("That game is in a character chain: stop the chain first (Stop, Shift+F5).")


def stoppable(frame: object, pid: int | None) -> bool:
    """Stop has something to stop on that game: a run, a chain or transfer between its runs, a look at
    the silent game of a lost run, or a game closing for restart_game - or anywhere, a script waiting for
    its character's game (there may be no game yet), or a chain whose lost game is gone and not replaced
    yet."""
    if getattr(frame, "login_starts", None) or chain_hook(frame, "chain_between_games"):
        return True
    return pid is not None and (pid in getattr(frame, "runs", {}) or bool(chain_hook(frame, "chain_active", pid))
                                or bool(chain_hook(frame, "transfer_active", pid))
                                or bool(chain_hook(frame, "looking_at_game", pid))
                                or bool(chain_hook(frame, "restarting_game", pid)) or idle_wait(frame, pid) is not None)


def game_busy(frame: Any, pid: int, profile: str | None) -> str | None:
    """Why no run can start in that game now (one runs there, or it is a character chain's), or None."""
    if pid in frame.runs:
        return _("Already running.")
    if chain_owns(frame, pid, profile):
        return owner_note(frame, pid)
    return None


class RunsMixin(FrameParts):
    # ------------------------------------------------------------ what to run
    def item_label(self, item: Item) -> str:
        kind, name = item
        if kind == "tool":
            return triggers.what(name)
        if kind == "trigger":
            return _("Before farming") if name == "before" else _("After farming")
        return name if kind == "plan" else _("{name} (script)", name=name)

    def fill_runs(self, select: Item | None = None) -> None:
        self.items = [("plan", n) for n in plans.names()] + [("script", n) for n in plans.script_names()]
        labels = [self.item_label(it) for it in self.items]
        self.what.Set(labels or [_("No plans yet")])
        self.plan_list.Set(labels)
        want = select or (saved_item(self.s.get("last_run", "")) if self.s.get("last_run") else None)
        i = self.items.index(want) if want in self.items else 0
        self.what.SetSelection(i)
        if self.items:
            self.plan_list.SetSelection(self.items.index(select) if select in self.items else
                                        max(0, min(self.plan_list.GetSelection(), len(self.items) - 1)))
        self.show_summary()
        self.restore_lost()          # a plan or script made again enables what its deletion had disabled
        chain_hook(self, "update_buttons")     # (a `login` line added or taken out changes what can start)
        chain_hook(self, "label_favorites")

    # ------------------------------------------------------------ favorites
    def favorites(self) -> dict[str, str]:
        """{"1": "plan:Night"...}: what the settings keep under each favorite."""
        kept: dict[str, str] = self.s.get("favorites") or dict[str, str]()
        return dict(kept)

    def favorite_name(self, slot: int) -> str:
        """The name kept under favorite *slot*, "" when it is empty."""
        return self.favorites().get(str(slot), "").partition(":")[2]

    def start_favorite(self, slot: int) -> None:
        """Run, Start favorite: the plan or script kept under that number is chosen and started on the
        selected game, as Start does."""
        saved = self.favorites().get(str(slot), "")
        if not saved:
            self.say(_("Favorite {n} is empty. Set it in the menu of the Plans list.", n=slot))
            return
        wanted = saved_item(saved)
        item = next((i for i in self.items if wanted and i[0] == wanted[0]
                     and i[1].casefold() == wanted[1].casefold()), None)
        if item is None:
            self.say(_("Favorite {n}, {name}, isn't there any more.", n=slot, name=self.favorite_name(slot)))
            return
        if self.selected_pid() not in self.runs:
            self.what.SetSelection(self.items.index(item))
        elif not names_login(self, item):         # (a script with a `login` line goes to its own game)
            self.say(_("Already running."))
            return
        self.start(item=item)

    def set_favorite(self, slot: int) -> None:
        """The plan or script highlighted in the Plans list becomes favorite *slot*."""
        item = self.listed_item()
        if item is None:
            return
        self.s["favorites"] = {**self.favorites(), str(slot): "%s:%s" % item}
        if save_file(self, settings.save_app, self.s):
            self.say(_("{what} is favorite {n}.", what=self.item_label(item), n=slot))
        self.label_favorites()

    def rename_favorites(self, kind: str, old: str, new: str) -> None:
        """A plan or script was renamed: the favorites that name it follow."""
        favorites = self.favorites()
        named = [slot for slot, saved in favorites.items() if saved.casefold() == (kind + ":" + old).casefold()]
        if not named:
            return
        favorites.update(dict.fromkeys(named, kind + ":" + new))
        self.s["favorites"] = favorites
        save_file(self, settings.save_app, self.s)
        self.label_favorites()

    def label_favorites(self) -> None:
        """The favorites' menu entries say which plan or script each one starts."""
        bases: dict[str, tuple[wx.MenuItem, str]] = getattr(self, "menu_bases", {})
        copies: dict[str, list[tuple[wx.MenuItem, str]]] = getattr(self, "action_copies", {})
        for slot in FAVORITES:
            action_id = "run_favorite%d" % slot
            text = _(shortcuts.BY_ID[action_id].label)
            if name := self.favorite_name(slot):
                text = _("{action}: {name}", action=text, name=literal(name))
            if action_id in bases:
                entry = bases[action_id][0]
                bases[action_id] = (entry, text)
                entry.SetItemLabel(menu_label(self, action_id, text))
            if action_id in copies:
                copies[action_id] = [(entry, text) for entry, _base in copies[action_id]]
                for entry, _base in copies[action_id]:
                    entry.SetItemLabel(menu_label(self, action_id, text))

    def selected_item(self) -> Item | None:
        """The plan chosen to run on the Bot tab."""
        i = self.what.GetSelection()
        return self.items[i] if 0 <= i < len(self.items) else None

    def listed_item(self) -> Item | None:
        """The plan or script selected on the Plans tab."""
        i = self.plan_list.GetSelection()
        return self.items[i] if 0 <= i < len(self.items) else None

    def active_item(self) -> Item | None:
        """The plan command's target: the Plans list there, otherwise the Bot tab's choice."""
        return self.listed_item() if self.nb.GetSelection() == 1 else self.selected_item()

    def start_from_tab(self) -> str | None:
        """The Start command (F5, the Run menu): on the Plans tab the plan or script highlighted there, from
        anywhere else the Bot tab's own choice, as the Start button there does."""
        return self.start(item=self.listed_item() if self.nb.GetSelection() == 1 else None)

    def show_summary(self) -> None:
        item = self.listed_item()
        if not item:
            self.summary.ChangeValue(_("No plans yet. Press New plan to make one."))
            return
        try:
            if item[0] == "plan":
                text = plan_text(plans.load(item[1]))
            else:
                with open(plans.script_path(item[1]), encoding="utf-8") as f:
                    text = f.read()
        except (OSError, ValueError) as e:
            text = _("Couldn't open it: {err}", err=e)
        self.summary.ChangeValue(text)

    def item_text(self, item: Item) -> str:
        kind, name = item
        if kind == "tool" and name in dict(triggers.TOOLS):
            return name + "\n"
        if kind == "trigger" and name in triggers.STAGES:
            return name
        if kind == "plan":
            return plans.to_script(plans.load(name))
        with open(plans.script_path(name), encoding="utf-8") as f:
            return f.read()

    # ------------------------------------------------------------ running
    def update_buttons(self) -> None:
        """The buttons follow the selected game: another game can be started while one runs. A script that
        names its character (names_login) starts with no game or a busy one too, so the choice stays open
        on a busy game when there is such a script."""
        pid = self.selected_pid()
        on = pid in self.runs
        logins = on and any(names_login(self, item) for item in self.items)
        self.what.Enable((not on or logins) and bool(self.items))
        shown: tuple[int, str] | None = None
        if pid is not None and on:
            shown = (pid, self.runs[pid].title)
            item = ("plan" if self.runs[pid].kind == "plan" else "script", self.runs[pid].title)
            # what the game runs is shown; with the choice open, once: the player's pick stays after it
            if item in self.items and (not logins or shown != getattr(self, "shown_run", None)):
                self.what.SetSelection(self.items.index(item))
        self.shown_run = shown
        self.start_btn.Enable(bool(self.items) and (pid is not None and not on
                                                    or names_login(self, self.selected_item())))
        self.stop_btn.Enable(stoppable(self, pid))      # a chain or transfer between its runs too
        self.sync_pause()

    def is_paused(self, pid: int | None) -> bool:
        run = self.runs.get(pid) if pid is not None else None
        return bool(run and run.bot is not None and run.bot.paused.is_set())

    def waiting_bot(self, pid: int | None) -> Any:
        """The bot of this game that is logged out for a while (a private message's wait), or None:
        the run's, or with no run the message thread's own."""
        if pid is None:
            return None
        run = self.runs.get(pid)
        messenger = self.messengers.get(pid)
        # (its wait's own bot first: a chore of the message thread since would have taken idle_bot_ref)
        bot = run.bot if run else getattr(messenger, "wait_bot", None) or getattr(messenger, "idle_bot_ref", None)
        return bot if logout.waiting(bot) is not None else None

    def sync_pause(self) -> None:
        """The Pause button follows the selected game's run: Pause while it runs, Go on while paused
        (a private message can pause and resume it too), Log back in now while a wait has the
        character logged out."""
        pid = self.selected_pid()
        run = self.runs.get(pid) if pid is not None else None
        bot = self.waiting_bot(pid)
        waiting = bot is not None
        label = _("&Log back in now") if waiting else _("Go &on") if self.is_paused(pid) else _("&Pause")
        if self.pause_btn.GetLabel() != label:
            self.pause_btn.SetLabel(label)
        self.pause_btn.Enable(waiting or bool(run and run.bot is not None))
        # (a wait with no run starts and ends on the message thread: nothing else enables Stop for it)
        self.stop_btn.Enable(stoppable(self, pid))

    def toggle_pause(self, pid: int | None = None) -> None:
        """Pause the run where it is - keys let go, the run not ended - or let a paused one go on.
        While paused the game is the player's: their own Shift, Ctrl and Alt work in it again."""
        pid = self.selected_pid() if pid is None else pid
        run = self.runs.get(pid) if pid is not None else None
        waiting = self.waiting_bot(pid)
        if waiting is not None:
            held = logout.account_held(waiting)
            if held:        # (never over another character of the account: the key says why it stays out)
                self.say(_("Still waiting to log back in: {why}", why=held), run)
            else:
                logout.cut_short(waiting)      # (False once the wait is over: it is logging in)
                self.say(_("Logging back in now."), run)
            self.sync_pause()
            return
        if not run or run.bot is None:
            self.say(_("The bot isn't running."))
            return
        if run.bot.paused.is_set():
            run.bot.paused.clear()
            self.say(_("Going on"), run)
        else:
            run.bot.paused.set()
            self.say(_("Paused"), run)
        self.sync_pause()
        self.label_games()

    def toggle(self) -> None:
        """The Pause key: the game window in front if it is one of ours, else the selected game."""
        pid = foreground_pid()
        if pid not in {g[0] for g in self.games}:
            pid = self.selected_pid()
        if pid in self.runs:
            self.stop(pid)
        elif not self._stop_moved_script(pid):
            self.start(pid)

    def _stop_moved_script(self, pid: int | None) -> bool:
        """The Pause key in a game whose `login` script went to another one, or waits for one: pressed
        again it stops it there, or cancels the wait, as when it ran in that very game. True if so."""
        if pid is not None:
            moved = next((game for game, run in self.runs.items() if getattr(run, "asked_from", None) == pid), None)
            if moved is not None:
                self.stop(moved)
                return True
        waiting = login_starts(self)
        mine = [profile for profile, wait in waiting.items() if wait.asked_from == pid]
        if not mine and waiting:
            named = login_script(self, pid, None)       # what this press would start: waiting already
            if named is not None and named[1] in waiting and waiting[named[1]].item == named[0]:
                here = next((g[1] for g in self.games if g[0] == pid), None)
                # (in its character's game, or one at the login screen, the press starts it now instead)
                if pid is None or here and not settings.is_profile_of(here, named[1]):
                    mine = [named[1]]
        if not mine:
            return False
        chain_hook(self, "cancel_shutdown")
        return self.cancel_login_starts(mine)

    def automatic_login_window(self, profile: str, ours_only: bool = False,
                               by_hand: bool = False) -> tuple[int | None, str]:
        """Find a window for *profile*, opening exactly one if no usable client exists.

        The eventual sign-in remains in :class:`Run`, after the game's agent is reachable.  This
        boundary only owns choosing or opening a client, which lets schedules and scripts follow
        the identical guarded sequence. by_hand: the player is pressing a key now (own_choice, among
        several games, is for the starts nobody pressed).
        """
        self.refresh_games()
        pending = getattr(self, "pending_logins", None)
        if pending is None:
            pending = self.pending_logins = {}
        pid = next((g[0] for g in self.games if settings.is_profile_of(g[1], profile)), None)
        if pid is not None:
            pending.pop(profile, None)
            return pid, ""
        # a game logged out for a while (an MP wait) reads as signed out, and is not: its character
        # logs back in there when the wait ends - another character logged in to it took the account
        # someone needed, and the same character in a second game made the two logins fight
        waits = waiting_games(self)
        label = settings.profile_display(profile)
        if any(settings.is_profile_of(key, profile) for key in waits.values()):
            return None, _("{name} is logged out for a while and logs back in by itself", name=label)
        signed_out = signed_out_games(self, profile, waits, ours_only)
        if not by_hand:
            signed_out = own_choice(self, signed_out)
        if len(signed_out) == 1:
            pending.pop(profile, None)
            return signed_out[0], ""
        if len(signed_out) > 1:
            return None, _("{name} has more than one signed-out game; close the extras or log in first", name=label)
        if starting_games(self):
            return None, _("waiting for the game opened for {name} to start", name=label)
        opened = pending.get(profile)
        if opened is not None and time.monotonic() - opened < LOGIN_OPEN_RETRY:
            return None, _("opening a game for {name}", name=label)
        problem = self.open_client_for_login()
        if problem:
            pending.pop(profile, None)
            return None, problem
        pending[profile] = time.monotonic()
        return None, _("opening a game for {name}", name=label)

    # ------------------------------------------------------------ a script that names its character
    def _login_game(self, profile: str, picked: int | None) -> tuple[int | None, str]:
        """The game for a script whose `login` line names profile: its character's own, else the picked one
        when that is at the login screen, else what automatic_login_window finds or opens: (pid, why we
        wait)."""
        self.refresh_games()
        names = {g[0]: g[1] for g in self.games}
        if picked is not None and settings.is_profile_of(names.get(picked), profile):
            return picked, ""
        waits = waiting_games(self)
        if picked is not None and settings.is_profile_of(waits.get(picked), profile):
            return picked, ""           # logged out for a while in the picked game: that is its game
        if not any(settings.is_profile_of(key, profile) for key in waits.values()):
            # a run of that character still logging in shows nobody in its game: no second login of it
            going = next((pid for pid, run in self.runs.items() if settings.is_profile_of(run.profile, profile)), None)
            if going is not None:
                return going, ""
            if picked in signed_out_games(self, profile, waits) and not any(
                    settings.is_profile_of(name, profile) for name in names.values()):
                getattr(self, "pending_logins", {}).pop(profile, None)
                return picked, ""
        return self.automatic_login_window(profile, by_hand=True)

    def _may_log_in(self, profile: str, item: Item, picked: int | None) -> bool:
        """Before a script started by hand connects its character: while another character of its account
        is in on that server, asked Yes or No. True to go on: also when no login comes of it (it runs where
        the character already is, or is on its way in), and when the script that waits for its game was
        asked for with those characters there already."""
        self.refresh_games()
        there = [*(name for _pid, name, _where in self.games), *(run.profile for run in self.runs.values())]
        if any(settings.is_profile_of(name, profile) for name in there):
            return True
        waits = waiting_games(self)
        if (not (picked is not None and settings.is_profile_of(waits.get(picked), profile))
                and any(settings.is_profile_of(key, profile) for key in waits.values())):
            return True                          # it logs back in by itself: the start says so
        signed_out = signed_out_games(self, profile, waits)
        if len(signed_out) > 1 and picked not in signed_out:
            return True                          # refused whatever the answer: which game is said
        holders = account_holders(self, profile, waiting_scripts=False, queue=[])    # (those waiting will wait)
        wait = login_starts(self).get(profile)
        if wait is not None and wait.item == item:
            new = set(new_holders(holders, wait.held))
            holders = [h for h in holders if h[0] in new]
        if not holders:
            return True
        if getattr(self, "asking_login", False):      # (a key pressed again while the question is up)
            speech.speak(_("Close the open Uncle Farmer window first."))
            return False
        self.asking_login = True
        try:
            return ask_other_out(self, settings.profile_display(profile), settings.profile_display(holders[0][0]))
        finally:
            self.asking_login = False

    def _start_by_login(self, pid: int | None, item: Item, login: str) -> str | None:
        """A script started by hand whose `login` line names a character: it runs in that character's game
        (docs/SCRIPTING.md), not in whichever one is picked (pid, or the selected one). While a game is
        opened for it, it waits (login_tick)."""
        picked = self.selected_pid() if pid is None else pid
        if not self._may_log_in(login, item, picked):    # (before a game is opened for it)
            return None
        before: float | None = getattr(self, "pending_logins", {}).get(login)
        game, waiting = self._login_game(login, picked)
        if game is None:
            self.say(waiting)
            if opening_for(self, login):
                after: float | None = getattr(self, "pending_logins", {}).get(login)
                self._start_later(login, item, picked, opened=after is not None and after != before)
            return None
        run = self.runs.get(game)
        if run is not None:        # its character's game is busy (the picked one too: F5 and Start come here)
            error(self, _("{who}'s game is busy with {what}", who=settings.profile_display(login), what=run.title))
            return None
        old = login_starts(self).pop(login, None)    # (one that waited is started now...
        if old is not None and old.item != item:
            self._say_wont_start(login, old.item)    # ... or dropped for another one, said)
        answer = self.start(game, item, profile=login)
        run = self.runs.get(game)
        if game != picked and run is not None:
            run.asked_from = picked                  # the Pause key there still stops it
            chain_hook(self, "select_game", game)    # Stop and Pause then act on what was just started
        return answer

    def _start_later(self, profile: str, item: Item, asked_from: int | None, opened: bool) -> None:
        """Note a script whose character's game is on the way, for login_tick. opened: this press opened
        that game."""
        waiting = login_starts(self)
        old = waiting.get(profile)
        if old is not None:
            if old.item != item:
                self._say_wont_start(profile, old.item)  # one script waits for a character: the last asked for
            opened = opened or (old.opened and bool(starting_games(self)))     # (the same game, still on its way)
        waiting[profile] = LoginStart(item, self.clock.time(), asked_from, opened,
                                      frozenset(account_holders(self, profile, waiting_scripts=False)))
        timer: wx.Timer | None = getattr(self, "login_timer", None)
        if timer is None:
            timer = self.login_timer = wx.Timer(self)
            self.Bind(wx.EVT_TIMER, lambda e: self.login_tick(), timer)
        if not timer.IsRunning():
            timer.Start(LOGIN_TICK_MS)
        self.update_buttons()                        # Stop cancels it

    def login_tick(self) -> None:
        """The scripts waiting for their character's game: each one started once it is there."""
        if self.destroyed or getattr(self, "updating", False):
            return
        waiting = login_starts(self)
        now = self.clock.time()
        for profile, wait in list(waiting.items()):
            why = self._start_waiting(profile, wait)
            if why is None:
                waiting.pop(profile, None)
            elif now - wait.since >= LOGIN_WAIT_MOST:
                waiting.pop(profile, None)
                self._say_not_started(profile, wait.item, why or _(
                    "the game opened for logging in wasn't ready after {n} min", n=round(LOGIN_WAIT_MOST / 60)))
        if not waiting:
            timer: wx.Timer | None = getattr(self, "login_timer", None)
            if timer is not None:
                timer.Stop()
            self.update_buttons()

    def _start_waiting(self, profile: str, wait: LoginStart) -> str | None:
        """Start one that waited: None once it is dealt with (started, or given up and said), else why it
        still waits ("": its game is only on the way). Nobody is pressing a key now, unlike at the start
        by hand that asked for it: no character is logged in over one that took the account since."""
        item = wait.item
        run = next((r for r in self.runs.values() if settings.is_profile_of(r.profile, profile)), None)
        if run is not None:                          # its character was started meanwhile
            if run.title != item[1]:                 # ... with something else: never this one after it
                self._say_not_started(profile, item, _("{who}'s game is busy with {what}",
                                                       who=settings.profile_display(profile), what=run.title))
            return None
        self.refresh_games()
        pid = next((g[0] for g in self.games if settings.is_profile_of(g[1], profile)), None)
        if pid is None:                              # a login is still to come
            holders = account_holders(self, profile, waiting_scripts=False)
            new = next(iter(new_holders(holders, wait.held)), None)
            if new is not None:
                self._say_not_started(profile, item, _("{other} is using the same account",
                                                       other=settings.profile_display(new)))
                return None
            pid, why, give_up = self._awaited_game(profile, wait)
            if give_up:
                self._say_not_started(profile, item, why)
                return None
            if pid is None:
                return why
        asked_from = wait.asked_from
        answer = self.start(pid, item, remote=True, profile=profile)     # (no message box: this is a timer)
        run = self.runs.get(pid)
        if run is None or run.title != item[1]:
            self._say_not_started(profile, item, answer or _("it didn't start"))
            return None
        if pid != asked_from:
            run.asked_from = asked_from              # the Pause key there still stops it
        if self.selected_pid() not in self.runs:     # (never off a game whose run the player is on)
            chain_hook(self, "select_game", pid)     # Stop and Pause then act on what was just started
        return None

    def _awaited_game(self, profile: str, wait: LoginStart) -> tuple[int | None, str, bool]:
        """The signed-out game for a script that waits: (pid, why there is none yet, whether to give
        up). One game at most is opened for it: closed by the player, or taken by another character, it
        is not replaced by one more."""
        label = settings.profile_display(profile)
        waits = waiting_games(self)
        if any(settings.is_profile_of(key, profile) for key in waits.values()):
            return None, _("{name} is logged out for a while and logs back in by itself", name=label), False
        signed_out = own_choice(self, signed_out_games(self, profile, waits))
        if len(signed_out) == 1:
            getattr(self, "pending_logins", {}).pop(profile, None)
            return signed_out[0], "", False
        if signed_out:
            return None, _("{name} has more than one signed-out game; close the extras or log in first",
                           name=label), False
        if starting_games(self):
            return None, "", False
        if wait.opened:
            return None, _("the game opened for logging in was closed, or is in use"), True
        before: float | None = getattr(self, "pending_logins", {}).get(profile)
        pid, why = self.automatic_login_window(profile)     # (it waited for another's game: its own now)
        if pid is not None:
            return pid, "", False
        after: float | None = getattr(self, "pending_logins", {}).get(profile)
        if after is None:
            return None, why, True                          # it can't be opened
        wait.opened = after != before
        return None, "", False

    def _say_not_started(self, profile: str, item: Item, why: str) -> None:
        self.say(_("Couldn't start {what} for {name}: {why}", what=self.item_label(item),
                   name=settings.profile_display(profile), why=why), event=True)

    def _say_wont_start(self, profile: str, item: Item) -> None:
        self.say(_("{what} for {name} won't start.", what=self.item_label(item),
                   name=settings.profile_display(profile)))

    def cancel_login_starts(self, only: list[str] | None = None) -> bool:
        """Stop: the scripts waiting for their character's game won't start (only: just those
        characters'). True if any was."""
        waiting = login_starts(self)
        gone = [profile for profile in waiting if only is None or profile in only]
        for profile in gone:
            self._say_wont_start(profile, waiting.pop(profile).item)
        if gone:
            self.update_buttons()
        return bool(gone)

    def _game_to_start(self, profile: str | None) -> tuple[int | None, str]:
        """The selected game, else the character's own (opening one to log in): (pid, why we wait)."""
        pid = self.selected_pid()
        if pid is None:
            self.refresh_games()
            pid = self.selected_pid()
        if pid is None and profile:
            return self.automatic_login_window(profile, by_hand=True)
        return pid, ""

    def _item_for_game(self, pid: int, item: Item | None) -> Item | None:
        """Started from inside a game window: what that character ran last, if anything."""
        if pid == self.selected_pid():
            return item
        name = next((g[1] for g in self.games if g[0] == pid), None)
        last = settings.last_run_of(self.s, name)
        return saved_item(last) if last and saved_item(last) in self.items else item

    def _game_busy(self, pid: int, profile: str | None) -> str | None:
        """Why no run can start in that game now (one runs there, or it is a character chain's), or None."""
        if pid in self.runs:
            return _("Already running.")
        if chain_owns(self, pid, profile):
            return owner_note(self, pid)
        return None

    def start(self, pid: int | None = None, item: Item | None = None, remote: bool = False,
              profile: str | None = None, schedule_mark: tuple[str, str] | None = None,
              resume_row: dict[str, Any] | None = None) -> str | None:
        """Start a bot. remote: asked by private message - no message boxes; returns what to answer.
        resume_row: carry on an interrupted run from its saved place (engine/resume.py)."""
        def fail(text: str) -> str | None:
            if remote:
                return text
            error(self, text)
            return None
        if not remote and profile is None and resume_row is None:     # by hand: F5, Start, the Pause key
            named = login_script(self, pid, item)
            if named is not None:
                return self._start_by_login(pid, *named)
        given = item
        wanted = profile                 # the scheduled character, before a script's login can name one
        item = item or self.selected_item()
        text: str | None = None
        if item:
            # read first: a script's `login` line names the character whose game it needs
            text, profile, problem = run_text_and_profile(item, wanted)
            if problem or text is None:
                return fail(problem or _("Couldn't open it."))
        if pid is None:
            pid, waiting = self._game_to_start(profile)
            if pid is None and waiting:
                self.say(waiting)
                return waiting if remote else None
        if pid is None:
            self.say(no_game_text(self))
            return None
        busy = game_busy(self, pid, profile)
        if busy is not None:
            return busy if busy == _("Already running.") else fail(busy)
        chosen = item if given else self._item_for_game(pid, item)
        if chosen != item:
            item, text = chosen, None    # that item's own steps, never the selected one's
        if not item:
            self.say(_("Make a plan first, in the Plans tab."))
            return _("There's no plan to run.")
        if text is None:
            text, profile, problem = run_text_and_profile(item, wanted)
            if problem or text is None:
                return fail(problem or _("Couldn't open it."))
        name = next((g[1] for g in self.games if g[0] == pid), None)
        note_last_run(self, item, name)
        run = Run(text, item[1], pid, self.on_log, self.on_done, clock=self.clock)
        run.locate = self.locate
        run.last_seen = self.last_seen
        run.kind = item[0]
        run.schedule = schedule_mark  # set before the thread can complete a short tool
        run.resume_row = resume_row
        run.character = settings.profile_name(name) or None   # for the log until the run reads it from the game itself
        run.profile = profile or name
        # the character named (a schedule, a `login` line), never another one; a private-message start
        # names none: the one in that game now
        run.expected_profile = (profile or name or None) if remote or wanted else None
        chain_hook(self, "chain_adopt", run)   # Run, Character chain: its row's run (before it can end)
        window_taken(self, pid)
        chain_hook(self, "drop_silent_look", pid, run.profile)
        self.runs[pid] = run
        self.last_line[pid] = _("Starting")
        self.label_games()
        self.update_buttons()
        run.start()
        self.poll()
        return _("Starting {what}.", what=item[1])

    def run_errand(self, text: str, title: str, walk: bool = False, pid: int | None = None,
                   expect: str | None = None, into_zones: bool = False,
                   for_now: dict[str, Any] | None = None) -> bool:
        """A one-off job, run like a script: a tool from the Tools menu, the Market window's own
        game (pid), or the walking assistant (walk). pid is the selected game unless given.
        Nothing starts at the login screen: the job would log in whichever character the Games
        list last named there (or stop at once), so a character must be logged in first.
        expect: the character the tool's window was opened for - the job starts only while that one
        is logged in on the game (a game closed meanwhile, or Switch account, and Clean the bag
        would have thrown away another character's list, unseen). into_zones: the Walk to window's walk,
        which may end inside a danger zone (never a script's or a message's: nothing would watch the
        character once they go on). for_now: a tool window's Check only - what it shows and didn't save,
        read by this job alone. True when the job started."""
        if pid is None:
            pid = self.selected_pid()
        if pid is None:
            self.say(no_game_text(self))
            return False
        if pid in self.runs:
            self.say(_("Stop the bot first."))
            return False
        if chain_owns(self, pid):
            self.say(owner_note(self, pid))
            return False
        snap = self.snapshot(pid)
        if not character_of(snap):
            self.say(_("Log in to the character in the game first."))
            return False
        if expect and not settings.is_profile_of(profile_of(snap), expect):
            self.say(_("{name} isn't logged in on that game any more - nothing was started.",
                       name=settings.profile_display(expect)))
            return False
        run = Run(text, title, pid, self.on_log, self.on_done, walk=walk, clock=self.clock)
        run.walk_into_zones = into_zones
        run.for_now = for_now
        run.locate = self.locate
        run.last_seen = self.last_seen
        run.kind = "errand"
        run.profile = expect or self.character(pid)
        run.expected_profile = expect or profile_of(snap)    # a menu tool: who is in at the click
        run.character = settings.profile_name(run.profile) or None
        window_taken(self, pid)
        chain_hook(self, "drop_silent_look", pid, run.profile)
        self.runs[pid] = run
        self.last_line[pid] = _("Starting")
        self.label_games()
        self.update_buttons()
        run.start()
        return True

    def errand_for(self, pid: int, text: str, title: str, tell: Callable[[str], None] | None = None,
                   follows: str | None = None, home: bool = False) -> str | None:
        """A job asked for by private message, run like the walking assistant (stays where it ends);
        tell(text) answers the player when it ends by itself. home: the player's `home`, which waits at
        the door of a poisoned map without its talent."""
        if pid in self.runs:
            return _("Busy - send stop first.")
        if chain_owns(self, pid):
            return owner_note(self, pid, remote=True)
        run = Run(text, title, pid, self.on_log, self.on_done, walk=True, clock=self.clock)
        run.locate = self.locate
        run.last_seen = self.last_seen
        run.tell = tell
        run.kind = "errand"
        run.follows = follows
        run.home_errand = home
        run.profile = self.character(pid)
        run.expected_profile = run.profile
        run.character = settings.profile_name(run.profile) or None
        window_taken(self, pid)
        chain_hook(self, "drop_silent_look", pid, run.profile)
        self.runs[pid] = run
        self.last_line[pid] = _("Starting")
        self.label_games()
        self.update_buttons()
        run.start()
        return None

    def follow_for(self, pid: int, leader: str, tell: Callable[[str], None] | None = None) -> str | None:
        """'follow' from a trusted player: this game's character follows them. A run already going
        is stopped first, and following starts once it has ended. Returns what to answer."""
        run = self.runs.get(pid)
        if run and getattr(run, "follows", None) == leader.lower():
            return _("Already following you.")
        if run:
            run.stop()
            self._when_stopped(pid, lambda: self._start_follow(pid, leader, tell))
            return _("Stopping {what}, then following you.", what=run.title)
        return self._start_follow(pid, leader, tell)

    def _when_stopped(self, pid: int, then: Callable[[], object], tries: int = 0) -> None:
        if self.destroyed:
            return
        if pid in self.runs and tries < 240:          # a run can take a while to end safely
            wx.CallLater(500, self._when_stopped, pid, then, tries + 1)
        elif pid not in self.runs:
            then()
        else:
            self.say(_("The bot didn't stop in time, so it isn't following you."))

    def _start_follow(self, pid: int, leader: str, tell: Callable[[str], None] | None = None) -> str:
        # an errand that stays where it ends: no daily stop, no results, no end place
        busy = self.errand_for(pid, 'follow "%s"' % leader, _("following {name}", name=leader), tell,
                               follows=leader.lower())
        return busy or _("Following you.")

    def unfollow(self, pid: int) -> str | None:
        run = self.runs.get(pid)
        if not run or not getattr(run, "follows", None):
            return _("I'm not following anyone.")
        run.stop()
        return _("Stopped following.")

    def stop(self, pid: int | None = None) -> None:
        which = self.selected_pid() if pid is None else pid
        run = self.runs.get(which) if which is not None else None
        looked = False
        if which is not None:
            cancel_follow_walks(self, which)    # a walk of the follow key is no run
            looked = bool(chain_hook(self, "cancel_silent_look", which))    # nor a look at a lost run's game
            looked = bool(chain_hook(self, "cancel_restart", which)) or looked      # or a game closing to restart
        if run:
            chain_hook(self, "cancel_shutdown")
            self.say(_("Stopping"), run)
            run.stop()
        elif which is not None and chain_hook(self, "chain_active", which):
            chain_hook(self, "cancel_shutdown")
            chain_hook(self, "cancel_chain")   # between two characters: no run to stop, the chain itself
        elif which is not None and chain_hook(self, "transfer_active", which):
            chain_hook(self, "cancel_shutdown")
            chain_hook(self, "cancel_transfer")    # the arnebia transfer, between its two halves
        elif which is not None and end_idle_waits(self, which):
            chain_hook(self, "cancel_shutdown")
        elif chain_hook(self, "chain_between_games"):
            chain_hook(self, "cancel_shutdown")
            chain_hook(self, "cancel_chain")   # its game is gone: Stop anywhere is for it
        elif pid is None and not looked and getattr(self, "login_starts", None):
            chain_hook(self, "cancel_shutdown")
            chain_hook(self, "cancel_login_starts")   # the Stop button: a script waiting for its game

    def stop_all(self) -> None:
        """Every bot, and every run waiting to carry on: a game the player closed by hand was
        opened again every minute and a half for five minutes, with no way to keep it closed."""
        chain_hook(self, "cancel_shutdown")
        cancelled = self.cancel_carry_on()
        cancelled = bool(chain_hook(self, "cancel_chain")) or cancelled
        cancelled = bool(chain_hook(self, "cancel_transfer")) or cancelled
        cancelled = bool(chain_hook(self, "cancel_waiting_schedules")) or cancelled
        cancelled = bool(chain_hook(self, "cancel_login_starts")) or cancelled
        cancelled = end_idle_waits(self) or cancelled
        cancel_follow_walks(self)               # (a walk of the follow key is no run)
        if not self.runs:
            if not cancelled:
                self.say(_("No bot is running."))
            return
        self.say(_("Stopping every bot"))
        for run in list(self.runs.values()):
            run.stop()

    def cancel_waiting_schedules(self) -> bool:
        """The scheduled occurrences waiting for a free game are skipped (stopped by you), not started
        a moment after Stop every bot. True if there was one."""
        scheduler: Any = getattr(self, "scheduler", None)
        if scheduler is None:
            return False
        try:
            gone = scheduler.cancel_waiting(self.now(), _("stopped by you"))
        except OSError as e:          # kept in memory: the next tick writes it
            self.say(_("Couldn't save the schedules: {err}", err=e))
            return True
        for s in gone:
            self.say(_("{what} for {who}: {outcome} ({why})", what=schedule.item_of(s)[1], who=s["character"],
                       outcome=_(schedule.OUTCOMES["skipped"]), why=_("stopped by you")))
        return bool(gone)

    def tagged(self) -> bool:
        """With more than one game, every log line says which character it is about."""
        return len(self.games) > 1 or len(self.runs) > 1
