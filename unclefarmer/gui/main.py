"""The main window: three tabs - Bot (games, start and stop, live status), Plans (plans and
scripts), Log.

Several game clients can run at once (the agent lets each one start), and each can run its own
plan: self.runs holds one Run per game process. Start, Stop and the status fields are about the
game selected in the Games list; the Pause key is about the game window in front, if it is one of
ours.
"""

from __future__ import annotations

import os
from collections.abc import Callable

import wx

from .. import applog, messages, paths, settings, shortcuts
from ..clock import CLOCK, Clock
from ..i18n import _
from .common import (Handler, MARGIN, ask, buttons, error, group, guide_text, info, labeled, opens, popup_actions,
                     show_text, tabs, when_destroyed)
from .listgestures import Act, ListGestures
from .mainparts import keys
from .mainparts.alerts import AlertsMixin
from .mainparts.awake import AwakeMixin
from .mainparts.carryon import CarryOnMixin
from .mainparts.chain import ChainMixin
from .mainparts.editing import EditingMixin, active_profile
from .mainparts.games import GamesMixin, closing_game
from .mainparts.gamespeech import GameSpeechMixin
from .mainparts.keys import KeysMixin
from .mainparts.logpane import LogMixin
from .mainparts.lostitems import LostItemsMixin
from .mainparts.results import ResultsMixin
from .mainparts.runs import RunsMixin, idle_waits, names_login, stoppable
from .mainparts.scheduling import SchedulingMixin
from .mainparts.talk import TalkMixin
from .mainparts.transfer import TransferMixin
from .mainparts.updates import UpdatesMixin
from .market import MarketFrame
from .silencer import SilencerDialog
from .. import updater
from ..soundrestore import SoundRestore

HOTKEY_ID = keys.HOTKEY_BASE          # Pause (shortcuts: run_toggle, the first action)
RESULTS_HOTKEY_ID = keys.HOTKEY_BASE + 1   # Shift+Pause (run_speak_front, the second)
BOT_STOP_WAIT = 5.0         # seconds each running bot gets to end when the app closes


def about_text() -> str:
    """Help, About: this copy's version as the update check knows it - a dev build's own number
    (1.2.2-dev.436) from its build.json, not only the release it was built from."""
    return _("Uncle Farmer {v}\nA farming bot for Mist World.", v=updater.installed_version())


def action_menu_states(*, available: bool, running: bool, any_running: bool, has_items: bool,
                       has_messengers: bool, selected: tuple[str, str] | None, stoppable: bool = False,
                       waiting: bool = False, closing: bool = False, login: bool = False) -> dict[str, bool]:
    """The menu availability matrix, kept separate from wx so every game and plan state is testable.
    waiting: the game's character is logged out for a private message's wait, with no run: Pause or go
    on then logs it back in, as the Log back in now button does.
    closing: the selected game is being closed by force already (or was, and its bot is still ending):
    the entry that does it again is greyed meanwhile. It is available with a bot running: that is a game
    it is for.
    login: the plan or script Start would run names its character (runs.names_login): it needs no game
    and no free one."""
    plan = bool(selected and selected[0] == "plan")
    return {
        "run_start": available and not running and has_items or login, "run_stop": running or stoppable,
        "run_pause": running or waiting, "run_stop_all": any_running or stoppable, "run_walk": available and not running,
        "run_schedules": True, "run_autopilot": available and not running and has_items, "run_chain": True,
        "run_disabled": True, "run_results": True, "run_speak_results": True,
        # always there: the command says itself why it can't (an empty favorite, a busy game)
        "run_favorite1": True, "run_favorite2": True, "run_favorite3": True,
        "game_mute": available, "game_unmute": available, "game_mute_all": True, "game_unmute_all": True,
        "game_open": True, "game_force_close": available and not closing,
        "messages_private": True, "messages_chat": available, "messages_reply_last": True,
        "messages_reset": has_messengers, "character_settings": available, "character_bag": available,
        "character_scan": available and not running, "character_other": True,
        "character_export": True, "character_import": True,
        "tools_gem": available and not running, "tools_breaker": available and not running,
        "tools_potions": available and not running,
        "tools_craftgear": available and not running,
        "tools_enhance": available and not running,
        "tools_keyboard": available and not running,
        "tools_chores": available and not running, "tools_gather": available and not running,
        "tools_dungeon": available and not running, "tools_xploss": available and not running,
        "tools_buycoll": available and not running, "tools_transfer": True,
        "tools_silencer": available, "tools_market": available, "tools_bounties": available and not running,
        "tools_construction": True,
        **{key: available and not running for key in ("tools_collection", "tools_shards", "tools_clean",
                                                     "tools_store", "tools_restock", "tools_prices")},
        "plans_new": True, "plans_new_script": True,
        "plans_edit": bool(selected), "plans_duplicate": plan, "plans_delete": bool(selected),
        "plans_export": plan, "plans_import": True,
    }


class MainFrame(GamesMixin, RunsMixin, LogMixin, TalkMixin, ResultsMixin, EditingMixin,
                UpdatesMixin, SchedulingMixin, CarryOnMixin, ChainMixin, TransferMixin, KeysMixin, GameSpeechMixin,
                LostItemsMixin, AwakeMixin, AlertsMixin, wx.Frame):
    """The window, its three tabs and its menus; what each part does is in gui/mainparts."""
    clock: Clock = CLOCK

    def __init__(self, clock: Clock = CLOCK) -> None:
        super().__init__(None, title=_("Uncle Farmer"), size=wx.Size(860, 640))
        self.clock = clock
        self.s = settings.load_app()
        self.runs = {}           # pid -> Run, one per game client
        self.farm_starts = {}    # pid -> (map, x, y) where that game's last farming run started (`home`)
        self.messengers = {}     # pid -> messages.Messenger, private messages of that game
        self.follow_keys = {}    # pid -> pfollow.Keeper, that game's follow key
        self.chats = {}          # pid -> chat.Feed, that game's chat (memory only, never saved)
        self.chat_windows = {}   # pid -> its open Chat window
        self.silencer_windows: dict[int, SilencerDialog] = {}
        self.market_windows: dict[int, MarketFrame] = {}
        self.sound_restorer = SoundRestore(self.sound_restore_failed, self.sound_put_back_failed)
        self.pending_update: updater.ApplyProcess | None = None
        self.games = []          # [(pid, character, map name)]
        self.game_instances = {}
        self.killing_games: set[int] = set()
        self.unavailable_agents = {}  # pid -> (port, secret) for stale or unreachable agent records
        self.items = []          # [("plan"|"script", name)]
        self.log_lines = []      # [(text, important)]
        self.last_line = {}      # pid -> the latest log line of that game's run
        self.silenced = set()    # games this window silenced because game_speech is "always"
        self.always_muted = set()  # those of them that talk again when "always" is left (not the ones the player chose)
        self.voice_fixed = {}    # pid -> what that game's voice player was last told (fix_voice)
        self.keys_allowed = {}   # pid -> whether that game was last told to take other programs' keys (other_keys)
        self.filling = False     # the Games list is being remade: its selection events mean nothing
        self.destroyed = False
        self.snap = None         # (pid, snapshot, when): the last reading of a game
        self.snap_busy = False
        self.scanning = set()    # characters being scanned on a worker thread
        self.pending_logins = {} # profile -> when automatic login opened its client
        self.login_starts = {}   # profile -> LoginStart: a script started by hand, its game being opened
        self.opened_games = {}   # pid -> when this window opened that game
        self.our_games: set[int] = set()   # every game this window opened (a lost run carries on only in one)
        self.hand_games: set[int] = set()  # of those, the ones the player opened from the menu
        self.updating = False
        self.preparing_update = False   # the update copier is being started on a worker (updates.py)
        self.close_reason = ""   # why the window closes, when it isn't the player (teardown.log)
        self.hotkeys: list[int] = []     # the global hotkeys this window holds

        panel = wx.Panel(self)
        root = wx.BoxSizer(wx.VERTICAL)
        self.nb = tabs(panel)
        self.bot_page()
        self.plans_page()
        self.log_page()
        root.Add(self.nb, 1, wx.EXPAND | wx.ALL, MARGIN)
        panel.SetSizer(root)
        self.CreateStatusBar()

        self.load_shortcuts()
        self.build_menu()
        self.Bind(wx.EVT_CLOSE, self.on_close)
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: self.poll(), self.timer)
        self.timer.Start(3000)
        applog.bootup.note("game list timer started (every 3 s)")
        self.start_following_front()
        self.register_hotkeys()

        self.fill_runs()
        self.refresh_games()
        self.update_buttons()
        self.start_schedules()
        self.start_carry_on()
        self.start_keeping_awake()
        self.start_alerts()
        self.game_list.SetFocus()
        wx.CallAfter(self.first_run)

    # ------------------------------------------------------------ tabs
    def bot_page(self) -> None:
        panel = wx.Panel(self.nb)
        box = wx.BoxSizer(wx.VERTICAL)
        self.game_list = labeled(panel, box, _("G&ames:"), lambda w: wx.ListCtrl(
            w, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, size=wx.Size(-1, 110)), 1)
        for i, (title, width) in enumerate(((_("Character"), 200), (_("Map"), 240), (_("Bot"), 300))):
            self.game_list.InsertColumn(i, title, width=width)
        self.game_list.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda e: None if self.filling else self.game_changed())
        self.game_list.Bind(wx.EVT_CONTEXT_MENU, self.game_context_menu)
        self.game_list.Bind(wx.EVT_KEY_DOWN, self.on_game_key)

        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(panel, label=_("Pla&n:")), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.what = wx.Choice(panel, size=wx.Size(320, -1))
        self.what.SetName(_("Plan"))
        row.Add(self.what, 1, wx.RIGHT, 12)
        self.what.Bind(wx.EVT_CHOICE, lambda e: self.update_buttons())   # (a login script starts more places)
        self.start_btn = wx.Button(panel, label=_("&Start"))
        self.pause_btn = wx.Button(panel, label=_("&Pause"))
        self.stop_btn = wx.Button(panel, label=_("S&top"))
        row.Add(self.start_btn, 0, wx.RIGHT, 8)
        row.Add(self.pause_btn, 0, wx.RIGHT, 8)
        row.Add(self.stop_btn)
        box.Add(row, 0, wx.EXPAND | wx.TOP, 12)
        self.start_btn.Bind(wx.EVT_BUTTON, lambda e: self.start())
        self.pause_btn.Bind(wx.EVT_BUTTON, lambda e: self.toggle_pause())
        self.stop_btn.Bind(wx.EVT_BUTTON, lambda e: self.stop())

        f = group(panel, box, _("Status"))
        self.fields = {}
        for key, label in (("activity", _("Activity:")), ("where", _("Location:")), ("hp", _("HP:")),
                           ("mp", _("MP:")), ("pet", _("Pet:")), ("players", _("Players near:")),
                           ("bag", _("Bag:")), ("drop", _("Drop time:")),
                           ("run", _("This run:"))):
            self.fields[key] = f.readonly(label)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(box, 1, wx.EXPAND | wx.ALL, 12)
        panel.SetSizer(outer)
        self.nb.AddPage(panel, _("Bot"))

    def plans_page(self) -> None:
        panel = wx.Panel(self.nb)
        box = wx.BoxSizer(wx.VERTICAL)
        row = wx.BoxSizer(wx.HORIZONTAL)
        left = wx.BoxSizer(wx.VERTICAL)
        self.plan_list = labeled(panel, left, _("Plans and &scripts:"), lambda w: wx.ListBox(w, size=wx.Size(280, -1)), 1)
        row.Add(left, 2, wx.EXPAND | wx.RIGHT, 12)
        right = wx.BoxSizer(wx.VERTICAL)
        self.summary = labeled(panel, right, _("Summary:"), lambda w: wx.TextCtrl(
            w, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_DONTWRAP), 1)
        row.Add(right, 3, wx.EXPAND)
        box.Add(row, 1, wx.EXPAND)
        buttons(panel, box, (opens(_("&New plan")), lambda e: self.new_plan()),
                (opens(_("New sc&ript")), lambda e: self.new_script()))
        self.plan_list.Bind(wx.EVT_LISTBOX, lambda e: self.show_summary())
        self.plan_gestures = ListGestures(self.plan_list, self.plan_actions(), hold_enter=True,
                                          empty_enter=lambda: self.new_plan())
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(box, 1, wx.EXPAND | wx.ALL, 12)
        panel.SetSizer(outer)
        self.nb.AddPage(panel, _("Plans"))

    def log_page(self) -> None:
        panel = wx.Panel(self.nb)
        box = wx.BoxSizer(wx.VERTICAL)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(panel, label=_("Sho&w:")), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        self.log_filter = wx.Choice(panel, choices=[_("Everything"), _("Important events only")])
        self.log_filter.SetName(_("Show"))
        self.log_filter.SetSelection(0)
        self.log_filter.Bind(wx.EVT_CHOICE, lambda e: self.show_log())
        row.Add(self.log_filter)
        box.Add(row)
        self.log_box = labeled(panel, box, _("&Log:"), lambda w: wx.TextCtrl(
            w, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2), 1)
        buttons(panel, box, (_("Cop&y all"), lambda e: self.copy_log()), (_("Cl&ear"), lambda e: self.clear_log()),
                (_("&Open the log folder"), lambda e: os.startfile(_logs())))
        self.log_box.Bind(wx.EVT_CONTEXT_MENU, self.log_context_menu)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(box, 1, wx.EXPAND | wx.ALL, 12)
        panel.SetSizer(outer)
        self.nb.AddPage(panel, _("Log"))

    # ------------------------------------------------------------ menus
    def build_menu(self) -> None:
        """The menus, every entry under its action's label (unclefarmer/shortcuts.py) with the keys
        the player gave it, and the accelerators of those that work in Uncle Farmer only."""
        bar = wx.MenuBar()
        if not hasattr(self, "shortcut_table"):
            self.shortcut_table = shortcuts.defaults()
        self.action_items: dict[str, wx.MenuItem] = {}
        self.action_handlers: dict[str, Handler] = {}
        self.action_ids: dict[str, int] = {}
        self.menu_bases: dict[str, tuple[wx.MenuItem, str]] = {}
        # an action can have a second entry in another menu (Force-close this game is in the game's menu and in
        # Game): action id -> [(entry, its label without keys)]. The first entry made is the action's own (its
        # command id takes the keys); the others only look and do the same.
        self.action_copies: dict[str, list[tuple[wx.MenuItem, str]]] = {}
        dialog_opens = {"help_changelog", "file_shortcuts"}

        def command(action_id: str, handler: Handler) -> tuple[str, Handler]:
            return action_id, handler

        def add(menu: wx.Menu, entries: list[tuple[str, Handler]], *, context: bool = False) -> None:
            # No separator lines: a screen reader counts each one as an entry, so a menu of four
            # read "1 of 5".
            for action_id, handler in entries:
                base = _(shortcuts.BY_ID[action_id].label)
                if action_id in dialog_opens:
                    base = opens(base)
                item = menu.Append(wx.ID_ANY, keys.menu_label(self, action_id, base))
                bound = self.context_handler(item, handler, action_id) if context else handler
                self.Bind(wx.EVT_MENU, bound, item)
                if action_id in self.action_items:
                    self.action_copies.setdefault(action_id, []).append((item, base))
                    continue
                self.action_items[action_id] = item
                self.action_handlers[action_id] = bound
                self.action_ids[action_id] = item.GetId()
                self.menu_bases[action_id] = (item, base)

        self.context_menu = wx.Menu()

        def menu(title: str, entries: list[tuple[str, Handler]], *, context: bool = False) -> wx.Menu:
            result = wx.Menu()
            add(result, entries, context=context)
            if context:
                self.context_menu.AppendSubMenu(result, title)
            else:
                bar.Append(result, title)
            return result

        tools_menu = menu(_("&Tools"), [command("tools_gem", lambda e: self.open_tool("gem")),
                           command("tools_breaker", lambda e: self.open_tool("break")),
                           command("tools_potions", lambda e: self.open_tool("potions")),
                           command("tools_craftgear", lambda e: self.open_tool("craftgear")),
                           command("tools_enhance", lambda e: self.open_tool("enhance")),
                           command("tools_chores", lambda e: self.open_tool("chores")),
                           command("tools_gather", lambda e: self.open_tool("gather")),
                           command("tools_dungeon", lambda e: self.open_tool("dungeon")),
                           command("tools_xploss", lambda e: self.open_tool("xploss")),
                           command("tools_market", lambda e: self.open_market()),
                           command("tools_buycoll", lambda e: self.open_tool("buycoll")),
                           command("tools_transfer", lambda e: self.open_transfer()),
                           command("tools_bounties", lambda e: self.open_tool("bounties")),
                           command("tools_construction", lambda e: self.open_construction_scan()),
                           command("tools_collection", lambda e: self.sell_collection_now()),
                           command("tools_shards", lambda e: self.sell_shards_now()),
                           command("tools_clean", lambda e: self.clean_bag_now()),
                           command("tools_store", lambda e: self.store_items_now()),
                           command("tools_restock", lambda e: self.restock_now()),
                           command("tools_prices", lambda e: self.update_shard_prices_now()),
                           command("tools_silencer", lambda e: self.open_silencer()),
                           command("tools_keyboard", lambda e: self.open_tool("keyboard"))],
                          context=True)
        character = menu(_("&Character"), [command("character_settings", lambda e: self.edit_profile()),
                                             command("character_bag", lambda e: self.edit_bag()),
                                             command("character_scan", lambda e: self.scan_now()),
                                             command("character_other", lambda e: self.edit_other_profile()),
                                             command("character_export", lambda e: self.export_character_settings()),
                                             command("character_import", lambda e: self.import_character_settings())],
                         context=True)
        menu(_("&File"), [command("file_settings", lambda e: self.open_setup()),
                          command("file_shortcuts", lambda e: self.open_shortcuts()),
                          command("file_logs", lambda e: os.startfile(_logs())),
                          command("file_results", lambda e: self.open_results_folder()),
                          command("file_exit", lambda e: self.Close())])
        menu(_("&View"), [command("view_bot", lambda e: self.go_tab(0)),
                          command("view_plans", lambda e: self.go_tab(1)),
                          command("view_log", lambda e: self.go_tab(2))])
        run_menu = menu(_("&Run"), [command("run_start", lambda e: self.start_from_tab()),
                         command("run_favorite1", lambda e: self.start_favorite(1)),
                         command("run_favorite2", lambda e: self.start_favorite(2)),
                         command("run_favorite3", lambda e: self.start_favorite(3)),
                         command("run_stop", lambda e: self.stop()),
                         command("run_pause", lambda e: self.toggle_pause()),
                         command("run_stop_all", lambda e: self.stop_all()),
                         command("run_walk", lambda e: self.walk()),
                         command("run_schedules", lambda e: self.open_schedules()),
                         command("run_autopilot", lambda e: self.open_autopilot()),
                         command("run_chain", lambda e: self.open_chain()),
                         command("run_disabled", lambda e: self.open_disabled()),
                         command("run_results", lambda e: self.show_results()),
                         command("run_speak_results", lambda e: self.speak_results())],
                        context=True)
        # The game's own command, last in its menu (the submenus are about what to do with it). It ends the game's
        # program, as the Games list's Delete and Shift+Delete do, but it ASKS first, as Delete does, wherever it is
        # reached from (both menu entries and a key given to it): a popup menu opens with nothing chosen, so Up (the
        # last entry) or its letter followed by Enter, or a slip of a key given to it, must not end a game with no
        # question. Shift+Delete in the list is the one way that doesn't ask: a deliberate chord, by design, and it
        # says what it did. The Game menu has the command too. The letter of a command in a popup menu does it at
        # once, so its letter (I) is one no other entry of either menu has in any language, and none that a player
        # types to reach T, C or R.
        def close_game(_event: wx.CommandEvent) -> None:
            self.force_close_game(ask=True)
        add(self.context_menu, [command("game_force_close", close_game)], context=True)
        game_menu = menu(_("&Game"), [command("game_mute", lambda e: self.set_game_speech(False)),
                         command("game_unmute", lambda e: self.set_game_speech(True)),
                         command("game_mute_all", lambda e: self.set_game_speech(False, every=True)),
                         command("game_unmute_all", lambda e: self.set_game_speech(True, every=True)),
                         command("game_next", lambda e: self.next_game()),
                         command("game_previous", lambda e: self.next_game(-1)),
                         command("game_status", lambda e: self.speak_status()),
                         command("game_show", lambda e: self.show_game()),
                         command("game_force_close", close_game),
                         command("game_open", lambda e: self.open_client())])
        messages_menu = menu(_("&Messages"), [command("messages_private", lambda e: self.edit_messages()),
                         command("messages_chat", lambda e: self.open_chat()),
                         command("messages_reply_last", lambda e: self.reply_last()),
                         command("messages_reset", lambda e: self.forget_answered())])
        self.action_menus = {"run": run_menu, "game": game_menu, "messages": messages_menu,
                             "character": character, "tools": tools_menu}
        for current in self.action_menus.values():
            current.Bind(wx.EVT_MENU_OPEN, self.sync_action_menus)
        menu(_("&Help"), [command("help_quick", lambda e: show_text(self, _("Quick guide"), GUIDE)),
                          command("help_user_guide", lambda e: self.open_user_guide()),
                          command("help_shortcuts", lambda e: show_text(self, _("Keyboard shortcuts"),
                                                                         shortcuts_text(self.shortcut_table))),
                          command("help_game", lambda e: show_text(self, _("How the game works"),
                                                                   guide_text("GAME_GUIDE.md"))),
                          command("help_scripting", lambda e: show_text(self, _("Script guide"), guide_text("SCRIPTING.md"))),
                          command("help_commands", lambda e: self.script_help()),
                          command("help_trusted",
                                  lambda e: show_text(self, _("Commands for trusted players"), messages.__doc__ or "")),
                          command("help_changelog", lambda e: self.show_changelog()),
                          command("help_updates", lambda e: self.check_updates()),
                          command("help_contact", lambda e: self.contact_developer()),
                          command("help_report", lambda e: self.prepare_report()),
                          command("help_telegram", lambda e: self.join_telegram()),
                          command("help_about", lambda e: info(self, about_text()))])
        self.SetMenuBar(bar)
        # the actions without a menu entry: the Plans tab's keys, and Pause and Shift+Pause
        unlisted: list[tuple[str, Handler]] = [("plans_edit", lambda e: self.edit_selected()),
                                               ("plans_duplicate", lambda e: self.copy_plan()),
                                               ("plans_new", lambda e: self.new_plan()),
                                               ("plans_new_script", lambda e: self.new_script()),
                                               ("run_toggle", lambda e: self.toggle()),
                                               ("run_speak_front", lambda e: self.speak_results(front=True))]
        for action_id, handler in unlisted:
            command_id = wx.Window.NewControlId()
            self.Bind(wx.EVT_MENU, handler, id=command_id)
            self.action_handlers[action_id] = handler
            self.action_ids[action_id] = command_id
        keys.install_accelerators(self)
        when_destroyed(self, self.destroy_context_menu)
        self.sync_action_menus()

    def context_handler(self, item: wx.MenuItem, handler: Handler, action_id: str) -> Handler:
        """Popup choices and their accelerators share the current selection's availability checks. An
        accelerator reaches a greyed entry too (the popup menus are not in the menu bar, so Windows
        doesn't hold the key back): it says so, as the keys that work from anywhere do."""
        def invoke(event: wx.CommandEvent) -> object:
            self.sync_action_menus()
            if item.IsEnabled():
                return handler(event)
            keys.say_cannot_use(action_id)
            return None
        return invoke

    def destroy_context_menu(self) -> None:
        """The game's menu is in no menu bar, so it does not go with the window by itself."""
        self.context_menu.Destroy()

    def sync_action_menus(self, event: wx.MenuEvent | None = None) -> None:
        """Make every selection-dependent menu action agree with the focused game and plan."""
        pid = self.selected_pid()
        running = pid in self.runs
        available = pid is not None
        selected = self.active_item()
        waiting_bot = getattr(self, "waiting_bot", None)      # (a stand-in window has none)
        # Stop every bot also cancels the runs waiting to carry on (a game closed by hand stays closed),
        # the schedules waiting for a game and the `wait`s with no run
        enabled = action_menu_states(available=available, running=running,
                                     any_running=bool(self.runs) or bool(getattr(self, "carry_queue", []))
                                     or bool(getattr(self, "carry_closing", ()))
                                     or bool(getattr(getattr(self, "scheduler", None), "waiting", None))
                                     or bool(idle_waits(self)),
                                     has_items=bool(self.items), has_messengers=bool(self.messengers), selected=selected,
                                     stoppable=stoppable(self, pid) or getattr(self, "chain_state", None) is not None
                                     or getattr(self, "transfer_job", None) is not None,
                                     waiting=waiting_bot is not None and waiting_bot(pid) is not None,
                                     closing=closing_game(self, pid), login=names_login(self, selected))
        copies = getattr(self, "action_copies", {})        # (a stand-in window has none)
        for key, value in enabled.items():
            if key in self.action_items:
                self.action_items[key].Enable(value)
            for entry, _base in copies.get(key, ()):
                entry.Enable(value)
        if event is not None:
            event.Skip()

    def game_context_menu(self, event: wx.ContextMenuEvent) -> None:
        pos = event.GetPosition()
        if pos != wx.DefaultPosition:
            index, _flags = self.game_list.HitTest(self.game_list.ScreenToClient(pos))
            if index != wx.NOT_FOUND:
                state = wx.LIST_STATE_SELECTED | wx.LIST_STATE_FOCUSED
                self.game_list.SetItemState(index, state, state)
        self.sync_action_menus()
        try:
            self.game_list.PopupMenu(self.context_menu)
        finally:
            if not self.game_list.IsBeingDeleted():
                self.game_list.SetFocus()

    def plan_actions(self) -> list[Act]:
        """What the Plans list can do, for its keys and its menu (Applications key). The keys written beside
        an entry are the ones the player gave the action, read when the menu opens (they can change at any
        time); Enter, Delete and the double click are the list's own."""
        def keys(action_id: str) -> Callable[[], str | None]:
            return lambda: self.shortcut_table[action_id].keys or None      # none given: the list's own key

        def is_plan() -> bool:
            item = self.listed_item()
            return bool(item and item[0] == "plan")

        def can_run() -> bool:
            free = self.selected_pid() is not None and self.selected_pid() not in self.runs
            return free or names_login(self, self.listed_item())
        return [
            Act("", _("&Run selected"), lambda: self.start(item=self.listed_item()), can=can_run, shown=""),
            Act("edit", _("&Edit"), lambda: self.edit_selected(), shown=keys("plans_edit")),
            Act("", _("D&uplicate"), lambda: self.copy_plan(), can=is_plan,
                shown=lambda: self.shortcut_table["plans_duplicate"].keys),
            Act("", _("E&xport"), lambda: self.export_plan(), can=is_plan, shown=""),
            Act("remove", _("&Delete"), lambda: self.delete_selected()),
            Act("add", _("&New plan"), lambda: self.new_plan(), bound=False,
                shown=lambda: self.shortcut_table["plans_new"].keys),
            Act("", _("New &script"), lambda: self.new_script(), needs_row=False,
                shown=lambda: self.shortcut_table["plans_new_script"].keys),
            Act("", _("&Import"), lambda: self.import_plan(), needs_row=False, shown=""),
            Act("", _("Set as favorite &1"), lambda: self.set_favorite(1), shown=""),
            Act("", _("Set as favorite &2"), lambda: self.set_favorite(2), shown=""),
            Act("", _("Set as favorite &3"), lambda: self.set_favorite(3), shown=""),
        ]

    def log_context_menu(self, _event: wx.ContextMenuEvent) -> None:
        start, end = self.log_box.GetSelection()
        popup_actions(self.log_box, [
            (_("Copy &selection"), lambda e: self.copy_log_selection(), start != end),
        ])

    def join_telegram(self) -> None:
        from .contact import join_telegram
        join_telegram(self)

    def contact_developer(self) -> None:
        from .contact import ContactDialog
        with ContactDialog(self) as d:
            d.ShowModal()

    def prepare_report(self) -> None:
        """Help, Prepare a report: the chosen days' logs, the agent's, profiles, plans and settings
        in one zip (report.py), saved where the player says; built off the window's thread."""
        from .reportdialog import prepare_report
        prepare_report(self)

    def open_silencer(self) -> None:
        pid = self.selected_pid()
        if pid is None:
            return
        window = self.silencer_windows.get(pid)
        if window is None:
            name = self.character(pid)
            def closed() -> None:
                self.silencer_windows.pop(pid, None)
            window = SilencerDialog(self, pid, settings.profile_display(name) if name else None, closed)
            self.silencer_windows[pid] = window
        saved = waits = False
        try:
            saved = window.ShowModal() == wx.ID_OK
            waits = saved and bool(getattr(window, "deferred", False))     # (read before the window goes)
        finally:
            if window:
                window.finish()
                window.Destroy()
        if waits:       # saved, but a script is muting this game's sounds: the rules go in when it ends
            self.say(_("Sound settings saved. A script is muting this game's sounds: the mute rules are applied "
                       "when it ends."))
        elif saved:     # the dialog only closes with OK once the list is saved and applied: say so
            self.say(_("Sound settings saved and mute rules applied."))

    def open_market(self) -> None:
        """Tools, Market searcher and buyer: one window per game, left open beside it."""
        pid = self.selected_pid()
        if pid is None:
            error(self, _("No game found. Start Mist World first."))
            return
        name = active_profile(self)
        if not name:
            error(self, _("Log in to the character in the game first."))
            return
        window = self.market_windows.get(pid)
        if window is not None and window.profile and not settings.is_profile_of(name, window.profile):
            window.Close()              # another character came in on that game: its own window
            window = None
        if window is None:
            window = MarketFrame(self, pid, settings.profile_display(name), profile=name)
            self.market_windows[pid] = window
        window.Show()
        window.Raise()

    def go_tab(self, i: int) -> None:
        self.nb.SetSelection(i)
        (self.game_list, self.plan_list, self.log_box)[i].SetFocus()

    def _stop_timers(self) -> None:
        down = applog.teardown
        with down.step("stop the game list timer", must=False):
            self.timer.Stop()
        for name, what in (("schedule_timer", "schedules"), ("carry_timer", "carry-on"), ("chain_timer", "character chain"),
                           ("transfer_timer", "arnebia transfer"), ("focus_timer", "game speech"),
                           ("login_timer", "login scripts"), ("awake_timer", "keep awake"), ("alert_timer", "alerts")):
            timer: wx.Timer | None = getattr(self, name, None)   # none if the window never got that far
            if timer is not None:
                with down.step("stop the %s timer" % what, must=False):
                    timer.Stop()
        release: Callable[[], None] | None = getattr(self, "stop_keeping_awake", None)
        if release is not None:
            with down.step("let the computer sleep again", must=False):
                release()
        close_alerts: Callable[[], None] | None = getattr(self, "close_alerts", None)
        if close_alerts is not None:
            with down.step("close the notifications", must=False):
                close_alerts()

    def on_close(self, evt: wx.CloseEvent) -> None:
        """Stop what runs, let go of the hotkeys and the timer, and go. Each step is in
        teardown.log; one that fails is written down there and the others still happen, so the
        window always closes. __main__ writes the END once the main loop is over."""
        down = applog.teardown
        down.begin("close requested (%s)" % (self.close_reason or (
            "the window" if evt.CanVeto() else "Windows is ending the session")))
        if getattr(self, "preparing_update", False) and evt.CanVeto():
            # the copier is being started (updates.py): the window closes by itself once it is ready,
            # and a close now would leave a paused copier nobody authorizes or cancels
            evt.Veto()
            self.say(_("The update is being prepared: Uncle Farmer closes by itself in a moment."))
            down.end("cancelled: an update is being prepared")
            return
        if self.runs:
            if not ask(self, _("A bot is running. Stop it and quit?")):
                evt.Veto()
                down.end("cancelled: the player kept the bots running")
                return
            runs = list(self.runs.values())
            with down.step("ask %d bot%s to stop" % (len(runs), "" if len(runs) == 1 else "s"), must=False):
                for run in runs:
                    run.app_closing = True      # not the player's Stop: the run's place is kept
                    run.stop()
            with down.step("wait for the bots to end", must=False):
                for run in runs:
                    run.join(BOT_STOP_WAIT)
                    if run.is_alive():
                        down.problem("the bot of game %d still runs after %g s" % (run.pid, BOT_STOP_WAIT))
        pending = getattr(self, "pending_update", None)
        if pending is not None and evt.CanVeto() and (any(run.is_alive() for run in self.runs.values())
                                                     or pending.process.poll() is not None):
            evt.Veto()
            self.say(_("The update can't start now, a bot is still stopping or the update program stopped. "
                       "Uncle Farmer stays open: close it again in a moment."))
            down.end("update cancelled: shutdown is not safe (a bot is still running or the copier stopped)")
            return
        with down.step("ask the private messages and chat readers to stop", must=False):
            for m in (*self.messengers.values(), *self.follow_keys.values()):
                m.stop()
            for f in self.chats.values():
                f.stop()
        with down.step("stop the sound readers", must=False):
            restorer = getattr(self, "sound_restorer", None)
            if restorer is not None:
                restorer.close()
            windows: list[wx.Window] = [*getattr(self, "silencer_windows", {}).values(),
                                        *getattr(self, "market_windows", {}).values()]
            for window in windows:
                window.Close()
        back = getattr(self, "speech_back", None)
        if back is not None:
            with down.step("let the games silenced while not in front talk again", must=False):
                back()
        with down.step("release the hotkeys", must=False):
            for hotkey in self.hotkeys:
                if not self.UnregisterHotKey(hotkey):
                    down.problem("Windows didn't take back hotkey %#x" % hotkey)
        self._stop_timers()
        with down.step("destroy the window", must=False):
            self.destroyed = self.Destroy()  # only successful destruction authorizes the paused updater


def _logs() -> str:
    return paths.LOGS


def shortcuts_text(table: shortcuts.Table) -> str:
    """Help, Keyboard shortcuts: the keys as the player has them (File, Keyboard shortcuts changes
    them), then the keys of each list and editor, which stay as they are."""
    lines = [_("KEYBOARD SHORTCUTS"), "", _("Change them in File, Keyboard shortcuts, or in {file}.",
                                             file=shortcuts.file_path()), ""]
    for where, title in ((shortcuts.EVERYWHERE, _("Anywhere, even inside the game")),
                         (shortcuts.IN_GAMES, _("In Uncle Farmer and in the games only")),
                         (shortcuts.IN_APP, _("In Uncle Farmer's main window"))):
        lines.append(title)
        rows = [(table[a.id].keys, shortcuts.label(a)) for a in shortcuts.ACTIONS
                if table[a.id].keys and table[a.id].where == where]
        lines += ["  %-20s%s" % row for row in rows] or ["  " + _("none")]
        lines.append("")
    lines.append(_("A key that works from anywhere acts on the game in front when it is one of yours (the Games "
                   "list selects it), and from any other program on the game selected in the list. The keys "
                   "about the selected game (the next or previous one, its status, its window) keep the "
                   "selection, so the next game, then the next, goes round the list even from inside a game."))
    lines.append(_("Ctrl+Tab moves between the main window's tabs."))
    return "\n".join(lines) + "\n\n" + SHORTCUTS


SHORTCUTS = """Games list
  Delete              Ask, then close the selected game by force
  Shift+Delete        Close the selected game by force at once, without asking (it says "Game closed by force")
  Applications key    The game's menu: Tools, Character and Run submenus, and Force-close this game (it asks first)
  Shift+F10           The same context menu; arrows open submenus, Escape closes them

Plans tab
  Enter               Edit the selected plan or script
  Delete              Delete it
  Applications key    Its menu: Run selected, Edit, Duplicate, Export, Delete, New, Import

Log tab
  Applications key    Copy the selected text

Every list you edit (the same keys in all of them)
  Enter               The list's main action: edit the entry (or what the list is for)
  Delete              Remove the entry (it asks first where the removal is saved at once)
  F2                  Rename the entry, where it can be renamed
  Ctrl+N              Add an entry
  Alt+Up, Alt+Down    Move the entry up or down
  Alt+Left, Alt+Right Move the entry to the list beside it (the bag's lists, the Sound Silencer)
  Ctrl+Space          Turn the entry on or off, where it has that choice
  Applications key    The list's menu, with every action of the list and its key
  A key that can't be used now says so, and a removal, a move or a switch is said aloud.

Plan editor, Farming spots
  Enter               Edit the selected spot
  Delete              Remove it
  Applications key    Its menu: Add, Edit, Move up, Move down, Remove

Schedules
  Enter               Edit the selected schedule
  Delete              Delete it
  Ctrl+Space          Turn it on or off
  Applications key    Its menu: Add, Edit, Turn on or off, History, Delete

Disabled items
  Enter               Enable the selected item again
  Delete              Keep it disabled
  Applications key    Its menu: Enable again, Choose another, Open where it is set, Keep disabled

Gathering, Gangs and Your places
  Delete              Remove the selected gang or place
  Ctrl+N              Add a gang by its name, or the place where you stand
  Applications key    Its menu: add, move a gang up or down, rename or remove a place

Bag and supplies, Shards and Other items
  Alt+Left, Alt+Right Move the selected item to the list beside it
  Applications key    Move the selected item to any other list

Script editor
  F1                  Script commands
  F5                  Check the script
  Ctrl+F              Find a text
  F3, Shift+F3        The next match, the one before
  Ctrl+S              Save
"""


GUIDE = """UNCLE FARMER - QUICK GUIDE

1. FIRST TIME
File, Settings, Game tab: choose the Mist World folder (or press "Find the running game" while it
runs), then press Install and restart the game. Do this once per computer.

2. YOUR CHARACTER
Select your game in the Games list and press the Applications key or Shift+F10, or right-click it.
Its context menu holds Tools, Character and Run, and the command Force-close this game (it ends
the program of a game that no longer answers, after a question, as Delete in the list does;
Shift+Delete in the list does it with no question). These submenu names are used throughout this
guide. Their keyboard shortcuts still work without opening the menu. Game and Messages stay in the
menu bar for sound, chat and private messages; Game has Force-close this game too.
Log in to the game. The bot scans the character by itself: class, skills, keys, potions, fusion
beasts and pets. Character, Settings (Ctrl+P) holds the choices that are yours to make: how to
fight, which potion, which beast, which pets. Keys and timings are under Advanced; most players
never need them.

3. THE BAG
Character, Bag and supplies (Ctrl+B). Shards tab: sort every shard into Throw away, Keep, Store or
Sell with the Move to entries of each list's menu (the Applications key or Shift+F10; there are no
buttons for it). To make gems, use Tools, Gem Maker. Other items: Keep, Store, Sell or Throw away.
Supplies: tick the potions and food to refill, and from where; potions are bought only with the
arnebia above your reserve ("Never spend arnebia below", on that page, the same number the tools
use). Full bag: what happens when the bag is full, and stopping when the day's drop time runs out.

EVERY LIST
The lists you edit all answer to the same keys: Enter edits, Delete removes, F2 renames, Ctrl+N adds,
Alt+Up and Alt+Down move, Ctrl+Space turns on or off, and the Applications key opens a menu with every
action of the list (Help, Keyboard shortcuts has the table). A key that can't be used now says so.

TOOLS
Tools, Buy collection items (Ctrl+Shift+L): at the market, the collection lots of the items you tick
(fish, ore, herbs), cheapest first, never above the most a unit you set, up to your day's count (the
game allows 500 a day, counted from 00:00 GMT). Check only says what it would buy. It can sell all the
bag's collection of the kinds bought (except what you keep) to the town's buyers when done, and when
the bag is too heavy.
Tools, Gem Breaker (Ctrl+Shift+B): break the gem colours you tick, up to the level you allow, into
shards, and if you want the Weapon or Equipment Enhance Crystals too (they cost arnebia). It can't be
undone: the window shows what would go, and asks before it starts.
Tools, Potion Maker (Ctrl+Shift+O): the gang Pharmacist makes potions from Bloods and Pelts and
fuses 5 of a size into 1 of the next (Small to Medium to Large, for free). Say how many of each potion
you want in the bag; for Medium and Large choose between making them from Smalls and fusing (usually
cheaper) or making them from their own recipe. Missing materials come from the town storehouse and
the market, cheapest lots first and never above the most a piece you set for each material. Check
only reads the real fees and says what it would do.
Tools, Craft equipment (Ctrl+Shift+Q): a list of equipment pieces (level, class, piece, the
recipe's quality, how many) crafted at your gang's Equipment Maker or a city blacksmith. A normal
recipe makes any grade, crude to legendary; tick the grades to throw away and the ones that end a
line, and keep the pieces with a bonus. Missing materials come from the storehouse and the market.
Check only reads the fees and spends nothing.
Tools, Gem Maker (Ctrl+G): make a gem (choose which, its level and how many, or as many as you
can; it gets more Level 1 shards from the storehouse or the Shard Market when you let it), or make
the most of your bag (every shard into gems, then every colour up as far as it goes). Tools, Equipment Enhancer (Ctrl+Shift+E): your
equipment up to +N (+12 at most), with protection runes; it makes the Enhance Crystals from crystal
shards it takes from the storehouse or buys at the Shard Broker, keeps a stock of them in the bag
if you want, and makes more when they run out. Use
your own gang's craftsmen (cheaper), another gang's by its name, or the nearest city's. Press Check only first: the bot walks there,
reads the real prices and chances, says what it would do, and spends nothing.
Tools, Daily chores (Ctrl+Shift+D): once a game day (from 00:00 GMT), whichever you tick: the bank's
incomes, the free rebirths of the pet you choose, Contribution Chests from Guard Captain Suke, the gang
donation, up to two construction builds a day (what the gang is building now, the inner hall's posts,
its highlands), feeding the gang's breed beast at the Animal Shed, the daily shot of the turrets you
keep, and the secret room. Check only walks to each one and reads its menus, spending nothing. Sharing
arnebia in a secret room: once in each half hour, 5 a day; the bot goes in just before a half hour,
shares, shares again as it starts, and leaves, and while farming it leaves for that and comes back by
itself. Tick "At the start of every plan or script run, first do the day's chores not done yet" and
each such run does them first: a chore that couldn't finish is tried again by the next one.
Tools, Hunting bounties: after your character landed the killing blow on a boss, ask the officers
you tick for what they pay. Each officer pays for bosses of his own.
Tools, Construction scanner: read how far your gang's Magic Cannon, Supply Camp and highland defences
are, without repairing anything; a gang elder can publish it as an announcement, a broadcast or a
system message, or several of them at once. "Highlands first" lists the highlands before the camps.
Tools, Gathering (Ctrl+Shift+F): fishing, mining or collecting herbs, whichever skill the character
has. First gangs' Lakes, Mining Areas or Herbal Gardens: your own gang's and other gangs' by name,
in the order you list them (each once a game day, half an hour inside), then outside: at a place of your own (stand where you gather by hand and press "Add where I stand")
or one the bot knows, the best area for your level. It fights whatever attacks it, starts again,
sells the collection to the Aquaculture, Ore or Herb Buyer when the bag is full and comes back (with
the "Items with no rule" box ticked in the character's settings, an item you never set a rule for stays
in the bag when it was there before the run began), and stops when Vitality runs out.
The game's Tools submenu (select it in the Games list, then the Applications key or Shift+F10) runs these
jobs right away. Sell the collection now: sells it from wherever you are. Sell shards now: sells
the shards the bag manager says to sell, at this city's Shard Market (or the nearest one). Clean
the bag now: throws away, where you stand, only what is on the bag manager's throw-away list,
after you say yes. Update shard prices: reads the nearest Shard Market's prices into the price
list the bag manager and the results use; a price that can't be read keeps its old value. Store
items now: puts into the storehouse what is on the bag manager's storage list (Move to
storehouse), keeping what each rule keeps, and nothing else. Restock now: fills the enabled
supplies to their targets, withdrawing or buying only what is missing, even when they are not
down to their refill points yet.
Character, Settings, Triggers: two ordered lists of jobs, Before farming and After farming. Add a
job (any of these, Gathering, a script of yours), put the jobs in the order you want and switch each
one on or off: the enabled ones run by themselves, in that order, before farming starts and after
it ends.
Tools, Dungeons (Ctrl+Shift+G): Spider cave, Scorpion Cave, Bottomless pit or White Bone Cave,
one a game day, for as many
kills as their 15 minutes give. Before setting out it tops up what you set on the Supplies tab (the
pet's blue potions and Rice Rolls, your blue and red potions) from the storehouse or the shop (potions only with
the arnebia above your reserve; what is still short is said, and the Supplies tab says whether to go anyway); then
it rides to the entrance, goes in, goes round the whole cave fighting whatever is in reach (the
attack that does the most damage, area skills counted for every monster they hit; only the few area
skills with no damage figure, Blizzard and Icicle, wait for the number of monsters you set;
potions instead of resting, the pet kept out and fed) until
the game moves it out, and ends where the Where to end tab says, as a plan does.
Tools, XP loser (Ctrl+Shift+X): for a character that shouldn't level up. Say how much experience
the next level should need at least (a goal in total), or how much to lose on each pass (each
time the tool runs: its Start, a list step, a script line, a scheduled day); the bot finds a guard - in sight, where
one was seen before, or in the nearest town - switches the PK mode to all mode, hits the guard once
and lets it kill the character (no potions, heals or fighting back), respawns in the city and goes
again until the character sheet says so, or after the most deaths you allow. Each death costs a
little less than the last: after three it says how many more it will take, and it stops when a
death costs too little or the level can't reach your number. The pet is put away
first and the PK mode put back at the end. Not for a black-name character: it can lose worn gear
when it dies. The Triggers tab can run it before or after farming.
Tools, Market searcher and buyer (Ctrl+Shift+K): what players sell at the marketplace, by
category, with lots, cheapest and usual prices. Refresh the market list reads it all (a minute or
two). Search by item, cheapest first, by seller ID or browse; tick lots in Results and Buy (one
question names the gold coins in all; lots in their first hour are never bought).

UPDATES
At start Uncle Farmer looks on GitHub for a new version; if there is one it says what's new and
asks. Yes: it downloads it, closes, updates and starts again, keeping your characters, plans,
scripts and settings. Close the games and stop the bots first. Help, Check for updates looks any
time; Settings, Updater turns the start-up check off and picks the release channel.

WALKING
Run, Walk to a dungeon or map (Ctrl+W). Dungeon entrance tab: the dungeons whose entrance NPC the
bot knows (a teleport circle or the NPC at the cave mouth); it walks up to the NPC and, if you
like, opens its menu so you choose. Map tab: any map of the open world (the ones you can walk to and
back from; closed maps and the maps inside dungeons aren't listed), or a cell on it. Show the route says the way
before you go. The whole way it rides your fastest Swift fusion beast, in towns and through
monster ground alike, and it doesn't stop to fight; potions still keep your HP up. Pause stops it.

4. A PLAN
Plans tab, New plan (Ctrl+N). Three tabs, three questions. Where to farm: one or more farming spots
(a map, how to move around, which monsters); with several, it goes round them in turn or through
them once. When to stop: a time, a clock time, a kill count or an item running low (the drop time,
a full bag, deaths and the daily stop time stop it by themselves). Where to end: back where you started it (the
default), a place you choose, home with the hearthstone, the nearest map without monsters, or
where it is - every end goes there. In the Plans list, a plan's own menu (the Applications key)
has Run selected, Edit, Duplicate, Export and Delete.

5. RUN IT
Bot tab: choose the game in the Games list, choose the plan, press Start (F5). The Pause key
starts and stops the bot from anywhere, even inside the game. The Status fields show what the bot
is doing, HP, MP, the bag and the drop time. Important events are spoken with NVDA, and the Log tab
keeps everything.

6. MORE THAN ONE GAME
Game, Open another game window (Ctrl+O). Every game shows in the Games list with its character;
each runs its own plan. Inside a game window, Pause starts and stops that game's bot.
Ctrl+Shift+S stops them all. Each game needs about 1 GB of memory.
Run, Schedules (Ctrl+Shift+H) starts a plan or script for a character at a set time: once, every
day or on chosen days. Each time runs once; a time missed while Uncle Farmer was closed doesn't run
later, and a game busy with another run waits up to 15 minutes. History says what happened.
Deleting a plan or script that a schedule, the character chain, an Autopilot day or a Before or After
farming list names disables them instead of leaving them to fail; Run, Disabled items lists them,
and making the plan or script again with the same name enables them again.

7. RESULTS
Run, Results (Ctrl+R): arnebia, shards, contribution, experience, levels and items, for this run,
today, a week, a month or ever, and the arnebia spent on what the run bought at the shops (items
used up or taken out of the storehouse aren't counted). Shift+Pause speaks a short summary from
anywhere.

8. PRIVATE MESSAGES
Messages, Reply to the last private message (Ctrl+Shift+Y) opens the Chat window on whoever wrote last.
Messages, Private messages (Ctrl+Shift+M). Strangers get a few of your reply lines, then a goodbye and
silence. Trusted players can send commands; send "help" to the character to get the list.

9. SCRIPTS
For anything a plan can't do: Plans tab, New script. Help, Script commands lists every command.
Questions, ideas or donations: Help, Contact the developer.
Talk with other players: Help, Join the Telegram group.

SAFETY
Stop always lets go of every key. The bot stops by itself when it gets stuck again and again, dies
too often, or can't read the game. If the bot says it can't find the game, a tool such as mwMod
may have removed the agent: open File, Settings and press Install again.
"""
