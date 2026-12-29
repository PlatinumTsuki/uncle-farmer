"""Tools, Daily chores: what the bot does once a game day for one character (engine/chores.py).

Saved in the character's profile. Check only walks to each NPC and reads the menus without
collecting, spending or entering anything; Start does the chores that aren't done today.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any, Generic, TypeVar

import wx

from .. import settings, speech
from ..engine import chores, constructionscan, turretfire
from ..i18n import _
from .checkonly import CHECK, START, ToolWindow
from .common import (Dialog, buttons, copy_text, enable_label, error, info, labeled, literal, modal, opens,
                     ok_cancel, with_code, Form, group, page, save_file, show_control, tabs)
from .listgestures import Act, ListGestures

T = TypeVar("T")

DONATIONS = ("off", "10000", "20000", "diamonds")
SCAN_CONSTRUCTIONS, PUBLISH_REPORT = wx.ID_HIGHEST + 111, wx.ID_HIGHEST + 112
PUBLISH_KINDS = ("announcement", "broadcast", "system")


def room_use_names() -> list[str]:
    """The secret room's uses, in the order of chores.ROOM_USES."""
    return [_("Don't use the room"), _("Share arnebia only"), _("Practise only"), _("Practise and share arnebia")]


def donation_names():
    return [_("Don't donate"), _("10,000 arnebia (1,500 gang contribution)"),
            _("20,000 arnebia (3,000 gang contribution)"), _("20 diamonds (5,000 gang contribution)")]


def count_names() -> list[str]:
    """How many a day of a chore the game allows twice; the index is the number."""
    return [_("None"), _("1 a day"), _("2 a day")]


def day_count(on: object, cfg: dict[str, Any], chore: str) -> int:
    """The entry of count_names() for a chore saved as on or off and a number a day."""
    return max(1, min(chores.quota(cfg, chore), 2)) if on else 0


def build_first_names() -> list[str]:
    """In the order of chores.BUILD_FIRST."""
    return [_("Damaged highlands"), _("Posts and camps")]


def stop_text(cfg: dict[str, Any]) -> str:
    """The field for the assets to stop rebirthing at: empty when none is set."""
    return "" if chores.rebirth_stop(cfg) == 0 else str(cfg.get("rebirth_stop"))


def aim_names() -> list[str]:
    return [_("Our gang's area"), _("Other gangs' highlands")]


def area_names() -> list[str]:
    return [_("Main mansion"), _("Mining area"), _("Lake"), _("Herbal garden")]


def spare_names() -> list[str]:
    """In the order of turretfire.WHO."""
    return [_("Everyone close to me: my other characters, team, trusted players and game friends"),
            _("Trusted players (Private messages) and my other characters"),
            _("My friends in the game and my other characters"), _("Only the names below")]


def part_names() -> list[str]:
    return [_("Hit the turret"), _("Hit the wall"), _("Hit the highest")]


Action = tuple[str, Callable[[wx.Event], None]]


def occupied(target: turretfire.Target) -> bool:
    """Whether a target is fired at even when another gang occupies the highland (what Ctrl+Space turns)."""
    return target.occupied


def occupied_hint(listed: turretfire.Target, asked: turretfire.Target) -> str:
    """The box was ticked for a highland listed without it: how to turn it on there."""
    if asked.occupied and not listed.occupied:
        return _("To fire at it even when another gang occupies it, press Ctrl+Space on it in the list.")
    return ""


class EditList(Generic[T]):
    """A labelled list in order, with an Add button (and extra ones). It has the keys and the menu every
    list has: Ctrl+N adds, Alt+Up and Down move the selected entry, Delete removes it, the Applications
    key opens a menu with all of those and the extra actions. ask() asks for a new entry (None: nothing
    added); show() is its line in the list. An entry of menu_only is on the list's menu and has no
    button: it turns something on or off for the selected entry (Ctrl+Space), and state(entry) says
    whether it is on."""

    def __init__(self, form: Form, label: str, add_label: str, items: list[T],
                 ask: Callable[[], T | None], show: Callable[[T], str], extra: Sequence[Action] = (),
                 menu_only: Sequence[Action] = (), state: Callable[[T], bool] | None = None,
                 again: Callable[[T, T], str] | None = None) -> None:
        self.items, self.ask, self.show = list(items), ask, show
        self.again = again                      # what to say more when the entry asked for is listed already
        self.extra, self.menu_only = list(extra), list(menu_only)
        self.changed: Callable[[], None] = lambda: None      # after every change of the list
        self.list = labeled(form.parent, form.box, label, lambda w: wx.ListBox(w, size=wx.Size(-1, 80)))
        self.label = label_before(self.list)
        self.buttons = buttons(form.parent, form.box, (opens(add_label), self.on_add),
                               *((opens(text), handler) for text, handler in self.extra))
        self.gestures = ListGestures(self.list, self.actions(state), size=lambda: len(self.items))
        self.fill(0)

    def actions(self, state: Callable[[T], bool] | None) -> list[Act]:
        """The list's actions, in the order of its menu."""
        def doing(handler: Callable[[wx.Event], None]) -> Callable[[], object]:
            return lambda: handler(wx.CommandEvent())

        def on(i: int) -> bool:
            return state(self.items[i]) if state is not None else False
        return [
            Act("add", _("&Add"), lambda: self.on_add(), opens=True),
            *(Act("", text, doing(handler), opens=True) for text, handler in self.extra),
            *(Act("toggle" if n == 0 else "", text, doing(handler), state=on if state is not None else None)
              for n, (text, handler) in enumerate(self.menu_only)),
            Act("up", _("Move u&p"), lambda: self.move(-1)),
            Act("down", _("Move do&wn"), lambda: self.move(1)),
            Act("remove", _("&Remove"), lambda: self.on_remove()),
        ]

    def fill(self, select: int | None = None) -> None:
        self.list.Set([self.show(x) for x in self.items])
        if self.items and select is not None:
            self.list.SetSelection(max(0, min(select, len(self.items) - 1)))
        self.changed()

    def refill(self) -> None:
        """Show the entries again, keeping the selection (another list they depend on changed)."""
        selected = self.list.GetSelection()
        self.list.Set([self.show(x) for x in self.items])
        if self.items and selected != wx.NOT_FOUND:
            self.list.SetSelection(min(selected, len(self.items) - 1))

    def on_add(self, _evt: wx.Event | None = None) -> None:
        item = self.ask()
        if item is None:
            return
        if item in self.items:
            at = self.items.index(item)
            listed = self.items[at]             # (told with its own options, not those just asked for)
            self.list.SetSelection(at)
            line = _("{entry} is in the list already.", entry=self.show(listed))
            more = self.again(listed, item) if self.again else ""
            info(self.list, "%s %s" % (line, more) if more else line)
            self.list.SetFocus()                # on the listed one, where its options are changed
            return
        self.items.append(item)
        self.fill(len(self.items) - 1)
        self.list.SetFocus()                      # on the new entry, not back on the Add button

    def selected(self) -> int:
        """The selected entry's index, or -1."""
        i = self.list.GetSelection()
        return i if 0 <= i < len(self.items) else -1

    def move(self, step: int) -> None:
        i = self.selected()
        j = i + step
        if i < 0 or not 0 <= j < len(self.items):
            return
        self.items[i], self.items[j] = self.items[j], self.items[i]
        self.fill(j)

    def on_remove(self, _evt: wx.Event | None = None) -> None:
        i = self.list.GetSelection()
        if 0 <= i < len(self.items):
            del self.items[i]
            self.fill(i)

    def enable(self, on: bool) -> None:
        for w in (self.list, self.label, *self.buttons):
            if w is not None:
                w.Enable(on)


class TargetDialog(Dialog):
    """A highland to fire at: the gang's name, the highland's number, and whether to fire at it when
    another gang occupies it."""

    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent, title=_("Add a highland"))
        self.target: turretfire.Target | None = None
        root = wx.BoxSizer(wx.VERTICAL)
        f = Form(self)
        self.gang = f.text(_("&Gang's name, exactly as the turret's list of gangs shows it, capitals too:"),
                           size=wx.Size(240, -1))
        self.number = f.text(_("&Highland number:"))
        self.occupied = f.check(_("&Fire at it even when another gang occupies it"), False)
        root.Add(f.grid, 0, wx.EXPAND | wx.ALL, 12)
        ok_cancel(self, root, _("&Add"))
        self.SetSizerAndFit(root)
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        self.gang.SetFocus()                      # the first field, not the Add button

    def on_ok(self, _evt: wx.CommandEvent) -> None:
        gang = " ".join(self.gang.GetValue().split())
        if not gang:
            error(self, _("Type the gang's name."), _("Add a highland"))
            self.gang.SetFocus()
            return
        n = turretfire.highland_number(self.number.GetValue())
        if n is None:
            error(self, _("\"{typed}\" isn't a highland number.", typed=self.number.GetValue().strip()),
                  _("Add a highland"))
            self.number.SetFocus()
            return
        self.target = turretfire.Target(gang, n, occupied=self.occupied.GetValue())
        self.EndModal(wx.ID_OK)


def label_before(ctrl: wx.Window) -> wx.Window | None:
    """The static text labeled() put just before ctrl (its label), to enable with it."""
    siblings = list(ctrl.GetParent().GetChildren())
    i = siblings.index(ctrl)
    return siblings[i - 1] if i > 0 and isinstance(siblings[i - 1], wx.StaticText) else None


def assistant_names():
    return [_("Snowflake prince"), _("Snowflake princess"), _("Snowball prince"), _("Snowball princess"),
            _("Snow mountain prince"), _("Snow mountain princess"), _("Glacier prince"), _("Glacier princess"),
            _("Ice prince"), _("Ice princess")]


class ChoresDialog(ToolWindow):
    def __init__(self, parent: wx.Window, character: str) -> None:
        super().__init__(parent, title=_("{tool} - {name}", tool=_("Daily chores"), name=settings.profile_display(character)),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.p = self.load_settings(parent, character)
        c = self.cfg = chores.config(self.p)
        # as saved (not as a Check only left them), to tell when they change
        self.firing_saved = turretfire.firing_settings(chores.config(settings.load_profile(character)))
        root = wx.BoxSizer(wx.VERTICAL)
        nb = tabs(self)

        panel, box = page(nb, _("City"))
        f = group(panel, box, _("Every day"))
        self.bank = f.check(_("Collect the &bank's deposit income and Value Product incomes"), c["bank"])
        f = group(panel, box, _("Pet rebirth (free ones only, never for diamonds)"))
        self.rebirth = f.choice(_("&Free rebirths a day (the game gives 2; a rebirth can lower the pet's assets):"),
                                count_names(), day_count(c["pet_rebirth"], c, "pet_rebirth"))
        scan: dict[str, Any] = self.p.get("scan") or {}
        # (an unnamed pet's name in the scan ends in a space, which saving takes off: one entry for both)
        scanned: list[str] = list(scan.get("pets") or [])
        pets = list(dict.fromkeys(" ".join(name.split()) for name in scanned if name.strip()))
        chosen = " ".join(str(c["pet"] or "").split())
        if chosen and chosen not in pets:
            pets.append(chosen)
        self.pet = f.add(_("&Pet:"), lambda w: wx.ComboBox(w, value=chosen, choices=pets))
        self.stop_at = f.text(_("&Stop when the pet's assets reach (empty: no limit):"), stop_text(c))
        f = group(panel, box, _("Contribution Chests"))
        self.chests = f.choice(_("Contribution Chests a &day (the game allows 2; 5,000 contribution each, at Guard "
                                 "Captain Suke):"),
                               count_names(), day_count(c["contribution_chests"], c, "contribution_chests"))

        panel, box = page(nb, _("Gang"))
        f = group(panel, box, _("Inner hall"))
        self.donation = f.choice(_("&Donation, once a day:"), donation_names(),
                                 DONATIONS.index(c["donation"]) if c["donation"] in DONATIONS else 0)
        self.keep_arnebia = f.number(_("Never spend arnebia belo&w (the donation and every other tool):"),
                                     self.p.get("gem_keep_arnebia", 20000), 0, 1000000000)
        self.construction = f.choice(_("Construction &builds a day (the game allows 2; free, each pays gang "
                                       "contribution, and arnebia if your rank gets any):"),
                                     count_names(), chores.quota(c, "construction"))
        self.build_first = f.choice(_("Build f&irst:"), build_first_names(),
                                    chores.BUILD_FIRST.index("posts" if c["build_first"] == "posts" else "highlands"))
        self.build_highlands = f.check(_("Repair our gang's &highlands (first what is under 100%, what is at 100% last)"),
                                       c["build_highlands"])
        self.build_taken = f.check(_("Also repair highlands taken from other &gangs"), c["build_taken_highlands"])
        self.build_cannon = f.check(_("Build the Magic Ca&nnon under construction"), c["build_cannon"])
        self.build_supply = f.check(_("Build the S&upply Camp under construction"), c["build_supply"])
        self.build_posts = f.check(_("Build at the East and West &posts"), c["build_posts"])
        self.feed = f.check(_("&Feed the gang's breed beast at the Animal Shed"), c["feed"])
        for choice in (self.rebirth, self.construction):
            choice.Bind(wx.EVT_CHOICE, lambda e: (e.Skip(), self.sync_chores()))
        for box_ in (self.build_highlands, self.build_cannon, self.build_supply, self.build_posts):
            box_.Bind(wx.EVT_CHECKBOX, lambda e: (e.Skip(), self.sync_chores()))
        self.sync_chores()

        self.turret_page(nb, c)

        panel, box = page(nb, _("Secret room"))
        f = Form(panel)
        self.use = f.choice(_("&Secret room:"), room_use_names(), chores.ROOM_USES.index(chores.room_use(c)))
        box.Add(f.grid, 0, wx.EXPAND)
        f = group(panel, box, _("Sharing arnebia (both players get some; once in each half hour, 5 times a day)"))
        self.share_with = f.text(_("Share &with (names, commas between, first one in the room first):"),
                                 c["share_with"])
        self.share_anyone = f.check(_("If none of them is in the room, share with &anyone there"), c["share_anyone"])
        self.trips = f.check(_("While farming, go and share just before each half &hour, then come back"),
                             c["share_trips"])
        self.lead = f.number(_("Leave the farm this many &minutes before the half hour (the way to the instructor "
                               "in town included; time in the room uses drop time):"), c["trip_lead"], 1, 29)
        f = group(panel, box, _("The room (also used to practise when the potions run out)"))
        self.room = f.text(_("Room (part of its &name; empty: the highest level free room):"), c["room"])
        self.assistant = f.choice(_("Assistant (it &kills for you; you can't fight in there):"), assistant_names(),
                                  int(c["assistant"]) - 1)
        self.minutes = f.number(_("&Practise for (minutes; time inside uses drop time):"),
                                c["practice_minutes"] or c["practice_kept"], 0, 180)
        self.use.Bind(wx.EVT_CHOICE, lambda e: (e.Skip(), self.sync_room()))
        self.trips.Bind(wx.EVT_CHECKBOX, lambda e: (e.Skip(), self.sync_room()))
        self.sync_room()

        panel, box = page(nb, _("When"))
        f = Form(panel)
        self.before = f.check(_("At the start of every plan or script run, &first do the day's chores not done yet"),
                              c["before_farming"])
        done = chores.done_today(character)
        turrets = turretfire.day_lines(character, c)    # (each turret's line says more than the chore's own)
        listed = bool(turrets or turretfire.settings_of(c).turrets)
        lines = ["%s: %s (%s)" % (chores.label(k), v.get("note", ""), v.get("at", "")[11:16])
                 for k, v in done.items() if k in chores.CHORES and not (k == "firing" and listed)]
        lines += turrets
        made, _used = chores.shares(character)
        if made:
            lines.append(_("arnebia shared {n} of {all} times", n=made, all=chores.SHARES_A_DAY))
        box.Add(f.grid, 0, wx.EXPAND)
        box.Add(wx.StaticText(panel, label=_("Done this game day (it starts at 00:00 GMT):")), 0, wx.TOP, 12)
        box.Add(wx.TextCtrl(panel, value="\n".join(lines) or _("Nothing yet."),
                            style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 120)), 1, wx.EXPAND)

        root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for label, code in ((_("Sa&ve"), wx.ID_OK), (_("&Check only"), CHECK), (_("Sta&rt"), START)):
            btn = wx.Button(self, label=label)
            btn.Bind(wx.EVT_BUTTON, with_code(self.done, code))
            buttons.Add(btn, 0, wx.RIGHT, 8)
        cancel = wx.Button(self, wx.ID_CANCEL, _("Cancel"))
        buttons.Add(cancel, 0)
        root.Add(buttons, 0, wx.ALL | wx.ALIGN_RIGHT, 12)
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(620, 520))

    def sync_chores(self) -> None:
        """What belongs to a chore that is off is greyed (and keeps its value)."""
        rebirth, building = self.rebirth.GetSelection() > 0, self.construction.GetSelection() > 0
        highlands = building and self.build_highlands.GetValue()
        # (which go first is a choice only between the highlands and something else)
        both = highlands and any(b.GetValue() for b in (self.build_cannon, self.build_supply, self.build_posts))
        for ctrl, on in ((self.pet, rebirth), (self.stop_at, rebirth), (self.build_first, both),
                         (self.build_highlands, building), (self.build_taken, highlands),
                         (self.build_cannon, building), (self.build_supply, building), (self.build_posts, building)):
            ctrl.Enable(on)
            enable_label(ctrl, on)

    def stop_value(self) -> tuple[bool, object]:
        """(whether the window can be saved, what to keep as the assets to stop rebirthing at): 0 for
        an empty field. What is no number is said and not saved; greyed, it stays as it was saved."""
        typed = self.stop_at.GetValue().strip()
        if not typed:
            return True, 0
        if typed.isdecimal() and int(typed) > 0:
            return True, int(typed)
        if not self.rebirth.GetSelection():
            return True, self.cfg.get("rebirth_stop", 0)
        wx.MessageBox(_("Type the assets to stop at as a whole number above 0, digits only, or leave the field "
                        "empty."), _("Pet rebirth"), wx.OK | wx.ICON_INFORMATION, self)
        show_control(self.stop_at)
        return False, None

    def room_use(self) -> str:
        return chores.ROOM_USES[max(0, self.use.GetSelection())]

    def sync_room(self) -> None:
        """Only what the chosen use of the room needs can be changed. The room and the assistant stay:
        practising for want of potions uses them too."""
        share, train = self.room_use() in chores.SHARING, self.room_use() in chores.PRACTISING
        for ctrl, on in ((self.share_with, share), (self.share_anyone, share), (self.trips, share),
                         (self.lead, share and self.trips.GetValue()), (self.minutes, train)):
            ctrl.Enable(on)
            enable_label(ctrl, on)

    def turret_page(self, nb: wx.Notebook, c: dict[str, Any]) -> None:
        """The Turret firing page: the daily shot of each turret this character keeps."""
        s = turretfire.settings_of(c)
        panel, box = page(nb, _("Turret firing"))
        f = group(panel, box, _("Your turrets"))
        self.fire = f.check(_("&Fire each turret once a game day"), c["fire"])
        self.fire.Bind(wx.EVT_CHECKBOX, lambda e: (e.Skip(), self.sync_aim()))
        self.turrets = EditList(f, _("Highlands where this character is the &turret administrator:"), _("&Add a turret"),
                                s.turrets, self.ask_turret,
                                lambda n: turretfire.turret_line(n, self.pairs(), self.nothing_for(n)))
        f = group(panel, box, _("What to fire at"))
        self.aim = f.choice(_("A&im at:"), aim_names(), turretfire.AIMS.index(s.aim))
        self.aim.Bind(wx.EVT_CHOICE, lambda _e: self.sync_aim())
        f = group(panel, box, _("Firing at our gang's area (a shot kills the player it hits)"))
        self.area = f.choice(_("Ar&ea:"), area_names(), turretfire.AREAS.index(s.area))
        self.who = f.choice(_("&Who to spare:"), spare_names(), turretfire.WHO.index(s.who))
        self.spare = EditList(f, _("Players never to &shoot (allies):"), _("Add a pla&yer"),
                              s.spare, self.ask_player, str)
        f = group(panel, box, _("Firing at other gangs' highlands"))
        self.part = f.choice(_("&Part to hit:"), part_names(), turretfire.PARTS.index(s.part))
        self.limit = f.number(_("Don't fire at a highland at or be&low this percent:"), s.limit, 1, 100)
        self.targets: EditList[turretfire.Target] = EditList(f, _("Tar&gets, tried in order:"),
                                _("A&dd a target"), s.targets, self.ask_target, turretfire.target_line,
                                [(_("Pair with a t&urret"), self.on_pair)],
                                [(_("Fire even when &occupied (on or off)"), lambda _e: self.toggle(self.targets))],
                                state=occupied, again=occupied_hint)
        self.targets.changed = self.turrets.refill        # the turret list shows each turret's pairs
        self.turrets.changed = self.unpair_gone           # a turret taken off: its pairs go, and show it
        self.turrets.refill()
        self.fallback: EditList[turretfire.Target] = EditList(f,
                                 _("Fallback highlands, tried in order whe&n no target can be hit (no limit):"),
                                 _("Add a fallback &highland"), s.fallback, self.ask_target, turretfire.target_line,
                                 menu_only=[(_("Fire even when &occupied (on or off)"),
                                             lambda _e: self.toggle(self.fallback))],
                                 state=occupied, again=occupied_hint)
        self.fallback.changed = self.turrets.refill       # (a turret with nothing to fire at says so)
        box.Add(wx.StaticText(panel, label=_(
            "In a list, Alt+Up and Alt+Down move the selected entry, Delete removes it, Ctrl+N adds one, and the "
            "Applications key opens a menu with every action of the list. "
            "A turret fires at the targets paired with it, then at the targets with no pair, then at the "
            "fallback highlands. A highland another gang occupies is left alone, unless its entry says to fire even "
            "when occupied (Ctrl+Space turns that on or off).")), 0, wx.TOP, 10)
        self.sync_aim()

    def pairs(self) -> list[turretfire.Target]:
        """The targets, as far as the page has made them (the turret list is made before them)."""
        targets: EditList[turretfire.Target] | None = getattr(self, "targets", None)
        return targets.items if targets is not None else []

    def sync_aim(self) -> None:
        """What the page's choices leave to set: nothing while firing is unticked (the values are kept)."""
        fire = self.fire.GetValue()
        own = fire and self.aim.GetSelection() == 0
        others = fire and not own
        for ctrl, on in ((self.aim, fire), (self.area, own), (self.who, own),
                         (self.part, others), (self.limit, others)):
            ctrl.Enable(on)
            enable_label(ctrl, on)
        self.turrets.enable(fire)
        self.spare.enable(own)
        self.targets.enable(others)
        self.fallback.enable(others)
        self.turrets.refill()

    def nothing_for(self, n: int) -> bool:
        """Turret n has no highland to fire at: every target is paired with another turret."""
        aim: wx.Choice | None = getattr(self, "aim", None)
        fallback: EditList[turretfire.Target] | None = getattr(self, "fallback", None)
        turrets: EditList[int] | None = getattr(self, "turrets", None)
        targets = self.pairs()
        if aim is None or fallback is None or turrets is None or not targets or fallback.items:
            return False
        if turretfire.AIMS[aim.GetSelection()] != "other":
            return False
        return all(t.turret is not None and t.turret != n and t.turret in turrets.items for t in targets)

    def ask_text(self, prompt: str, title: str) -> str | None:
        with modal(wx.TextEntryDialog(self, prompt, title)) as d:
            if d.ShowModal() != wx.ID_OK:
                return None
            return " ".join(d.GetValue().split()) or None

    def ask_number(self, prompt: str, title: str) -> int | None:
        text = self.ask_text(prompt, title)
        if text is None:
            return None
        n = turretfire.highland_number(text)
        if n is None:
            error(self, _("\"{typed}\" isn't a highland number.", typed=text), title)
        return n

    def ask_turret(self) -> int | None:
        return self.ask_number(_("The number of a highland whose turret this character keeps:"), _("Add a turret"))

    def ask_target(self) -> turretfire.Target | None:
        with TargetDialog(self) as d:
            return d.target if d.ShowModal() == wx.ID_OK else None

    @staticmethod
    def toggle(entries: EditList[turretfire.Target]) -> None:
        """Turn "fire even when occupied" on or off for the selected entry."""
        i = entries.selected()
        if i < 0:
            return
        t = entries.items[i]
        entries.items[i] = replace(t, occupied=not t.occupied)
        entries.fill(i)

    def unpair_gone(self) -> None:
        """A turret taken off the list: the targets paired with it are free again, and say so at once
        (they used to show the old pair until the window was saved, then went free unsaid)."""
        items = turretfire.unpaired(self.targets.items, list(self.turrets.items))
        if [t.turret for t in items] != [t.turret for t in self.targets.items]:
            self.targets.items = items
            self.targets.refill()

    def on_pair(self, _evt: wx.Event) -> None:
        """Pair the selected target with one of the turrets (or none); a turret can have several."""
        i = self.targets.selected()
        if i < 0:
            return
        turrets = list(self.turrets.items)
        if not turrets:
            error(self, _("Add a turret first."), _("Pair with a turret"))
            return
        choices = [_("No turret")] + [_("Turret {n}", n=n) for n in turrets]
        now = self.targets.items[i].turret
        with modal(wx.SingleChoiceDialog(self, _("Which turret fires at {entry}? (only that one does)",
                                                 entry=turretfire.entry_label(self.targets.items[i])),
                                         _("Pair with a turret"), choices)) as d:
            d.SetSelection(turrets.index(now) + 1 if now in turrets else 0)
            if d.ShowModal() != wx.ID_OK:
                return
            k = d.GetSelection()
        self.targets.items = turretfire.pair(self.targets.items, i, turrets[k - 1] if k > 0 else None)
        self.targets.fill(i)
        self.targets.list.SetFocus()

    def ask_player(self) -> str | None:
        return self.ask_text(_("The player's name, as the game writes it:"), _("Never shoot"))

    def fire_settings(self) -> dict[str, Any] | None:
        """The page's settings, or None (said) when firing is ticked without what it needs."""
        aim = turretfire.AIMS[self.aim.GetSelection()]
        if self.fire.GetValue() and not self.turrets.items:
            show_control(self.fire)
            error(self, _("Add a turret this character keeps, or untick firing."), _("Turret firing"))
            return None
        if self.fire.GetValue() and aim == "other" and not (self.targets.items or self.fallback.items):
            show_control(self.aim)
            error(self, _("Add a highland to fire at, or aim at our gang's area."), _("Turret firing"))
            return None

        def saved(entries: list[turretfire.Target]) -> list[dict[str, Any]]:
            """Pairs with a turret no longer listed are dropped."""
            return turretfire.saved_targets(turretfire.targets(turretfire.saved_targets(entries), self.turrets.items))
        return {"fire": self.fire.GetValue(), "fire_turrets": list(self.turrets.items), "fire_aim": aim,
                "fire_area": turretfire.AREAS[self.area.GetSelection()],
                "fire_part": turretfire.PARTS[self.part.GetSelection()], "fire_limit": self.limit.GetValue(),
                "fire_targets": saved(self.targets.items), "fire_fallback": saved(self.fallback.items),
                "fire_spare": list(self.spare.items), "fire_spare_who": turretfire.WHO[self.who.GetSelection()]}

    def done(self, code: int) -> None:
        fire = self.fire_settings()
        if fire is None:
            return
        pet = self.pet.GetValue().strip()
        rebirths, chests = self.rebirth.GetSelection(), self.chests.GetSelection()
        if rebirths and not pet:
            wx.MessageBox(_("Choose the pet to rebirth, or set the free rebirths to None."), _("Pet rebirth"),
                          wx.OK | wx.ICON_INFORMATION, self)
            show_control(self.pet)
            return
        fine, stop = self.stop_value()
        if not fine:
            return
        use = self.room_use()
        if use in chores.PRACTISING and not self.minutes.GetValue():
            wx.MessageBox(_("Choose how many minutes to practise in the secret room."), _("Secret room"),
                          wx.OK | wx.ICON_INFORMATION, self)
            show_control(self.minutes)
            return
        self.cfg.update(bank=self.bank.GetValue(),
                        # (the keys older versions read: on or off, and the number a day, kept at None)
                        pet_rebirth=rebirths > 0, pet=pet, rebirths=rebirths or self.cfg["rebirths"],
                        rebirth_stop=stop,
                        donation=DONATIONS[self.donation.GetSelection()],
                        construction=self.construction.GetSelection(),
                        build_first=chores.BUILD_FIRST[max(0, self.build_first.GetSelection())],
                        build_highlands=self.build_highlands.GetValue(),
                        build_taken_highlands=self.build_taken.GetValue(), build_cannon=self.build_cannon.GetValue(),
                        build_supply=self.build_supply.GetValue(), build_posts=self.build_posts.GetValue(),
                        feed=self.feed.GetValue(), contribution_chests=chests > 0,
                        chest_count=chests or self.cfg["chest_count"],
                        room_use=use, secret_room=use in chores.SHARING, room=self.room.GetValue().strip(),
                        assistant=self.assistant.GetSelection() + 1,
                        # (an older version practises whenever it shares and minutes are set: with sharing
                        # only, none are written for it, and they are kept here for later)
                        practice_minutes=0 if use == "share" else self.minutes.GetValue(),
                        practice_kept=self.minutes.GetValue() if use == "share" else 0,
                        share_with=self.share_with.GetValue().strip(), share_anyone=self.share_anyone.GetValue(),
                        share_trips=self.trips.GetValue(), trip_lead=self.lead.GetValue(),
                        before_farming=self.before.GetValue(), **fire)
        for old in ("room_minutes", "share", "build_highland", "highland", "build_at", "bounty"):       # settings of earlier versions
            self.cfg.pop(old, None)
        self.p["chores"] = self.cfg
        self.p["gem_keep_arnebia"] = self.keep_arnebia.GetValue()
        if self.keep_settings(code, self.p):
            if code != CHECK and turretfire.firing_settings(self.cfg) != self.firing_saved:
                self.try_turrets_again()
            self.tell_idle_turrets()
            self.EndModal(code)

    def try_turrets_again(self) -> None:
        """The firing settings changed: what was given up today for lack of them is tried again."""
        try:
            turretfire.forget_tries(self.character)
        except OSError as e:
            error(self, _("couldn't write down what was done today: {err}", err=e), _("Turret firing"))

    def tell_idle_turrets(self) -> None:
        """Say which turrets have nothing to fire at (saved all the same)."""
        idle = [n for n in self.turrets.items if self.nothing_for(n)] if self.fire.GetValue() else []
        if idle:
            info(self, "\n".join(turretfire.turret_line(n, (), True) for n in idle), _("Turret firing"))


class BountiesDialog(ToolWindow):
    """Tools, Hunting bounties: which officers to ask. Each pays for bosses of his own, and only
    after the character landed the killing blow, so this runs when the player asks."""

    LABELS = {"Guard Captain Suke": "&Guard Captain Suke", "Chancellor Bren": "Chancellor &Bren",
              "General Paul": "General &Paul", "Colonel Demar": "Colonel &Demar"}

    def __init__(self, parent: wx.Window, character: str) -> None:
        super().__init__(parent, title=_("{tool} - {name}", tool=_("Hunting bounties"),
                                         name=settings.profile_display(character)))
        self.p = self.load_settings(parent, character)
        self.cfg = chores.config(self.p)
        root = wx.BoxSizer(wx.VERTICAL)
        inner = wx.BoxSizer(wx.VERTICAL)
        f = group(self, inner, _("Officers to visit (each pays for his own bosses, after your killing blow)"))
        chosen: list[str] = list(self.cfg["bounty_officers"])
        self.officers = {n: f.check(self.LABELS[n], n in chosen) for n in chores.BOUNTY_OFFICERS}
        root.Add(inner, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for label, code in ((_("Sa&ve"), wx.ID_OK), (_("&Check only"), CHECK), (_("Sta&rt"), START)):
            btn = wx.Button(self, label=label)
            btn.Bind(wx.EVT_BUTTON, with_code(self.done, code))
            buttons.Add(btn, 0, wx.RIGHT, 8)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, _("Cancel")), 0)
        root.Add(buttons, 0, wx.ALL | wx.ALIGN_RIGHT, 12)
        self.SetSizerAndFit(root)

    def done(self, code: int) -> None:
        chosen = [n for n, box in self.officers.items() if box.GetValue()]
        if not chosen and code != wx.ID_OK:
            wx.MessageBox(_("Choose at least one officer."), _("Hunting bounties"), wx.OK | wx.ICON_INFORMATION, self)
            return
        self.cfg["bounty_officers"] = chosen
        self.cfg.pop("bounty", None)
        self.p["chores"] = self.cfg
        self.close_window(code, self.p)


class ConstructionScanDialog(Dialog):
    """Tools, Construction scanner: the last reading of the gang's constructions, to read, copy or publish.
    Publishing takes a gang elder's rights, and asks first unless "Publish when the scan finishes" is
    ticked. can_act: a character is logged in on
    the selected game and no bot runs there; without it the last report can still be read and copied.
    character: that character's profile key. The report is one for the whole PC and a character sends
    only what it read itself (it may be in another gang than the one who scanned last)."""

    def __init__(self, parent: wx.Window, can_act: bool = True, character: str | None = None) -> None:
        super().__init__(parent, title=_("Construction scanner"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.report = constructionscan.load()
        # a report read by someone else is read and copied here, and published after this character scans
        theirs = bool(can_act and self.report is not None and not constructionscan.written_by(self.report, character))
        self.kinds = ""
        app = settings.load_app()
        root = wx.BoxSizer(wx.VERTICAL)
        if self.report is None:
            shown = _("No report yet. Scan the constructions: the bot visits each one and repairs nothing.")
        else:
            shown = self.shown(app.get("construction_highlands_first", False))
        root.Add(wx.StaticText(self, label=_("&Report:")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        self.text = wx.TextCtrl(self, value=shown, style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(520, 240))
        root.Add(self.text, 1, wx.EXPAND | wx.ALL, 12)
        ways = group(self, root, _("Publish as"))
        self.where: dict[str, wx.CheckBox] = {}
        for kind, label in zip(PUBLISH_KINDS, (_("Gang &announcement"), _("Broa&dcast (with a sound)"),
                                               _("S&ystem message"))):
            key = "construction_" + kind
            box = ways.check(label, app.get(key, kind == "announcement"))
            box.Bind(wx.EVT_CHECKBOX, self.on_where)
            box.Enable(can_act)
            self.where[kind] = box
        form = Form(self)
        self.highlands = form.check(_("&Highlands first"), app.get("construction_highlands_first", False))
        self.highlands.Bind(wx.EVT_CHECKBOX, self.on_highlands)
        self.per_line = form.check(_("Put each highland on its own &line (gang announcement only)"),
                                   app.get("construction_lines", False))
        self.per_line.Bind(wx.EVT_CHECKBOX, self.on_per_line)
        self.taken = form.check(_("Include highlands taken from other &gangs"), app.get("construction_taken", False))
        self.taken.Bind(wx.EVT_CHECKBOX, self.on_taken)
        self.publish_after = form.check(_("Publish when the scan &finishes, without asking"),
                                        app.get("construction_publish", False))
        self.publish_after.Bind(wx.EVT_CHECKBOX, self.on_publish_after)
        self.publish_after.Enable(can_act)
        root.Add(form.grid, 0, wx.LEFT | wx.RIGHT, 12)
        if not can_act:
            root.Add(wx.StaticText(self, label=_("To scan or publish, log in to the character in the game and stop "
                                                 "its bot first.")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        if theirs and self.report is not None:
            root.Add(wx.StaticText(self, label=_("This report was read by {who}. To publish, scan with this "
                                                 "character first.", who=literal(self.report.get("by") or "?"))),
                     0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        buttons = wx.BoxSizer(wx.HORIZONTAL)
        self.buttons: dict[str, wx.Button] = {}
        for key, label, handler in (("scan", _("&Scan the constructions"), self.on_scan),
                                    ("copy", _("C&opy"), self.on_copy), ("publish", _("&Publish"), self.on_publish)):
            btn = wx.Button(self, label=label)
            btn.Bind(wx.EVT_BUTTON, handler)
            has_report = self.report is not None or key == "scan"
            btn.Enable(has_report and (can_act or key == "copy") and not (theirs and key == "publish"))
            self.buttons[key] = btn
            buttons.Add(btn, 0, wx.RIGHT, 8)
        buttons.Add(wx.Button(self, wx.ID_CANCEL, _("Close")), 0)
        root.Add(buttons, 0, wx.ALL | wx.ALIGN_RIGHT, 12)
        self.SetSizerAndFit(root)

    def shown(self, highlands_first: bool) -> str:
        """The kept report as the window reads it."""
        assert self.report is not None
        return "\n".join((_("Read {at} by {who}", at=self.report.get("at", "?"), who=self.report.get("by", "?")),
                          constructionscan.details(self.report, highlands_first)))

    def ticked(self) -> list[str]:
        """The ways of publishing that are ticked, in the order they go out."""
        return [kind for kind, box in self.where.items() if box.GetValue()]

    def on_scan(self, _event: wx.CommandEvent) -> None:
        self.kinds = ",".join(self.ticked())
        if self.publish_after.GetValue() and not self.kinds:
            wx.MessageBox(_("No way of publishing is ticked, so this scan publishes nothing."),
                          _("Construction scanner"), wx.OK | wx.ICON_INFORMATION, self)
        self.EndModal(SCAN_CONSTRUCTIONS)

    def scan_command(self) -> str:
        """The script line a scan runs: it publishes as chosen when it ends, if ticked (as a schedule does:
        not when everything is at 100% or nothing changed). The box is a setting of the whole PC, so a
        character without a gang elder's rights still scans (then=), and only the publishing is left out."""
        kinds = ",".join(self.ticked())
        return "construction_scan then=%s" % kinds if self.publish_after.GetValue() and kinds else "construction_scan"

    def on_per_line(self, _event: wx.CommandEvent) -> None:
        save_file(self, settings.update_app, {"construction_lines": self.per_line.GetValue()})

    def on_taken(self, _event: wx.CommandEvent) -> None:
        save_file(self, settings.update_app, {"construction_taken": self.taken.GetValue()})

    def on_publish_after(self, _event: wx.CommandEvent) -> None:
        save_file(self, settings.update_app, {"construction_publish": self.publish_after.GetValue()})

    def on_where(self, _event: wx.CommandEvent) -> None:
        save_file(self, settings.update_app,
                  {"construction_" + kind: box.GetValue() for kind, box in self.where.items()})

    def on_highlands(self, _event: wx.CommandEvent) -> None:
        save_file(self, settings.update_app, {"construction_highlands_first": self.highlands.GetValue()})
        if self.report is not None:
            self.text.SetValue(self.shown(self.highlands.GetValue()))

    def report_text(self, announcement: bool = True) -> str:
        """The report as it would go out: a line to a place when ticked (and it is an announcement), the
        highlands first when ticked."""
        if self.report is None:
            return ""
        first = self.highlands.GetValue()
        if announcement and self.per_line.GetValue():
            return "\n".join(constructionscan.message_lines(self.report, first))
        return constructionscan.message(self.report, first)

    def confirmation(self, kinds: list[str]) -> str:
        """What Publish asks before sending: every way it goes out, and the text of each."""
        texts: dict[str, list[str]] = {}              # text -> the ways it goes out as
        for kind in kinds:
            texts.setdefault(self.report_text(kind == "announcement"), []).append(_(constructionscan.NAMES[kind]))
        where = ", ".join(name for names in texts.values() for name in names)
        if len(texts) == 1:
            report = next(iter(texts))
        else:
            report = "\n\n".join("%s:\n%s" % (", ".join(names), text) for text, names in texts.items())
        return _("Send this to the whole gang as: {where}?\n\n{report}", where=where, report=report)

    def on_copy(self, _event: wx.CommandEvent) -> None:
        if self.report is None:
            return
        if copy_text(self.report_text()):
            speech.speak(_("Copied"))
        else:
            wx.MessageBox(_("The clipboard couldn't be opened."), _("Construction scanner"), wx.OK | wx.ICON_ERROR, self)

    def on_publish(self, _event: wx.CommandEvent) -> None:
        if self.report is None:
            return
        kinds = self.ticked()
        if not kinds:
            wx.MessageBox(_("Tick at least one way of publishing: gang announcement, broadcast or system message."),
                          _("Construction scanner"), wx.OK | wx.ICON_INFORMATION, self)
            return
        if constructionscan.nothing_to_tell(self.report):
            wx.MessageBox(constructionscan.nothing_to_tell_line(self.report), _("Construction scanner"),
                          wx.OK | wx.ICON_INFORMATION, self)
            return
        self.kinds = ",".join(kinds)
        ask = self.confirmation(kinds)
        if wx.MessageBox(ask, _("Construction scanner"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) == wx.YES:
            self.EndModal(PUBLISH_REPORT)
