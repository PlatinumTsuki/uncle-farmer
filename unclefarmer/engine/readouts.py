"""What a script reads off the game without changing anything: a line of the open menu
(`read_menu`), with a number from it; the experience card; a worn piece's description
(`read_item`); the character's class and gang.

Nothing here chooses, uses or moves anything: no key is pressed."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from .. import jsonio
from ..applog import CHARACTER_CLASSES
from ..clock import clock_for
from . import keyboard, medals, menus, xpcard
from .botparts.bag import names_item
from .botparts.dialogs import MENU_PLACEHOLDER_WAIT, MENU_RESPONSE_WAIT, MENU_STATE_POLL
from .repair import DETAILS_AGENT

if TYPE_CHECKING:
    from .bot import Bot

HAS_MENU = 2048          # an entry's flag: the game words it with one of its options, not all of them
VALUE = re.compile(r"\{0,(\d+)\}")             # "{0,n}": the entry's n-th number
PLACEHOLDER = re.compile(r"\{\d+,\d+\}")       # any other the game fills from what the agent doesn't send
# a number as a menu writes it: 500, 99.8, 1,234,567 (a plain space never joins two: "Level 3 500 arnebia")
NUMBER = re.compile("(?:\\d{1,3}(?:[,\u00a0\u202f]\\d{3})+(?!\\d)|\\d+)(?:\\.\\d+)?")
# ... and one a /regex/ group holds on its own, where spaces may separate the thousands
SPACED = re.compile("\\s*(\\d{1,3}(?:[ ,\u00a0\u202f]\\d{3})+(?:\\.\\d+)?)\\s*")


def filled(text: str, cmd: list[Any]) -> str:
    """An entry's words with its numbers in, as the game fills them (the agent fills the entry's
    own text only, not its options)."""
    def value(m: re.Match[str]) -> str:
        i = int(m.group(1))
        return str(cmd[i]) if i < len(cmd) else m.group(0)
    return VALUE.sub(value, text)


def words(entry: dict[str, Any]) -> str:
    """A menu entry as the game says it: its label and its options (of an entry with a menu of its
    own, the one option it stands on), else its text."""
    cmd: list[Any] = entry.get("cmd") or []
    options: list[Any] = entry.get("options") or []
    if int(entry.get("flags") or 0) & HAS_MENU:
        k = cmd[-1] if cmd else -1
        options = [options[k]] if isinstance(k, int) and 0 <= k < len(options) else []
    said = [t for t in [entry.get("i"), *options] if t] or [entry.get("text") or entry.get("raw") or ""]
    return "; ".join(medals.display(filled(str(t), cmd)) for t in said if t)


def _number(text: str) -> int | float:
    plain = re.sub("[ ,\u00a0\u202f]", "", text)
    return float(plain) if "." in plain else int(plain)


def number_in(found: re.Match[str], line: str) -> int | float:
    """The number a line was read for: with a group in the pattern, the one in the first group that
    holds a digit; else the first of the line. -1 when there is none."""
    text = line
    if found.re.groups:
        text = next((g for g in found.groups() if g and re.search(r"\d", g)), "")
        alone = SPACED.fullmatch(text)
        if alone:
            return _number(alone.group(1))
    m = NUMBER.search(PLACEHOLDER.sub(" ", text))
    return _number(m.group(0)) if m else -1


def match_line(top: dict[str, Any], pattern: str) -> tuple[str, int | float] | None:
    """(the words, the number) of the first line of the menu holding the pattern: the whole line, or
    one entry of it. A line is a row of the menu, its entries one after the other."""
    rows: list[list[dict[str, Any] | None]] = top.get("rows") or []
    for row in rows:
        cells = [w for w in (words(e) for e in row if e) if w]
        line = "; ".join(cells)
        for text in [line, *cells] if cells else []:
            found = re.search(pattern, text, re.I)
            if found:
                return line, number_in(found, line)
    return None


def read_line(b: Bot, pattern: str) -> tuple[str, int | float] | None:
    """The open menu's line holding the pattern (match_line); None with no menu or no such line. A
    menu just put up is given the time `choose` gives it to fill; another one taking the place of
    a filled menu ends the look."""
    clock = clock_for(b)
    d = b.dialog()
    top: dict[str, Any] | None = d.get("top")
    if not top:
        return None
    instance = top.get("instance")
    end = clock.time() + (MENU_RESPONSE_WAIT if menus.has_entries(top) else MENU_PLACEHOLDER_WAIT)
    while True:
        found = match_line(top, pattern)
        if found is not None or instance is None or clock.time() >= end:
            break
        b.sleep(MENU_STATE_POLL)
        before, d = top, b.dialog()
        top = d.get("top")
        if not top or (top.get("instance") != instance and menus.has_entries(before)):
            return None
        instance = top.get("instance")
    if found is None:
        b.note_dialog(d, "reading /%s/" % pattern)      # what the menu did hold, for logs/dialogs.log
    return found


def class_name(b: Bot, me: dict[str, Any]) -> str:
    """The character's class in English (Warrior ... Witcher): what the game says of the character,
    else (no class shown just now, as with another shape taken) what its last scan read; "" when
    neither says."""
    n = me.get("class")
    if isinstance(n, int) and 0 <= n < len(CHARACTER_CLASSES):
        return CHARACTER_CLASSES[n].capitalize()
    return keyboard.class_of(getattr(b, "p", None) or {})


def gang_of(me: dict[str, Any]) -> int:
    """The game's number for the character's gang (the character's own "side"): 0 in no gang, -1
    when the game didn't say."""
    side = me.get("side")
    if not isinstance(side, int):
        return -1
    return max(0, side)


UNKNOWN_CARD = (-1, False, -1)      # card() when what card there is can't be told


def names_card(item: str) -> bool:
    """Whether `use <item>` may spend an experience card: the words are part of a card's name, as
    use_item matches them."""
    want = item.strip().lower()
    return bool(want) and (xpcard.strength(want) is not None
                           or any(names_item(want, xpcard.name_of(k).lower()) for k in xpcard.KINDS))


def card(b: Bot, sheet: dict[str, Any]) -> tuple[int, bool, int]:
    """(the experience card's bonus in percent, whether it is paused, the seconds it has left) as
    the sheet shows it; (0, False, 0) with no card. UNKNOWN_CARD when that can't be told: no
    sheet with the card on it, or none shown inside a dungeon (the sheet has shown none there
    while one ran) or after a card the bot used that it never showed (engine/xpcard.py)."""
    got = xpcard.card_of(sheet)
    if got is None or (got["bonus"] <= 0 and (xpcard.in_dungeon(b) or xpcard.unshown(b))):
        return UNKNOWN_CARD
    if got["bonus"] <= 0:
        return 0, False, 0
    return got["bonus"], got["paused"], got["seconds"]


def _plain(name: object) -> str:
    """A piece's name to compare: the game's colour marks, spacing and capitals set aside."""
    return " ".join(medals.display(str(name or "")).split()).casefold()


def worn_pieces(b: Bot) -> list[tuple[int, str]] | None:
    """(uid, name) of every worn piece, a broken one too; None when the game didn't say."""
    got: object = b.a.json("mem equipment")
    if not jsonio.is_array(got):
        return None
    return [(int(r["uid"]), medals.display(str(r.get("name") or ""))) for r in got
            if jsonio.is_object(r) and isinstance(r.get("uid"), int) and r.get("equipped")]


def piece_named(pieces: list[tuple[int, str]], name: str) -> tuple[int, str] | None:
    """The piece of that name: the whole name first, else a name holding it; the first of two alike."""
    want = _plain(name)
    found = [p for p in pieces if _plain(p[1]) == want] or [p for p in pieces if want in _plain(p[1])]
    return found[0] if found else None


def can_describe(b: Bot) -> bool:
    """Whether this game's agent can ask for a piece's description."""
    version = int(getattr(b, "agent_version", 0) or 0)
    return not version or version >= DETAILS_AGENT


def description(b: Bot, uid: int, name: str) -> str:
    """A piece's description as the game says it for the details key (G), its marks left out; ""
    when none came."""
    said = medals.details(b, uid, name, having=";") or ""
    return " ".join(medals.display(said.replace(">||<", " ")).split())
