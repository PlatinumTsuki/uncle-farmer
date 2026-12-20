"""Tools, Construction scanner: how far the gang's constructions are, for its elders to pass on.

The bot reads, repairing and building nothing, the Magic Cannon and Supply Camp under construction
in the inner hall ("Level 5 Magic Cannon Construction; Completed 62.0%") and every Crystal Turret and
Wall barricade of the gang's own highlands under Occupied Highlands ("the completeness is 97.5%"), and
of those it took from other gangs too when asked (setting construction_taken, or `taken=yes`). The
result is kept in profiles/_construction_scan.json, so it can be read, copied or published afterwards.

Publishing takes an elder's rights. The Action menu's gang line has "send system message", "send
broadcast" (the same with a sound) and "send an announcement", next to "transfer the gang" and
"disband": only those three exact entries are ever chosen. Each opens a text box. The game says
"sent" for an announcement; the other two come back in the chat under our own name (seen live
2026-11-18: channels 10 and 43). 43 is the broadcast: the game's reader takes its 32 as "a sound comes
with it", and 10 has none. So the two lines, the same word for word, are told apart by their channel.

The notices key (W_NOTICE) -> "gang announcement" lists the announcements: a title row, then a row
"<author> issued at <date>" with "delete" beside it, then "Are you sure ...?" -> Confirm. An elder
is offered "delete" on everyone's, so a new report replaces only this character's own old ones.

An announcement can go a line to each camp and highland (setting construction_lines, or `lines=yes`):
the announcement box keeps a pasted line break (agent 80's `typepaste`; typing one does nothing, and
Shift+Enter is no line break there), while a broadcast and a system message turn it into a space (seen
live 2026-11-25), so only an announcement is laid out that way.

The report lists the least complete first; with construction_highlands_first (or `highlands_first=yes`)
every highland entry comes before the Magic Cannon and Supply Camp, each group least complete first.
When that changes the order, the title says "highlands first" instead of "least complete first".
Only the report: the bot walks the places in the same order either way.

A report goes whole, up to the game's own limit (LONG_TEXT), then "and N more". All three boxes take
typed text past 300 characters (they are the game's mode 3 box, which its typing limit leaves out), and
the server sent a 644-character broadcast and system message and a 629-character announcement in full
(live 2026-11-30).

Several ways of publishing can be asked at once ("announcement,broadcast"): they go out one after the
other, and the log then says which went out, which the game didn't confirm and which weren't sent.

A schedule (or `construction_scan auto=<kinds>`) scans and publishes at once. It stays quiet when
everything is at 100%, and leaves out each way whose line this character last sent is the same.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Sequence
from typing import Any

from .. import gamekeys, jsonio, paths, settings
from ..i18n import N_, _
from . import chores, town
from .bot import Bot, Stopped

TITLE = "Gang constructions, least complete first"
# said when the highlands-first order isn't least complete first; short, since the notices list cuts a title at 48
HIGHLANDS_TITLE = "Gang constructions, highlands first"
OLD_TITLES = (TITLE, HIGHLANDS_TITLE, "Highland components most damaged to least")     # our earlier reports too
ALL_FINE = "All scanned constructions are at 100%."
FILE = "_construction_scan.json"
LONG_TEXT = 1000              # the game's own limit for the three (sent in full, live 2026-11-30), then "and N more"
OLD_REPORTS_MOST = 5          # old reports of ours removed in one go
SHORT = {"Crystal Turret": "turret", "Wall barricade": "wall"}
ENTRIES = {"announcement": r"^\s*send an announcement\s*$", "broadcast": r"^\s*send broadcast\s*$",
           "system": r"^\s*send system message\s*$"}
NAMES = {"announcement": N_("gang announcement"), "broadcast": N_("broadcast"), "system": N_("system message")}
CHANNELS = {"broadcast": 43, "system": 10}      # the chat channel our own line comes back on
SEND_GAP = 1.5                # seconds between two sends: the game's "you act too fast" is about 1 s
ANNOUNCEMENTS = r"(?i)^\s*gang announcement"
DELETE = r"(?i)^\s*delete\s*$"
SENT = re.compile(r"^\s*sent\s*[.!]?\s*$", re.I)
SENT_WAIT = 3.0               # seconds the game gets to show that a message went out
ASKS = 3                      # asks for a menu that doesn't come, or comes for another camp
CAMP_KINDS = ("magic cannon", "supply camp")
# a title at the start of a listed announcement, after its number and "New"
OUR_TITLE = re.compile(r"^\s*(?:\d+\s*;\s*)?(?:New\s*;\s*)?(?:%s|%s\.*\s*(?:;|$))"
                       % ("|".join(map(re.escape, OLD_TITLES)), re.escape(ALL_FINE)))

Row = tuple[str, float | None]      # (what it is, percent; None: couldn't be read)


def _path() -> str:
    return os.path.join(paths.PROFILES, FILE)


def load() -> dict[str, Any] | None:
    """The last report kept, or None."""
    try:
        got: object = jsonio.read(_path(), None, encoding="utf-8")
    except (OSError, ValueError):
        return None
    return got if jsonio.is_object(got) and got.get("rows") is not None else None


def written_by(report: dict[str, Any], character: str | None) -> bool:
    """Whether this character (its profile key, or its name) read the report. The file is one for the
    whole PC, and two characters may be in two gangs: a character sends only what it read itself.
    A report kept before the reader's key was noted is told by its name."""
    if not character:
        return False
    key = report.get("by_key")
    if isinstance(key, str) and key:
        if key == character or settings.same_character(key, character):
            return True
        if settings.profile_id(key) and settings.profile_id(character):
            return False                  # two characters known by their ids: two characters
        # a name-only key (a profile not yet tied to its id, or a window that knows only the name):
        # told by the name, as for a report kept by an older version
        name = settings.profile_name(character)
        return bool(name) and settings.profile_name(key) == name
    name = settings.profile_name(character)
    return bool(name) and report.get("by") == name


def _highlands_first(first: bool | None) -> bool:
    """Whether the report lists the highlands before the camps: `first` None, the app setting decides."""
    return bool(settings.load_app().get("construction_highlands_first", False)) if first is None else first


def _least_first(report: dict[str, Any], first: bool | None = None) -> list[tuple[str, float]]:
    """The places read, the least complete first; every highland entry before the camps when the
    highlands come first."""
    rows = [(str(r[0]), float(r[1])) for r in report["rows"] if r[1] is not None]
    ahead = _highlands_first(first)
    return sorted(rows, key=lambda r: (ahead and not r[0].startswith("highland "), r[1], r[0]))


def _title(rows: list[tuple[str, float]]) -> str:
    """The title that is true of the places in this order."""
    percents = [percent for _what, percent in rows]
    return TITLE if percents == sorted(percents) else HIGHLANDS_TITLE


def unread(report: dict[str, Any]) -> int:
    """How many places couldn't be read: never counted as finished."""
    return sum(1 for row in report["rows"] if row[1] is None)


def nothing_to_tell(report: dict[str, Any]) -> bool:
    """Every place that was read is at 100%, but some weren't read: nothing true to publish."""
    return unread(report) > 0 and all(row[1] is None or float(row[1]) >= 100 for row in report["rows"])


def nothing_to_tell_line(report: dict[str, Any]) -> str:
    return _("construction scanner: every place that was read is at 100%, but {unread} couldn't be read, "
             "so nothing is published", unread=unread(report))


def message(report: dict[str, Any], highlands_first: bool | None = None) -> str:
    """The one line to publish: what isn't finished, the least complete first, within LONG_TEXT."""
    open_rows = [r for r in _least_first(report, highlands_first) if r[1] < 100]
    missing = unread(report)
    tail = "%d couldn't be read" % missing if missing else ""
    if not open_rows:
        return "%s: %s" % (TITLE, tail) if missing else ALL_FINE
    tail = "; " + tail if tail else ""
    most = LONG_TEXT - len(tail)
    text = _title(open_rows) + ":"
    for i, (what, percent) in enumerate(open_rows):
        part = "%s %s %.1f%%" % ("" if i == 0 else ";", what, percent)
        if len(text) + len(part) + len(" and %d more" % len(open_rows)) > most:
            return text + " and %d more" % (len(open_rows) - i) + tail
        text += part
    return text + tail


def message_lines(report: dict[str, Any], highlands_first: bool | None = None) -> list[str]:
    """The same report a line to a place, for an announcement (the game keeps a pasted line break there):
    the title, then each camp, and each highland with its open turret and wall together, the least
    complete first, within LONG_TEXT counting the line breaks. No line ends in a space."""
    open_rows = [r for r in _least_first(report, highlands_first) if r[1] < 100]
    missing = unread(report)
    tail = ["%d couldn't be read" % missing] if missing else []
    if not open_rows:
        return [TITLE + ":"] + tail if missing else [ALL_FINE]
    most = LONG_TEXT - sum(1 + len(line) for line in tail)
    places: dict[str, list[tuple[str, float]]] = {}      # in order of the least complete part of each
    for what, percent in open_rows:
        m = re.match(r"^(highland \d+) (\w+)$", what)
        places.setdefault(m.group(1) if m else what, []).append((m.group(2) if m else "", percent))
    lines = [_title(open_rows) + ":"]
    used = len(lines[0])
    for i, (place, parts) in enumerate(places.items()):
        if parts[0][0]:
            ordered = sorted(parts, key=lambda p: list(SHORT.values()).index(p[0]) if p[0] in SHORT.values() else 99)
            line = "%s: %s" % (place, ", ".join("%s %.1f%%" % (name, percent) for name, percent in ordered))
        else:
            line = "%s %.1f%%" % (place, parts[0][1])
        if used + 1 + len(line) + len(" and %d more" % (len(places) - i)) > most:
            lines.append("and %d more" % (len(places) - i))
            break
        lines.append(line)
        used += 1 + len(line)
    return lines + tail


def details(report: dict[str, Any], highlands_first: bool | None = None) -> str:
    """Everything read, for the window: the least complete first, then what couldn't be read."""
    lines = [_("{what}: {percent}%", what=what, percent="%.1f" % percent) for what, percent in _least_first(report, highlands_first)]
    lines += [_("{what}: couldn't be read", what=str(r[0])) for r in report["rows"] if r[1] is None]
    return "\n".join(lines)


def _read_place(b: Bot, name: str, stand: tuple[float, float] | None = None) -> float | None:
    if stand is not None:
        b.walk_to(stand)
    for _ask in range(ASKS):
        try:
            if not b.talk(name, None, stand):
                return None
            b.wait_dialog(3.0)
            text = town.menu_text(b)
            if _other_camp(name, text):
                continue           # a late answer of the other camp's: closed, and this one asked again
            m = chores.COMPLETE.search(text)
            return float(m.group(1)) if m else None
        finally:
            b.close_dialogs()
    return None


def _other_camp(name: str, text: str) -> bool:
    """The menu names the other camp and not the one being read."""
    mine = " ".join(name.split()).casefold()
    shown = " ".join(text.split()).casefold()
    return any(kind in mine and other in shown and kind not in shown
               for kind, other in (CAMP_KINDS, CAMP_KINDS[::-1]))


def _camp_label(name: str) -> str:
    return re.sub(r"(?i)\s+construction\s*$", "", name)


def _taken(taken: bool | None) -> bool:
    """Whether highlands taken from other gangs are scanned: `taken` None, the app setting decides."""
    return bool(settings.load_app().get("construction_taken", False)) if taken is None else taken


def _read_camps(b: Bot) -> list[Row]:
    """The Magic Cannon and Supply Camp under construction, read in the inner hall."""
    chores.inner_hall(b)
    return [(_camp_label(name), _read_place(b, name)) for name in chores.gang_camps(b)]


def _read_highlands(b: Bot, held: bool) -> list[Row]:
    """The turret and wall of each highland, one after the other, back to the inner hall after each.
    Once every highland on the list has been read, no last trip to the Highland Entrance to find
    nothing left (only when the whole list was seen: with more pages, that trip still checks)."""
    rows: list[Row] = []
    seen: set[int] = set()
    whole: set[int] = set()
    while True:
        number = chores.next_highland(b, seen, held, whole)
        if number is None:
            return rows
        seen.add(number)
        with chores.leaving_highland(b):
            rows += [("highland %d %s" % (number, SHORT[name]), _read_place(b, name, stand))
                     for name, stand in chores.HIGHLAND_SITES]
        if whole and whole <= seen:
            return rows


def scan(b: Bot, taken: bool | None = None) -> dict[str, Any]:
    """Read what the gang is building and every defence of its highlands, and keep the report.
    taken: highlands taken from other gangs too (None: the app setting decides)."""
    rows = _read_camps(b)
    rows += _read_highlands(b, _taken(taken))
    if not rows:
        raise Stopped(_("no construction of the gang was found to read"), final=True)
    before = load() or {}
    report: dict[str, Any] = {"at": time.strftime("%Y-%m-%d %H:%M"), "by": _name(b), "by_key": chores.who(b) or "",
                              "rows": rows, "sent": before.get("sent") or {}}
    jsonio.save(_path(), report, indent=1)
    unfinished = sum(1 for _what, percent in rows if percent is not None and percent < 100)
    missing = unread(report)
    if missing:
        b.log(_("construction scanner: {n} places read, {open} under 100%, {unread} couldn't be read; open Tools, "
                "Construction scanner to read the report", n=len(rows) - missing, open=unfinished, unread=missing),
              speak=True)
    else:
        b.log(_("construction scanner: {n} places read, {open} under 100%; open Tools, Construction scanner "
                "to read the report", n=len(rows), open=unfinished), speak=True)
    return report


def _name(b: Bot) -> str:
    return settings.profile_name(chores.who(b)) or ""


def _chat_mark(b: Bot) -> int:
    try:
        return int(b.a.json("chat 0").get("last", 0))
    except Exception:              # an agent without it: nothing to compare, never a crash
        return 0


def _went_out(b: Bot, said_from: int, chat_from: int, kind: str, text: str, late_sent: int = 0) -> bool:
    """The game's "sent", or our own line back in the chat: a broadcast or a system message only on its
    own channel, so the other's line, however late, is never taken for it. late_sent: announcements of
    this run still unconfirmed, whose late "sent" would look the same: that many are not taken for this one."""
    end = b.clock.time() + SENT_WAIT
    while True:
        if sum(1 for s in chores.said_since(b, said_from) if SENT.search(s)) > late_sent:
            return True
        lines: list[dict[str, Any]] = b.a.json("chat %d" % chat_from).get("chat", [])
        if any(m.get("name") == _name(b) and str(m.get("text") or "").strip() == text
               and (kind not in CHANNELS or m.get("channel") == CHANNELS[kind]) for m in lines):
            return True
        if b.clock.time() >= end:
            return False
        b.sleep(0.25)


def _own_reports(b: Bot, top: dict[str, Any]) -> list[str]:
    """The "<us> issued at <date>" rows of this character's reports, newest first."""
    who = re.escape(_name(b))
    rows: list[list[dict[str, Any] | None]] = top.get("rows", [])

    def first(row: list[dict[str, Any] | None]) -> str:
        return next(iter(b.entry_texts(row[0])), "") if row and row[0] else ""
    return [first(after) for row, after in zip(rows, rows[1:])
            if OUR_TITLE.match(first(row)) and re.match(who + r"\s+issued at\b", first(after))]


def _announcements(b: Bot) -> dict[str, Any] | None:
    """The list of the gang's announcements, open; None when it doesn't come."""
    for _ask in range(ASKS):
        b.close_dialogs()
        b.key(gamekeys.notice_key())
        if b.wait_dialog(3.0) is None:
            continue
        if b.choose(ANNOUNCEMENTS) is None:
            break                           # the menu came, without the entry
        d = b.wait_dialog(3.0)
        if d:
            return d.get("top") or {}
    return None


def _drop_old_reports(b: Bot) -> int:
    """This character's older reports, keeping the newest (the one just sent). How many went: only
    those seen gone from the list read again."""
    gone = 0
    asked: str | None = None               # the row whose removal was asked
    while True:
        top = _announcements(b)
        own = _own_reports(b, top) if top is not None else []
        if asked is not None:
            if not own or asked in own:
                break
            gone += 1
        if len(own) < 2 or gone >= OLD_REPORTS_MOST:
            break
        asked = own[-1]
        if b.choose(DELETE, row="^%s$" % re.escape(asked)) is None:
            break
        chores.confirm(b)
        b.sleep(0.5)
    b.close_dialogs()
    return gone


def kinds_of(value: str | Sequence[str]) -> list[str]:
    """The ways asked ("broadcast", "announcement,system" or a list), each once, in the order they go out."""
    asked = value.split(",") if isinstance(value, str) else value
    return [k for k in ENTRIES if k in asked]


def _no_rights() -> Stopped:
    return Stopped(_("this character can't publish that: it takes a gang elder's rights"), final=True)


def _no_menu() -> Stopped:
    return Stopped(_("the Action menu didn't open"))


def _open_action_menu(b: Bot, kinds: Sequence[str]) -> bool | None:
    """Open the Action menu; True when it has one of these ways of publishing, else it is closed again:
    False for a menu without them, None when no menu came (asked ASKS times). Other characters' menus
    differ (only the gang's leader has "disband"): an entry is found by its own name."""
    for _ask in range(ASKS):
        b.close_dialogs()
        b.key(b.p.get("action_menu_key", "lctrl+enter"))
        d = b.wait_dialog(3.0)
        if d is None:
            continue
        if all(b.find_entry(d.get("top"), ENTRIES[k]) is None for k in kinds):
            b.close_dialogs()
            return False
        return True
    b.close_dialogs()
    return None


def _sent_key(b: Bot, kind: str) -> str:
    return "%s|%s" % (_name(b), kind)


def _note_sent(b: Bot, report: dict[str, Any], kind: str, text: str | None) -> None:
    kept = load() or report          # another game may have scanned meanwhile: only "sent" is ours to change
    for target in (report, kept):
        sent: dict[str, str] = target.setdefault("sent", {})
        if text is None:
            sent.pop(_sent_key(b, kind), None)
        else:
            sent[_sent_key(b, kind)] = text
    jsonio.save(_path(), kept, indent=1)


def _per_line(b: Bot, kind: str, lines: bool | None, quiet: bool = False) -> bool:
    """Whether this report goes out a line to a place. Only an announcement keeps a line break (a broadcast
    and a system message turn it into a space), so `lines=yes` for those is left unheeded. `lines` None:
    the app setting decides (Tools, Construction scanner). quiet: the others going as one line is no news (an
    announcement is asked too, or it has been said already)."""
    wanted = settings.load_app().get("construction_lines", False) if lines is None else lines
    if not wanted:
        return False
    if kind != "announcement":
        if not quiet:
            b.log(_("construction scanner: only a gang announcement keeps line breaks, so this goes out as one line"))
        return False
    if not town.can_paste(b):
        b.log(_("construction scanner: the game's agent is too old for line breaks, so this goes out as one line; "
                "restart Mist World so it loads the new one"), speak=True)
        return False
    return True


def _outgoing(b: Bot, report: dict[str, Any], kind: str, lines: bool | None, highlands_first: bool | None = None,
              quiet: bool = False) -> list[str]:
    """What goes out, a line to each entry: one entry unless the report is to go a line to a place."""
    line = message(report, highlands_first)
    if line != ALL_FINE and _per_line(b, kind, lines, quiet):
        return message_lines(report, highlands_first)
    return [line]


def scan_and_publish(b: Bot, kind: str, lines: bool | None = None, taken: bool | None = None,
                     need_rights: bool = True, highlands_first: bool | None = None) -> None:
    """A schedule's run: scan, then publish, unless there is nothing new to tell the gang. kind: one
    way of publishing or several ("announcement,broadcast"), each told only when its own line is new.
    A schedule (need_rights) stops at once for a character who can't send any of them: no tour of the
    highlands for nothing. The scanner's own "publish when the scan finishes" (need_rights False, a
    setting of the whole PC) still scans with such a character, and only the publishing is left out."""
    kinds = kinds_of(kind)
    menu = _open_action_menu(b, kinds)
    if not menu:
        if need_rights:
            raise _no_menu() if menu is None else _no_rights()
        scan(b, taken)
        if menu is None:
            b.log(_("construction scanner: scanned; the Action menu didn't open, so nothing was sent"), speak=True)
        else:
            b.log(_("construction scanner: scanned; this character can't publish (it takes a gang elder's rights), "
                    "so nothing was sent"), speak=True)
        return
    b.close_dialogs()
    report = scan(b, taken)
    if nothing_to_tell(report):           # what was sent last stays remembered: nothing is known to be finished
        b.log(nothing_to_tell_line(report), speak=True)
        return
    if message(report, highlands_first) == ALL_FINE:
        for k in kinds:
            _note_sent(b, report, k, None)
        b.log(_("construction scanner: everything is at 100%, nothing published"), speak=True)
        return
    sent: dict[str, str] = report.get("sent") or {}
    same = [k for i, k in enumerate(kinds) if sent.get(_sent_key(b, k)) == "\n".join(
        _outgoing(b, report, k, lines, highlands_first, "announcement" in kinds or i > 0))]
    changed = [k for k in kinds if k not in same]
    if not changed:
        b.log(_("construction scanner: nothing changed since the last report, nothing published"), speak=True)
        return
    publish(b, changed, lines, highlands_first, unchanged=same)


def _send(b: Bot, report: dict[str, Any], kind: str, parts: list[str], state: dict[str, str]) -> None:
    """Type the report into the box of this way of publishing, the Action menu being open, and note in
    state how it went: "unsure" from the first letter typed, so a Stop on the way never reads as unsent."""
    text = "\n".join(parts)
    late_sent = int(state.get("announcement") == "unsure" and kind != "announcement")
    said_from = chores.said_mark(b)
    chat_from = _chat_mark(b)
    b.choose(ENTRIES[kind])
    state[kind] = "unsure"
    if not (town.type_lines(b, parts) if len(parts) > 1 else town.type_text(b, text)):
        state[kind] = "unsent"
        b.a.send("typeesc")
        b.close_dialogs()
        raise Stopped(_("the game didn't take the construction report"), final=True)
    if not _went_out(b, said_from, chat_from, kind, text, late_sent):
        b.log(_("the construction report was typed, but the game didn't confirm it - check before sending it again"),
              speak=True)
        return
    state[kind] = "sent"
    _note_sent(b, report, kind, text)
    gone = _drop_old_reports(b) if kind == "announcement" else 0
    b.log(_("construction report published; {n} older reports of yours removed", n=gone) if gone
          else _("construction report published"), speak=True)


def _summary(b: Bot, state: dict[str, str], unchanged: Sequence[str]) -> None:
    """Which of several ways went out and which didn't, so that nothing is sent twice by mistake."""
    def names(how: str) -> str:
        return ", ".join(_(NAMES[k]) for k, v in state.items() if v == how)
    told: list[str] = []
    if names("sent"):
        told.append(_("sent: {kinds}", kinds=names("sent")))
    if names("unsure"):
        told.append(_("not confirmed, check before sending it again: {kinds}", kinds=names("unsure")))
    if names("unsent"):
        told.append(_("not sent: {kinds}", kinds=names("unsent")))
    if unchanged:
        told.append(_("unchanged, not sent again: {kinds}", kinds=", ".join(_(NAMES[k]) for k in unchanged)))
    b.log(_("construction report: {summary}", summary="; ".join(told)), speak=True)


def publish(b: Bot, kind: str | Sequence[str], lines: bool | None = None, highlands_first: bool | None = None,
            unchanged: Sequence[str] = ()) -> None:
    """Send the kept report as an announcement, a broadcast or a system message, or several of them one
    after the other. A way this character can't use is passed over, and a report the game doesn't take
    ends it there; with several ways, the log says at the end how each went, however it ended."""
    report = load()
    if report is None:
        raise Stopped(_("no construction report yet: scan first"), final=True)
    if not written_by(report, chores.who(b)):
        raise Stopped(_("the kept construction report was read by {who}, not by this character, and may be another "
                        "gang's: scan with this character first", who=report.get("by") or "?"), final=True)
    if nothing_to_tell(report):
        b.log(nothing_to_tell_line(report), speak=True)
        return
    kinds = kinds_of(kind)
    several = len(kinds) + len(unchanged) > 1
    state = {k: "unsent" for k in kinds}
    refused = unopened = False
    try:
        for i, k in enumerate(kinds):
            if i:
                b.sleep(SEND_GAP)
            quiet = i > 0 or "announcement" in kinds or "announcement" in unchanged
            parts = _outgoing(b, report, k, lines, highlands_first, quiet)
            menu = _open_action_menu(b, [k])
            if menu:
                _send(b, report, k, parts, state)
            elif menu is None:
                unopened = True
            else:
                refused = True
    finally:
        if several:
            _summary(b, state, unchanged)
    if refused:
        raise _no_rights()
    if unopened:
        raise _no_menu()
