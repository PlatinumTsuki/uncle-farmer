"""Bag and supplies: what happens to every shard and item, how supplies are refilled, and what a
full bag means.

Shards are sorted into four lists - throw away, keep, store, sell - by the player, whatever their
price (prices change; the player knows them). Other items into the same four.
A shard or item the player never sorted stays in Keep. Native controls only, each with its label
created before it, for screen readers.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import wx

from .. import settings, speech, stats
from ..engine import bagcopy, bagrules, gearthrow
from ..engine.town import shard_catalog
from ..i18n import N_, _, label_name
from .common import (CONTROL_GAP, Dialog, Form, buttons, enable_label, group, info, labeled, modal,
                     ok_cancel, opens, page, pick, save_file, tabs)
from .copyfrom import CopyFromDialog, other_characters
from .listgestures import Act, ListGestures

SOURCE_LABELS = (("both", N_("Storehouse, then the shop")), ("storage", N_("Storehouse only")),
                 ("buy", N_("Shop only")), ("tell", N_("Don't refill, just tell me")))
FULL_LABELS = (("stop", N_("Go somewhere safe and stop")),
               ("unload", N_("Sell and store by these lists, then come back")),
               ("nothing", N_("Keep farming, just tell me")))
# What "Copy from another character" can copy, in its list's order.
COPY_PARTS = (("throw", N_("Throw-away list (shards and items)")), ("sell", N_("Sell list")),
              ("store", N_("Storehouse list")), ("keep", N_("Keep list")), ("supplies", N_("Supplies")),
              ("full", N_("Full bag and equipment by rarity")))
LIST_NAMES = {"throw": N_("Throw-away list"), "sell": N_("Sell list"), "store": N_("Storehouse list"),
              "keep": N_("Keep list")}
KEEP_MAX = 1_000_000_000        # the most the reserve field takes (the same in every window that has one)


def _clamped(value: Any, default: int) -> int:
    """The reserve as the field shows it: a whole number from 0 to KEEP_MAX, the default for anything else."""
    try:
        shown = default if isinstance(value, bool) else int(value)
    except (TypeError, ValueError, OverflowError):
        shown = default
    return max(0, min(KEEP_MAX, shown))


class SortLists:
    """Side-by-side lists, one per action; the player moves things between them.

    Moving: the "Move to" entries of the context menu (Applications key or Shift+F10) inside a
    list - there are no buttons - or Alt+Left and Alt+Right for the list beside it (the lists are
    side by side, in that order). The focused list's selection moves to the next item, so a player
    can sort a list top to bottom without leaving it.
    """

    def __init__(self, parent: wx.Window, sizer: wx.Sizer, columns: Sequence[tuple[str, str, str]], names: list[str],
                 action_of: Callable[[str], str], describe: Callable[[str], str],
                 on_move: Callable[[str, str], object], label: Callable[[str], str] | None = None,
                 on_select: Callable[[], object] | None = None, extra: Sequence[Act] = ()) -> None:
        """columns: [(action, list label, "Move to" menu entry)]. action_of(name) -> action now.
        describe(name) -> the details line. on_move(name, action) records the move. label(name) ->
        the list's text for it. on_select() is called when the selection or focused list changes.
        extra: more actions of every list (the page's Add an item), first in each list's menu."""
        self.columns = columns
        self.label: Callable[[str], str] = label or (lambda n: n)
        self.on_select = on_select
        self.names = names
        self.action_of = action_of
        self.describe = describe
        self.on_move = on_move
        self.lists: dict[str, wx.ListBox] = {}
        self.listed: dict[str, list[str]] = {}      # action -> the names its list shows, in order
        self.current = columns[0][0]
        self.gestures: dict[str, ListGestures] = {}
        row = wx.BoxSizer(wx.HORIZONTAL)
        for action, title, _button in columns:
            col = wx.BoxSizer(wx.VERTICAL)
            lb = labeled(parent, col, title, lambda w: wx.ListBox(w), 1)
            lb.SetMinSize(wx.Size(150, 230))       # equal columns, whatever their contents
            self.bind_list(lb, action)
            self.lists[action] = lb
            row.Add(col, 1, wx.EXPAND | wx.RIGHT, 10)
        sizer.Add(row, 1, wx.EXPAND)
        self.details = labeled(parent, sizer, _("Details:"),
                               lambda w: wx.TextCtrl(w, style=wx.TE_READONLY | wx.TE_MULTILINE, size=wx.Size(-1, 48)))
        for n, (action, _title, _button) in enumerate(columns):
            self.gestures[action] = ListGestures(self.lists[action], self.actions(n, extra),
                                                 size=lambda a=action: len(self.listed.get(a, [])))
        self.fill()

    def bind_list(self, lb: wx.ListBox, action: str) -> None:
        """One list's events: focus and selection show its item."""
        lb.Bind(wx.EVT_SET_FOCUS, lambda e: self.focused(e, action))
        lb.Bind(wx.EVT_LISTBOX, lambda e: self.show(action))

    def actions(self, n: int, extra: Sequence[Act]) -> list[Act]:
        """What the n-th list can do: move the item to each of the other lists (its menu entries; Alt+Left
        and Alt+Right for the lists on either side), and the page's own actions."""
        here = self.columns[n][0]
        acts = list(extra)
        for m, (to, _title, button) in enumerate(self.columns):
            if m != n:
                kind = "left" if m == n - 1 else "right" if m == n + 1 else ""
                acts.append(Act(kind, button, lambda here=here, to=to: self.move_from(here, to)))
        # at the ends of the row there is no list to go to: the key says so (it has no entry in the menu)
        if n == 0:
            acts.append(Act("left", _("Move to the list on the left"), lambda: None, can=lambda: False, menu=False))
        if n == len(self.columns) - 1:
            acts.append(Act("right", _("Move to the list on the right"), lambda: None, can=lambda: False, menu=False))
        return acts

    def move_from(self, here: str, to: str) -> None:
        """Move the selected item of the list `here` to the list `to`."""
        self.current = here
        self.move(to)

    def focused(self, evt: wx.FocusEvent, action: str) -> None:
        self.current = action
        self.show(action)
        evt.Skip()

    def members(self, action: str) -> list[str]:
        return [n for n in self.names if self.action_of(n) == action]

    def fill(self, keep: dict[str, int] | None = None) -> None:
        for action, lb in self.lists.items():
            names = self.members(action)
            lb.Set([self.label(n) for n in names] or [])
            self.listed[action] = names
            if names:
                want = keep.get(action, 0) if keep else 0
                lb.SetSelection(max(0, min(want, len(names) - 1)))
        self.show(self.current)

    def selected(self, action: str | None = None) -> str | None:
        which = action or self.current
        i = self.lists[which].GetSelection()
        names = self.listed.get(which, [])
        return names[i] if 0 <= i < len(names) else None

    def show(self, action: str) -> None:
        self.current = action
        name = self.selected(action)
        self.details.ChangeValue(self.describe(name) if name else "")
        if self.on_select:
            self.on_select()

    def move(self, to: str) -> None:
        src = self.current
        name = self.selected(src)
        if not name or to == src:
            return
        pos = {a: lb.GetSelection() for a, lb in self.lists.items()}
        if self.on_move(name, to) is False:
            return
        self.fill(keep=pos)
        lb = self.lists[src]
        lb.SetFocus()
        title = label_name(next(l for a, l, _b in self.columns if a == to))
        speech.answer(_("{name} moved to {list}", name=name, list=title), interrupt=True)


def _as_offered(r: dict[str, Any]) -> tuple[str, Any, Any, str, bool]:
    """What a supply row says, set apart from how it is written (old storage_first/buy flags)."""
    return (str(r.get("item") or "").lower(), r.get("min"), r.get("stock"), bagrules.supply_rule(r),
            bool(r.get("on", True)))


class BagManagerDialog(Dialog):
    def __init__(self, parent: wx.Window, character: str, profile: dict[str, Any] | None = None) -> None:
        super().__init__(parent, title=_("Bag and supplies - {name}", name=settings.profile_display(character)),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER, size=wx.Size(820, 600))
        self.character = character
        self.p = profile if profile is not None else settings.load_profile(character)
        p = self.p
        scan: dict[str, Any] = p.get("scan") or {}
        hotkeys: list[dict[str, Any]] = scan.get("hotkeys", [])
        self.hot: set[str] = {h["item"].lower() for h in hotkeys if h.get("item")}
        self.counts: dict[str, int] = {}
        rows: list[dict[str, Any]] = scan.get("bag", [])
        for b in rows:
            self.counts[b["name"]] = self.counts.get(b["name"], 0) + int(b.get("count") or 0)
        saved_rules: dict[str, dict[str, Any]] = p.get("bag_rules") or {}
        self.rules = {k: dict(v) for k, v in saved_rules.items()}
        self.shard_info, _m = shard_catalog()
        names = {n.lower(): n for n in list(self.counts) + list(self.shard_info)}
        for k in self.rules:
            names.setdefault(k, k)
        everything = sorted(names.values(), key=str.lower)
        self.shards = [n for n in everything if stats.is_shard(n)]
        self.others = [n for n in everything if not stats.is_shard(n)
                       and (n in self.counts or n.lower() in self.rules)]
        restock: list[dict[str, Any]] = p.get("restock") or []
        self.supplies = [dict(r) for r in restock]
        known = {r["item"].lower() for r in self.supplies}
        self.offered: list[dict[str, Any]] = []       # the suggestions as offered, untouched
        for r in bagrules.suggest_supplies(scan, p):
            if r["item"].lower() not in known:
                r["on"] = False          # offered, not refilled until the player ticks it
                self.offered.append(dict(r))
                self.supplies.append(r)

        root = wx.BoxSizer(wx.VERTICAL)
        nb = tabs(self)
        self.shards_page(nb)
        self.items_page(nb)
        self.supplies_page(nb)
        self.full_page(nb)
        root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        ok_cancel(self, root, _("Save"),
                  extra=[(opens(_("Copy &from another character")), lambda e: self.on_copy())])
        self.SetSizer(root)
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        self.show_supplies(0)

    # ------------------------------------------------------------ copy from another character
    def on_copy(self) -> None:
        """Copy one character's throw-away list (or any part of the bag settings) to this one: each
        list sorted item by item for every character was a lot of work. Nothing is kept until Save."""
        others = other_characters(self.character)
        if not others:
            info(self, _("No other character has settings yet."))
            return
        with CopyFromDialog(self, others, COPY_PARTS) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            source, parts, replace = d.picked()
        lines = self.copy_parts(settings.load_profile(source), parts, replace)
        info(self, _("From {name}:\n{lines}\n\nNothing is kept until you save.",
                     name=settings.profile_display(source), lines="\n".join(lines)),
             _("Copy from another character"))

    def copy_parts(self, theirs: dict[str, Any], parts: Sequence[str], replace: bool) -> list[str]:
        """Put the other character's parts into this window (not saved), and say what changed."""
        lines: list[str] = []
        lists = [a for a in bagcopy.LISTS if a in parts]
        if lists:
            self.set_leave()              # what was being typed here counts first
            self.rules, added, same = bagcopy.copy_rules(self.rules, theirs.get("bag_rules") or {}, lists, replace)
            for a in lists:
                lines.append(_("{list}: {added} put in, {same} already there", list=_(LIST_NAMES[a]),
                               added=added[a], same=same[a]))
            self._list_new_names(theirs)
        if "supplies" in parts:
            self.set_supply()
            # a suggestion nobody ticked or changed is not a line of this character: it neither counts as "already
            # there" nor stops their line coming in (it stays offered where theirs doesn't name the item)
            offered = self.untouched_offers()
            mine = [r for r in self.supplies if not any(r is o for o in offered)]
            self.supplies, added_n, same_n = bagcopy.copy_supplies(mine, theirs.get("restock") or [], replace)
            named = {str(r.get("item") or "").strip().lower() for r in self.supplies}
            self.supplies += [o for o in offered if str(o.get("item") or "").strip().lower() not in named]
            lines.append(_("Supplies: {added} put in, {same} already there", added=added_n, same=same_n))
            self.show_supplies(0)
        if "full" in parts:
            self._copy_full(bagcopy.full_settings(theirs))
            lines.append(_("Full bag and equipment by rarity: set as theirs"))
        self.shard_lists.fill()
        self.item_lists.fill()
        self.show_leave()
        return lines

    def _copy_full(self, got: dict[str, Any]) -> None:
        self.full_at.SetValue(int(got.get("bag_full_at", self.full_at.GetValue())))
        acts = [a for a, _l in FULL_LABELS]
        self.when_full.SetSelection(pick(acts, got.get("when_bag_full", acts[max(0, self.when_full.GetSelection())])))
        thrown = set(gearthrow.chosen(dict(got)))
        for rarity, box in self.gear.items():
            box.SetValue(rarity in thrown)
        self.gear_minutes.SetValue(int(got.get("gear_throw_minutes", self.gear_minutes.GetValue())))
        self.gear_bonus.SetValue(bool(got.get("gear_keep_bonus", self.gear_bonus.GetValue())))

    def _list_new_names(self, theirs: dict[str, Any]) -> None:
        """Items the copy brought in that this window doesn't list yet, by the game's spelling
        where it is known (their bag, the shard list)."""
        scan: dict[str, Any] = theirs.get("scan") or {}
        bag: list[dict[str, Any]] = scan.get("bag", [])
        spelled = {str(b.get("name", "")).lower(): str(b.get("name", "")) for b in bag if b.get("name")}
        spelled.update({n.lower(): n for n in self.shard_info})
        known = {n.lower() for n in self.shards + self.others}
        for key in self.rules:
            if key in known:
                continue
            name = spelled.get(key, key)
            (self.shards if stats.is_shard(name) else self.others).append(name)
            known.add(key)
        self.shards.sort(key=str.lower)
        self.others.sort(key=str.lower)

    def untouched_offers(self) -> list[dict[str, Any]]:
        """The supply rows that are only suggestions: unticked and as they were offered."""
        offered = {_as_offered(r) for r in self.offered}
        return [r for r in self.supplies if _as_offered(r) in offered]

    # ------------------------------------------------------------ rules
    def action_of(self, name: str) -> str:
        r = self.rules.get(name.lower())
        if r:
            return r.get("action", "keep")
        return bagrules.suggest(name, name.lower() in self.hot)[0]

    def set_action(self, name: str, action: str) -> None:
        old = self.rules.get(name.lower(), {})
        self.rules[name.lower()] = {"action": action, "keep": int(old.get("keep", 0))}

    def in_bag(self, name: str) -> str:
        n = self.counts.get(name)
        return _("{n} in the bag", n=n) if n else _("None in the bag")

    def describe(self, name: str) -> str:
        bits = [self.in_bag(name)]
        known: dict[str, Any] = self.shard_info.get(name) or {}
        price = known.get("price")
        if price:
            bits.append(_("Shard Market price when last seen: {price} arnebia", price=price))
        facts = bagrules.about(name, self.counts.get(name), name.lower() in self.hot)
        if facts != "nothing known yet" and not price:
            bits.append(facts)
        if self.action_of(name) == "sell" and not bagrules.can_sell(name):
            bits.append(_("No known buyer, so it will be stored instead"))
        when: str = (FULL_LABELS[max(0, self.when_full.GetSelection())][0] if hasattr(self, "when_full")
                else self.p.get("when_bag_full", "stop"))      # the Full bag page is built after the lists
        if self.action_of(name) in ("store", "sell") and when != "unload":
            bits.append(_("Stored or sold on a bag trip: on the Full bag page, choose to sell and store "
                          "when the bag is full"))
        return ". ".join(bits) + "."

    # ------------------------------------------------------------ shards
    def shards_page(self, nb: wx.Notebook) -> None:
        panel, box = page(nb, _("Shards"))
        self.shard_lists = SortLists(panel, box, [
            ("throw", _("&Throw away:"), _("Move to throw a&way")),
            ("keep", _("&Keep:"), _("Move to kee&p")),
            ("store", _("St&ore:"), _("Move to sto&rehouse")),
            ("sell", _("&Sell:"), _("Move to se&ll")),
        ], self.shards, self.action_of, self.describe, self.set_action, self.short_label)

    def short_label(self, name: str) -> str:
        n = self.counts.get(name)
        return _("{name} ({n})", name=name, n=n) if n else name

    # ------------------------------------------------------------ other items
    def items_page(self, nb: wx.Notebook) -> None:
        panel, box = page(nb, _("Other items"))
        self.item_lists = SortLists(panel, box, [
            ("keep", _("&Keep:"), _("Move to kee&p")),
            ("store", _("S&tore:"), _("Move to st&orehouse")),
            ("sell", _("&Sell:"), _("Move to se&ll")),
            ("throw", _("Throw awa&y:"), _("Move to thro&w away")),
        ], self.others, self.action_of, self.describe, self.set_action, self.short_label,
            lambda: self.show_leave(), extra=[Act("add", _("&Add an item"), lambda: self.add_item(), opens=True)])
        f = Form(panel)
        self.leave = f.number(_("Always leave this many in the &bag:"), 0, 0, 1000000)
        box.Add(f.grid, 0, wx.TOP, 10)
        self.leave.Bind(wx.EVT_SPINCTRL, lambda e: self.set_leave())
        buttons(panel, box, (opens(_("&Add an item")), lambda e: self.add_item()))
        self.show_leave()

    def show_leave(self) -> None:
        if not hasattr(self, "leave"):
            return              # the lists fill before the field exists
        name = self.item_lists.selected()
        on = bool(name) and self.action_of(name) != "keep"
        self.leave.Enable(on)
        enable_label(self.leave, on)
        rule: dict[str, Any] = (self.rules.get(name.lower()) or {}) if name else {}
        self.leave.SetValue(int(rule.get("keep", 0)) if name else 0)

    def set_leave(self) -> None:
        name = self.item_lists.selected()
        if name and self.action_of(name) != "keep":
            self.set_action(name, self.action_of(name))
            self.rules[name.lower()]["keep"] = self.leave.GetValue()

    def add_item(self) -> None:
        with modal(wx.TextEntryDialog(self, _("Item name, exactly as the game writes it:"), _("Add an item"))) as d:
            if d.ShowModal() != wx.ID_OK or not d.GetValue().strip():
                return
            name = d.GetValue().strip()
        if name.lower() not in {n.lower() for n in self.others + self.shards}:
            if stats.is_shard(name):
                self.shards.append(name)
                self.shards.sort(key=str.lower)
            else:
                self.others.append(name)
                self.others.sort(key=str.lower)
        if name.lower() not in self.rules:
            self.set_action(name, "keep")       # named by the player: a choice, saved like any other
        self.shard_lists.fill()
        self.item_lists.fill()
        shard = stats.is_shard(name)
        lists = self.shard_lists if shard else self.item_lists
        action = self.action_of(name)
        title = label_name(next((t for a, t, _b in lists.columns if a == action), ""))
        # a shard goes to the Shards page, not the one the player is on: say so
        said = (_("{name} added to {list} on the Shards page", name=name, list=title) if shard
                else _("{name} added to {list}", name=name, list=title))
        speech.answer(said, interrupt=True)

    # ------------------------------------------------------------ supplies
    def supplies_page(self, nb: wx.Notebook) -> None:
        panel, box = page(nb, _("Supplies"))
        self.supply_list = labeled(panel, box, _("&Supplies (ticked ones are refilled):"),
                                   lambda w: wx.CheckListBox(w, size=wx.Size(-1, 170)), 1)
        self.supply_list.Bind(wx.EVT_LISTBOX, lambda e: self.on_supply())
        self.supply_list.Bind(wx.EVT_CHECKLISTBOX, lambda e: self.set_supply(checked=e.GetInt()))
        f = Form(panel)
        self.low = f.number(_("Refill when fewer &than:"), 30, 0, 100000)
        self.fill = f.number(_("Fill &up to:"), 200, 0, 100000)
        self.source = f.choice(_("&Get more from:"), [_(l) for _s, l in SOURCE_LABELS])
        self.supply_about = f.readonly(_("Shop:"))
        box.Add(f.grid, 0, wx.EXPAND | wx.TOP, 10)
        for spin in (self.low, self.fill):
            spin.Bind(wx.EVT_SPINCTRL, lambda e: self.set_supply())
        self.source.Bind(wx.EVT_CHOICE, lambda e: self.set_supply())
        buttons(panel, box, (opens(_("&Add a supply")), lambda e: self.add_supply()),
                (_("&Remove"), lambda e: self.remove_supply()))
        # the keys and the menu every list has (a ticked box is Space's, as it always was; Enter stays the window's)
        self.supply_gestures = ListGestures(self.supply_list, [
            Act("add", _("&Add a supply"), lambda: self.add_supply(), opens=True),
            Act("remove", _("&Remove"), lambda: self.remove_supply()),
        ], size=lambda: len(self.supplies))
        # the one number the tools read as well (profile gem_keep_arnebia): what the restock may spend on potions
        # is what is above it. Its facts are in the group's title and the field's label, which a screen reader says.
        shown = _clamped(self.p.get("gem_keep_arnebia"), settings.PROFILE_DEFAULTS["gem_keep_arnebia"])
        keep = group(panel, box, _("Arnebia reserve: supply potions, the tools and the blacksmith never spend below "
                                   "it, except the Arnebia transfer, which has its own (a change counts from the next "
                                   "run)"))
        self.keep_arnebia = keep.number(_("&Never spend arnebia below:"), shown, 0, KEEP_MAX)
        self.keep_shown = shown            # what the field was opened with: saved only if it was changed
        box.Add(wx.StaticText(panel, label=_("Potions are bought only with the arnebia above this amount: if it "
                                             "isn't enough, the bot buys fewer or none, and says so.")),
                0, wx.TOP, CONTROL_GAP)

    def supply_label(self, r: dict[str, Any]) -> str:
        src = dict(SOURCE_LABELS).get(bagrules.supply_rule(r), SOURCE_LABELS[0][1])
        return _("{item}: below {low}, fill to {fill}, {src}", item=r["item"], low=r.get("min", 0),
                 fill=r.get("stock", 0), src=_(src).lower())

    def show_supplies(self, select: int) -> None:
        self.supply_list.Set([self.supply_label(r) for r in self.supplies])
        for i, r in enumerate(self.supplies):
            self.supply_list.Check(i, bool(r.get("on", True)))
        if self.supplies:
            self.supply_list.SetSelection(max(0, min(select, len(self.supplies) - 1)))
        self.on_supply()

    def on_supply(self) -> None:
        i = self.supply_list.GetSelection()
        on = 0 <= i < len(self.supplies)
        for c in (self.low, self.fill, self.source):
            c.Enable(on)
        if not on:
            self.supply_about.ChangeValue("")
            return
        r = self.supplies[i]
        self.low.SetValue(int(r.get("min", 0)))
        self.fill.SetValue(int(r.get("stock", 0)))
        self.source.SetSelection(pick([s for s, _l in SOURCE_LABELS], bagrules.supply_rule(r)))
        sl = bagrules.seller(r["item"])
        self.supply_about.ChangeValue(_("{npc}, {price} {cur} each", npc=sl[0], price=sl[1], cur=sl[2])
                                      if sl else _("No shop seen selling it yet"))

    def set_supply(self, checked: int | None = None) -> None:
        if checked is not None:
            if 0 <= checked < len(self.supplies):
                self.supplies[checked]["on"] = self.supply_list.IsChecked(checked)
            return
        i = self.supply_list.GetSelection()
        if not 0 <= i < len(self.supplies):
            return
        r = self.supplies[i]
        src = SOURCE_LABELS[max(0, self.source.GetSelection())][0]
        r.update({"min": self.low.GetValue(), "stock": self.fill.GetValue(), "source": src,
                  "storage_first": src in ("both", "storage"), "buy": src in ("both", "buy")})
        self.supply_list.SetString(i, self.supply_label(r))

    def add_supply(self) -> None:
        with modal(wx.TextEntryDialog(self, _("Item name, exactly as the game writes it:"), _("Add a supply"))) as d:
            if d.ShowModal() != wx.ID_OK or not d.GetValue().strip():
                return
            name = d.GetValue().strip()
        here = next((i for i, r in enumerate(self.supplies) if str(r.get("item") or "").strip().lower() == name.lower()),
                    None)
        if here is not None:
            # one line for an item: the one there is, ticked as the player asked for it
            self.supplies[here]["on"] = True
            self.show_supplies(here)
            self.supply_list.SetFocus()
            speech.answer(_("{item} is already in the list", item=self.supplies[here].get("item", name)), interrupt=True)
            return
        self.supplies.append(bagrules.new_supply(name))
        self.show_supplies(len(self.supplies) - 1)
        self.supply_list.SetFocus()

    def remove_supply(self) -> None:
        i = self.supply_list.GetSelection()
        if 0 <= i < len(self.supplies):
            del self.supplies[i]
            self.show_supplies(i)
            self.supply_list.SetFocus()

    # ------------------------------------------------------------ full bag
    def full_page(self, nb: wx.Notebook) -> None:
        panel, box = page(nb, _("Full bag"))
        p = self.p
        f = group(panel, box, _("Full bag"))
        self.full_at = f.number(_("The bag is full at (% of its load; crafting and gathering outside use it too):"),
                                p.get("bag_full_at", 100), 30, 100)
        acts = [a for a, _l in FULL_LABELS]
        self.when_full = f.choice(_("&When the bag is full:"), [_(l) for _a, l in FULL_LABELS],
                                  pick(acts, p.get("when_bag_full", "stop")))
        f = group(panel, box, _("Equipment picked up while farming: throw away these rarities"))
        keys = {"crude": _("&Crude"), "common": _("C&ommon"), "sophisticated": _("&Sophisticated"),
                "perfect": _("&Perfect"), "rare": _("&Rare"), "legendary": _("&Legendary")}
        thrown = gearthrow.chosen(p)
        self.gear = {r: f.check(keys[r], r in thrown) for r in gearthrow.RARITIES}
        self.gear_minutes = f.number(_("Every this many minutes, and when the ba&g is full:"),
                                     p.get("gear_throw_minutes", gearthrow.DEFAULT_MINUTES), 1, 600)
        self.gear_bonus = f.check(_("&Keep pieces with a bonus (\"plus\" in their details, the G key)"),
                                  p.get("gear_keep_bonus", True))
        box.Add(wx.StaticText(panel, label=_("Only pieces picked up during the run are thrown away: never one that "
                                             "was in the bag when it began.")), 0, wx.TOP, CONTROL_GAP)

    # ------------------------------------------------------------ save
    def on_ok(self, _evt: wx.Event) -> None:
        self.set_leave()          # typed (not clicked) spin values are read from the controls
        self.set_supply()
        p = self.p
        # self.rules holds only what somebody chose (an item only shown in Keep has no entry), so all
        # of it is stored: a "keep" rule is what a collection sale leaves alone (town.collection_left)
        p["bag_rules"] = {k: dict(v) for k, v in self.rules.items()}
        # an offered row left unticked and as it was offered is only a suggestion: not stored; every other line is,
        # ticked or not (an unticked "just tell me" line is a line the player made)
        offered = self.untouched_offers()
        p["restock"] = [r for r in self.supplies if not any(r is o for o in offered)]
        p["bag_full_at"] = self.full_at.GetValue()
        p["when_bag_full"] = FULL_LABELS[max(0, self.when_full.GetSelection())][0]
        p["gear_throw"] = [r for r, c in self.gear.items() if c.GetValue()]
        p["gear_throw_minutes"] = self.gear_minutes.GetValue()
        p["gear_keep_bonus"] = self.gear_bonus.GetValue()
        if self.keep_arnebia.GetValue() != self.keep_shown:      # a value that was not touched stays as the file has it
            p["gem_keep_arnebia"] = self.keep_arnebia.GetValue()
        if save_file(self, settings.save_profile, self.character, p):
            self.EndModal(wx.ID_OK)
