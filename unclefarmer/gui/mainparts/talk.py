"""Host of the private messages (messages.py) and the game chat (chat.py, memory only)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar, TypeVarTuple

import wx

from ... import applog, chat, chat_filters, messages, settings, speech, tones, trust
from ...errors import carry_on
from ...i18n import _
from ..chat import ChatFrame, line_text
from ..common import error, save_file
from ...engine import pfollow
from ...engine.botparts.parts import Sighting, Where
from ...engine.runner import Run
from .base import FrameParts, foreground_pid, saved_item
from .runs import wait_login_wait, window_wait

T = TypeVar("T")
Ts = TypeVarTuple("Ts")


def _follow_saved(frame: Any) -> dict[int, settings.SavedProfile]:
    """Each game's character settings as the follow key last read them (follow_keys_for)."""
    saved: dict[int, settings.SavedProfile] | None = getattr(frame, "follow_saved", None)
    if saved is None:
        saved = {}
        frame.follow_saved = saved
    return saved


class TalkMixin(FrameParts):
    # ------------------------------------------------------------ private messages (messages.py)
    def game_in_front(self, pid: int | None) -> bool:
        """That game's own window is the one in front: the player is in the game, reading and
        hearing it there - our reports and tones would only talk over it."""
        return pid is not None and foreground_pid() == pid

    def run_for(self, pid: int) -> Run | None:
        return self.runs.get(pid)

    def farm_start_for(self, pid: int) -> Where | None:
        """(map, x, y) where this game's last farming run started, or None: where `home` goes."""
        starts: dict[int, Where] = getattr(self, "farm_starts", {})
        return starts.get(pid)

    def locate(self, name: str) -> Where | None:
        """(map id, x, y) of a character one of our games is playing, read from that game; None
        when no game here plays them. Lets `come` and `follow` find our own characters anywhere."""
        want = (name or "").strip().lower()
        for pid, m in list(self.messengers.items()):
            link = m.link
            if link is None or settings.profile_name(self.character(pid)).strip().lower() != want:
                continue
            try:
                s = link.json("mem")
                if s.get("ok"):
                    return s["map"]["id"], s["self"]["x"], s["self"]["y"]
            except Exception as e:
                carry_on(e, "locating a character")
                applog.write("locating %s: %r" % (want, e), "WARNING")
                return None
        return None

    SEEN_FOR = 600.0     # seconds a sighting of a player stays worth walking to

    def last_seen(self, name: str) -> Sighting | None:
        """(map id, x, y, seconds ago) where any of our games last saw this trusted player, or
        None. For a player we don't play here, who has walked out of view."""
        want = (name or "").strip().lower()
        best: Sighting | None = None
        for m in list(self.messengers.values()):
            hit = m.sightings.get(want)
            if hit and (best is None or hit[3] > best[3]):
                best = hit
        if best is None or self.clock.time() - best[3] > self.SEEN_FOR:
            return None
        return best[0], best[1], best[2], self.clock.time() - best[3]

    def character(self, pid: int) -> str | None:
        return next((g[1] for g in self.games if g[0] == pid), None)

    def account_wait_for(self, pid: int, profile: str, asking: object = None) -> tuple[str] | None:
        """Why a `wait` that is over mustn't log *profile* back in to game *pid* yet: its account is in use
        on its server, as a schedule looks at it, or by another character in that very game, or something
        else has the window (window_wait; another character in it is seen by the wait itself). "" when it
        may (a tuple, so that the messenger can tell an answer from none); None while the game can't say
        who is in it. asking: the wait's bot, a run's or the one with no run."""
        self.refresh_games()
        answered, there = self.game_character(pid)
        if not answered:
            return None
        why = window = ""
        if not settings.is_profile_of(there, profile):
            why = wait_login_wait(self, pid, there, profile)
            if not why:
                why = window = window_wait(self, pid, asking)
        bot: Any = asking if asking is not None else self.waiting_bot(pid)
        if bot is not None:
            # noted here, on the window's thread: of two waits over at once, the second sees the first held
            bot.__dict__.update(account_held=why or None, window_held=bool(window))
        return (why,)

    def call(self, fn: Callable[[*Ts], T], *args: *Ts) -> T | str | None:
        """Run fn on the window's thread (a messenger asks from its own) and return its result: what
        went wrong if it raised, None if the window didn't get to it within 15 s - and then it is
        never done: a call the caller has given up on must not happen behind its back later."""
        if threading.current_thread() is threading.main_thread():
            return fn(*args)
        box: list[T | str] = []
        done = threading.Event()
        gate = threading.Lock()
        state = {"started": False, "given_up": False}

        def go() -> None:
            with gate:
                if state["given_up"]:
                    done.set()
                    return
                state["started"] = True
            try:
                box.append(fn(*args))
            except Exception as e:
                carry_on(e, "calling the window thread")
                box.append(messages.why_it_failed(e))
            finally:
                done.set()
        wx.CallAfter(go)
        if not self.clock.wait(done, 15):
            with gate:
                if not state["started"]:
                    state["given_up"] = True
                    return None
            self.clock.wait(done, 15)         # it began in time: its end is waited for
        return box[0] if box else None

    def start_bot(self, pid: int, plan: str | None) -> str | None:
        """'start [plan]' from a trusted player: that plan, or what the character ran last."""
        if plan:
            want = plan.lower()
            found = [it for it in self.items if it[1].lower() == want] or \
                    [it for it in self.items if want in it[1].lower()]
            if not found:
                return _("No plan called {name}.", name=plan)
            if len(found) > 1 and found[0][1].lower() != want:
                # a word that is part of several names: the first of the list is not a good guess
                return _("Several plans fit {name}: {names}. Send the whole name.", name=plan,
                         names=", ".join(it[1] for it in found[:5]))
            item = found[0]
        else:
            last = settings.last_run_of(self.s, self.character(pid))
            if not last or saved_item(last) not in self.items:
                return _("Which plan? Send: start <plan name>")
            item = saved_item(last)
        return self.start(pid, item, remote=True)

    def stop_bot(self, pid: int) -> None:
        self.stop(pid)

    def log(self, line: str, speak: bool = False, who: str | None = None, private: bool = False) -> None:
        wx.CallAfter(self._note, line, speak, who, private)

    def _note(self, line: str, speak: bool, who: str | None, private: bool = False) -> None:
        """A line for the window's log (and speech). private: someone's own words, shown and spoken
        but never written to the log file."""
        if self.destroyed:
            return
        stamp = time.strftime("%H:%M:%S")
        name = settings.profile_name(who)
        text = "%s  %s: %s" % (stamp, name, line) if name and self.tagged() else "%s  %s" % (stamp, line)
        if not private:
            path = (applog.existing_character(settings.profile_server(who), settings.profile_id(who), name)
                    if who and name else None)
            if path is not None:
                applog.character(path, line, who=name)
            else:
                applog.write("%s  %s: %s" % (stamp, name, line) if name else text)
        self._append(text, speak)

    def keep_messengers(self) -> None:
        """One messenger per game with the agent, started and ended with the game list."""
        live = {g[0] for g in self.games}
        for pid, m in list(self.messengers.items()):
            if pid not in live or (not m.is_alive() and not m.unsupported):
                m.stop()
                del self.messengers[pid]
        for pid in live:
            if pid not in self.messengers:
                m = messages.Messenger(pid, self, clock=self.clock)
                self.messengers[pid] = m
                m.start()

    def keep_follow_keys(self) -> None:
        """One keeper of the follow key per game with the agent (engine/pfollow.py)."""
        live = {g[0] for g in self.games}
        for pid, keeper in list(self.follow_keys.items()):
            if pid not in live or (not keeper.is_alive() and not keeper.unsupported):
                keeper.stop()
                del self.follow_keys[pid]
        for pid in live:
            if pid not in self.follow_keys:
                keeper = pfollow.Keeper(pid, self, clock=self.clock)
                keeper.wanted = self.follow_keys_for(pid)
                self.follow_keys[pid] = keeper
                keeper.start()
            else:
                self.follow_keys[pid].wanted = self.follow_keys_for(pid)

    def follow_keys_for(self, pid: int) -> dict[str, Any]:
        """What walks this game's follow key, {} while the key is the game's: no character, or one that
        didn't tick the box. (A bot running there gets the key given back by the keeper itself.) While the
        character's file can't be read, as it was at the last look: the defaults, box unticked, would
        drop a walk under way without a word."""
        who = self.character(pid)
        if not who:
            return {}
        saved = _follow_saved(self)
        try:
            p = saved.setdefault(pid, settings.SavedProfile()).read(who)
        except (OSError, ValueError) as e:
            carry_on(e, "reading the follow key setting")
            return {}
        if not p or not p.get("follow_arrows"):
            return {}
        return {"move_keys": dict(p["move_keys"]), "diagonal": bool(p.get("walk_diagonal", True))}

    # ------------------------------------------------------------ chat (chat.py: memory only)
    def keep_chats(self) -> None:
        """One chat feed per game, started and ended with the game list."""
        live = {g[0] for g in self.games}
        for pid, f in list(self.chats.items()):
            if pid not in live or (not f.is_alive() and not f.unsupported):
                f.stop()
                del self.chats[pid]
        for pid in live:
            if pid not in self.chats:
                f = chat.Feed(pid, lambda feed, line: wx.CallAfter(self.chat_line, feed.pid, line),
                              lambda feed: wx.CallAfter(self.chat_names, feed.pid))
                self.chats[pid] = f
                f.start()

    def chat_line(self, pid: int, line: chat.Line) -> None:
        """A new chat line: into that game's Chat window if open; a private message to us plays its
        tone (trusted players' and everyone else's can differ); a channel line is read out when the
        player wants that channel read and the moment fits (by default only while the Chat window
        is open). With more than one game, it starts with the name of the character whose game got
        it, as log lines do: a team or gang line comes to each of our games in it, and is read for
        each. Never into the log: chat is not kept."""
        w = self.chat_windows.get(pid)
        if w:
            w.add(line)
        me = settings.profile_name(self.character(pid))
        mine = line.get("mine") or (line["name"] or "").lower() == me.lower()
        if mine or self.game_in_front(pid):
            return              # the player is in that game's window: no tones, nothing read out
        if line["channel"] == chat.PRIVATE:
            server = settings.profile_server(self.character(pid) or "")
            trusted = trust.from_settings(self.s, server).has(line["name"], line.get("peer_id"))
            tones.play(self.s.get("chat_tone_trusted", "chime") if trusted else self.s.get("chat_tone_others", "ding"))
            return              # read out (or not) by the private messages settings, as before
        when = self.s.get("chat_read", "open")
        if when == "never" or (when == "open" and not w):
            return
        if line["channel"] in self.s.get("chat_speak", chat.SPEAK_DEFAULT):
            words = line_text(line)                 # no time: who and what is what matters
            if self.tagged():
                words = "%s: %s" % (me or _("game {pid}", pid=pid), words)
            speech.speak(words)

    def chat_names(self, pid: int) -> None:
        w = self.chat_windows.get(pid)
        if w:
            w.names_learnt()

    def open_chat(self, pid: int | None = None) -> None:
        """The Chat window of game pid, or of the selected game."""
        if pid is None:
            pid = self.selected_pid()
        if pid is None:
            error(self, _("No game found. Start Mist World first."))
            return
        w = self.chat_windows.get(pid)
        if w is None:
            key = self.character(pid)
            w = ChatFrame(self, pid, settings.profile_display(key) if key else None)
            self.chat_windows[pid] = w
        if w.IsIconized():
            w.Iconize(False)
        w.Show()
        w.Raise()

    def last_private(self) -> tuple[int, chat.Line] | None:
        """(game, line) of the latest private message any of our games received, or None. Not what we
        sent, not what the chat filters hide (the conversation would not show it), and only from games
        still running."""
        rules = chat_filters.load(self.s)
        live = {g[0] for g in self.games}
        found: tuple[int, chat.Line] | None = None
        for pid, feed in list(self.chats.items()):
            if pid not in live:
                continue
            for line in reversed(feed.buffer(chat.PRIVATE)):
                if not line.get("mine") and not chat_filters.matching(rules, line["text"]):
                    if found is None or line["when"] > found[1]["when"]:
                        found = pid, line
                    break
        return found

    def reply_last(self) -> None:
        """Messages, Reply to the last private message: that game's Chat window, on the conversation with
        the player who wrote, ready to type into. What was already typed there stays."""
        found = self.last_private()
        if found is None:
            self.say(_("No private message yet."))
            return
        pid, line = found
        self.open_chat(pid)
        # (the conversation's key is made now: the server may have been learnt since the line came)
        self.chat_windows[pid].open_conversation(chat.Feed.peer_key(line))

    def edit_messages(self) -> None:
        from ..messages import MessagesDialog
        # new trusted names get the selected character's server (trust.with_server)
        with MessagesDialog(self, self.s, settings.profile_server(self.selected_profile() or "")) as d:
            if d.ShowModal() == wx.ID_OK:
                save_file(self, settings.save_app, self.s)

    def forget_answered(self) -> None:
        for m in self.messengers.values():
            m.book.forget()
        self.say(_("Everyone can get replies again."))
