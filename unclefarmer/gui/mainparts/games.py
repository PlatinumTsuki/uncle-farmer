"""The Games list, reading the selected game, the live status fields and the character scans."""

from __future__ import annotations

import threading

import wx

from ... import applog, jsonio, nearby, scan, settings, speech, stats
from ...engine import logout
from ...engine.runner import Run
from ...errors import carry_on
from ...i18n import _
from ...link import AgentError, AgentLink, agents, character_in, games, server_name
from .. import agentfix
from ..common import error, first_selected, select_row
from .base import SNAP_FRESH, FrameParts, Game, duration_text, out_of, process_instance, profile_of, saved_item
from .carryon import forget_look
from typing import Any

UNAVAILABLE_RETRY = 15.0   # seconds between quiet checks of an agent that didn't answer the last refresh
NAMES_EVERY = 20.0         # seconds between readings of every game's character (keep_names)


def _same_person(before: str, now: str) -> bool:
    """Whether two keys of a game's row are the same character: the same key, the same name and id, or a
    name-only key (no id known yet) and the key it was completed to."""
    if before == now or settings.same_character(before, now):
        return True
    return settings.profile_name(before) == settings.profile_name(now) and not (
        settings.profile_id(before) and settings.profile_id(now))


def closing_game(frame: object, pid: int | None) -> bool:
    """That game is being closed by force (its program is being ended), or was, and its run is still ending:
    a second Shift+Delete or menu choice has nothing to do there, and the menu entry is greyed meanwhile."""
    if pid is None:
        return False
    run = getattr(frame, "runs", {}).get(pid)
    return pid in getattr(frame, "killing_games", ()) or bool(getattr(run, "closed_by_force", False))


def _answers(pid: int) -> bool:
    """Whether this game's agent answers now: one short ping, no list rebuild."""
    try:
        with AgentLink(pid=pid, timeout=1) as a:
            return a.send("ping") == "pong"
    except (AgentError, OSError, ValueError):
        return False


class GamesMixin(FrameParts):
    plan_for: str | None = None     # the character the Bot tab's plan choice was made for (pick_last_run)

    # ------------------------------------------------------------ game and status
    def selected_index(self) -> int | None:
        i = first_selected(self.game_list)
        return i if 0 <= i < len(self.games) else None

    def selected_pid(self) -> int | None:
        i = self.selected_index()
        return self.games[i][0] if i is not None else None

    def on_game_key(self, event: wx.KeyEvent) -> None:
        modifiers = event.GetModifiers()
        if event.GetKeyCode() != wx.WXK_DELETE or modifiers not in (wx.MOD_NONE, wx.MOD_SHIFT):
            event.Skip()
            return
        if event.IsAutoRepeat() or self.destroyed:
            return                  # (a key held down closes one game, not each game the selection passes on to)
        # Delete asks first. Shift+Delete is a deliberate chord, by design: it doesn't ask, and it says what it did
        # (_game_killed). The menu entry Force-close this game asks, as Delete does (see build_menu).
        self.force_close_game(ask=modifiers == wx.MOD_NONE)

    def force_close_game(self, ask: bool = False) -> None:
        """Close the selected game: its program is ended, for a game that no longer answers. The Games list's
        Delete and the menu entry Force-close this game (in the game's menu and in Game, or a key given to it) come
        here with ask (a question first, answered No unless the player chooses Yes); Shift+Delete comes without.
        When it is done, _game_killed says so."""
        if self.destroyed:
            return
        index = self.selected_index()
        if index is None:
            speech.speak(_("No game with the agent is running.") if not self.games else _("Select a game first."))
            return
        pid, profile, _where = self.games[index]
        if closing_game(self, pid):
            return                  # already on its way (or just done, its bot still ending): once is enough
        name = settings.profile_display(profile) if profile else _("Not logged in (process {pid})", pid=pid)
        if ask and wx.MessageBox(
            _("Are you sure you want to close this game by force?\n\n{name}", name=name), _("Force-close game"),
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self,
        ) != wx.YES:
            return
        # The list can refresh while the confirmation is open. Keep the original target.
        if self.destroyed or not any(game[:2] == (pid, profile) for game in self.games):
            return
        self.killing_games.add(pid)
        forget_look(self, pid)          # a lost run whose silent game is being looked at: not opened again
        run = self.runs.get(pid)
        if run is not None:
            run.closed_by_force = True      # its own "stopped: lost the connection" isn't spoken: _game_killed says it
        try:
            agentfix.close_then([pid], lambda left: self._game_killed(pid, name, left, run), force=True)
        except (OSError, RuntimeError) as e:
            carry_on(e, "starting the game termination worker")
            self._game_killed(pid, name, [pid], run)

    def _game_killed(self, pid: int, name: str, left: list[int], run: Run | None = None) -> None:
        """The close ended (left: the games it could not close). Said once, and only when it worked. The list is
        made again first, and what NVDA is saying (the reading of the row that took the selection) is cut off
        for the line, as the keys that move the selection do, so that it is heard; the bot of the game is
        stopped after it ("Stopping"). The run's own "stopped: lost the connection" isn't spoken (closed_by_force)."""
        self.killing_games.discard(pid)
        if run is not None and left:
            run.closed_by_force = False     # the game is still there, or went by itself: the run speaks for itself
        if self.destroyed:
            return
        if left:
            error(self, _("Couldn't close {name} by force. It may have already closed.", name=name))
            self.refresh_games()
            return
        if self.snap is not None and self.snap[0] == pid:
            self.snap = None
        self.refresh_games()
        said = _("Game closed by force: {name}.", name=name)
        speech.cancel()
        self.say(said)
        path = getattr(run, "log_path", None)
        if run is not None and path is not None:
            applog.character(path, said, who=run.character or "")      # (the character's own log: why it ended)
        self.stop(pid)

    def selected_character(self) -> str | None:
        i = self.selected_index()
        return self.games[i][1] if i is not None else None

    def selected_profile(self) -> str | None:
        """The selected game profile, but only while a character is actually logged in."""
        return self.selected_character() if profile_of(self.snapshot()) else None

    def game_row(self, game: Game) -> tuple[str, str, str]:
        pid, name, where = game
        run = self.runs.get(pid)
        bot = self.waiting_bot(pid)
        until = logout.waiting(bot)
        if logout.window_held(bot) and logout.account_held(bot):
            # (the row may name the character now played there: who waits is said)
            waits = str(getattr(bot, "profile_key", None) or "")
            state = _("{name} waits for this window to log back in", name=settings.profile_display(waits))
        elif logout.account_held(bot):
            state = _("Logged out: waiting for its account to be free")
        elif until is not None:
            state = _("Logged out for a while ({n} min left)", n=max(1, int((until - self.clock.time()) / 60 + 0.99)))
        elif not run:
            state = _("Stopped")
        elif self.is_paused(pid):
            state = _("Paused {what}", what=run.title)
        else:
            state = _("Running {what}", what=run.title)
        return (settings.profile_display(name) if name else _("Not logged in"), where or "", state)

    def label_games(self) -> None:
        """Rewrite the rows in place (running or not) without moving the selection."""
        for i, game in enumerate(self.games):
            for col, text in enumerate(self.game_row(game)):
                if self.game_list.GetItemText(i, col) != text:
                    self.game_list.SetItem(i, col, text)

    def sound_restore_failed(self, pid: int) -> None:
        """The saved Sound Silencer list can't be applied to a game (called from the restore's worker)."""
        who = self.game_name(pid)
        self.say_later(_("The saved muted sounds couldn't be applied to {game}: its sounds may still play. Open the "
                         "Sound Silencer to try again.", game=settings.profile_display(who) if who else _("game {pid}", pid=pid)))

    def sound_put_back_failed(self, pid: int) -> None:
        """A script muted sounds in a game and the saved list can't be put back after it (the restore's worker)."""
        who = self.game_name(pid)
        self.say_later(_("The sounds a script muted couldn't be put back on {game}: some may stay silent. Open the "
                         "Sound Silencer and save to try again.", game=settings.profile_display(who) if who else _("game {pid}", pid=pid)))

    def game_name(self, pid: int) -> str:
        return next((name for game_pid, name, _where in self.games if game_pid == pid and name), "")

    def say_later(self, text: str) -> None:
        """Said by the window's own thread (the restore calls from a worker)."""
        try:
            wx.CallAfter(self.say, text)
        except RuntimeError:            # the app is closing
            pass

    def refresh_games(self) -> None:
        if self.destroyed:
            return
        old = self.selected_pid()
        asked = self.clock.time()
        self.games = games()
        self.game_instances = {g[0]: process_instance(g[0]) for g in self.games}
        self.games_read = asked
        advertised = {pid: (port, secret) for port, pid, secret in agents()}
        confirmed = {pid for pid, _name, _where in self.games}
        # A crashed game can leave its port record behind and Windows can later reuse its PID.
        # Do not make poll() refresh recursively for that record. A restarted agent has a new
        # port or secret, so poll() will immediately notice it again; a live game that was only
        # slow to answer is pinged again every UNAVAILABLE_RETRY seconds (poll), so it comes back.
        self.unavailable_agents = {pid: record for pid, record in advertised.items() if pid not in confirmed}
        # a closed game's process id can come round again: nothing noted about it holds for the new one
        self.forget_games(set(advertised) | set(self.runs))
        self.unavailable_checked = self.clock.time()
        # a game whose bot is still running stays in the list even if it didn't answer just now
        listed = {g[0] for g in self.games}
        for pid, run in self.runs.items():
            if pid not in listed:
                self.games.append((pid, run.profile or run.character, None))
        # (after those rows: a running game that missed this reading keeps its reading)
        if self.snap is not None and self._stale_reading(*self.snap):
            self.snap = None            # the list is newer: the poll reads the game again
        self.filling = True
        self.game_list.DeleteAllItems()
        for i, game in enumerate(self.games):
            for col, text in enumerate(self.game_row(game)):
                if col == 0:
                    self.game_list.InsertItem(i, text)
                else:
                    self.game_list.SetItem(i, col, text)
        if not self.games:
            self.game_list.InsertItem(0, _("No game found"))
        pids = [g[0] for g in self.games]
        sel = pids.index(old) if old in pids else 0
        select_row(self.game_list, sel)
        self.filling = False
        if self.selected_pid() != old:
            self.pick_last_run()
        else:
            self.follow_character()
        self.update_buttons()
        self.poll()

    def game_character(self, pid: int) -> tuple[bool, str | None]:
        """Who is in that game right now, from the game itself (link.character_in): what the
        arnebia transfer and the character chain decide from, never the rows of the list."""
        return character_in(pid)

    def game_changed(self) -> None:
        self.pick_last_run()
        self.update_buttons()
        self.poll()

    def pick_last_run(self) -> None:
        """Each character remembers what it ran last; choosing its game selects that again."""
        who = self.selected_character()
        self.plan_for = who
        if self.selected_pid() in self.runs:
            return
        last = settings.last_run_of(self.s, who)
        if last:
            want = saved_item(last)
            if want in self.items:
                self.what.SetSelection(self.items.index(want))

    def follow_character(self) -> None:
        """Another character came into the selected game (Switch account): the plan it ran last is
        proposed, as when its game is chosen. The first character after the login screen leaves the
        player's own choice alone, and so does a poll that reads the same character again."""
        who = self.selected_character()
        if not who:
            return
        before = self.plan_for
        if before is None:
            self.plan_for = who
        elif not _same_person(before, who):
            self.pick_last_run()

    def snapshot(self, pid: int | None = None, max_age: float = SNAP_FRESH) -> dict[str, Any] | None:
        """A game's state (the selected game's unless pid is given), or None. Used by the poll, by
        the editors' "from the game" buttons and by the Chat window; a reading newer than max_age
        is reused, so opening a window right after a poll doesn't wait on the agent again."""
        if pid is None:
            pid = self.selected_pid()
            if pid is None:
                self.refresh_games()
                pid = self.selected_pid()
                if pid is None:
                    return None
        s = self.cached(pid, max_age)
        return s if s is not None else self._snapshot_for(pid)

    def cached(self, pid: int | None, max_age: float = SNAP_FRESH) -> dict[str, Any] | None:
        if self.snap and self.snap[0] == pid and self.clock.time() - self.snap[2] <= max_age:
            return self.snap[1]
        return None

    @staticmethod
    def _snapshot_for(pid: int) -> dict[str, Any] | None:
        try:
            with AgentLink(pid=pid, timeout=3) as a:
                s = a.json("mem")
                if jsonio.is_object(s) and s.get("ok"):
                    s["_server"] = server_name(a)
                    account: object = {}
                    try:
                        account = jsonio.loads(a.send("loginaccount"))
                    except ValueError:
                        pass
                    if jsonio.is_object(account) and account.get("ok") and isinstance(account.get("email"), str):
                        s["_account"] = account["email"]
                    return s
                return None
        except (AgentError, OSError, ValueError):
            return None

    def request_snapshot(self, pid: int | None) -> None:
        """Read the game on a worker thread: the window stays responsive if the agent is slow or
        the game is hung, which a three-second read on the window's thread was not."""
        if self.destroyed or pid is None or self.snap_busy:
            return
        answered = self.snap_answered
        if answered is not None and answered[0] == pid and self.clock.time() - answered[1] <= 2.0:
            return              # like a fresh reading, a fresh failure: don't hammer the agent
                                # (from the answer: a slow game's reading is older than 2 s on arrival)
        self.snap_busy = True
        game = pid

        def work() -> None:
            try:
                begun = self.clock.time()
                s = self._snapshot_for(game)
                wx.CallAfter(self._got_snapshot, game, s, begun)
            except Exception as e:        # a dead worker must not stop the status for good
                carry_on(e, "reading the game status")
                self.snap_busy = False
        threading.Thread(target=work, daemon=True).start()

    def _got_snapshot(self, pid: int, s: dict[str, Any] | None, begun: float | None = None) -> None:
        """begun: when the reading was asked for. It is kept as the reading's time (a reading asked
        before a logout and answered after it is as old as its question), and a reading older than
        the game list that names another character is dropped (_stale_reading)."""
        self.snap_busy = False
        if self.destroyed:
            return
        self.snap_answered = (pid, self.clock.time())
        begun = self.clock.time() if begun is None else begun
        if self._stale_reading(pid, s, begun):
            return
        self.snap = (pid, s, begun)
        if pid == self.selected_pid():
            self.poll()

    def _stale_reading(self, pid: int, s: dict[str, Any] | None, begun: float) -> bool:
        """A reading begun before the game list was read that names another character than the
        list's row (or a game no longer listed). render writes a reading's character into the
        selected row, and the poll reuses one up to 10 s old: right after Switch account, the
        character that had left came back into the row, and the arnebia transfer and the
        character chain, which read the row half a second after a logout, logged it out again
        (at the login screen: "the setting menu didn't open")."""
        if begun >= self.games_read:
            return False
        row = next((game for game in self.games if game[0] == pid), None)
        if row is None:
            return True
        was, now = profile_of(s), row[1]
        if was == now:
            return False
        return not (was and now and settings.same_character(was, now))

    def keep_names(self) -> None:
        """Every game's row follows its character, not only the selected one's (render): after
        Switch account in a game that wasn't selected, its row named the character that had left it
        until a game opened or closed, and the pause key in that game ran the other character's
        last plan (logging it back in at the login screen), the results and the "start" private
        message went to it, and come/follow didn't find ours. Read on a worker every NAMES_EVERY
        seconds; the rows are rewritten in place, the selection never moves."""
        if self.destroyed or self.names_busy or len(self.games) < 2:
            return
        if self.clock.time() - self.names_read < NAMES_EVERY:
            return
        asked = self.clock.time()
        self.names_busy, self.names_read = True, asked

        def work() -> None:
            try:
                found = games()
            except Exception as e:        # a failed reading leaves the rows as they were
                carry_on(e, "reading every game's character")
                found = []
            wx.CallAfter(self._got_names, found, asked)
        threading.Thread(target=work, daemon=True).start()

    def _got_names(self, found: list[tuple[int, str | None, str | None]], asked: float | None = None) -> None:
        """asked: when the reading began. One begun before the game list was last read is older than
        the rows (a character logged out meanwhile would come back into its row): left out."""
        self.names_busy = False
        if self.destroyed or (asked is not None and asked < self.games_read):
            return
        now = {pid: (name, where) for pid, name, where in found}
        selected = self.selected_pid()
        changed = False
        for i, (pid, name, where) in enumerate(self.games):
            if pid == selected or pid not in now:
                continue              # the selected row is render's; a game that didn't answer stays
            new_name, new_where = now[pid]
            if new_name and name and settings.same_character(name, new_name):
                new_name = name       # the same character: keep the server label the row has
            if (new_name, new_where) != (name, where):
                self.games[i] = (pid, new_name, new_where)
                changed = True
                if new_name:
                    stats.adopt_old_file(new_name)
        if changed:
            self.label_games()

    def show_status(self, **values: str) -> None:
        for key, ctrl in self.fields.items():
            text = values.get(key, "")
            if ctrl.GetValue() != text:
                ctrl.ChangeValue(text)

    def poll(self) -> None:
        if self.destroyed:
            return
        # a client opened or closed since the list was made: remake it (port files only, cheap)
        live = {pid for port, pid, secret in agents()
                if self.unavailable_agents.get(pid) != (port, secret)} | set(self.runs)
        if live != {g[0] for g in self.games}:
            self.refresh_games()
            return
        if self.unavailable_agents and self.clock.time() - self.unavailable_checked >= UNAVAILABLE_RETRY:
            self.unavailable_checked = self.clock.time()
            if any(_answers(pid) for pid in self.unavailable_agents):
                self.refresh_games()
                return
        running = len(self.runs)
        self.sync_pause()
        self.label_games()
        self.SetStatusText(_("{games} games, {bots} bots running", games=len(self.games), bots=running)
                           if len(self.games) != 1 else
                           (_("1 game, bot running") if running else _("1 game, bot stopped")))
        self.keep_names()
        self.keep_messengers()
        self.keep_follow_keys()
        self.keep_chats()
        if not self.games:
            self.keep_silent()      # forgets the games that closed: no look at the window in front for a dead one
            self.show_status(activity=_("No game found. Start Mist World. (First time? File, Settings, Install.)"))
            return
        self.progress()
        self.keep_silent()
        self.keep_voice_fix()
        self.keep_other_keys()
        self.keep_speech_cut()
        restorer = getattr(self, "sound_restorer", None)
        if restorer is not None:
            restorer.sync([game[0] for game in self.games])
        pid = self.selected_pid()
        run = self.runs.get(pid) if pid is not None else None
        values = {"run": self.run_text(run)}
        if pid is not None and run:
            values["activity"] = self.last_line.get(pid, _("Starting"))
        self.request_snapshot(pid)              # a worker fills the cache; never blocks here
        s = self.cached(pid, 10.0)
        tried = self.snap is not None and self.snap[0] == pid and self.clock.time() - self.snap[2] <= 10.0
        if s is None and not tried:
            values.setdefault("activity", _("Reading the game"))
            self.show_status(**values)
            return
        self.render(pid, s, values)

    def render(self, pid: int | None, s: dict[str, Any] | None, values: dict[str, str]) -> None:
        """The status fields from one game reading. A reading can be partial (at the log-in screen,
        or an agent still starting): no key is trusted without asking."""
        run = self.runs.get(pid) if pid is not None else None
        i = self.selected_index()
        if i is None or pid is None:
            self.show_status(**values)
            return
        me = s.get("self") if s is not None else None
        if s is None or not jsonio.is_object(me) or not me.get("name") or not jsonio.is_object(s.get("map")) \
                or not s["map"].get("name"):
            values.setdefault("activity", _("The game is running but no character is logged in."))
            self.show_status(**values)
            return
        game = self.games[i]
        profile = profile_of(s)
        same = bool(game[1] and profile and settings.same_character(game[1], profile))
        if same and game[1] and settings.profile_server(game[1]) and not settings.profile_server(profile or ""):
            profile = game[1]       # a brief failed lookup must not make an announced identity ambiguous again
        if not same or game[1] != profile or game[2] != s["map"]["name"]:     # logged in, changed map, switched character
            self.games[i] = (game[0], profile, s["map"]["name"])
            self.label_games()
            self.follow_character()
            if profile:
                stats.adopt_old_file(profile)   # logged in: its name-only results become its own
        elif game[1]:
            profile = game[1]       # retain the server label gathered with this game's first reading
        if profile:
            applog.ensure_character(applog.character_path(settings.profile_server(profile), me.get("id"),
                                                          me["name"], me.get("class")))
        account = s.get("_account")
        if profile and isinstance(account, str):
            try:
                settings.remember_character_account(profile, account)
            except (OSError, ValueError) as e:
                applog.write("couldn't remember the saved account for %s: %r" % (profile, e), "WARNING")
        if not run:
            self.auto_scan_async(profile or me["name"], pid)     # never while the bot runs: it has the keyboard
            values["activity"] = _("Ready")
        sheet: dict[str, Any] = me.get("sheet") or {}
        vit: dict[str, Any] = me.get("vitals") or {}
        mp = vit.get("mp") if vit.get("mp", -1) >= 0 else sheet.get("mp")
        values.update(
            where=_("{map}, {x}, {y}", map=s["map"]["name"], x=int(me.get("x", 0)), y=int(me.get("y", 0))),
            hp=out_of(me.get("hp"), me.get("maxhp")),
            mp=out_of(mp, sheet.get("maxmp")),
            pet=nearby.pet_text(s),
            players=nearby.players_text(s),
            bag=(_("{pct}% full ({load} of {max})", pct=int(100.0 * sheet["load"] / sheet["maxload"]),
                   load=sheet["load"], max=sheet["maxload"]) if sheet.get("maxload", 0) > 0 and sheet.get("load", -1) >= 0
                 else _("Not read yet")),
            drop=(_("{left} left", left=duration_text(sheet["drop_seconds"])) if sheet.get("drop_seconds", -1) >= 0
                  else _("Not read yet")))
        self.show_status(**values)

    def run_text(self, run: Run | None) -> str:
        if not run:
            return _("Not running")
        bits = [duration_text(self.clock.time() - run.started)]
        bot = run.bot
        if bot is not None:
            bits.append(_("{n} kills", n=bot.kills))
            if bot.deaths:
                bits.append(_("{n} deaths", n=bot.deaths))
        return ", ".join(bits)

    def auto_scan(self, name: str, pid: int | None = None) -> Exception | None:
        """Scan a logged-in character into its profile when it has never been scanned or the scan
        is old: the player never has to type skills, potions, beasts or pets in. Blocking: the
        poll calls auto_scan_async instead. What went wrong when the scan failed (it is tried again
        in a minute), else None."""
        when: dict[str, float] = getattr(self, "scanned", {})
        self.scanned = when
        if self.clock.time() - when.get(name, 0) < scan.RESCAN_AFTER:
            return None
        when[name] = self.clock.time()
        pid = self.selected_pid() if pid is None else pid
        try:
            with AgentLink(pid=pid, timeout=5) as a:
                scan.scan_and_save(a, name, self.s.get("game_folder", ""))
        except Exception as e:       # scanning is a convenience; never break the window over it
            carry_on(e, "scanning a character")
            applog.write("auto-scan of %s failed: %r" % (name, e), "WARNING")
            when[name] = self.clock.time() - scan.RESCAN_AFTER + 60     # try again in a minute
            return e
        return None

    def auto_scan_async(self, name: str, pid: int) -> None:
        """The poll's scan, on a worker thread: the status keeps updating while it reads the game."""
        when: dict[str, float] = getattr(self, "scanned", {})
        if not name or name in self.scanning or self.clock.time() - when.get(name, 0) < scan.RESCAN_AFTER:
            return
        self.scanning.add(name)

        def work() -> None:
            try:
                self.auto_scan(name, pid)
            finally:
                self.scanning.discard(name)
        threading.Thread(target=work, daemon=True).start()

    def scan_now(self) -> None:
        name = self.selected_profile()
        if not name:
            error(self, _("Log in to a character in the game first."))
            return
        if self.selected_pid() in self.runs:
            error(self, _("Stop the bot first. It uses the keyboard while it runs."))
            return
        self.scanned = getattr(self, "scanned", {})
        self.scanned.pop(name, None)
        with wx.BusyCursor():
            failed = self.auto_scan(name)
        if failed is not None:      # the scan was tried and failed: never "scanned"
            self.say(_("couldn't scan {name}: {err}", name=settings.profile_display(name), err=failed))
            return
        self.say(_("{name} scanned.", name=settings.profile_display(name)))
