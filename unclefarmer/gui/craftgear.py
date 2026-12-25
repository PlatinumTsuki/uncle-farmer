"""Tools, Craft equipment (engine/craftgear.py does the work).

The list of pieces to craft, top to bottom (level, class, piece, quality of the recipe, how many),
where the materials come from and the most a piece the market may charge for each, and what
happens to each piece made: the grades thrown away, a piece with a bonus kept, the pieces put into
the storehouse, and when to stop. Check only walks to the artisan, reads the fees and spends
nothing; Start runs it.
"""

from __future__ import annotations

from typing import Any

import wx

from ..engine import craftgear as cg, gearthrow
from ..i18n import _
from .common import Form, buttons, group, labeled, page, tabs
from .crafting import CHECK, START, ToolDialog
from .listgestures import Act, ListGestures


def grade_labels() -> list[str]:
    return [_(gearthrow.LABELS[g]) for g in gearthrow.RARITIES]


def class_of(p: dict[str, Any]) -> str:
    """The character's class as the artisan's list names it (its Witcher is "Sorcerer")."""
    scanned: dict[str, Any] = p.get("scan") or {}
    cls = str(scanned.get("class") or "")
    cls = "Sorcerer" if cls.lower() == "witcher" else cls
    return cls if cls in cg.CLASSES else cg.CLASSES[0]


def level_of(p: dict[str, Any]) -> int:
    """The highest crafting level the character can use (the list's first one when unknown)."""
    scanned: dict[str, Any] = p.get("scan") or {}
    try:
        lv = int(scanned.get("level") or 0)
    except (TypeError, ValueError):
        lv = 0
    usable = [x for x in cg.LEVELS if x <= lv]
    return usable[-1] if usable else cg.LEVELS[0]


def _price(v: object) -> int:
    try:
        return max(0, int(str(v)))
    except ValueError:
        return 0


def line_label(line: dict[str, Any]) -> str:
    n = cg.count_of(line)
    return _("Level {level} {cls}, {piece}, {quality}: {count}", level=line.get("level"), cls=line.get("class"),
             piece=line.get("piece"), quality=_(cg.QUALITY_LABELS.get(str(line.get("quality")), "?")),
             count=n if n else _("as many as it can"))


class CraftGearDialog(ToolDialog):
    KEY = "craft_equipment"
    shown = ""                  # the material whose price the price box shows

    def __init__(self, parent: wx.Window, character: str) -> None:
        super().__init__(parent, character, _("Craft equipment"))
        c = self.cfg = cg.config({"craft_equipment": self.cfg})
        self.book = cg.catalogue()
        self.lines: list[dict[str, Any]] = cg.lines_of(c)
        self.prices: dict[str, int] = {str(m): _price(v) for m, v in dict(c["prices"]).items() if _price(v) > 0}
        nb = tabs(self)

        panel, box = page(nb, _("List"))
        self.list = labeled(panel, box, _("&To craft, top to bottom:"),
                            lambda w: wx.ListBox(w, size=wx.Size(-1, 140)), 1)
        f = group(panel, box, _("A piece to add"))
        self.level = f.choice(_("&Level:"), [str(lv) for lv in cg.LEVELS], cg.LEVELS.index(level_of(self.p)))
        self.cls = f.choice(_("Cl&ass:"), list(cg.CLASSES), cg.CLASSES.index(class_of(self.p)))
        self.piece = f.choice(_("&Piece:"), [], 0)
        self.quality = f.choice(_("&Quality of the recipe:"), [], 0)
        self.count = f.number(_("&How many (0: as many as it can):"), 1, 0, 100000)
        self.needs = labeled(panel, box, _("Materials for &one, and what your bag had at the last scan:"),
                             lambda w: wx.TextCtrl(w, style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 70)))
        buttons(panel, box, (_("A&dd to the list"), self.on_add), (_("Change the &number"), self.on_count),
                (_("Remo&ve"), self.on_remove), (_("Move &up"), lambda e: self.on_move(-1)),
                (_("Move do&wn"), lambda e: self.on_move(1)), (_("Empty the l&ist"), self.on_clear))
        # the keys and the menu every list has (Enter stays the window's own: the list has nothing to edit)
        self.gestures = ListGestures(self.list, [
            Act("add", _("A&dd to the list"), lambda: self.on_add()),
            Act("", _("Change the &number"), lambda: self.on_count()),
            Act("up", _("Move &up"), lambda: self.on_move(-1)),
            Act("down", _("Move do&wn"), lambda: self.on_move(1)),
            Act("remove", _("Remo&ve"), lambda: self.on_remove()),
            Act("", _("Empty the l&ist"), lambda: self.on_clear(), needs_row=False, can=lambda: bool(self.lines)),
        ], size=lambda: len(self.lines))

        panel, box = page(nb, _("Materials"))
        f = group(panel, box, _("Equipment Maker and spending"))
        self.common(f)
        f = group(panel, box, _("Missing materials"))
        self.storage = f.check(_("Take them out of the town &storehouse"), c["storage"])
        self.buy = f.check(_("&Buy what is still missing at the market"), c["buy"])
        self.gold_cap = f.number(_("Most gold c&oins on materials in one run (0: no limit):"),
                                 int(c["gold_cap"] or 0), 0, 2000000000)
        f = group(panel, box, _("Most gold coins a piece at the market"))
        self.material = f.choice(_("&Material:"), [], 0)
        self.price = f.number(_("Most gold coins a &piece (0: any price):"), 0, 0, 100000000)
        buttons(panel, box, (_("S&et that price"), self.on_price))
        self.price_list = labeled(panel, box, _("Prices &kept:"), lambda w: wx.ListBox(w, size=wx.Size(-1, 90)), 1)

        panel, box = page(nb, _("Each piece"))
        self.throw = labeled(panel, box, _("&Throw away the pieces of these grades as they come:"),
                             lambda w: wx.CheckListBox(w, choices=grade_labels(), size=wx.Size(-1, 110)))
        f = Form(panel)
        self.keep_bonus = f.check(_("&Keep a piece with a bonus, whatever its grade"), c["keep_bonus"])
        self.store = f.check(_("Put the pieces kept into the town st&orehouse"), c["store"])
        box.Add(f.grid, 0, wx.EXPAND | wx.TOP, 8)
        self.stop_grades = labeled(panel, box, _("&End a line as soon as one of these grades comes (a normal recipe "
                                                 "makes any grade):"),
                                   lambda w: wx.CheckListBox(w, choices=grade_labels(), size=wx.Size(-1, 110)))
        f = Form(panel)
        self.stop_bonus = f.check(_("Stop the &whole run when a piece with a bonus comes (else it is said and the "
                                    "list goes on)"), c["stop_bonus"])
        box.Add(f.grid, 0, wx.EXPAND | wx.TOP, 8)
        for ctrl, key in ((self.throw, "throw"), (self.stop_grades, "stop_grades")):
            chosen = {str(g).lower() for g in c[key]}
            for i, g in enumerate(gearthrow.RARITIES):
                ctrl.Check(i, g in chosen)

        self.level.Bind(wx.EVT_CHOICE, lambda e: self.fill_pieces())
        self.cls.Bind(wx.EVT_CHOICE, lambda e: self.fill_pieces())
        self.piece.Bind(wx.EVT_CHOICE, lambda e: self.fill_qualities())
        self.material.Bind(wx.EVT_CHOICE, lambda e: self.on_material())
        self.quality.Bind(wx.EVT_CHOICE, lambda e: self.show_needs())
        self.root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        self.finish_layout()
        self.fill_pieces()
        self.show_lines()
        self.show_prices()

    # ------------------------------------------------------------------------------------ the piece to add
    def chosen_level(self) -> int:
        return cg.LEVELS[max(0, self.level.GetSelection())]

    def chosen_class(self) -> str:
        return cg.CLASSES[max(0, self.cls.GetSelection())]

    def fill_pieces(self) -> None:
        self.piece.Set(cg.pieces_of(self.book, self.chosen_level(), self.chosen_class()))
        if self.piece.GetCount():
            self.piece.SetSelection(0)
        self.fill_qualities()

    def chosen_piece(self) -> str:
        i = self.piece.GetSelection()
        return self.piece.GetString(i) if i >= 0 else ""

    def fill_qualities(self) -> None:
        self.qualities = cg.qualities_of(self.book, self.chosen_level(), self.chosen_class(), self.chosen_piece())
        self.quality.Set([_(cg.QUALITY_LABELS[q]) for q in self.qualities])
        if self.qualities:
            self.quality.SetSelection(0)
        self.show_needs()

    def chosen_recipe(self) -> cg.Recipe | None:
        i = self.quality.GetSelection()
        if i < 0 or i >= len(self.qualities):
            return None
        return cg.find(self.book, {"level": self.chosen_level(), "class": self.chosen_class(),
                                   "piece": self.chosen_piece(), "quality": self.qualities[i]})

    def bag_count(self, name: str) -> int:
        return sum(n for k, n in self.bag.items() if cg.squeeze(k).lower() == cg.squeeze(name).lower())

    def show_needs(self) -> None:
        r = self.chosen_recipe()
        if r is None:
            self.needs.ChangeValue("")
            return
        lines = [_("{n} {item} (you had {have})", n=k, item=m, have=self.bag_count(m)) for m, k in r.needs.items()]
        if not r.seen:
            lines.append(_("Not read in the game yet: the bot reads the real recipe at the artisan."))
        self.needs.ChangeValue("\n".join(lines))

    # ------------------------------------------------------------------------------------ the list
    def show_lines(self, select: int | None = 0) -> None:
        self.list.Set([line_label(x) for x in self.lines])
        if select is not None and 0 <= select < len(self.lines):
            self.list.SetSelection(select)
        self.fill_materials()

    def selected(self) -> int:
        i = self.list.GetSelection()
        return i if 0 <= i < len(self.lines) else -1

    def on_add(self, _evt: wx.Event | None = None) -> None:
        r = self.chosen_recipe()
        if r is None:
            return
        self.lines.append({"level": r.level, "class": r.cls, "piece": r.piece, "quality": r.quality,
                           "count": self.count.GetValue(), "id": r.id})
        self.show_lines(len(self.lines) - 1)

    def on_count(self, _evt: wx.Event | None = None) -> None:
        i = self.selected()
        if i >= 0:
            self.lines[i]["count"] = self.count.GetValue()
            self.show_lines(i)

    def on_remove(self, _evt: wx.Event | None = None) -> None:
        i = self.selected()
        if i >= 0:
            del self.lines[i]
            self.show_lines(min(i, len(self.lines) - 1))

    def on_move(self, step: int) -> None:
        i = self.selected()
        j = i + step
        if i >= 0 and 0 <= j < len(self.lines):
            self.lines[i], self.lines[j] = self.lines[j], self.lines[i]
            self.show_lines(j)

    def on_clear(self, _evt: wx.Event | None = None) -> None:
        if self.lines and wx.MessageBox(_("Take every piece off the list?"), _("Craft equipment"),
                                        wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) == wx.YES:
            self.lines = []
            self.show_lines()

    # ------------------------------------------------------------------------------------ market prices
    def materials(self) -> list[str]:
        out: list[str] = []
        for line in self.lines:
            r = cg.find(self.book, line)
            if r is None:
                continue
            for m in r.needs:
                if m not in out:
                    out.append(m)
        return out

    def materials_to_buy(self) -> list[str]:
        """The materials the list still lacks in the bag (from the last scan; a line of "as many as it can" always
        lacks): only those can be bought, so only those need a most price."""
        need: dict[str, int | None] = {}
        for line in self.lines:
            r = cg.find(self.book, line)
            if r is None:
                continue
            n = cg.count_of(line)
            for m, k in r.needs.items():
                have = need.get(m, 0)
                need[m] = None if (have is None or n == 0) else have + k * n
        return [m for m, k in need.items() if k is None or k > self.bag_count(m)]

    def fill_materials(self) -> None:
        was = self.chosen_material()
        self.keep_typed_for(was)            # the list is rebuilt: a price typed and not set stays with its material
        mats = self.materials()
        self.material.Set(mats)
        if mats:
            self.material.SetSelection(mats.index(was) if was in mats else 0)
        self.show_price()

    def chosen_material(self) -> str:
        i = self.material.GetSelection()
        return self.material.GetString(i) if 0 <= i < self.material.GetCount() else ""

    def show_price(self) -> None:
        self.shown = self.chosen_material()
        self.price.SetValue(self.prices.get(self.shown, 0))

    def on_material(self) -> None:
        """Another material chosen: a price typed for the one the box showed, and not set, stays with it."""
        self.keep_typed_for(self.shown)
        self.show_price()

    def keep_typed_for(self, material: str) -> None:
        """A price typed in the box for this material and not set is kept (0 never takes a limit off)."""
        typed = self.price.GetValue()
        if material and typed and typed != self.prices.get(material, 0):
            self.prices[material] = typed
            self.show_prices()

    def show_prices(self) -> None:
        self.price_list.Set([_("{item}: {n} gold coins", item=m, n=n) for m, n in sorted(self.prices.items())])

    def on_price(self, _evt: wx.Event) -> None:
        self.keep_typed_price()

    def keep_typed_price(self) -> None:
        """The price in the box becomes the chosen material's (0: none), as "Set that price" does."""
        m = self.chosen_material()
        if not m:
            return
        if self.price.GetValue():
            self.prices[m] = self.price.GetValue()
        else:
            self.prices.pop(m, None)
        self.show_prices()

    # ------------------------------------------------------------------------------------ saving
    def grades(self, ctrl: wx.CheckListBox) -> list[str]:
        return [g for i, g in enumerate(gearthrow.RARITIES) if ctrl.IsChecked(i)]

    def settings_now(self) -> dict[str, Any]:
        self.keep_typed_for(self.chosen_material())         # typed and not set: it still counts
        return {"lines": [dict(x) for x in self.lines], "storage": self.storage.GetValue(), "buy": self.buy.GetValue(),
                "gold_cap": self.gold_cap.GetValue(), "prices": dict(self.prices), "throw": self.grades(self.throw),
                "keep_bonus": self.keep_bonus.GetValue(), "store": self.store.GetValue(),
                "stop_grades": self.grades(self.stop_grades), "stop_bonus": self.stop_bonus.GetValue()}

    def collect(self) -> bool:
        self.cfg.update(self.settings_now())
        return True

    def done(self, code: int) -> None:
        now = self.settings_now()
        if code in (CHECK, START) and not now["lines"]:
            wx.MessageBox(_("Add at least one piece to the list."), _("Craft equipment"),
                          wx.OK | wx.ICON_INFORMATION, self)
            return
        priced = {cg.squeeze(m).lower() for m, n in now["prices"].items() if n}      # as the run matches them
        unpriced = [m for m in self.materials_to_buy() if cg.squeeze(m).lower() not in priced]
        if code == START and now["buy"] and unpriced \
                and wx.MessageBox(_("No most price is set for {items}, so the market's cheapest lots of these are "
                                    "bought at any price. Go on?", items=", ".join(unpriced)), _("Craft equipment"),
                                  wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self) != wx.YES:
            return
        super().done(code)
