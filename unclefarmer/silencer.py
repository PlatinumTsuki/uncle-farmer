"""The app-wide named sound list, stored with the existing application settings.

Saving stores the user's choice before applying it to the selected game. A failed agent
request never discards saved choices, and never claims that live muting succeeded.

A game has ONE mute list, and a script's `sound_mute` replaces it. So that the game is never left half
muted, a script that muted takes the list (HELD) and keeps it until that script ends; its end puts the
saved list back (give_back), after a Stop and a lost connection too. A script used as a Before or After
farming step is a script like any other: it gives the list back when it ends, not when the run does. While
a script holds a game, the Save of the Silencer keeps the list and applies it at that end, and the
automatic restore leaves the game alone.
A put back that could not be done leaves the game STALE, and the restore tries again. All of this is in
memory only, by the game's process number: nothing of it is written to a file.
"""

from __future__ import annotations

import contextlib
import gzip
from collections.abc import Callable, Generator
from pathlib import Path
import threading
from typing import TypedDict
import unicodedata
import zlib

from . import applog, gameinstall, jsonio, settings, sounds
from .errors import carry_on
from .i18n import _
from .link import AgentError, AgentLink, JsonLink

KEY = "sound_silencer"
_save_lock = threading.RLock()

HELD = "held"           # a script's sound_mute is in force: the script is master of this game's mute list
STALE = "stale"         # the script is over but the saved list is not back yet: the restore tries again
FRESH_TIMEOUT = 2.0     # seconds a new connection to a game waits, to put the list back when the script's link is gone
_state_lock = threading.Lock()
_state: dict[int | None, str] = {}                      # game process number -> HELD or STALE (no entry: nothing to do)
_turns: dict[int | None, threading.Lock] = {}           # one lock for each game number seen: a few at most


class SoundRow(TypedDict):
    id: int
    name: str
    muted: bool


def validate(rows: object) -> list[SoundRow]:
    if not jsonio.is_array(rows) or len(rows) > 99999:
        raise ValueError(_("The sound list must be a list of sound entries."))
    result: list[SoundRow] = []
    seen: set[int] = set()
    for row in rows:
        if not jsonio.is_object(row):
            raise ValueError(_("Each sound needs an ID, a name, and a mute setting."))
        sound_id, name, muted = row.get("id"), row.get("name"), row.get("muted")
        if type(sound_id) is not int or not 1 <= sound_id <= 99999:
            raise ValueError(_("Sound IDs must be whole numbers between 1 and 99999."))
        if sound_id in seen:
            raise ValueError(_("Sound ID {id} is already in the list.", id=sound_id))
        if not isinstance(name, str) or len(name.strip()) > 100 or any(unicodedata.category(c).startswith("C") for c in name):
            raise ValueError(_("Sound names must be at most 100 characters without control characters."))
        if type(muted) is not bool:
            raise ValueError(_("A sound's mute setting must be on or off."))
        seen.add(sound_id)
        result.append(SoundRow(id=sound_id, name=name.strip(), muted=muted))
    return result


def load(strict: bool = False) -> list[SoundRow]:
    """The saved list. An unreadable settings file or an invalid list gives an empty one, and a line in
    the log - unless strict: then the OSError or ValueError is raised, for whoever acts on the list
    (the game would be unmuted by an empty one, and a save would put it over the real one)."""
    try:
        return validate(settings.load_app_strict().get(KEY, []))
    except (OSError, ValueError) as error:
        if strict:
            raise
        applog.write(_("Could not read the saved sound list: {error}", error=error), "WARNING")
        return []


def mute_text(rows: object) -> str:
    muted = [str(row["id"]) for row in validate(rows) if row["muted"]]
    return sounds.IdSet.parse(",".join(muted) if muted else "off").text


def _apply(link: JsonLink, text: str) -> None:
    status = sounds.mute(link, text)
    # Nothing muted needs no hook: from agent 68 the game's sound dispatcher is only hooked once
    # something is muted or watched, so "off" leaves a game that never used the silencer untouched.
    if not status["hooked"] and text != "off":
        raise AgentError(_("Sound observer is unavailable: {reason}", reason=status["reason"]))


def save(rows: object, link: JsonLink, pid: int | None = None) -> bool:
    """Save the list and apply it to the game (pid, when the caller knows it). True: it is in the game.
    False: a script holds this game's mute list - the rules are saved, and go in when the script ends."""
    normalized = validate(rows)
    with _save_lock:
        # only the sound list, onto settings.json as it is now: a whole copy read here and saved
        # after put back what the window or the scheduler had saved meanwhile (daily_stop_at)
        settings.update_app({KEY: normalized})
        with game_turn(pid):
            if script_holds(pid):
                return False
            try:
                _apply(link, mute_text(normalized))
            except (AgentError, OSError, ValueError) as error:
                raise AgentError(_("Sound settings were saved, but active muting could not be confirmed: {error}",
                                   error=error)) from error
            settled(pid)
    return True


def apply_saved(link: JsonLink) -> None:
    """Apply the named list on game discovery/restart; the caller decides when to retry. A list that
    can't be read now is raised (OSError, ValueError), never applied as an empty one."""
    _apply(link, mute_text(load(strict=True)))


# ---------------------------------------------------------------- a script and the game's one mute list
@contextlib.contextmanager
def game_turn(pid: int | None, wait: bool = True) -> Generator[bool]:
    """One at a time, for each game, for whatever changes its mute list (a script's sound_mute, the
    Silencer's Save, the automatic restore, the put back): none can slip in between another one's look at
    the state and its send. Yields False, without waiting, when wait is off and the turn is taken."""
    with _state_lock:
        turn = _turns.setdefault(pid, threading.Lock())
    if not turn.acquire(blocking=wait):
        yield False
        return
    try:
        yield True
    finally:
        turn.release()


def _set_state(pid: int | None, state: str | None) -> None:
    with _state_lock:
        if state is None:
            _state.pop(pid, None)
        else:
            _state[pid] = state


def script_takes(pid: int | None) -> None:
    """A script is about to set the game's mute list (called inside game_turn, before the send, so that
    a send that fails half way is put back too)."""
    _set_state(pid, HELD)


def script_holds(pid: int | None) -> bool:
    with _state_lock:
        return _state.get(pid) == HELD


def needs_putting_back(pid: int | None) -> bool:
    with _state_lock:
        return _state.get(pid) == STALE


def settled(pid: int | None) -> None:
    """The saved list is in the game: nothing is left to put back."""
    _set_state(pid, None)


def stale_games() -> list[int]:
    with _state_lock:
        return [pid for pid, state in _state.items() if state == STALE and pid is not None]


def put_back(link: JsonLink, quick: bool = False) -> bool:
    """A script that muted is over: the saved list goes back into its game (nothing saved, or nothing muted
    in it, gives "off": the sounds the script muted play again). True: it is back. False: the game is gone,
    and its list with it. AgentError, OSError or ValueError when it could not be done: the game is STALE
    then, for the restore to try again; whatever happens, the script no longer holds the game.

    A saved list that can't be read now is never taken for an empty one (the same rule as every other
    reader of it): the game is left as it is, and STALE. quick (Stop, the app closing: the app waits a
    few seconds for the run) tries a new connection first, since the run's own may be the one that hangs."""
    pid = getattr(link, "pid", None)
    with game_turn(pid):
        state: str | None = STALE
        try:
            text = mute_text(load(strict=True))
            back = _put_text(link, pid, text, quick)
            state = None
            return back
        finally:
            _set_state(pid, state)


def _put_text(link: JsonLink, pid: int | None, text: str, quick: bool) -> bool:
    """text into the game by the run's link and, when that connection itself failed, by a new one (the
    game may be fine while the bot's link to it is not); a quick put back goes the other way round."""
    ways: list[tuple[bool, Callable[[], contextlib.AbstractContextManager[JsonLink]]]] = [
        (False, lambda: contextlib.nullcontext(link))]
    if pid is not None:
        ways.append((True, lambda: AgentLink(pid=pid, timeout=FRESH_TIMEOUT)))
        if quick:
            ways.reverse()
    failure: Exception | None = None
    for is_new, open_link in ways:
        failure = _on_link(open_link, text)
        if failure is None:
            return True
        if is_new and str(failure) == "no_game":
            return False                    # no such game now: it closed, and its list with it
    assert failure is not None
    raise failure


def _on_link(open_link: Callable[[], contextlib.AbstractContextManager[JsonLink]], text: str) -> Exception | None:
    """text sent over this link. The error when the connection itself failed (none could be made, it was
    closed, it timed out): another one may do. Any other error is raised: the game answered, and a second
    connection would hear the same."""
    link: JsonLink | None = None
    try:
        with open_link() as link:
            _apply(link, text)
        return None
    except (AgentError, OSError) as error:
        if link is None or isinstance(error, OSError) or getattr(link, "broken", None):
            return error
        raise


def give_back(link: JsonLink, log: Callable[[str], None], quick: bool = False) -> None:
    """The end of a script that took the game's mute list (does nothing for one that did not): the saved
    list back, said in the log, and a failure said too - never raised, since this runs where a script
    ends and must not hide how it ended. Afterwards no script holds the game, whatever happened."""
    pid = getattr(link, "pid", None)
    if not script_holds(pid):
        return
    try:
        if put_back(link, quick):
            log(_("the Sound Silencer's list is back in the game"))
    except Exception as error:      # (a bug too: the game must not stay held)
        log(_("the Sound Silencer's list wasn't put back: {err}", err=error))
        if not isinstance(error, (AgentError, OSError, ValueError)):
            carry_on(error, "putting the Sound Silencer's list back")
    finally:
        if script_holds(pid):
            _set_state(pid, STALE)


def known_ids(pid: int | None) -> set[int]:
    """Use the same sound index/asset rules as the Java observer, scoped to this game copy."""
    app = settings.load_app()
    folder = gameinstall.folder_of(pid, str(app.get("game_folder") or ""))
    if not folder:
        return set()
    game = Path(folder)
    ids: set[int] = set()
    try:
        index = game / "sound-index.csv.gz"
        if index.is_file():
            with gzip.open(index, "rt", encoding="utf-8") as stream:
                for line in stream:
                    _add_known(ids, line.split(",", 1)[0].strip())
        else:
            for asset in (game / "sound").iterdir():
                if asset.is_file() and asset.suffix:
                    _add_known(ids, asset.stem)
    except (OSError, UnicodeError, EOFError, zlib.error) as error:      # (zlib.error: a damaged index)
        applog.write(_("Could not read known sound IDs: {error}", error=error), "WARNING")
        return set()
    return ids


def _add_known(ids: set[int], text: str) -> None:
    try:
        sound_id = int(text)
        if 1 <= sound_id <= 99999:
            ids.add(sound_id)
    except ValueError:
        pass
