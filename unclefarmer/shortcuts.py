"""The keyboard shortcuts, which the player can change: every command of the main window's menus, the
two keys that work from anywhere (Pause, Shift+Pause) and a few commands made for keys alone (the
next game, its status, its window).

Each action has its keys (or none) and where they work: EVERYWHERE, even inside the game or another
program (a Windows hotkey, which takes the key away from every other program while Uncle Farmer
runs); IN_GAMES, in Uncle Farmer and in the games only (the accelerator in Uncle Farmer, and a hotkey
held only while one of our games is in front, so the key still reaches every other program - a
player asked for it); or IN_APP, only while an Uncle Farmer window is in front (the menus'
accelerators).

They live in shortcuts.txt beside settings.json, one line an action, as a player asked for it:

    run_start = F5 = inapp
    run_toggle = Pause = global
    game_next = F11 = games

File, Keyboard shortcuts edits the same file. A line that can't be used (an unknown action, a key the
bot doesn't take, two actions on one key) is reported and left out: that action keeps its default,
and the rest of the file still counts. No file: every default, as the bot always had them. The file
is the player's own, never shipped, so an update leaves it alone.

Saving writes into the file as it is: the player's comments and blank lines stay, and so does every
line that can't be used (it is said at every load, until the player corrects or removes it), so a line a
newer version wrote is never lost. Only the action a change was made to gets its line replaced.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from . import applog, jsonio, keepkeys, paths
from .i18n import N_, _, without_mark

EVERYWHERE, IN_GAMES, IN_APP = "global", "games", "inapp"
WHERE = (EVERYWHERE, IN_GAMES, IN_APP)
NONE = "none"                   # the file's word for no key
NAME = "shortcuts.txt"


def file_path() -> str:
    """The shortcuts file, beside settings.json."""
    return os.path.join(os.path.dirname(paths.SETTINGS), NAME)


@dataclass(frozen=True)
class Action:
    id: str            # the file's name for it, and the menu item's key (gui/main.py action_items)
    group: str         # the menu it is in (a msgid, with its & letter)
    label: str         # its menu label (a msgid, with its & letter)
    keys: str = ""     # the default keys ("" none), as canonical() writes them
    where: str = IN_APP
    quiet: bool = False  # does its work without opening a window: may run with a window open


T, C, F, V, R, G, M, H, P = (N_("&Tools"), N_("&Character"), N_("&File"), N_("&View"), N_("&Run"), N_("&Game"),
                             N_("&Messages"), N_("&Help"), N_("Plans"))
ACTIONS: tuple[Action, ...] = (
    # from anywhere, as they always were
    Action("run_toggle", R, N_("Start or stop the bot (in a game window: that game's bot)"), "Pause", EVERYWHERE, True),
    Action("run_speak_front", R, N_("Speak the results of the game in front"), "Shift+Pause", EVERYWHERE, True),
    # the Run menu
    Action("run_start", R, N_("&Start"), "F5", quiet=True),
    # the plans and scripts kept as favorites (the Plans list's menu): no key until the player gives one
    Action("run_favorite1", R, N_("Start favorite &1"), quiet=True),
    Action("run_favorite2", R, N_("Start favorite &2"), quiet=True),
    Action("run_favorite3", R, N_("Start favorite &3"), quiet=True),
    Action("run_stop", R, N_("S&top"), "Shift+F5", quiet=True),
    Action("run_pause", R, N_("&Pause or go on"), "F6", quiet=True),
    Action("run_stop_all", R, N_("Stop &every bot"), "Ctrl+Shift+S", quiet=True),
    Action("run_walk", R, N_("Wa&lk to a dungeon or map"), "Ctrl+W"),
    Action("run_schedules", R, N_("Sche&dules"), "Ctrl+Shift+H"),
    Action("run_autopilot", R, N_("&Autopilot: the whole day"), "Ctrl+Shift+A"),
    Action("run_chain", R, N_("&Character chain"), "Ctrl+Shift+C"),
    Action("run_disabled", R, N_("Disa&bled items")),
    Action("run_results", R, N_("&Results"), "Ctrl+R"),
    Action("run_speak_results", R, N_("Spea&k the results"), "Ctrl+Shift+R", quiet=True),
    # the Game menu
    Action("game_mute", G, N_("&Mute this game"), "Ctrl+M", quiet=True),
    Action("game_unmute", G, N_("&Unmute this game"), "Ctrl+U", quiet=True),
    Action("game_mute_all", G, N_("Mute e&very game"), quiet=True),
    Action("game_unmute_all", G, N_("Unmute every &game"), quiet=True),
    Action("game_next", G, N_("Select the &next game"), "", EVERYWHERE, True),
    Action("game_previous", G, N_("Select the &previous game"), "", EVERYWHERE, True),
    Action("game_status", G, N_("Speak the selected game's st&atus"), "", EVERYWHERE, True),
    Action("game_show", G, N_("Bring the selected game to the &front"), "", EVERYWHERE, True),
    # ends the game's program, after a question (the Games list's Delete asks too; its Shift+Delete does it without):
    # the game's menu and Game (no key by default: a key that works from anywhere would close a game from inside
    # it, so the player picks it)
    Action("game_force_close", G, N_("Force-close th&is game")),
    Action("game_open", G, N_("Open another game &window"), "Ctrl+O", quiet=True),
    # the Tools menu
    Action("tools_gem", T, N_("&Gem Maker"), "Ctrl+G"),
    Action("tools_breaker", T, N_("Gem Brea&ker"), "Ctrl+Shift+B"),
    Action("tools_potions", T, N_("P&otion Maker"), "Ctrl+Shift+O"),
    Action("tools_craftgear", T, N_("Craft e&quipment"), "Ctrl+Shift+Q"),
    Action("tools_enhance", T, N_("&Equipment Enhancer"), "Ctrl+Shift+E"),
    Action("tools_chores", T, N_("&Daily chores"), "Ctrl+Shift+D"),
    Action("tools_gather", T, N_("Gathe&ring"), "Ctrl+Shift+F"),
    Action("tools_dungeon", T, N_("D&ungeons"), "Ctrl+Shift+G"),
    Action("tools_xploss", T, N_("&XP loser"), "Ctrl+Shift+X"),
    Action("tools_market", T, N_("&Market searcher and buyer"), "Ctrl+Shift+K"),
    Action("tools_buycoll", T, N_("Buy co&llection items"), "Ctrl+Shift+L"),
    Action("tools_transfer", T, N_("&Arnebia transfer"), "Ctrl+Shift+T"),
    Action("tools_bounties", T, N_("Hunting bount&ies")),
    Action("tools_construction", T, N_("Construction &scanner")),
    Action("tools_collection", T, N_("Sell the &collection now")),
    Action("tools_shards", T, N_("Sell s&hards now")),
    Action("tools_clean", T, N_("Clean the &bag now")),
    Action("tools_store", T, N_("S&tore items now")),
    Action("tools_restock", T, N_("Restock no&w")),
    Action("tools_prices", T, N_("Update shard &prices")),
    Action("tools_silencer", T, N_("Sou&nd Silencer")),
    Action("tools_keyboard", T, N_("Ke&yboard Manager")),
    # the Character menu
    Action("character_settings", C, N_("&Settings"), "Ctrl+P"),
    Action("character_bag", C, N_("&Bag and supplies"), "Ctrl+B"),
    Action("character_scan", C, N_("S&can now")),
    Action("character_other", C, N_("&Another character")),
    Action("character_export", C, N_("E&xport character settings")),
    Action("character_import", C, N_("&Import character settings")),
    # the Messages menu
    Action("messages_private", M, N_("&Private messages"), "Ctrl+Shift+M"),
    Action("messages_chat", M, N_("C&hat"), "Ctrl+T"),
    Action("messages_reply_last", M, N_("Reply to the &last private message"), "Ctrl+Shift+Y"),
    Action("messages_reset", M, N_("Let everyone get replies &again"), quiet=True),
    # the Plans tab
    Action("plans_new", P, N_("&New plan"), "Ctrl+N"),
    Action("plans_new_script", P, N_("New &script"), "Ctrl+Shift+N"),
    Action("plans_edit", P, N_("&Edit"), "Ctrl+E"),
    Action("plans_duplicate", P, N_("D&uplicate"), "Ctrl+D"),
    # the File, View and Help menus
    Action("file_settings", F, N_("&Settings")),
    Action("file_shortcuts", F, N_("Keyboard s&hortcuts")),
    Action("file_logs", F, N_("Open the &log folder"), quiet=True),
    Action("file_results", F, N_("Open the &results folder"), quiet=True),
    Action("file_exit", F, N_("E&xit")),
    Action("view_bot", V, N_("&Bot"), "Ctrl+1"),
    Action("view_plans", V, N_("&Plans"), "Ctrl+2"),
    Action("view_log", V, N_("&Log"), "Ctrl+3"),
    Action("help_quick", H, N_("&Quick guide"), "F1"),
    Action("help_user_guide", H, N_("&User guide (opens in your browser)"), quiet=True),
    Action("help_shortcuts", H, N_("&Keyboard shortcuts")),
    Action("help_game", H, N_("Ho&w the game works")),
    Action("help_scripting", H, N_("Script &guide")),
    Action("help_commands", H, N_("&Script commands")),
    Action("help_trusted", H, N_("&Commands for trusted players")),
    Action("help_changelog", H, N_("Change&log")),
    Action("help_updates", H, N_("Check &for updates")),
    Action("help_contact", H, N_("Contact the &developer")),
    Action("help_report", H, N_("&Prepare a report for the developers")),
    Action("help_telegram", H, N_("Join the &Telegram group"), quiet=True),
    Action("help_about", H, N_("&About Uncle Farmer")),
)
BY_ID = {a.id: a for a in ACTIONS}

# Keys a shortcut can't take: the ones every window needs (copy, paste, the menu bar, the context
# menu, moving between tabs, closing a window).
RESERVED = {"Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+A", "Ctrl+Z", "Ctrl+Y", "Ctrl+Insert", "Ctrl+Tab", "Ctrl+Shift+Tab",
            "Ctrl+PageUp", "Ctrl+PageDown", "F10", "Shift+F10", "Alt+F4", "Ctrl+F4"}
_NAMED = {"pause": "Pause", "break": "Pause", "space": "Space", "insert": "Insert", "ins": "Insert",
          "delete": "Delete", "del": "Delete", "home": "Home", "end": "End", "pageup": "PageUp", "pgup": "PageUp",
          "pagedown": "PageDown", "pgdn": "PageDown", "up": "Up", "down": "Down", "left": "Left", "right": "Right"}
_MODIFIERS = {"ctrl": "Ctrl", "control": "Ctrl", "alt": "Alt", "shift": "Shift"}
_ORDER = ("Ctrl", "Alt", "Shift")
# Windows' virtual-key codes, for RegisterHotKey
_VK = {"Pause": 0x13, "Space": 0x20, "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24, "Left": 0x25,
       "Up": 0x26, "Right": 0x27, "Down": 0x28, "Insert": 0x2D, "Delete": 0x2E}
MOD_ALT, MOD_CONTROL, MOD_SHIFT = 0x0001, 0x0002, 0x0004
_MOD_BITS = {"Ctrl": MOD_CONTROL, "Alt": MOD_ALT, "Shift": MOD_SHIFT}


class BadKeys(ValueError):
    """Keys the bot can't use, with why, for the player."""


def canonical(text: str) -> str:
    """The keys as the bot writes them ("Ctrl+Shift+R"), from any spelling ("shift + ctrl + r");
    "" for no key ("", "none"). BadKeys says why keys can't be a shortcut."""
    raw = text.strip()
    if not raw or raw.lower() == NONE:
        return ""
    parts = [p.strip() for p in raw.split("+")]
    if any(not p for p in parts):
        raise BadKeys(_("\"{keys}\": write the keys joined by +, for example Ctrl+Shift+R.", keys=raw))
    mods: set[str] = set()
    for p in parts[:-1]:
        m = _MODIFIERS.get(p.lower())
        if m is None:
            raise BadKeys(_("\"{keys}\": {part} isn't Ctrl, Alt or Shift.", keys=raw, part=p))
        mods.add(m)
    key = _key_name(parts[-1], raw)
    out = "+".join([m for m in _ORDER if m in mods] + [key])
    _check(out, mods, key)
    return out


def _key_name(part: str, raw: str) -> str:
    low = part.lower()
    if low in _MODIFIERS:
        raise BadKeys(_("\"{keys}\": a shortcut needs a key besides Ctrl, Alt and Shift.", keys=raw))
    if len(part) == 1 and (part.isascii() and part.isalnum()):
        return part.upper()
    if re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", low):
        return low.upper()
    if low in _NAMED:
        return _NAMED[low]
    raise BadKeys(_("\"{keys}\": the bot doesn't know the key {part}. Use a letter, a digit, F1 to F24, Pause, "
                    "Space, Insert, Delete, Home, End, PageUp, PageDown or an arrow.", keys=raw, part=part))


def _check(keys: str, mods: set[str], key: str) -> None:
    if keys in RESERVED:
        raise BadKeys(_("{keys} is kept for every window (copy, paste, menus, tabs): choose another.", keys=keys))
    plain = len(key) == 1 or key in ("Space", "Insert", "Delete", "Home", "End", "PageUp", "PageDown",
                                     "Up", "Down", "Left", "Right")
    if plain and "Ctrl" not in mods:
        raise BadKeys(_("{keys}: a letter, a digit, Space, an arrow or Insert, Delete, Home, End, PageUp or "
                        "PageDown needs Ctrl, or it would be typed into the bot's own boxes.", keys=keys))
    if plain and "Alt" in mods:
        raise BadKeys(_("{keys}: Ctrl+Alt with a letter is AltGr on many keyboards, which types characters. "
                        "Use Ctrl or Ctrl+Shift.", keys=keys))


def hotkey(keys: str) -> tuple[int, int]:
    """(modifier bits, virtual-key code) of canonical keys, for Windows' RegisterHotKey."""
    *mods, key = keys.split("+")
    bits = 0
    for m in mods:
        bits |= _MOD_BITS[m]
    if len(key) == 1:
        return bits, ord(key)
    if key[0] == "F" and key[1:].isascii() and key[1:].isdigit():
        return bits, 0x6F + int(key[1:])          # F1 = 0x70
    return bits, _VK[key]


@dataclass
class Shortcut:
    keys: str          # canonical, "" for none
    where: str


Table = dict[str, Shortcut]


def defaults() -> Table:
    return {a.id: Shortcut(a.keys, a.where) for a in ACTIONS}


def label(action: Action) -> str:
    """The action as the player reads it, without its & letter: "Run, Start"."""
    return "%s, %s" % (without_mark(_(action.group)), without_mark(_(action.label)))


def where_label(where: str) -> str:
    if where == EVERYWHERE:
        return _("everywhere, even in the game")
    if where == IN_GAMES:
        return _("in Uncle Farmer and in the games only")
    return _("only in Uncle Farmer")


def clashes(table: Table) -> list[tuple[str, str]]:
    """Pairs of actions (in ACTIONS' order) given the same keys. A key from everywhere also works in
    the bot's windows, so any two on one key clash, wherever each works."""
    seen: dict[str, str] = {}
    out: list[tuple[str, str]] = []
    for a in ACTIONS:
        keys = table[a.id].keys
        if not keys:
            continue
        if keys in seen:
            out.append((seen[keys], a.id))
        else:
            seen[keys] = a.id
    return out


def parse(text: str) -> tuple[Table, list[str]]:
    """The table a shortcuts file gives, and what in it couldn't be used (one line each, for the
    player). Every action the file doesn't name keeps its default; a line that can't be used is left
    out; an action named twice takes its last line. Two actions on one key: see _settle."""
    table = defaults()
    problems: list[str] = []
    named: dict[str, int] = {}          # action -> the line that set it
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip().lstrip("\ufeff")
        if not line or line.startswith("#"):
            continue
        name, got = _read_line(n, line)
        if isinstance(got, str):
            problems.append(got)
            continue
        if name in named:
            problems.append(_("shortcuts.txt line {n}: {name} is on line {first} too; this line counts.",
                              n=n, name=name, first=named[name]))
        table[name] = got
        named[name] = n
    problems += _settle(table, set(named))
    return table, problems


def _read_line(n: int, line: str) -> tuple[str, Shortcut | str]:
    """One line of the file (line n, trimmed, not blank and not a comment): the action it names (lower case; what
    comes before its first = when it isn't an action), and what it says - the Shortcut, or why it can't be used
    (the sentence for the player)."""
    parts = [p.strip() for p in line.split("=")]
    name = parts[0].lower()
    if len(parts) != 3:
        return name, _("shortcuts.txt line {n}: write action = keys = where, for example run_start = F5 = inapp.", n=n)
    keys, where = parts[1], parts[2].lower()
    if name not in BY_ID:
        return name, _("shortcuts.txt line {n}: there is no action called {name}.", n=n, name=parts[0])
    if where not in WHERE:
        return name, _("shortcuts.txt line {n}: {where} isn't global, games or inapp.", n=n, where=parts[2])
    try:
        return name, Shortcut(canonical(keys), where)
    except BadKeys as e:
        return name, _("shortcuts.txt line {n}: {why}", n=n, why=e)


def _settle(table: Table, named: set[str]) -> list[str]:
    """No two actions left on one key, one clash at a time until none is left: a key the file gave
    wins over a default (the default's action has no key then); two the file gave, the first in the
    menus' order keeps it and the other goes back to its own default, which may clash in turn."""
    problems: list[str] = []
    while True:
        pairs = clashes(table)
        if not pairs:
            return problems
        first, second = pairs[0]
        if first in named and second in named:
            keys = table[second].keys
            table[second] = Shortcut(BY_ID[second].keys, table[second].where)
            named.discard(second)                   # it holds its default now
            problems.append(_("{keys} is given to both {one} and {other}: {other} keeps its own key.",
                              keys=keys, one=label(BY_ID[first]), other=label(BY_ID[second])))
        else:
            keep, drop = (first, second) if first in named or second not in named else (second, first)
            problems.append(_("{action} has no key now: {keys} is {other}'s.", action=label(BY_ID[drop]),
                              keys=table[drop].keys, other=label(BY_ID[keep])))
            table[drop] = Shortcut("", table[drop].where)


def render(table: Table) -> str:
    """The shortcuts file for this table: every action, under its menu's name, with what it does."""
    lines = ["# " + _("Uncle Farmer's keyboard shortcuts. One line an action: action = keys = where."),
             "# " + _("keys: for example F5, Ctrl+Shift+R or Shift+Pause; none for no key."),
             "# " + _("where: global works everywhere, even inside the game (the key no longer reaches the game or "
                      "any other program while Uncle Farmer runs); inapp only in Uncle Farmer's windows."),
             "# " + _("games works in Uncle Farmer's windows and in the games' windows, and nowhere else: in any "
                      "other program the key does what it always did."),
             "# " + _("A line that can't be used is said when Uncle Farmer starts, and that action keeps its default."),
             ""]
    group = ""
    for a in ACTIONS:
        if a.group != group:
            group = a.group
            lines.append("# --- " + _(group).replace("&", ""))
        s = table[a.id]
        lines.append("# " + _(a.label).replace("&", ""))
        lines.append("%s = %s = %s" % (a.id, s.keys or NONE, s.where))
    return "\n".join(lines) + "\n"


def _line_for(action: Action, table: Table) -> str:
    s = table[action.id]
    return "%s = %s = %s" % (action.id, s.keys or NONE, s.where)


def render_over(table: Table, text: str) -> str:
    """The shortcuts file `text` with `table` written into it, and nothing else changed: the player's comments,
    blank lines, the order and the spelling of every line (RUN_START=f7=InApp) stay, and so does every line
    this version can't use (an action a newer version has, text of the player's own, a key the bot doesn't
    take) - such a line is still said at the next load, as it was. A line is replaced only for an action whose
    keys or place in `table` are not what the file gives it when loaded: with its canonical text, and, when the
    line wasn't used as written (it couldn't be, or two actions were on its key), the old text kept above it as
    a comment. A line of an action this version has that is followed, further down, by a line of the same action
    that counts (a duplicate, a mistake corrected below) is made a comment as it stands: an action named twice
    takes its last line, in any version, so nothing is lost, and it is no longer said at every start. A line of such
    an action that comes after the one that counts, or that is the only one, stays: it may be one a newer version
    reads. The actions the file doesn't name are added at the end, under their menus' names, as render()
    writes them. A file with nothing in it (or only blanks) is render()'s."""
    if not text.replace("\ufeff", "").strip():
        return render(table)
    lines = text.splitlines()
    loaded = parse(text)[0]
    lines_of: dict[str, list[int]] = {}         # action -> the lines naming it
    own: dict[str, tuple[int, Shortcut]] = {}   # action -> its last line that can be used, and what it says by itself
    for i, line in enumerate(lines):
        body = line.strip().lstrip("\ufeff")
        if not body or body.startswith("#"):
            continue
        name, got = _read_line(i + 1, body)
        if name not in BY_ID:
            continue
        lines_of.setdefault(name, []).append(i)
        if not isinstance(got, str):
            own[name] = (i, got)
    replace: dict[int, list[str]] = {}
    for name, at in lines_of.items():
        by_itself = own[name][1] if name in own else None
        for i in at:
            if name in own and i < own[name][0]:       # (an action named again below, by a line that counts: no version
                replace[i] = ["# " + lines[i].strip().lstrip("\ufeff")]     # reads this one, and it keeps being said)
        if table[name] == loaded[name] and (by_itself is None or by_itself == table[name]):
            continue                            # as the file gives it: the line stays as the player wrote it
        target = own[name][0] if name in own else at[-1]
        old = lines[target].strip().lstrip("\ufeff")
        replace[target] = ([] if by_itself is not None and by_itself == loaded[name] else ["# " + old]) \
            + [_line_for(BY_ID[name], table)]
    out: list[str] = []
    for i, line in enumerate(lines):
        out += replace.get(i, [line])
    missing = [a for a in ACTIONS if a.id not in lines_of]
    if missing and out and out[-1].strip():
        out.append("")
    group = ""
    for a in missing:
        if a.group != group:
            group = a.group
            out.append("# --- " + _(group).replace("&", ""))
        out.append("# " + _(a.label).replace("&", ""))
        out.append(_line_for(a, table))
    return "\n".join(out) + "\n"


def load(path: str | None = None) -> tuple[Table, list[str]]:
    """The player's shortcuts and what in their file couldn't be used; every default without a file.
    A file that can't be read is said, and the defaults are used."""
    path = path or file_path()
    try:
        text = jsonio.read_text(path, "utf-8-sig")     # (waits out a file another program holds for a moment)
    except FileNotFoundError:
        return defaults(), []
    except (OSError, UnicodeDecodeError) as e:
        return defaults(), [_("shortcuts.txt couldn't be read ({err}): the default shortcuts are used.", err=e)]
    return parse(text)


def save(table: Table, path: str | None = None) -> None:
    """Write the table (atomically), into the file as it is now when there is one (render_over: the
    player's comments, blank lines and the lines this version can't use stay). A file that isn't text
    (UTF-8) is copied aside as .corrupt and written again; one that can't be read just now is written
    again from the table, and the log says so. OSError when it can't be written."""
    target = path or file_path()
    with jsonio.lock_for(target):
        text: str | None = None
        try:
            text = keepkeys.patiently(lambda: jsonio.read_text(target, "utf-8-sig"))     # (a file in use is waited for)
        except FileNotFoundError:
            pass
        except UnicodeDecodeError:
            keepkeys.aside(target)
        except OSError as e:
            applog.write("%s can't be read to keep what is in it (%s): it is written from the table" % (target, e),
                         "WARNING")
        jsonio.save_text(target, render(table) if text is None else render_over(table, text), newline="\r\n")
