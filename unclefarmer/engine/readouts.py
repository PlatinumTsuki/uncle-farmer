"""What a script reads off the game without changing anything: a line of the open menu
(`read_menu`), with a number from it.

Nothing here chooses, uses or moves anything: no key is pressed."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from ..clock import clock_for
from . import medals, menus
from .botparts.dialogs import MENU_PLACEHOLDER_WAIT, MENU_RESPONSE_WAIT, MENU_STATE_POLL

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
