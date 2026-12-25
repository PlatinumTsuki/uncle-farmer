"""Tools: the Gem Maker and the Equipment Enhancer (engine/crafting.py does the work).

Each window sets up its tool for one character and saves it in the character's profile; Check
only runs it without spending anything (it walks there, reads the craftsman's real menus and
prices, and says what it would do), Start runs it. Both run as a job on that character's game.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, cast

import wx

from .. import settings
from ..engine import gembreak
from ..engine.crafting import CRYSTAL_LEVELS, MAX_ENHANCE, enhanceable, gear_name, shortfall
from ..engine.town import shard_catalog
from ..i18n import _
from .common import Dialog, Form, enable_label, group, labeled, ok_cancel, page, pick, save_file, tabs

CHECK = wx.ID_HIGHEST + 101
START = wx.ID_HIGHEST + 102
WHERE = ("gang", "other_gang", "city")
PROTECT = ("always", "from", "never")
GEM = re.compile(r"^\s*Level (\d+) ([A-Za-z' ]+?)\s*$")


def _enable(ctrl: wx.Window, on: bool) -> None:
    """A field and its label on or off together."""
    ctrl.Enable(on)
    enable_label(ctrl, on)


def where_names() -> list[str]:
    return [_("My own gang's (gangs pay less)"), _("Another gang's, by its name"), _("The nearest city's")]


def bag_counts(p: dict[str, Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    scan: dict[str, Any] = p.get("scan") or {}
    rows: list[dict[str, Any]] = scan.get("bag", [])
    for r in rows:
        out[r["name"]] = out.get(r["name"], 0) + int(r.get("count") or 0)
    return out


class ToolDialog(Dialog):
    """Shared parts: the profile, the craftsman choice, the arnebia reserve, Check only / Start."""

    KEY = ""

    def __init__(self, parent: wx.Window, character: str, title: str) -> None:
        super().__init__(parent, title=_("{tool} - {name}", tool=title, name=character),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.character = character
        self.p = settings.load_profile(character)
        self.cfg: dict[str, Any] = dict(self.p.get(self.KEY) or {})
        self.bag = bag_counts(self.p)
        self.root = wx.BoxSizer(wx.VERTICAL)

    def finish_layout(self) -> None:
        ok_cancel(self, self.root, _("Save"), extra=[(_("&Check only"), lambda e: self.done(CHECK)),
                                                     (_("Sta&rt"), lambda e: self.done(START))])
        self.SetSizerAndFit(self.root)
        self.SetMinSize(wx.Size(620, 520))
        self.Bind(wx.EVT_BUTTON, lambda e: self.done(wx.ID_OK), id=wx.ID_OK)

    def collect(self) -> bool:
        """Read the fields and say whether they can be used; each tool implements it."""
        raise NotImplementedError

    def common(self, f: Form) -> None:
        where = self.cfg.get("where", "gang")
        self.where = f.choice(_("Cra&ftsman:"), where_names(), WHERE.index(where) if where in WHERE else 0)
        self.gang_name = f.text(_("&Gang name (another gang's):"), self.cfg.get("gang_name", ""))
        self.gang_name.Enable(self.where.GetSelection() == 1)
        self.where.Bind(wx.EVT_CHOICE, self.on_where)
        self.keep_arnebia = f.number(_("Never spend arnebia belo&w:"), self.p.get("gem_keep_arnebia", 20000),
                                     0, 1000000000)

    def on_where(self, event: wx.CommandEvent) -> None:
        self.gang_name.Enable(self.where.GetSelection() == 1)
        event.Skip()

    def done(self, code: int) -> None:
        if not self.collect():
            return
        self.cfg["where"] = WHERE[self.where.GetSelection()]
        self.cfg["gang_name"] = self.gang_name.GetValue().strip()
        if self.cfg["where"] == "other_gang" and not self.cfg["gang_name"]:
            wx.MessageBox(_("Type the name of the gang whose craftsmen to use."), _("Gang name"),
                          wx.OK | wx.ICON_INFORMATION, self)
            self.gang_name.SetFocus()
            return
        self.p[self.KEY] = self.cfg
        self.p["gem_keep_arnebia"] = self.keep_arnebia.GetValue()
        if save_file(self, settings.save_profile, self.character, self.p):
            self.EndModal(code)


SUPPLY = ("none", "both", "storage", "buy")
AMOUNT = ("count", "most", "total")
MODES = ("gem", "bag", "stock")


def colour_of(name: str | None) -> str | None:
    m = re.match(r"^\s*Level \d+ ([A-Za-z' ]+?)(?: Shard)?\s*$", name or "", re.I)
    return m.group(1).strip() if m and "crystal" not in m.group(1).lower() else None


class GemMakerDialog(ToolDialog):
    """Two jobs: make a gem (which one, which level, how many - fetching Level 1 shards when the bag
    runs short), or make the most of the bag (every shard and gem of the ticked colours as high as
    it goes). Boost shards, protection runes, craftsman and arnebia reserve serve both."""

    KEY = "gem_maker"

    def __init__(self, parent: wx.Window, character: str) -> None:
        super().__init__(parent, character, _("Gem Maker"))
        c = self.cfg
        # profiles saved before the three questions: take what they had ("kind" made one shard's gems)
        colour: str = c.get("colour") or colour_of(c.get("kind")) or ""
        amount = "most" if c.get("amount") in ("most", "fill") else "total" if c.get("amount") == "total" else "count"
        mode = c.get("mode") if c.get("mode") in MODES else "gem"
        nb = tabs(self)

        panel, box = page(nb, _("Gems"))
        f = Form(panel)
        self.mode = f.choice(_("&What to do:"), [_("Make a gem: choose which, its level and how many"),
                                                 _("Make the most of my bag: every shard and gem as high as it goes"),
                                                 _("Stock shards: buy Level 1 shards and keep them in the storehouse")],
                             MODES.index(mode))
        box.Add(f.grid, 0, wx.EXPAND)

        # ------------------------------------------------------------ a gem
        f = group(panel, box, _("Make a gem"))
        known = {colour_of(n) for n in shard_catalog()[0]} | {colour_of(n) for n in self.bag}
        self.gem_colours = sorted({col for col in known if col} | ({colour} if colour else set()), key=str.lower)
        self.colour = f.choice(_("&Gem:"), [self.colour_label(col) for col in self.gem_colours],
                               self.gem_colours.index(colour) if colour in self.gem_colours else 0)
        self.level = f.number(_("&Level:"), c.get("level", 2), 1, 30)
        self.amount = f.choice(_("&How many:"), [_("This many more"), _("As many as I can"), _("Until the bag holds this many")],
                               AMOUNT.index(amount))
        self.count = f.number(_("&Number of gems:"), c.get("count", 10), 1, 100000)
        self.supply = f.choice(_("Get more Level 1 shards &from:"), [_("Nowhere, use what's in the bag"),
                                                                    _("The storehouse first, then the Shard Market"),
                                                                    _("The storehouse only"),
                                                                    _("The Shard Market only")],
                               pick(SUPPLY, c.get("supply", "both")))
        self.price_on, self.max_price = f.optional(_("Limit the &price at the market"), bool(c.get("max_price")),
                                                   _("Most to pay per shard (arnebia):"),
                                                   c.get("max_price") or 2000, 1, 100000000)
        self.store_gems = f.check(_("Put finished gems in the s&torehouse, so the bag keeps its room"),
                                  c.get("store_gems", False))

        # ------------------------------------------------------------ stocking shards
        f = group(panel, box, _("Stock shards (the gem and the price limit above)"))
        self.stock_count = f.number(_("Number of &shards to stock:"), c.get("stock_count", 1000), 1, 100000000)

        # ------------------------------------------------------------ the whole bag
        f = group(panel, box, _("Make the most of my bag"))
        chosen: list[str] = c.get("colours", [])
        self.colours = sorted({name_colour for n in self.bag if (name_colour := colour_of(n))}
                              | set(chosen), key=lambda colour: colour.lower())
        self.colour_list = labeled(f.parent, f.box, _("Colo&urs (none ticked: all of them):"),
                                   lambda w: wx.CheckListBox(w, size=wx.Size(-1, 110)), 1)
        self.colour_list.Set([self.colour_label(col) for col in self.colours])
        for i, col in enumerate(self.colours):
            self.colour_list.Check(i, col in chosen)
        f2 = Form(f.parent)
        self.up_to = f2.number(_("Highest l&evel to make:"), c.get("up_to", 20), 2, 30)
        self.keep = f2.number(_("&Keep at least this many of each level:"), c.get("keep", 0), 0, 1000)
        f.box.Add(f2.grid, 0, wx.EXPAND | wx.ALL, 8)

        # ------------------------------------------------------------ combining, craftsman, plan
        panel, box = page(nb, _("Combining and craftsman"))
        f = group(panel, box, _("Combining gems (3 make 1, 50% chance)"))
        self.boost = f.check(_("&Add a leftover matching shard for +20% (level 2 and up)"), c.get("boost", True))
        self.protect = f.check(_("Use Gem &Protection Runes (a failure breaks no gem)"), c.get("protect", False))
        f = group(panel, box, _("Craftsman and spending"))
        self.common(f)
        self.plan = labeled(panel, box, _("Plan, from the last scan of your bag:"),
                            lambda w: wx.TextCtrl(w, style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 140)), 1)

        def changed(_evt: wx.Event) -> None:
            self.sync()
            self.show_plan()
        for choice in (self.mode, self.colour, self.amount, self.supply):
            choice.Bind(wx.EVT_CHOICE, changed)
        for spin in (self.level, self.count, self.up_to, self.keep, self.stock_count):
            spin.Bind(wx.EVT_SPINCTRL, changed)
        for box_ in (self.price_on, self.boost, self.protect, self.store_gems):
            box_.Bind(wx.EVT_CHECKBOX, changed)
        self.colour_list.Bind(wx.EVT_CHECKLISTBOX, changed)
        self.root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        self.finish_layout()
        self.sync()
        self.show_plan()

    def sync(self) -> None:
        mode = MODES[self.mode.GetSelection()]
        gem_mode, stock_mode = mode == "gem", mode == "stock"
        for ctrl in (self.level, self.amount, self.supply, self.store_gems):
            _enable(ctrl, gem_mode)
        _enable(self.colour, gem_mode or stock_mode)
        for ctrl in (self.colour_list, self.up_to, self.keep):
            _enable(ctrl, mode == "bag")
        _enable(self.stock_count, stock_mode)
        market = stock_mode or (gem_mode and self.supply.GetSelection() not in (0, 2))
        _enable(self.count, gem_mode and AMOUNT[self.amount.GetSelection()] != "most")
        _enable(self.price_on, market)
        _enable(self.max_price, market and self.price_on.GetValue())

    def levels(self, colour: str, shards: bool = False) -> dict[int, int]:
        out: dict[int, int] = {}
        for n, k in self.bag.items():
            if colour_of(n) == colour and (("Shard" in n) == shards):
                m = re.match(r"^\s*Level (\d+)", n)
                lv = int(m.group(1)) if m else 0
                out[lv] = out.get(lv, 0) + k
        return out

    def colour_label(self, colour: str) -> str:
        gems, shards = self.levels(colour), self.levels(colour, True)
        bits = [_("{n} gems at level {lv}", n=gems[k], lv=k) for k in sorted(gems)]
        bits += [_("{n} shards at level {lv}", n=shards[k], lv=k) for k in sorted(shards)]
        if not bits:
            return _("{colour} (none in the bag)", colour=colour)
        return _("{colour}: {what}", colour=colour, what=", ".join(bits))

    def simulate(self, colour: str, gems_in: Mapping[int, float], shards_in: Mapping[int, float], up_to: int,
                 keep: int = 0) -> list[str]:
        """Expected results for one colour, the way the Gem Maker works: shards into gems, then up."""
        gems: dict[int, float] = dict(gems_in)
        shards: dict[int, float] = dict(shards_in)
        lines: list[str] = []
        boost = self.boost.GetValue()
        for _round in range(6):
            moved = False
            for lv in sorted(shards):
                kept = boost and 2 <= lv < up_to and gems.get(lv, 0) - keep >= 3     # for the +20%
                if lv <= up_to and shards[lv] >= 4 and not kept:
                    gems[lv] = gems.get(lv, 0) + shards[lv] // 4
                    shards[lv] %= 4
                    moved = True
            for lv in range(1, up_to):
                tries = int(max(0, gems.get(lv, 0) - keep) // 3)
                if not tries:
                    continue
                helped = min(tries, shards.get(lv, 0)) if boost and lv >= 2 else 0     # a shard goes in each try
                if helped:
                    shards[lv] -= helped
                chance = 0.5 + 0.2 * helped / tries
                made, failed = tries * chance, tries * (1 - chance)
                # success: 3 gems become 1 a level up; failure: one of the 3 shatters into a shard
                # (a protection rune saves it)
                gems[lv] = gems.get(lv, 0) - 3 * made - (0 if self.protect.GetValue() else failed)
                if not self.protect.GetValue():
                    shards[lv] = shards.get(lv, 0) + failed
                gems[lv + 1] = gems.get(lv + 1, 0) + made
                moved = True
            if not moved:
                break
        top = {lv: int(round(n)) for lv, n in gems.items() if int(round(n)) > 0}
        if top:
            lines.append(_("{colour}: about {gems}", colour=colour,
                           gems=", ".join(_("{n} at level {lv}", n=top[lv], lv=lv) for lv in sorted(top))))
        return lines

    def show_plan(self) -> None:
        plans = {"gem": self.gem_plan, "bag": self.bag_plan, "stock": self.stock_plan}
        self.plan.ChangeValue("\n".join(plans[MODES[self.mode.GetSelection()]]()))

    def stock_plan(self) -> list[str]:
        if not self.gem_colours:
            return [_("No gem kinds known yet.")]
        col = self.gem_colours[max(0, self.colour.GetSelection())]
        shard1, n = "Level 1 %s Shard" % col, self.stock_count.GetValue()
        known: dict[str, Any] = shard_catalog()[0].get(shard1) or {}
        price = known.get("price")
        cost = _(", about {total} arnebia at the market's last seen price", total=n * price) if price else ""
        return [_("Buy {n} {shard} at the Shard Market, a bagful at a time, and put each bagful in the storehouse{cost}.",
                  n=n, shard=shard1, cost=cost),
                _("It stops at the number, the price limit, your arnebia reserve, or a full storehouse.")]

    def bag_plan(self) -> list[str]:
        lines: list[str] = []
        ticked = [col for i, col in enumerate(self.colours) if self.colour_list.IsChecked(i)] or self.colours
        for col in ticked:
            lines += self.simulate(col, dict(self.levels(col)), dict(self.levels(col, True)),
                                   self.up_to.GetValue(), self.keep.GetValue())
        if lines:
            lines.insert(0, _("Every shard into gems, then each colour up as far as it goes (failures give back "
                              "a shard, which is used again). Expected:"))
        return lines or [_("Nothing to do: no gems or shards in the bag yet.")]

    def gem_plan(self) -> list[str]:
        if not self.gem_colours:
            return [_("No gem kinds known yet.")]
        col = self.gem_colours[max(0, self.colour.GetSelection())]
        level = self.level.GetValue()
        gem, shard1 = "Level %d %s" % (level, col), "Level 1 %s Shard" % col
        supply = SUPPLY[self.supply.GetSelection()]
        gems, shards = self.levels(col), self.levels(col, True)
        lines = [_("In the bag: {n} {gem}.", n=gems.get(level, 0), gem=gem)]
        source = {"none": "", "both": _("the storehouse, then the Shard Market"), "storage": _("the storehouse"),
                  "buy": _("the Shard Market")}[supply]
        if AMOUNT[self.amount.GetSelection()] != "most":
            n = self.count.GetValue()
            if AMOUNT[self.amount.GetSelection()] == "total":
                n = max(0, n - gems.get(level, 0))
            _short, need = shortfall(gems, shards, level, n, self.protect.GetValue())
            lines.append(_("Make {n} more {gem}.", n=n, gem=gem))
            if not need:
                lines.append(_("What's in the bag should be enough (a combine works half the time, so maybe not)."))
            else:
                known: dict[str, Any] = shard_catalog()[0].get(shard1) or {}
                price = known.get("price")
                cost = _(", about {total} arnebia at the market's last seen price", total=need * price) if price else ""
                lines.append(_("That takes about {k} more {shard}{cost}, plus the craftsman's fees.",
                               k=need, shard=shard1, cost=cost))
                lines.append(_("They come from {source}, a bagful at a time.", source=source) if source else
                             _("Nowhere to get them from: it makes what the bag allows."))
        else:
            lines.append(_("Make as many {gem} as I can.", gem=gem))
            lines += self.simulate(col, dict(gems), dict(shards), level)
            if source:
                lines.append(_("Then fill the bag with {shard} from {source} and make them up, again and again.",
                               shard=shard1, source=source))
        return lines

    def collect(self) -> bool:
        c = self.cfg
        c["mode"] = MODES[self.mode.GetSelection()]
        c["colour"] = self.gem_colours[max(0, self.colour.GetSelection())] if self.gem_colours else ""
        c["level"] = self.level.GetValue()
        c["amount"] = AMOUNT[self.amount.GetSelection()]
        c["count"] = self.count.GetValue()
        c["supply"] = SUPPLY[self.supply.GetSelection()]
        c["max_price"] = self.max_price.GetValue() if self.price_on.GetValue() else 0
        c["store_gems"] = self.store_gems.GetValue()
        c["stock_count"] = self.stock_count.GetValue()
        c["colours"] = [col for i, col in enumerate(self.colours) if self.colour_list.IsChecked(i)]
        c["up_to"] = self.up_to.GetValue()
        c["keep"] = self.keep.GetValue()
        c["boost"] = self.boost.GetValue()
        c["protect"] = self.protect.GetValue()
        for old in ("kind", "each", "raise_after", "shards", "raise"):
            c.pop(old, None)
        return True


class GemBreakerDialog(ToolDialog):
    """What to break into shards (engine/gembreak.py). It can't be undone: nothing is ticked at first,
    the plan shows what would go, and Start asks once more."""

    KEY = "gem_breaker"

    def __init__(self, parent: wx.Window, character: str) -> None:
        super().__init__(parent, character, _("Gem Breaker"))
        c = self.cfg = {**gembreak.DEFAULTS, **self.cfg}
        nb = tabs(self)

        panel, box = page(nb, _("What to break"))
        chosen: list[str] = c["colours"]
        self.colours = sorted({col for n in self.bag if (col := colour_of(n))} | set(chosen), key=str.lower)
        self.colour_list = labeled(panel, box, _("&Gems to break:"),
                                   lambda w: wx.CheckListBox(w, size=wx.Size(-1, 130)), 1)
        self.colour_list.Set([self.colour_label(col) for col in self.colours])
        for i, col in enumerate(self.colours):
            self.colour_list.Check(i, col in chosen)
        f = Form(panel)
        self.top = f.number(_("&Highest gem level to break:"), c["top"], 1, 30)
        self.stop = f.choice(_("Break &down to:"), [_("Shards"), _("Gems of a level")],
                             pick(gembreak.STOPS, c["stop"]))
        self.stop_level = f.number(_("Gem &level to stop at:"), c["stop_level"], 1, 29)
        self.keep = f.number(_("&Keep at least this many of each gem and level:"), c["keep"], 0, 100000)
        box.Add(f.grid, 0, wx.EXPAND | wx.TOP, 8)
        f = group(panel, box, _("Enhance Crystals (breaking them costs arnebia)"))
        self.weapon = f.check(_("Break &Weapon Enhance Crystals"), c["weapon"])
        self.equipment = f.check(_("Break &Equipment Enhance Crystals"), c["equipment"])
        self.crystal_top = f.number(_("Highest crystal level to &break:"), c["crystal_top"], 1, 8)
        self.crystal_keep = f.number(_("Keep at least this many of each crystal and le&vel:"), c["crystal_keep"],
                                     0, 100000)

        panel, box = page(nb, _("Craftsman and selling"))
        f = group(panel, box, _("Craftsman and spending"))
        self.common(f)
        f = group(panel, box, _("Afterwards"))
        self.sell = f.check(_("&Sell shards by the bag manager's rules (when done, or when too heavy)"), c["sell"])
        self.plan = labeled(panel, box, _("Plan, from the last scan of your bag:"),
                            lambda w: wx.TextCtrl(w, style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 140)), 1)

        def changed(_evt: wx.Event) -> None:
            self.sync()
        self.stop.Bind(wx.EVT_CHOICE, changed)
        for spin in (self.top, self.stop_level, self.keep, self.crystal_top, self.crystal_keep):
            spin.Bind(wx.EVT_SPINCTRL, changed)
        for tick in (self.weapon, self.equipment):
            tick.Bind(wx.EVT_CHECKBOX, changed)
        self.colour_list.Bind(wx.EVT_CHECKLISTBOX, changed)
        self.root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        self.finish_layout()
        self.sync()

    def colour_label(self, colour: str) -> str:
        got = sorted((int(m.group(1)), n) for name, n in self.bag.items()
                     if (m := GEM.match(name)) and m.group(2).lower() == colour.lower())
        if not got:
            return colour
        return _("{colour}: {what}", colour=colour,
                 what=", ".join(_("{n} at level {lv}", n=n, lv=lv) for lv, n in got))

    def settings_now(self) -> dict[str, Any]:
        return {"colours": [col for i, col in enumerate(self.colours) if self.colour_list.IsChecked(i)],
                "top": self.top.GetValue(), "stop": gembreak.STOPS[self.stop.GetSelection()],
                "stop_level": self.stop_level.GetValue(), "keep": self.keep.GetValue(),
                "weapon": self.weapon.GetValue(), "equipment": self.equipment.GetValue(),
                "crystal_top": self.crystal_top.GetValue(), "crystal_keep": self.crystal_keep.GetValue(),
                "sell": self.sell.GetValue()}

    def plan_lines(self) -> list[str]:
        gone, made = gembreak.outcome(self.bag, self.settings_now())
        if not gone:
            return [_("Nothing would be broken: tick what to break.")]
        prices = {k.lower(): (v or {}).get("price") or 0 for k, v in shard_catalog()[0].items()}
        lines = [_("Breaks {n} {item}.", n=n, item=gembreak.pretty(name)) for name, n in gone.items()]
        lines += [_("Leaves {n} {item}.", n=n, item=gembreak.pretty(name)) for name, n in made.items()]
        worth = sum(n * prices.get(name, 0) for name, n in made.items())
        if worth:
            lines.append(_("The shards are worth about {total} arnebia at the last seen prices.", total=worth))
        if any((item := gembreak.parse(name)) and item.crystal for name in gone):
            lines.append(_("Crystals: what they give and cost is read from the craftsman's page."))
        return lines

    def sync(self) -> None:
        _enable(self.stop_level, gembreak.STOPS[self.stop.GetSelection()] == "level")
        crystals = self.weapon.GetValue() or self.equipment.GetValue()
        _enable(self.crystal_top, crystals)
        _enable(self.crystal_keep, crystals)
        self.plan.ChangeValue("\n".join(self.plan_lines()))

    def collect(self) -> bool:
        now = self.settings_now()
        if not (now["colours"] or now["weapon"] or now["equipment"]):
            wx.MessageBox(_("Tick at least one gem, or a kind of crystal."), _("Gem Breaker"),
                          wx.OK | wx.ICON_INFORMATION, self)
            self.colour_list.SetFocus()
            return False
        self.cfg.update(now)
        return True

    def done(self, code: int) -> None:
        if code == START and wx.MessageBox(
                _("Breaking can't be undone.") + "\n" + "\n".join(self.plan_lines()) + "\n" + _("Break them now?"),
                _("Gem Breaker"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
            return
        super().done(code)


def unclear(pieces: Sequence[Mapping[str, Any]]) -> bool:
    """Several bag pieces of one name, the quality or the level of one of them missing from the scan
    (an older scan did not keep the quality): equal on what the scan has does not make them alike."""
    return len(pieces) > 1 and any(type(p.get("quality")) is not int or type(p.get("enhanced")) is not int
                                   for p in pieces)


def _bag_pieces(scan: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]] | None:
    """The scan's bag gear that can be enhanced, by name; None when the scan has no list of it."""
    rows: object = scan.get("bag_gear")
    if not isinstance(rows, list):
        return None
    by_name: dict[str, list[dict[str, Any]]] = {}
    for row in cast("list[object]", rows):
        if isinstance(row, dict) and isinstance(cast("dict[str, Any]", row).get("name"), str):
            piece = cast("dict[str, Any]", row)
            name = gear_name(piece["name"])
            if name and enhanceable(name):
                by_name.setdefault(name, []).append(piece)
    return by_name


def _all_maxed(pieces: Sequence[Mapping[str, Any]]) -> bool:
    return all(isinstance(p.get("enhanced"), int) and p["enhanced"] >= MAX_ENHANCE for p in pieces)


def has_unclear(scan: Mapping[str, Any]) -> bool:
    """Whether a name the list offers is marked for want of a quality or a level in the scan."""
    return any(unclear(pieces) for pieces in (_bag_pieces(scan) or {}).values() if not _all_maxed(pieces))


def bag_candidates(scan: Mapping[str, Any]) -> tuple[dict[str, str], bool]:
    """(the pieces the list offers: name -> what the list shows, whether the scan listed the bag's gear at all).
    A name is offered when a piece of it in the bag can still go up; a name that several bag pieces
    bear, not all alike (the tool can't tell which is meant, or the scan lacks what would tell), is marked so."""
    by_name = _bag_pieces(scan)
    if by_name is None:
        return {}, False
    out: dict[str, str] = {}
    for name, pieces in by_name.items():
        if _all_maxed(pieces):
            continue
        differ = len({(p.get("quality"), p.get("enhanced")) for p in pieces}) > 1 or unclear(pieces)
        out[name] = _("{name} (the bag has pieces of this name that differ: only the one below your goal is enhanced, "
                      "and only if just one is; otherwise none is touched)",
                      name=name) if differ else name
    return out, True


def _same(name: str) -> str:
    """A piece's name as the enhancer compares it: spaces and capitals left out."""
    return " ".join(name.split()).casefold()


def enhancer_note(scanned: bool, offers: bool, kept: bool, lacking: bool = False) -> str:
    """What to know about the Equipment Enhancer's list, read before the list itself."""
    if not scanned:
        return _("There is no scan of this character's bag with its gear yet. Scan it in the profile window, "
                 "then open this window again: only pieces in the bag are enhanced.")
    lines = [_("From the last scan of your bag. The Forger enhances only pieces in the bag, never a worn one: "
               "take it off first. A piece you got after the scan is listed once you scan again.")]
    if not offers:
        lines.append(_("The last scan found no piece in the bag that can be enhanced."))
    if lacking:
        lines.append(_("The last scan lacks the quality or the level of some pieces that share a name, so they can't "
                       "be told apart: scan again."))
    if kept:
        lines.append(_("A piece marked as chosen before is not offered by the last scan (not in the bag, or at the "
                       "highest level); the tool looks in the bag when it runs. Untick it to forget it."))
    return " ".join(lines)


class EnhancerDialog(ToolDialog):
    KEY = "enhancer"

    def __init__(self, parent: wx.Window, character: str) -> None:
        super().__init__(parent, character, _("Equipment Enhancer"))
        c = self.cfg
        nb = tabs(self)

        panel, box = page(nb, _("Equipment"))
        # The Forger enhances only pieces in the bag, so the list is the bag's gear from the last scan.
        # A saved choice that scan doesn't show stays in the list (said so), never dropped unseen.
        scan: dict[str, Any] = self.p.get("scan") or {}
        offered, scanned = bag_candidates(scan)
        saved: object = c.get("items")
        chosen = {gear_name(g) for g in (cast("list[object]", saved) if isinstance(saved, list) else [])
                  if isinstance(g, str)}
        # a name the game spells with other spaces or capitals is the same piece (the enhancer reads it so)
        like = {_same(name) for name in chosen}
        known = {_same(name) for name in offered}
        kept: list[str] = []
        for g in sorted(chosen, key=str.lower):
            if _same(g) not in known and enhanceable(g):
                known.add(_same(g))
                kept.append(g)
        self.gear = sorted(offered, key=str.lower) + kept
        labels = [offered[g] for g in sorted(offered, key=str.lower)] + [
            _("{name} (chosen before, not offered by the last scan)", name=g) for g in kept]
        self.note = labeled(panel, box, _("About this list:"),
                lambda w: wx.TextCtrl(w, value=enhancer_note(scanned, bool(offered), bool(kept), has_unclear(scan)),
                                      style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 70)))
        self.items = labeled(panel, box, _("&Equipment to enhance:"), lambda w: wx.CheckListBox(w, size=wx.Size(-1, 170)), 1)
        self.items.Set(labels)
        for i, g in enumerate(self.gear):
            self.items.Check(i, _same(g) in like)
        f = Form(panel)
        self.up_to = f.number(_("Enhance &up to (+):"), min(MAX_ENHANCE, c.get("up_to", 10)), 1, MAX_ENHANCE)
        box.Add(f.grid, 0, wx.EXPAND | wx.TOP, 10)

        panel, box = page(nb, _("Crystals"))
        f = group(panel, box, _("Enhance Crystals"))
        self.crystals = f.check(_("&Make Enhance Crystals from crystal shards when needed"),
                                c.get("make_crystals", True))
        self.supply = f.choice(_("Get crystal shards &from:"), [_("Nowhere, use what's in the bag"),
                                                                _("The storehouse first, then the Shard Broker"),
                                                                _("The storehouse only"), _("The Shard Broker only")],
                               pick(SUPPLY, c.get("crystal_supply", "both")))
        self.price_on, self.max_price = f.optional(_("Limit the &price at the Shard Broker"),
                                                   bool(c.get("crystal_max_price")),
                                                   _("Most to pay per shard (arnebia):"),
                                                   c.get("crystal_max_price") or 5000, 1, 100000000)
        self.stock = f.number(_("&Keep this many crystals in the bag before starting (0: only as needed):"),
                              c.get("crystal_stock", 0), 0, 100000)
        self.refill = f.number(_("When crystals run &out, make this many more:"), c.get("crystal_refill", 10),
                               1, 100000)
        have = ["%s: %d" % (n, k) for n, k in sorted(self.bag.items())
                if re.search(r"Enhance (Crystal|Protection Rune|Boost Rune)", n)]
        self.have = labeled(panel, box, _("You have (last scan):"),
                            lambda w: wx.TextCtrl(w, value="\n".join(have) or _("No crystals or runes seen yet."),
                                                  style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 90)), 1)
        self.levels = labeled(panel, box, _("Which crystal level an item takes:"),
                              lambda w: wx.TextCtrl(w, value=crystal_notes(),
                                                    style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 90)), 1)

        panel, box = page(nb, _("Runes and limits"))
        f = group(panel, box, _("Runes"))
        self.protect = f.choice(_("&Protection runes (a failure keeps the level):"),
                                [_("On every try"), _("From a level on"), _("Never")],
                                pick(PROTECT, c.get("protect", "always")))
        self.protect_from = f.number(_("From (+):"), min(MAX_ENHANCE, c.get("protect_from", 8)), 1, MAX_ENHANCE)
        self.boost = f.check(_("Use &boost runes when I have enough (+5%)"), c.get("boost", False))
        f = group(panel, box, _("Limits"))
        self.max_fails = f.number(_("Give up a piece after this many failures &in a row (then the next piece):"),
                                  c.get("max_fails", 5), 1, 100)
        f = group(panel, box, _("Craftsman and spending"))
        self.common(f)
        for choice in (self.protect, self.supply):
            choice.Bind(wx.EVT_CHOICE, lambda e: self.sync())
        for box_ in (self.crystals, self.price_on):
            box_.Bind(wx.EVT_CHECKBOX, lambda e: self.sync())
        self.root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        self.finish_layout()
        self.sync()

    def sync(self) -> None:
        _enable(self.protect_from, self.protect.GetSelection() == 1)
        making = self.crystals.GetValue()
        for ctrl in (self.supply, self.stock, self.refill):
            _enable(ctrl, making)
        broker = making and self.supply.GetSelection() not in (0, 2)
        _enable(self.price_on, broker)
        _enable(self.max_price, broker and self.price_on.GetValue())

    def collect(self) -> bool:
        items = [g for i, g in enumerate(self.gear) if self.items.IsChecked(i)]
        self.cfg.update(items=items, up_to=self.up_to.GetValue(), protect=PROTECT[self.protect.GetSelection()],
                        protect_from=self.protect_from.GetValue(), boost=self.boost.GetValue(),
                        make_crystals=self.crystals.GetValue(), max_fails=self.max_fails.GetValue(),
                        crystal_supply=SUPPLY[self.supply.GetSelection()],
                        crystal_max_price=self.max_price.GetValue() if self.price_on.GetValue() else 0,
                        crystal_stock=self.stock.GetValue(), crystal_refill=self.refill.GetValue())
        return True


def crystal_notes() -> str:
    """The crystal-level table as lines for the window."""
    rows: list[str] = []
    top: int | None = None
    for lo, lv in CRYSTAL_LEVELS:
        rows.append(_("Gear of level {lo} and up: Level {lv} crystals", lo=lo, lv=lv) if top is None else
                    _("Gear of levels {lo} to {hi}: Level {lv} crystals", lo=lo, hi=top - 1, lv=lv))
        top = lo
    return "\n".join(reversed(rows)) + "\n" + _("The bot reads the real one from the Forger every try.")
