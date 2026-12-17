"""Results, and the game's own voice (muting it while the bot runs)."""

from __future__ import annotations

import os
import threading
from typing import Any

import wx

from ... import settings, speech, stats
from ...stats import Tally
from ...i18n import _
from ...link import AgentError, AgentLink
from ..results import ResultsDialog
from .base import FrameParts, foreground_pid, tell_done, tell_failed, told_before


def _ask_speech(pid: int, want: str) -> str:
    """One game told to talk ("on") or be silent ("off"): "changed", "same" (it was so already), "old" (an
    agent without the command), "loading" (the game's sound isn't loaded yet, so the agent can't tell)
    or "" (it didn't answer, or didn't take it)."""
    try:
        with AgentLink(pid=pid, timeout=3) as a:
            now = a.send("speech")
            if now == "unknown":
                return "loading"
            if now not in ("on", "off"):
                return "old"
            if now == want:
                return "same"
            return "changed" if a.send("speech " + want) == want else ""
    except (AgentError, OSError):
        return ""


_speech_lock = threading.Lock()


class ResultsMixin(FrameParts):
    # ------------------------------------------------------------ results and the game's voice
    def live_tally(self, character: str) -> Tally | None:
        run = next((r for r in self.runs.values() if r.tally and (r.profile == character or r.character == character)),
                   None)
        return run.tally if run else None

    def show_results(self) -> None:
        with ResultsDialog(self, self.selected_character() or None, self.live_tally) as d:
            d.ShowModal()

    def open_results_folder(self) -> None:
        os.makedirs(stats.RESULTS, exist_ok=True)
        os.startfile(stats.RESULTS)

    def speak_results(self, front: bool = False) -> None:
        """Shift+Pause from anywhere (the game in front, else the selected one), or the menu."""
        pid = foreground_pid() if front else None
        if pid not in {g[0] for g in self.games}:
            pid = self.selected_pid()
        key = next((g[1] for g in self.games if g[0] == pid), None) or None
        name = settings.profile_name(key) or None
        run = self.runs.get(pid) if pid is not None else None
        if run and run.tally:
            speech.speak(_("{name}: {results}", name=run.character or name,
                           results=stats.short(run.tally.result(), run.tally.drop_left)))
            return
        # the last farming run; a character that has only run tools (gems, chores, a transfer...) is
        # told what its last job made, not that there are no results
        past = (stats.runs(key) or stats.runs(key, kind=stats.TOOL)) if key else []
        if past:
            # the drop time is today's, from the game open now (the last run may be from yesterday)
            snap = self.snapshot(pid) if pid is not None else None
            me: dict[str, Any] = (snap or {}).get("self") or {}
            drop = stats.drop_left(me.get("sheet"))
            speech.speak(_("{name}, last run: {results}", name=name, results=stats.short(past[-1], drop)))
        else:
            speech.speak(_("No results yet."))

    def progress(self) -> None:
        """A short spoken line per running bot every results_every minutes (0 = never)."""
        every = self.s.get("results_every", 0) or 0
        if every <= 0:
            return
        for run in list(self.runs.values()):
            t = run.tally
            if t and self.clock.time() - t.spoken >= every * 60:
                t.spoken = self.clock.time()
                speech.speak(_("{name}: {results}", name=run.character, results=stats.short(t.result(), t.drop_left)))

    def keep_voice_fix(self) -> None:
        """fix_voice: tell each game's agent whether to mend the game's voice message player. A game
        starts mended, so only a change is sent: to every game when the setting changes, and to each
        game that starts while it is off. Once per game and change (an older agent can't, and isn't
        asked again). On a worker, like keep_silent."""
        want = bool(self.s.get("fix_voice", True))
        todo = [pid for pid, _n, _w in list(self.games) if self.voice_fixed.get(pid, True) != want]
        if not todo:
            return
        for pid in todo:
            self.voice_fixed[pid] = want

        def work() -> None:
            for pid in todo:
                try:
                    with AgentLink(pid=pid, timeout=3) as a:
                        a.send("voicefix " + ("on" if want else "off"))
                    tell_done(self, "voice", pid)
                except (AgentError, OSError):
                    # a game that didn't answer (slow, busy) is told again at the next look, a few times
                    if tell_failed(self, "voice", pid) and self.voice_fixed.get(pid) == want:
                        told_before(self.voice_fixed, pid, want)
        threading.Thread(target=work, daemon=True).start()

    def keep_other_keys(self) -> None:
        """other_keys: tell each game's agent whether keys other programs send count in the game
        (NVDA Remote, a controller mapper, anything that presses keys with SendInput). The game
        itself drops them; with the agent a game starts out taking them, so only a change is sent:
        to every game when the setting changes, and to each game that starts while it is off. Once
        per game and change (an older agent has no such switch, and isn't asked again). On a
        worker, like keep_voice_fix."""
        want = bool(self.s.get("other_keys", True))
        todo = [pid for pid, _n, _w in list(self.games) if self.keys_allowed.get(pid, True) != want]
        if not todo:
            return
        for pid in todo:
            self.keys_allowed[pid] = want

        def work() -> None:
            for pid in todo:
                try:
                    with AgentLink(pid=pid, timeout=3) as a:
                        a.send("injected " + ("on" if want else "off"))
                    tell_done(self, "keys", pid)
                except (AgentError, OSError):
                    if tell_failed(self, "keys", pid) and self.keys_allowed.get(pid) == want:
                        told_before(self.keys_allowed, pid, want)      # not told: asked again at the next look
        threading.Thread(target=work, daemon=True).start()

    def speech_chosen(self, pid: int, want: str) -> None:
        """The player muted ("off") or unmuted ("on") this game by hand - at the keys or by a message to
        it. The run's end leaves it like this, "always mute" doesn't overrule it, and leaving "always"
        doesn't change it."""
        run = self.runs.get(pid)
        if run is not None:
            run.speech_choice = want
        self.silenced.add(pid)
        muted: set[int] | None = getattr(self, "always_muted", None)
        if muted is not None:
            muted.discard(pid)
        owed: set[int] | None = getattr(self, "speech_owed", None)
        if owed is not None:
            owed.discard(pid)           # the player's own choice is the last word

    def set_game_speech(self, talk: bool, every: bool = False) -> None:
        """Mute (talk False) or unmute the selected game - each game on its own, so muting one that
        is botting leaves the one being played talking - or, with every, all of them. Two commands,
        not a toggle: a run mutes its game when it starts, so a toggle pressed "to mute" turned the
        speech back on. A run that ends doesn't undo the player's own choice. The games are asked on
        a worker (one that doesn't answer holds a send up for 3 seconds), and the answer is said
        from the window's own thread."""
        want = "on" if talk else "off"
        if every:
            games = list(self.games)
        else:
            i = self.selected_index()
            if i is None and len(self.games) == 1:
                i = 0
            if i is None:
                self.say(_("No game with the agent is running.") if not self.games else _("Select a game first."))
                return
            games = [self.games[i]]
        threading.Thread(target=self._speech_work, args=(games, want, every), daemon=True).start()

    def _speech_work(self, games: list[Any], want: str, every: bool) -> None:
        """Worker of set_game_speech: ask each game, then report on the window's thread."""
        with _speech_lock:          # one after the other, as asked: Ctrl+M then Ctrl+U ends with the speech on
            answers = [(pid, _ask_speech(pid, want)) for pid, _name, _where in games]
        wx.CallAfter(self._speech_set, games, want, every, answers)

    def _speech_set(self, games: list[Any], want: str, every: bool, answers: list[tuple[int, str]]) -> None:
        if self.destroyed:
            return
        changed, same, old, loading, failed = (sum(1 for _p, a in answers if a == kind)
                                               for kind in ("changed", "same", "old", "loading", ""))
        for pid, answer in answers:
            if answer in ("changed", "same"):
                self.speech_chosen(pid, want)
        talk = want == "on"
        if not (changed or same or old or loading):
            # no game answered: a game that is there but silent is not a game that is gone
            self.say(_("No game answered. Try again in a moment.") if failed else _("No game with the agent is running."))
        elif loading and not (changed or same):
            self.say(_("The game's sound isn't ready yet. Try again in a moment."))
        elif old and not (changed or same):
            self.say(_("This game started with an older agent. Restart it to mute it."))
        elif not every:
            name = settings.profile_display(games[0][1]) if games[0][1] else _("This game")
            if talk:
                self.say(_("{name} unmuted.", name=name) if changed else _("{name} was already talking.", name=name))
            else:
                self.say(_("{name} muted.", name=name) if changed else _("{name} was already muted.", name=name))
        elif talk:
            self.say(_("Games unmuted.") if changed else _("The games were already talking."))
        else:
            self.say(_("Games muted.") if changed else _("The games were already muted."))
