"""Log out for a while, then back in: a trusted player's `wait` by private message.

Someone else may need the account, or the character should be out of the game for a while. The
bot logs the character out the way the player does (the setting menu's Switch account: the key
W_OPTION, F1 by default, then that entry), waits at the login screen, then logs the same character
back in with the game's saved account (the agent's autologin, as a run started at the login screen
does) and the run goes on where it was. The wait counts as a pause: nothing in it is the run's.

Seen live (2026-11-24): the setting menu lists "switch account" just before "quit"; once it is
chosen the game has no character at once (`mem`: "noplayer: id 0") and the connection is closed
5 s later ("noworld"); after the login, the character list is a menu, then the world is back on
the map it was left on.

Stopped from Uncle Farmer during the wait (Stop), the character stays logged out: the player is
at the computer. No private message reaches a character that is logged out, so the wait is cut
short from Uncle Farmer (cut_short: the Pause button reads "Log back in now" meanwhile). A login
that fails TRIES times, a minute apart, ends the run.

The game lets an account in once on each server: when another character of it is on that server
once the wait is over, the character stays out until the account is free, as a schedule does
(bot.account_wait, which the window answers). It stays out as long too while its window is used for
something else: the player playing another character there or another account (at its characters,
say), a run or a chain started in it. A run's window the player plays in is theirs from then on, as in
a pause (_hand_over), and the run takes it back once its character is in again.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from .. import gamekeys, numerals, settings
from ..i18n import _
from . import freewalk, hazards, poisonmap, restarts
from .botparts.base import Stopped

if TYPE_CHECKING:
    from .bot import Bot

DEFAULT_MINUTES = 30
MOST_MINUTES = 999
SWITCH = r"^(switch account|cambiar de cuenta)"
MENU_WAIT = 3.0          # seconds for the setting menu to open
GONE_WAIT = 15.0         # seconds for the character to leave the game after Switch account
LOGIN_WAIT = 90.0        # seconds one login may take (the agent's own steps take 30 s each)
TRIES = 5                # logins tried after the wait ...
TRY_GAP = 60.0           # ... this many seconds apart
ACCOUNT_LOOK = 10.0      # seconds between two looks at an account in use, before logging back in
UNTOLD_LOOKS = 3         # looks more when the window can't tell (busy) before logging in all the same
KEEPALIVE = 60.0         # the agent drops a connection quiet for 120 s
REPORT_EVERY = 10        # minutes between two "still waiting" lines
# the agent's words for another saved account on in this window: at its characters, or in the server's queue
OTHER_ACCOUNT = "another saved account is already connecting"

Tell = Callable[[str], None]


def account(bot: Bot) -> tuple[str, int, str] | None:
    """(saved account, character id, server) to log back in with, or None when one isn't known."""
    key = getattr(bot, "profile_key", None) or ""
    email = settings.load_profile(key).get("login_email") if key else None
    entity_id, server = settings.profile_id(key), settings.profile_server(key)
    if not isinstance(email, str) or not email or not entity_id or not server:
        return None
    return email, int(entity_id), server


def gone(answer: dict[str, Any]) -> bool:
    """Whether `mem state` says the character has left the game (logged out, connection closed)."""
    why = str(answer.get("error") or "")
    return not answer.get("ok") and (why.startswith("noplayer: id 0 ") or why.startswith("noworld"))


def log_out(bot: Bot) -> str | None:
    """The setting menu's Switch account. None once the character has left the game, else why not."""
    bot.close_dialogs()
    bot.tap_key(gamekeys.option_key())
    end = bot.clock.time() + MENU_WAIT
    while not bot.dialog().get("open"):
        if bot.clock.time() > end:
            return _("the setting menu didn't open")
        bot.sleep(0.2)
    if bot.choose(SWITCH) is None:
        return _("the setting menu has no Switch account")
    end = bot.clock.time() + GONE_WAIT
    while bot.clock.time() < end:
        if gone(bot.a.json("mem state")):
            return None
        if bot.clock.wait(bot.stop_event, 0.25):
            raise Stopped(_("stopped by you"), final=True)
    return _("the character didn't leave the game")


def log_in(bot: Bot, who: tuple[str, int, str]) -> str | None:
    """The saved account's own login, back into the same character. None once it is in, else why not."""
    email, entity_id, server = who
    link = bot.a
    if link.send("arm") != "armed":
        return _("the game refused the login request")
    reply = link.json("autologin %s %s %s" % (email, entity_id, server))
    if not reply.get("ok"):
        return str(reply.get("error") or _("automatic login could not start"))
    end = bot.clock.time() + LOGIN_WAIT
    while bot.clock.time() < end:
        if bot.clock.wait(bot.stop_event, 0.25):
            return _("stopped by you")
        state = link.json("autologinstatus")
        if state.get("running"):
            continue
        if state.get("status") != "ready":
            return str(state.get("status") or _("automatic login stopped"))
        me = link.json("mem self")
        if me.get("id") != entity_id:
            return _("another character came in")
        return None
    return _("the login took too long")


def waiting(bot: Bot | None) -> float | None:
    """When this bot's wait at the login screen ends, while it is in one; else None."""
    return getattr(bot, "waiting_until", None) if bot is not None else None


def account_held(bot: Bot | None) -> str | None:
    """Why this bot, its wait over, still stays at the login screen: its account is in use, or its window
    is (window_held). Else None."""
    if bot is None:
        return None
    return getattr(bot, "account_held", None) or _window_used(bot)


def window_held(bot: Bot | None) -> bool:
    """Whether what holds this bot's wait (account_held) is its window: something else uses it."""
    return bot is not None and (bool(getattr(bot, "window_held", False)) or _window_used(bot) is not None)


def _window_used(bot: Bot) -> str | None:
    """What the wait itself sees of another's use of its window: another character played in it, or another
    account at its characters or in the server's queue there. None when it sees neither. (Kept apart from
    the window's own answer, which is noted anew at every look.)"""
    other: str | None = getattr(bot, "played_by", None)
    if other is not None:
        return _("{other} is being played in this window", other=other)
    if getattr(bot, "other_account", False):
        return _("another account is being used in this window")
    return None


def cut_short(bot: Bot) -> bool:
    """End the wait now: the character logs back in at once. False when it isn't waiting."""
    cut: threading.Event | None = getattr(bot, "wait_cut", None)
    if cut is None or waiting(bot) is None:
        return False
    cut.set()
    return True


def hold(bot: Bot, minutes: int, tell: Tell, entity_id: int) -> bool:
    """Wait at the login screen. False when Uncle Farmer's Stop ended the wait; cut_short ends it
    early (True: log back in now). Another character than entity_id played in the window meanwhile
    gets it (_notice_player)."""
    end = bot.clock.time() + minutes * 60
    cut = threading.Event()
    bot.__dict__.update(wait_cut=cut, waiting_until=end)
    try:
        return _hold(bot, end, cut, minutes, tell, entity_id)
    finally:
        bot.__dict__.update(wait_cut=None, waiting_until=None)


def _hold(bot: Bot, end: float, cut: threading.Event, minutes: int, tell: Tell, entity_id: int) -> bool:
    asked = said = looked = bot.clock.time()
    done = 0
    while bot.clock.time() < end:
        if bot.clock.wait(bot.stop_event, min(1.0, max(0.0, end - bot.clock.time()))):
            return False
        if cut.is_set():
            bot.log(_("the wait was cut short from Uncle Farmer"))
            return True
        now = bot.clock.time()
        if now - asked >= KEEPALIVE:
            asked = now
            bot.a.send("version")
        if now - looked >= ACCOUNT_LOOK:
            looked = now
            _notice_player(bot, entity_id)
        if now - said >= REPORT_EVERY * 60:
            said = now
            done += REPORT_EVERY
            tell(_("{done} of {minutes} minutes waited", done=done, minutes=minutes))
    return True


def _look_again(bot: Bot, look: Callable[[], str | None]) -> str | None:
    """The window's answer ACCOUNT_LOOK later. Stopped when Stop ends the wait meanwhile."""
    if bot.clock.wait(bot.stop_event, ACCOUNT_LOOK):
        raise Stopped(_("stopped by you during the wait: the character stays logged out"), final=True)
    bot.a.send("version")              # (the agent drops a connection quiet too long)
    return look()


def _window_user(bot: Bot, entity_id: int) -> str | None:
    """Another character in this window's game (the player's, logged in there during the wait): its name.
    None when there is none."""
    state = bot.a.json("mem state")
    me: dict[str, Any] = state.get("self") or {}
    if not state.get("ok") or me.get("id") in (None, entity_id):
        return None
    return str(me.get("name") or "")


def _hand_over(bot: Bot) -> None:
    """Another is on in a run's window: it is the player's, as in a pause - their own Shift, Ctrl and Alt
    count in it, it speaks (unless the window in front decides that) and casts pause as the game has it.
    after_login takes all that back once our character is in again. Done once a wait: a mute by hand
    then stays."""
    if getattr(bot, "handed_over", False):
        return
    bot.__dict__["handed_over"] = True
    if getattr(bot, "after_login", None) is None:      # (a wait with no run: nothing of the game was taken)
        return
    if getattr(bot, "guarding", False):
        bot.a.send("guardmods off")
    if not getattr(bot, "speech_front", False) and bot.a.send("speech") == "off":
        bot.a.send("speech on")
    freewalk.paused(bot)


def _notice_player(bot: Bot, entity_id: int) -> str | None:
    """Another character in this window's game, if any: the window is then the player's (_hand_over)."""
    other = _window_user(bot, entity_id)
    if other is not None:
        _hand_over(bot)
    return other


def _why_held(bot: Bot, entity_id: int) -> str | None:
    """Why the character can't be logged back in just now: what bot.account_wait() says (the window's
    answer: its account in use, or its window taken), else another character in this very game, which a
    login would only fail over. "" when nothing holds it, None when that can't be told just now (a bot
    with no account_wait is only held by its window)."""
    ask: Callable[[], str | None] | None = getattr(bot, "account_wait", None)
    why = ask() if ask is not None else ""
    other = bot.__dict__["played_by"] = _notice_player(bot, entity_id)
    return why if why or other is None else _window_used(bot)


def _wait_for_account(bot: Bot, entity_id: int) -> bool:
    """While the character's account is in use on its server, or another character in this window, stay at
    the login screen: logging in would put the other one out of the game, or fail. What can't be told just
    now is asked again UNTOLD_LOOKS times before logging in all the same. True when it waited."""
    def look() -> str | None:
        return _why_held(bot, entity_id)
    why = look()
    for _again in range(UNTOLD_LOOKS):
        if why is not None:
            break
        why = _look_again(bot, look)
    if not why:
        return False
    said = ""
    try:
        while why:
            bot.__dict__.update(account_held=why)
            if why != said:
                said = why
                bot.log(_("waiting to log back in: {why}", why=why), speak=True)
            answer = _look_again(bot, look)
            if answer is not None:
                why = answer
    finally:
        bot.__dict__.update(account_held=None, window_held=False, played_by=None)
    return True


def _sit_out_other_account(bot: Bot) -> None:
    """The agent refused the login: another saved account is on in this window. Waited for like a character
    played there, no try counted, said once; Stopped when Stop ends the wait meanwhile."""
    if not getattr(bot, "other_account", False):
        bot.__dict__["other_account"] = True
        bot.log(_("waiting to log back in: {why}", why=_window_used(bot)), speak=True)
    _hand_over(bot)
    if bot.clock.wait(bot.stop_event, ACCOUNT_LOOK):
        raise Stopped(_("stopped by you during the wait: the character stays logged out"), final=True)
    bot.a.send("version")


def _back_already(bot: Bot, entity_id: int) -> bool:
    """That very character is in the game again (logged in by hand meanwhile): a login on top of it would
    wait for a character picker that never comes."""
    state = bot.a.json("mem state")
    me: dict[str, Any] = state.get("self") or {}
    return bool(state.get("ok")) and me.get("id") == entity_id


def _stopped_logging_in(why: str) -> Stopped:
    """Stop came while the login was tried: what is said. Once the agent's login is under way (log_in's
    "stopped by you") it goes on by itself, and may still bring the character in."""
    if why == _("stopped by you"):
        return Stopped(_("stopped by you during the wait: a login already under way may still bring the "
                         "character back in"), final=True)
    return Stopped(_("stopped by you during the wait: the character stays logged out"), final=True)


def _server_away(bot: Bot, away: restarts.Outage | None, now: float) -> tuple[restarts.Outage, bool]:
    """A login that found no server: (the outage so far, True when it was waited out and the login is tried
    again; False once it lasted too long). Stopped when Stop ends the wait meanwhile."""
    if away is None:
        away = restarts.Outage(now)
        away.say(bot.log, _("the server doesn't answer: waiting for it to come back"))
    else:
        away.say(bot.log)
    if away.over(now):
        return away, False
    if restarts.sit(away.gap(now), lambda s: bot.clock.wait(bot.stop_event, s), bot.a):
        raise Stopped(_("stopped by you during the wait: the character stays logged out"), final=True)
    return away, True


def _back_in(bot: Bot, who: tuple[str, int, str]) -> None:
    """The login after the wait, tried until it works, never over another character of its account or in
    this window. Stopped when it doesn't work, or Stop is pressed."""
    attempt = 0
    away: restarts.Outage | None = None
    back_at = bot.clock.time()
    while True:
        if _wait_for_account(bot, who[1]):
            back_at = bot.clock.time()
        if _back_already(bot, who[1]):
            return
        why = log_in(bot, who)
        if why == OTHER_ACCOUNT:
            _sit_out_other_account(bot)
            back_at = bot.clock.time()
            continue
        bot.__dict__["other_account"] = False
        if why is None:
            if away is not None and away.no_internet:       # (said down, and not said back since)
                bot.log(away.back_words(max(1, round((bot.clock.time() - away.since) / 60))), speak=True)
            return
        if bot.stop_event.is_set():           # (stopped while logging in: no failed try to say)
            raise _stopped_logging_in(why)
        if _window_user(bot, who[1]) is not None:
            continue                  # someone got into this window just now: no try of ours (waited for above)
        now = bot.clock.time()
        if restarts.undecided(why) and now - back_at < restarts.UNDER_WAY_MOST:
            if restarts.sit(10.0, lambda s: bot.clock.wait(bot.stop_event, s), bot.a):
                raise Stopped(_("stopped by you during the wait: the character stays logged out"), final=True)
            continue                      # the player is logging in by hand: no try of ours
        if restarts.no_server(why):       # a server away meanwhile is waited for, as in a run
            away, waited = _server_away(bot, away, now)
            if waited:
                continue
        attempt += 1
        bot.log(_("logging back in didn't work ({n} of {most}): {why}", n=attempt, most=TRIES, why=restarts.in_words(why)))
        if attempt >= TRIES:
            raise Stopped(_("Could not log back in after the wait, so the run is stopping."), final=True)
        if bot.clock.wait(bot.stop_event, TRY_GAP):
            raise Stopped(_("stopped by you during the wait: the character stays logged out"), final=True)


def wait_out(bot: Bot, minutes: int, asked_by: str, tell: Tell) -> None:
    """Log out, wait minutes, log back in. tell: a line for the log (and the one who asked, before
    the logout and after the login). Raises Stopped when the character can't come back."""
    who = account(bot)
    if who is None:
        tell(_("I don't know this character's saved account, so I couldn't log back in. "
               "Log in to it once with Uncle Farmer open first."))
        return
    if hazards.farming_inside(bot):
        hazards.require_out(bot)    # logged out inside a zone, it would come back in it, maybe unprotected
    poisonmap.require_out(bot)      # ... and never on a map poisoned all over
    # as after a pause: a walk or a farm's round under way is planned and read again
    bot.pause_moves = getattr(bot, "pause_moves", 0) + 1
    count: Callable[[bool], None] | None = getattr(bot, "_count_pause", None)
    if count is not None:
        count(True)                 # read the bag and sheet while the character is still in
    bot.let_go()
    if getattr(bot, "wait_cancelled", False):      # Stop in Uncle Farmer before it left: it stays in
        if count is not None:
            count(False)
        raise Stopped(_("stopped by you"), final=True)
    why = log_out(bot)
    if why:
        if count is not None:
            count(False)
        tell(_("Couldn't log out: {why}", why=why))
        return
    bot.log(_("logged out for {minutes} minutes, as {name} asked", minutes=minutes, name=asked_by), speak=True)
    began = bot.clock.time()
    bot.__dict__.update(handed_over=False, played_by=None, other_account=False)
    if not hold(bot, minutes, bot.log, who[1]):
        raise Stopped(_("stopped by you during the wait: the character stays logged out"), final=True)
    bot.log(_("the wait is over: logging back in"), speak=True)
    # still counted as logged out until it is back in, held for its account or not: nothing else may
    # log a character of that account in meanwhile
    bot.__dict__["waiting_until"] = bot.clock.time()
    try:
        _back_in(bot, who)
    finally:
        bot.__dict__.update(waiting_until=None, other_account=False)
    after: Callable[[], None] | None = getattr(bot, "after_login", None)
    if after is not None:
        after()                     # the run's keys, guards and muted speech, as after a reconnect
    bot.resumed_at = bot.clock.time()
    bot.__dict__["_snap_at"] = 0.0
    if count is not None:
        count(False)
    tell(_("Back in after {minutes} minutes.", minutes=max(1, round((bot.clock.time() - began) / 60))))


def minutes_in(rest: str, default: int) -> int | None:
    """The minutes asked for: "wait 45" is 45, "wait" the setting; None when it isn't 1 to 999."""
    word = rest.strip().lower().removesuffix("min").removesuffix("minutes").strip()
    if not word:
        return default if 1 <= default <= MOST_MINUTES else DEFAULT_MINUTES
    minutes = numerals.to_int(word)
    if minutes is None or not 1 <= minutes <= MOST_MINUTES:
        return None
    return minutes
