"""The games' own speech, as the player set it (settings.game_speech_mode): each character's own
choice (Character settings, Overview) or the app's (File, Settings, Speech and language).

- "always": each game is silenced once, when it comes up (Ctrl+U still lets it talk); when its mode
  becomes another one, it talks again (a run still going keeps it quiet, as "while a bot runs" does).
  A game that didn't take the command (it didn't answer, or its sound isn't loaded yet) is asked again
  at the next look, and so is one that was to talk again;
- "front": a game talks only while its window is in front. Players with several games open asked
  for it: switching to a game lets it talk, switching away silences it. Only a change of the window
  in front is acted on, so Ctrl+M or Ctrl+U holds until the next switch;
- "running" and "never": the runs see to it (engine/runner.py), as before.

Apart from these, the app's "the game speaks without cutting off NVDA" (File, Settings, Speech and
language) tells every game's agent whether its lines may still cancel the screen reader
(keep_speech_cut); a game muted says nothing and cancels nothing either way.

A game this window silenced for "front" talks again when it leaves that mode and when Uncle Farmer
closes; one silenced for "always" talks again when it leaves that mode. A game found silent the
first time this window looks at it (a bot run or an earlier window that stopped without giving the
speech back: a crash, a forced close) talks again, unless its mode wants it quiet ("always", "front")
or the player muted it by hand since. The window in front is looked
at four times a second (a Windows call, nothing else); each game's mode is read again every few
seconds, its profile only when the file changed.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

import wx

from ... import settings
from ...i18n import _
from ...link import AgentError, AgentLink
from .base import FrameParts, foreground_pid, tell_done, tell_failed

AGENT_SPEECH_CUT = 93       # `speech cut on|off` (StateServer.VERSION); an older agent answers only the speech state
FOLLOW_EVERY = 250          # ms between looks at the window in front
FRONT = "front"
GIVE_UP_FOR = 60.0        # seconds a game that never answered is left alone before it is asked again


class GameSpeechMixin(FrameParts):
    speech_modes: dict[int, str]              # pid -> its game's mode (refreshed with the game list)
    speech_profiles: dict[str, tuple[float, str]]   # profile -> (its file's time, its own choice)
    front_said: dict[int, str]                # pid -> "on"/"off", what follow_front last told it
    always_muted: set[int]                    # games this window silenced for "always" (and the player didn't touch since)
    speech_pause: dict[int, float]            # pid -> when a game that never answered is asked again
    speech_owed: set[int]                     # games to tell "on" that didn't take it yet (asked again at each look)
    cut_told: dict[int, bool]                 # pid -> what keep_speech_cut last told it (no entry: cutting, as games start)
    front_busy: set[int]
    speech_checked: set[int]                  # games already looked at once for a speech left off by an earlier window
    speech_checking: set[int]                 # games a worker is looking at just now
    focus_timer: wx.Timer

    def start_following_front(self) -> None:
        self.speech_state()
        self.focus_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.follow_front(), self.focus_timer)
        self.focus_timer.Start(FOLLOW_EVERY)

    def speech_state(self) -> None:
        """This part's own state, made the first time it is needed (a stand-in window has none)."""
        if getattr(self, "speech_modes", None) is None:
            self.speech_modes, self.speech_profiles, self.front_said, self.front_busy = {}, {}, {}, set()
        if getattr(self, "always_muted", None) is None:
            self.always_muted = set()
        if getattr(self, "speech_owed", None) is None:
            self.speech_owed = set()
        if getattr(self, "speech_pause", None) is None:
            self.speech_pause = {}
        if getattr(self, "speech_checked", None) is None:
            self.speech_checked, self.speech_checking = set(), set()
        if getattr(self, "cut_told", None) is None:
            self.cut_told = {}

    def forget_games(self, alive: set[int]) -> None:
        """What this window noted about games that are gone (their process ids come round again: a new
        game with the id of a closed one was taken for the old one, and never silenced or set)."""
        for name in ("silenced", "always_muted", "speech_owed", "speech_checked"):
            noted: set[int] | None = getattr(self, name, None)
            if noted is not None:
                noted.intersection_update(alive)
        for name in ("voice_fixed", "keys_allowed", "cut_told"):
            kept: dict[int, bool] | None = getattr(self, name, None)
            if kept is not None:
                for pid in [p for p in kept if p not in alive]:
                    kept.pop(pid, None)
        paused: dict[int, float] | None = getattr(self, "speech_pause", None)
        if paused is not None:
            for pid in [p for p in paused if p not in alive]:
                paused.pop(pid, None)
        failures: dict[tuple[str, int], int] | None = self.__dict__.get("tell_failures")
        if failures is not None:            # a new game with the number of a closed one starts with a clean count
            for key in [k for k in failures if k[1] not in alive]:
                failures.pop(key, None)

    def speech_paused(self, pid: int) -> bool:
        """A game that never answered is left alone for GIVE_UP_FOR seconds, then asked again."""
        until = self.speech_pause.get(pid)
        if until is None:
            return False
        if time.monotonic() >= until:
            self.speech_pause.pop(pid, None)
            return False
        return True

    def speech_mode_of(self, profile: str | None) -> str:
        """The game speech mode for this character (the app's when no character is logged in)."""
        if not profile:
            return settings.game_speech_mode(self.s, None)
        path = settings.profile_path(profile)
        try:
            when = os.path.getmtime(path)
        except OSError:
            when = -1.0
        self.speech_state()
        known = self.speech_profiles.get(profile)
        if known is None or known[0] != when:
            # read even without its own file yet: load_profile also takes an older file of the character
            own = str(settings.load_profile(profile).get("game_speech") or "")
            known = self.speech_profiles[profile] = (when, own)
        return settings.game_speech_mode(self.s, {"game_speech": known[1]})

    def keep_silent(self) -> None:
        """Each game's mode, read again (with the game list, every few seconds): "always" silences a
        game once, each time one comes up; a game this window silenced for "front" that left that
        mode talks again (unless it is "always" now), and so does one silenced for "always" that is
        no longer in that mode - unless a bot is still running in it and the mode is "while a bot
        runs", whose run gives the speech back. A game is silenced again when "always" comes back.
        On a worker: a slow game must not hold the status fields up."""
        self.speech_state()
        modes = {pid: self.speech_mode_of(profile) for pid, profile, _w in list(self.games)}
        before = self.speech_modes
        self.speech_modes = modes
        said = self.front_said
        todo: list[tuple[int, str]] = []
        running: dict[int, Any] = getattr(self, "runs", None) or {}
        owed = self.speech_owed
        for pid, mode in modes.items():
            if mode == "always" and pid not in self.silenced and not self.speech_paused(pid):
                self.silenced.add(pid)      # once per game (an older agent can't, and isn't asked again; a game that
                                            # fails to take it is forgotten again: _speech_failed)
                self.always_muted.add(pid)
                todo.append((pid, "off"))
            elif mode != "always" and pid in self.always_muted and (mode != "running" or pid not in running):
                self.always_muted.discard(pid)
                self.silenced.discard(pid)      # "always" mutes it again if it comes back
                if mode != FRONT:               # a "front" game is told by follow_front, by its window
                    todo.append((pid, "on"))
            if mode != FRONT and before.get(pid) == FRONT and said.pop(pid, None) == "off" and mode != "always":
                todo.append((pid, "on"))
            if pid in owed and not self.speech_paused(pid):   # one that didn't take "talk again" before: asked again, unless it no longer applies
                owed.discard(pid)
                if mode not in ("always", FRONT) and not any(p == pid for p, _w in todo) and (
                        mode != "running" or pid not in running):
                    todo.append((pid, "on"))
        for pid in [p for p in said if p not in modes]:
            said.pop(pid)                   # gone
        owed.intersection_update(modes)
        if todo:
            threading.Thread(target=self._tell_speech, args=(todo,), daemon=True).start()
        self.look_for_left_silent(modes, running)

    def look_for_left_silent(self, modes: dict[int, str], running: dict[int, Any]) -> None:
        """A game found silent the first time it is looked at was left so by a window that closed
        without giving its speech back (a crash, a forced close: the agent keeps the speech off, and
        the player has no way to tell why the game went mute). Give it back, once. Not for a game
        whose mode wants it quiet ("always" mutes it again, "front" is told by follow_front), one a
        run holds, or one the player muted by hand. A game that did not answer is looked at again."""
        todo: list[int] = []
        for pid, mode in modes.items():
            if pid in self.speech_checked or pid in self.speech_checking:
                continue
            if mode in ("always", FRONT) or pid in running or pid in self.silenced:
                self.speech_checked.add(pid)
                continue
            self.speech_checking.add(pid)
            todo.append(pid)
        if todo:
            threading.Thread(target=self._give_back_left_speech, args=(todo,), daemon=True).start()

    def _give_back_left_speech(self, pids: list[int]) -> None:
        for pid in pids:
            done = False
            try:
                with AgentLink(pid=pid, timeout=3) as a:
                    now = a.send("speech")
                    # a run may have started and muted it, or the player muted it by hand, since the look was planned
                    if now == "off" and pid not in self.silenced and pid not in (getattr(self, "runs", None) or {}):
                        a.send("speech on")
                done = True                 # an older agent, which can't, counts: left alone
            except (AgentError, OSError):
                pass
            self.speech_checking.discard(pid)       # plain set changes: no window needed, one thread at a time per game
            if done:
                self.speech_checked.add(pid)

    def follow_front(self) -> None:
        """A game in "front" mode talks while its window is in front and is silent otherwise: what
        changed since the last look is sent, on a worker. What a game was told is noted once it
        answered: one busy or gone for a moment is told again at the next look after its worker."""
        if self.destroyed:
            return
        front = foreground_pid()
        follow_keys = getattr(self, "follow_front_keys", None)
        if follow_keys is not None:
            follow_keys(front)              # the keys that work in the games only (KeysMixin)
        if getattr(self, "speech_closing", False) or not getattr(self, "speech_modes", None):
            return
        todo: list[tuple[int, str]] = []
        for pid, mode in self.speech_modes.items():
            if mode != FRONT or pid in self.front_busy:
                continue
            want = "on" if pid == front else "off"
            if self.front_said.get(pid) != want:
                self.front_busy.add(pid)
                todo.append((pid, want))
        if todo:
            threading.Thread(target=self._tell_speech, args=(todo, True), daemon=True).start()

    def _tell_speech(self, todo: list[tuple[int, str]], following: bool = False) -> None:
        for pid, want in todo:
            if following and getattr(self, "speech_closing", False):
                wx.CallAfter(self._front_told, pid, want, False)
                continue                    # closing: speech_back gives every game its speech back
            answer = self._ask_speech(pid, want)
            told = answer == "took"
            if following:
                wx.CallAfter(self._front_told, pid, want, told)
            elif told:
                tell_done(self, "speech", pid)
            else:
                wx.CallAfter(self._speech_failed, pid, want, answer == "loading")

    def _send_speech(self, pid: int, want: str) -> bool:
        """Tell one game; True once it took it (an older agent, which can't, counts: left alone). False
        when it didn't answer, or its sound engine isn't loaded yet (the game is asked again)."""
        return self._ask_speech(pid, want) == "took"

    def _ask_speech(self, pid: int, want: str) -> str:
        """"took" (an older agent, which can't, counts: left alone), "loading" (the agent answers
        "unknown": its sound engine isn't loaded yet, so nothing was changed) or "failed" (no answer)."""
        try:
            with AgentLink(pid=pid, timeout=3) as a:
                now = a.send("speech")
                if now == "unknown":
                    return "loading"
                if now in ("on", "off"):
                    return "took" if a.send("speech " + want) == want else "failed"
            return "took"
        except (AgentError, OSError):
            return "failed"

    def _speech_failed(self, pid: int, want: str, loading: bool = False) -> None:
        """A game didn't take what keep_silent told it (on the interface's thread): the notes made
        before the telling are undone, so the next look tells it again - unless the player chose by hand
        since (speech_chosen), which these notes don't hold any more. A game whose sound is only not loaded
        yet is not counted; one that failed TELL_TRIES times in a row is left alone for GIVE_UP_FOR seconds
        (notes undone, so it is asked again after that)."""
        self.speech_state()
        if not loading and not tell_failed(self, "speech", pid):
            self.speech_pause[pid] = time.monotonic() + GIVE_UP_FOR
            tell_done(self, "speech", pid)
        if want == "off":
            if pid in self.always_muted:
                self.always_muted.discard(pid)
                self.silenced.discard(pid)
        elif pid not in self.silenced:
            self.speech_owed.add(pid)

    def _front_told(self, pid: int, want: str, told: bool) -> None:
        self.front_busy.discard(pid)
        if told:
            self.front_said[pid] = want

    def keep_speech_cut(self) -> None:
        """speech_no_cut: tell each game's agent whether the game's lines may cancel what NVDA is reading.
        A game starts out cancelling, as the game does, so only a change is sent: to every game when the
        setting changes, and to each game that starts while it is on. Off and never touched: nothing is
        sent. On a worker, like keep_voice_fix."""
        self.speech_state()
        want = bool(self.s.get("speech_no_cut", False))
        todo = [(pid, who) for pid, who, _where in list(self.games) if self.cut_told.get(pid, False) != want]
        if not todo:
            return
        for pid, _who in todo:
            self.cut_told[pid] = want
        threading.Thread(target=self._tell_cut, args=(todo, want), daemon=True).start()

    def _tell_cut(self, todo: list[tuple[int, str]], want: bool) -> None:
        """A game that didn't take it is asked again at the next look (a few times at most when it doesn't
        answer; for as long as it takes while its screen reader isn't loaded yet). One with an older agent
        can't: said once when it was to stop cutting."""
        state = "off" if want else "on"
        for pid, who in todo:
            answer = ""
            try:
                with AgentLink(pid=pid, timeout=3) as a:
                    version = a.send("version").split()
                    if len(version) < 2 or version[0] != "mwagent" or int(version[1]) < AGENT_SPEECH_CUT:
                        if want:
                            wx.CallAfter(self.say, _("{name}: restart this game so that its speech no longer cuts "
                                                     "off NVDA.", name=settings.profile_name(who)
                                                     or _("game {pid}", pid=pid)), event=True)
                        answer = state          # nothing more to ask of it
                    else:
                        answer = a.send("speech cut " + state)
            except (AgentError, OSError, ValueError):
                pass
            if answer == state:
                tell_done(self, "cut", pid)
            elif (answer == "unknown" or tell_failed(self, "cut", pid)) and self.cut_told.get(pid) == want:
                self.cut_told[pid] = not want   # not told: asked again at the next look

    def speech_back(self) -> None:
        """Uncle Farmer closes: every game in "front" mode that may be silent talks again - also one a
        worker is telling something just now. Each game on its own thread, a few seconds at most in
        all, so a game that doesn't answer doesn't hold the close up."""
        self.speech_closing = True
        timer: wx.Timer | None = getattr(self, "focus_timer", None)
        if timer is not None:
            timer.Stop()
        modes: dict[int, str] = getattr(self, "speech_modes", None) or {}
        said: dict[int, str] = getattr(self, "front_said", None) or {}
        busy: set[int] = getattr(self, "front_busy", None) or set()
        pids = [pid for pid, mode in modes.items() if mode == FRONT and (said.get(pid) != "on" or pid in busy)]
        pids += [pid for pid, now in said.items() if now == "off" and pid not in pids]
        workers = [threading.Thread(target=self._send_speech, args=(pid, "on"), daemon=True) for pid in pids]
        for w in workers:
            w.start()
        for w in workers:
            w.join(3.5)
        said.clear()
