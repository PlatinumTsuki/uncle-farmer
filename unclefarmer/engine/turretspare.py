"""Who the turret spares in our gang's area, by the page's "Who to spare" (turretfire.WHO).

A shot kills the player it hits, so a list the choice needs that can't be read is never taken for an
empty one: CantTell, and nothing is fired. The names typed on the page are not here: pick_player has
them, whatever the choice.

  my other characters   the profiles on this computer: by the game's id (and server, when both are
                        known); by name only for a profile without an id
  trusted players       Private messages' list (settings.json), by name or id
  friends in the game   the game's own list (Action menu, "friends"), offline friends too
  my team               the member list (Action menu, "<name> team"), when we are in a team
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TypeVar

from .. import paths, settings, trust
from ..i18n import _
from . import teamlead
from .bot import Bot, Stopped

Close = Callable[[str, int], bool]          # (a player's name, their id) -> spared

ASKS = 3                      # a game menu that doesn't come is asked for this many times in all
ASK_GAP = 2.0                 # seconds before it is asked again
# a profile whose inside can't be used is listed by its file's name: Name--<server>--<id> or Name--<id>
FILE_KEY = re.compile(r"(.+?)(?:--([^-]+))?--(\d+)")

T = TypeVar("T")


class CantTell(Stopped):
    """A list the choice needs can't be read now: nothing is fired."""


def close_to_us(b: Bot, who: str) -> Close:
    """Who is spared by the choice who. The files are read first, then the game's menus (which close
    whatever menu is open). CantTell when one can't be read."""
    checks: list[Close] = []
    if who != "names":
        checks.append(_own_characters(b))
    if who in ("everyone", "trusted"):
        checks.append(_trusted(b))
    if who in ("everyone", "friends"):
        checks.append(_friends(b))
    if who == "everyone":
        checks.append(_team(b))
    return lambda name, pid: any(check(name, pid) for check in checks)


def _server(b: Bot) -> str:
    """The server this character plays on, "" when its profile key doesn't name one: then an id or
    an entry of any server spares."""
    return settings.profile_server(getattr(b, "profile_key", None) or "")


def _own_characters(b: Bot) -> Close:
    try:
        keys = settings.profiles(strict=True)
    except OSError as e:
        raise CantTell(_("this computer's character profiles can't be read ({err})", err=e)) from e
    here = _server(b).casefold()
    ids: set[int] = set()
    names: set[str] = set()                 # of the profiles without an id, as a file name writes them
    for key in keys:
        name, server, pid = settings.profile_name(key), settings.profile_server(key), settings.profile_id(key)
        from_file = None if pid else FILE_KEY.fullmatch(key)
        if from_file is not None:
            server, pid = from_file.group(2) or "", from_file.group(3)
        if pid is None:
            names.add(paths.safe_name(name).casefold())
        elif pid.isascii() and pid.isdigit() and not (here and server and server.casefold() != here):
            ids.add(int(pid))
    return lambda name, pid: pid in ids or paths.safe_name(name).casefold() in names


def _trusted(b: Bot) -> Close:
    try:
        entries: list[object] = list(settings.load_app_strict().get("pm_trusted", []))
    except OSError as e:
        raise CantTell(_("the trusted players can't be read ({err})", err=e)) from e
    server = _server(b)
    if not server:                          # an entry naming a server can't be ruled out: it spares
        entries = [trust.split(e)[0] for e in entries]
    return trust.Trusted(entries, server).has


def _in(players: list[tuple[int, str]]) -> Close:
    ids = {pid for pid, _name in players}
    names = {name.casefold() for _pid, name in players if name}
    return lambda name, pid: pid in ids or name.casefold() in names


def _friends(b: Bot) -> Close:
    # (no row read: no friends, or a list that didn't come - the two can't be told apart)
    return _in(_asked(b, lambda: teamlead.friend_rows(b) or None, _(
        "the game showed no friends list. A character with no friends in the game needs another choice "
        "in \"Who to spare\"")))


def _team(b: Bot) -> Close:
    return _in(_asked(b, lambda: _members(b), _("our team's member list can't be read")))


def _members(b: Bot) -> list[tuple[int, str]] | None:
    """(id, name) of our team's members: none when we are in no team, None when it couldn't be read."""
    top = teamlead.open_action_menu(b)
    if top is None:
        return None
    entry = teamlead.team_entry(b, top)
    if entry is None:
        alone = b.find_entry(top, teamlead.NO_TEAM) is not None
        b.close_dialogs()
        return [] if alone else None
    if b.choose(r"^\s*%s\s*$" % re.escape(entry[1])) is None:
        return None
    shown = (b.wait_dialog(3.0) or {}).get("top")
    got = [(pid, name) for _row, name, pid in teamlead.members(b, shown)] if shown else []
    b.close_dialogs()
    return got or None


def _asked(b: Bot, read: Callable[[], T | None], why: str) -> T:
    """read(), asked again while it gives None, ASKS in all; CantTell(why) when it never does."""
    for ask in range(ASKS):
        if ask:
            b.sleep(ASK_GAP)
        got = read()
        if got is not None:
            return got
    raise CantTell(why)
