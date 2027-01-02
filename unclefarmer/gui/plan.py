"""The plan editor: farming plans built from forms, no scripting needed."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from typing import Any

import wx

from .. import atlas, jsonio, numerals, settings, travel
from ..engine import lost, plan as plans, uses
from ..engine.script import check as check_script
from ..i18n import _
from ..link import AgentError, AgentLink
from .common import (CONTROL_GAP, Dialog, Form, Reader, ask, buttons, enable_label, error, group, info, labeled,
                     modal, opens, ok_cancel, page, pick, save_file, show_control, show_text, standing, tabs, warn)
from .listgestures import Act, ListGestures

PATROLS = ("random", "full", "quick", "short", "points")
MOST_POINTS = 10
CIRCLE_RADIUS = 30          # a new no-go circle's radius, until the player changes it
NOT_SEEN = _("The game isn't readable. Is it running, with a character logged in?")


def level_for_game(pid: int | None) -> int | None:
    """Read the selected agent directly. None means no readable player, 0 means no current sheet."""
    if pid is None:
        return None
    try:
        with AgentLink(pid=pid, timeout=1) as link:
            me = link.json("mem self")
            if not jsonio.is_object(me) or not me.get("id"):
                return None
            level = travel.own_level(me)
            if level:
                return level
            if link.send("ask sheet") not in ("asked", "error: too soon"):
                return 0
            end = time.monotonic() + 2.0
            while time.monotonic() < end:
                time.sleep(0.1)
                current = link.json("mem self")
                if not jsonio.is_object(current) or current.get("id") != me["id"]:
                    return None
                level = travel.own_level(current)
                if level:
                    return level
            return 0
    except (AgentError, OSError):
        return None


def patrol_names() -> list[str]:
    return [_("Wander at random"), _("Full patrol loop"), _("Quick patrol loop"),
            _("Short patrol loop (fights what comes near it)"), _("My own points, in order, round and round")]


def cells_text(cells: Sequence[Sequence[int]] | None) -> str:
    """[[120, 80], [150, 90]] as the player edits it: "120,80; 150,90"."""
    return "; ".join(",".join(str(int(v)) for v in c) for c in cells or [])


def parse_cells(text: str, size: int) -> list[list[int]] | None:
    """The player's "120,80; 150,90" (size 2) or "26,219,45; ..." (size 3) back as lists of whole
    numbers, or None when a part isn't size numbers."""
    out: list[list[int]] = []
    for part in text.replace("|", ";").split(";"):
        if not part.strip():
            continue
        bits = [b.strip() for b in part.replace(" ", ",").split(",") if b.strip()]
        numbers = [numerals.to_int(b) for b in bits]
        if len(bits) != size or any(n is None for n in numbers):
            return None
        out.append([n for n in numbers if n is not None])
    return out


class StepDialog(Dialog):
    """One farming spot: which map, how to move, what to fight, and - with several spots - how long
    before moving on."""

    def __init__(self, parent: wx.Window, step: dict[str, Any], game: Reader,
                 game_pid: Callable[[], int | None] | None = None) -> None:
        super().__init__(parent, title=_("Farming spot"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.step = dict(step)
        self.items: list[tuple[int, str, str]] = []
        self.game = game
        self.game_pid = game_pid
        self.filter_level = 0
        self.all_farming = atlas.farming_maps()
        root = wx.BoxSizer(wx.VERTICAL)
        nb = tabs(self)

        panel, box = page(nb, _("Map"))
        self.search = labeled(panel, box, _("&Find:"), lambda p: wx.TextCtrl(p))
        self.maps = labeled(panel, box, _("&Map:"), lambda p: wx.ListBox(p, size=wx.Size(-1, 200)), 1)
        f = Form(panel)
        self.show_all = f.check(_("Include maps &without monsters"), False)
        self.for_level = f.check(_("Only maps for my &level (monsters 9 levels below to 5 above: full experience and loot)"),
                                 False)
        box.Add(f.grid, 0, wx.TOP, 8)
        buttons(panel, box, (_("Use the &current map"), self.on_here))
        self.about = labeled(panel, box, _("About this map:"),
                             lambda p: wx.TextCtrl(p, style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 100)))

        panel, box = page(nb, _("Farming"))
        f = group(panel, box, _("Before moving on to the next spot (only with more than one spot)"))
        self.minutes_on, self.minutes = f.optional(_("&Time limit"), bool(step.get("minutes")),
                                                   _("Minutes:"), step.get("minutes") or 30, 1, 100000)
        self.kills_on, self.kills = f.optional(_("&Kill limit"), bool(step.get("kills")),
                                               _("Kills:"), step.get("kills") or 100, 1, 1000000)
        self.drop_on, self.drop = f.optional(
            _("A share of the day's &drop time (kept across restarts)"), bool(step.get("drop_minutes")),
            _("Minutes of drop time on this spot:"), step.get("drop_minutes") or 180, 1, plans.DROP_DAY)
        f = group(panel, box, _("Where"))
        self.patrol = f.choice(_("&Movement:"), patrol_names(), pick(PATROLS, step.get("patrol", "random")))
        area: list[int] = step.get("area") or [0, 0, 0, 0]
        self.whole = f.check(_("Use the map's whole monster &area"), not step.get("area"))
        self.x1 = f.number(_("West edge (x):"), area[0], 0, 2000)
        self.y1 = f.number(_("North edge (y):"), area[1], 0, 2000)
        self.x2 = f.number(_("East edge (x):"), area[2], 0, 2000)
        self.y2 = f.number(_("South edge (y):"), area[3], 0, 2000)
        buttons(f.parent, f.box, (_("Area a&round me"), self.on_around))
        self.points = f.text(_("&Patrol points (x,y; x,y; ... up to 10):"), cells_text(step.get("points")))
        buttons(f.parent, f.box, (_("Add where I &stand"), self.on_point))
        f = group(panel, box, _("No-go circles: no monster in them is looked for, and the patrol keeps out"))
        self.nogo = f.text(_("&Circles (x,y,radius; ...):"), cells_text(step.get("nogo")))
        self.radius = f.number(_("Radius of a new c&ircle:"), CIRCLE_RADIUS, 1, 400)
        buttons(f.parent, f.box, (_("Add a circle aro&und me"), self.on_circle))

        panel, box = page(nb, _("Monsters"))
        f = group(panel, box, _("Monsters"))
        self.only = f.text(_("&Only fight (names, separated by commas):"), names_text(step.get("only", "")))
        self.skip = f.text(_("&Never fight:"), names_text(step.get("skip", "")))
        self.avoid = f.check(_("Stay away from &elite zones"), step.get("elites") == "avoid")
        self.no_boss_zone = f.check(_("Always stay away from &boss zones"), step.get("bosses") == "avoid")
        buttons(f.parent, f.box, (opens(_("&Pick from monsters near me")), self.on_mobs))

        root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        ok_cancel(self, root)
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(560, 520))

        self.search.Bind(wx.EVT_TEXT, lambda e: self.fill())
        self.show_all.Bind(wx.EVT_CHECKBOX, lambda e: self.fill())
        self.for_level.Bind(wx.EVT_CHECKBOX, self.on_for_level)
        self.maps.Bind(wx.EVT_LISTBOX, lambda e: self.describe())
        self.whole.Bind(wx.EVT_CHECKBOX, lambda e: self.enable_area())
        # Bound on the dialog, not the button: Enter in a text box sends OK to the dialog directly,
        # skipping a handler bound on the button (that saved steps with the wrong map).
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        wanted = step.get("map")
        known = {mid for mid, _name in atlas.all_maps()}
        if wanted in known and wanted not in {m for m, _l, _e in self.all_farming}:
            self.show_all.SetValue(True)     # a spot on a map without monster zones: listed, so it stays selected
        self.fill(select=wanted)
        if wanted is not None and wanted not in known:
            self.maps.SetSelection(wx.NOT_FOUND)    # a map this version doesn't know: not swapped for the first one
            self.describe()
        self.enable_area()
        self.maps.SetFocus()

    def my_level(self) -> int | None:
        if self.game_pid is not None:
            return level_for_game(self.game_pid())
        me: dict[str, Any] = (self.game() or {}).get("self") or {}
        return travel.own_level(me) if me else None

    def on_for_level(self, _evt: wx.Event) -> None:
        if self.for_level.GetValue():
            level = self.my_level()
            if not level:
                self.for_level.SetValue(False)
                error(self, NOT_SEEN if level is None else
                      _("Couldn't read the character's level. Open the character sheet in the game, then try again."))
                return
            if not atlas.maps_for_level(level):
                self.for_level.SetValue(False)     # (an empty list, with no word said, is no answer)
                error(self, _("No map has monsters for level {level} (9 levels below to 5 above). "
                              "The list shows all maps again.", level=level))
                self.fill()
                return
            self.filter_level = level
        self.fill()

    def shown(self) -> list[tuple[int, str, str]]:
        level = self.filter_level if self.for_level.GetValue() else 0
        if level:
            items = atlas.maps_for_level(level)
        elif self.show_all.GetValue():
            items = [(mid, lab, "") for mid, lab in atlas.all_maps()]
        else:
            items = self.all_farming
        q = self.search.GetValue().strip().lower()
        return [t for t in items if not q or q in t[1].lower()]

    def fill(self, select: int | None = None) -> None:
        current = select if select is not None else self.selected()
        self.items = self.shown()
        self.maps.Set(["%s%s" % (lab, (", " + extra) if extra else "") for _m, lab, extra in self.items])
        ids = [m for m, _l, _e in self.items]
        if current in ids:
            self.maps.SetSelection(ids.index(current))
        elif self.items:
            self.maps.SetSelection(0)
        self.describe()

    def selected(self) -> int | None:
        i = self.maps.GetSelection()
        return self.items[i][0] if 0 <= i < len(self.items) else None

    def describe(self) -> None:
        mid = self.selected()
        if mid is None:
            self.about.SetValue("")
            return
        m = atlas.maps()[mid]
        lines = [_("{w} by {h} tiles, {n} exits.", w=m["w"], h=m["h"], n=len(m["exits"]))]
        what = atlas.kind_words(atlas.kind(mid))
        lines.append(_("Kind: {what}", what=what or _("farming map")))
        for z in atlas.zones(mid):
            lines.append(_("{kind} zone: x {x1} to {x2}, y {y1} to {y2}", kind=z["kind"], x1=z["rect"][0],
                           y1=z["rect"][1], x2=z["rect"][2], y2=z["rect"][3]))
        if m["spawn"].get("levels"):
            lines.append(_("Monster levels: {lv}", lv=", ".join(str(v) for v in m["spawn"]["levels"])))
        loops: list[str] = [{"full": _("full"), "quick": _("quick"), "short": _("short")}[v] for v in ("full", "quick", "short")
                 if atlas.patrol_loop(mid, v)]
        lines.append(_("Patrol loops: {loops}", loops=", ".join(loops) or _("none")))
        self.about.SetValue("\n".join(lines))

    def enable_area(self) -> None:
        on = not self.whole.GetValue()
        for c in (self.x1, self.y1, self.x2, self.y2):
            c.Enable(on)
            enable_label(c, on)

    def on_here(self, _evt: wx.Event) -> None:
        snap = self.game() or {}
        where: dict[str, Any] = snap.get("map") or {}
        mid: int | None = where.get("id")
        if mid is None:
            error(self, NOT_SEEN)
            return
        self.search.ChangeValue("")
        if mid not in [m for m, _l, _e in self.all_farming]:
            self.show_all.SetValue(True)
        self.fill(select=mid)
        self.maps.SetFocus()

    def on_around(self, _evt: wx.Event) -> None:
        at = self.where_i_stand()
        if at is None:
            return
        x, y = at
        self.whole.SetValue(False)
        self.enable_area()
        self.x1.SetValue(max(1, x - 40))
        self.y1.SetValue(max(1, y - 40))
        self.x2.SetValue(x + 40)
        self.y2.SetValue(y + 40)
        info(self, _("The area is now 40 tiles around you."))

    def where_i_stand(self) -> tuple[int, int] | None:
        """Where the character stands, for a point, a circle or the area of this spot: only on the spot's own
        map - on another, the cell is that map's, and the patrol walked to a place it never meant."""
        snap = self.game() or {}
        me: dict[str, Any] = snap.get("self") or {}
        if not me:
            error(self, NOT_SEEN)
            return None
        where: dict[str, Any] = snap.get("map") or {}
        here = where.get("id")
        mid = self.selected()
        if mid is not None and isinstance(here, int) and here != mid:
            error(self, _("The character is on {here}, not on {map}: go to this spot's map first.",
                          here=atlas.label(here), map=atlas.label(mid)))
            return None
        return int(me["x"]), int(me["y"])

    def on_point(self, _evt: wx.Event) -> None:
        at = self.where_i_stand()
        if at is None:
            return
        have = parse_cells(self.points.GetValue(), 2) or []
        if len(have) >= MOST_POINTS:
            error(self, _("A spot has 10 patrol points at most."))
            return
        have.append(list(at))
        self.points.SetValue(cells_text(have))
        self.patrol.SetSelection(PATROLS.index("points"))
        info(self, _("Point {n} added at {x}, {y}. Movement is now My own points.", n=len(have), x=at[0], y=at[1]))

    def on_circle(self, _evt: wx.Event) -> None:
        at = self.where_i_stand()
        if at is None:
            return
        have = parse_cells(self.nogo.GetValue(), 3) or []
        have.append([at[0], at[1], self.radius.GetValue()])
        self.nogo.SetValue(cells_text(have))
        info(self, _("A no-go circle of {r} tiles around {x}, {y} added.", r=self.radius.GetValue(), x=at[0], y=at[1]))

    def on_mobs(self, _evt: wx.Event) -> None:
        snap = self.game()
        if not snap:
            error(self, NOT_SEEN)
            return
        entities: list[dict[str, Any]] = snap.get("entities") or []
        names: list[str] = sorted({e["name"] for e in entities
                        if e.get("kind") == "monster" and e.get("name") and 1 < e.get("maxhp", 0) < 20000000})
        if not names:
            info(self, _("No monsters near you right now."))
            return
        with modal(wx.MultiChoiceDialog(self, _("Tick the monsters to fight:"), _("Monsters near you"), names)) as d:
            if d.ShowModal() == wx.ID_OK:
                old = names_list(self.only.GetValue())
                picked = [names[i] for i in d.GetSelections()]
                self.only.SetValue(", ".join(old + [p for p in picked if p not in old]))

    def on_ok(self, _evt: wx.Event) -> None:
        mid = self.selected()
        if mid is None:
            show_control(self.maps)
            error(self, _("Choose a map."))
            return
        patrol = PATROLS[self.patrol.GetSelection()]
        points = parse_cells(self.points.GetValue(), 2)
        nogo = parse_cells(self.nogo.GetValue(), 3)
        if points is None or len(points) > MOST_POINTS:
            show_control(self.points)
            error(self, _("Write the patrol points as x,y separated by semicolons, 10 at most: 120,80; 150,90"))
            return
        if nogo is None or any(c[2] < 1 for c in nogo):
            show_control(self.nogo)
            error(self, _("Write each no-go circle as x,y,radius, separated by semicolons: 26,219,45"))
            return
        if patrol == "points" and not points:
            show_control(self.points)
            error(self, _("Add a patrol point first (Add where I stand), or choose another movement."))
            return
        if patrol not in ("random", "points") and not atlas.patrol_loop(mid, patrol):
            show_control(self.patrol)
            error(self, _("This map has no patrol loop. Choose Wander at random."))
            return
        area: list[int] | None = None
        if not self.whole.GetValue():
            area = [self.x1.GetValue(), self.y1.GetValue(), self.x2.GetValue(), self.y2.GetValue()]
            if area[0] >= area[2] or area[1] >= area[3]:
                show_control(self.x1)
                error(self, _("The east edge must be greater than the west edge, and the south edge greater "
                              "than the north edge."))
                return
        self.step.update(map=mid, minutes=self.minutes.GetValue() if self.minutes_on.GetValue() else 0,
                         kills=self.kills.GetValue() if self.kills_on.GetValue() else 0,
                         drop_minutes=self.drop.GetValue() if self.drop_on.GetValue() else 0, patrol=patrol,
                         area=area, only=names_pattern(self.only.GetValue()),
                         skip=names_pattern(self.skip.GetValue()),
                         elites="avoid" if self.avoid.GetValue() else "fight",
                         bosses="avoid" if self.no_boss_zone.GetValue() else "seen", points=points, nogo=nogo)
        self.EndModal(wx.ID_OK)


def _literal(name: str) -> str:
    """A monster name as a pattern that matches only itself (escapes just the special characters)."""
    return "".join("\\" + c if c in ".^$*+?{}[]\\|()" else c for c in name)


def names_list(text: str) -> list[str]:
    return [n.strip() for n in text.replace("|", ",").split(",") if n.strip()]


def names_text(pattern: str | None) -> str:
    """A saved name pattern ("Wolf|Fox \\(Elite\\)") as the comma list the player edits."""
    parts = re.split(r"(?<!\\)\|", pattern or "")
    return ", ".join(re.sub(r"\\(.)", r"\1", p).strip() for p in parts if p.strip())


def names_pattern(text: str) -> str:
    """The comma list back as a pattern that matches each name (or part of one) literally."""
    return "|".join(_literal(n) for n in names_list(text))


def step_text(s: dict[str, Any], several: bool = True) -> str:
    bits = [atlas.label(s["map"])]
    if several:
        if s.get("minutes"):
            bits.append(_("{n} minutes", n=s["minutes"]))
        if s.get("kills"):
            bits.append(_("{n} kills", n=s["kills"]))
        share = plans.drop_share(s)       # (none on a dungeon spot: it spends no drop time)
        if share:
            bits.append(_("{n} minutes of drop time", n=share))
        if not s.get("minutes") and not s.get("kills") and not share:
            bits.append(_("until the plan stops"))
    bits.append({"random": _("random"), "full": _("full loop"), "quick": _("quick loop"),
                 "short": _("short loop"), "points": _("{n} own points", n=len(s.get("points") or []))
                 }.get(s.get("patrol", "random"), _("random")))
    if s.get("nogo"):
        bits.append(_("{n} no-go circles", n=len(s["nogo"])))
    if s.get("only"):
        bits.append(_("only {names}", names=names_text(s["only"])))
    if s.get("elites") == "avoid":
        bits.append(_("avoiding elites"))
    if s.get("bosses") == "avoid":
        bits.append(_("never in boss zones"))
    return ", ".join(bits)


def end_text(end: dict[str, Any] | None) -> str:
    end = end or {}
    how = end.get("how", "start")
    if how == "place" and end.get("map"):
        cell: list[int] | None = end.get("cell")
        return _("Ends at {map}{at}.", map=atlas.label(end["map"]), at=(" (%d,%d)" % (cell[0], cell[1])) if cell else "")
    return {"start": _("Ends back where the run started."),
            "hearthstone": _("Ends at home, with the hearthstone."),
            "safe": _("Ends on the nearest map without monsters."),
            "here": _("Ends where it is.")}.get(how, "")


def plan_text(p: dict[str, Any]) -> str:
    """A plan in a few lines for the Plans tab's summary."""
    spots: list[dict[str, Any]] = p.get("spots", [])
    several = len(spots) > 1
    lines = ["%d. %s" % (i + 1, step_text(s, several)) for i, s in enumerate(spots)] or [_("No farming spots yet.")]
    if several and plans.has_drop_shares(p):
        lines.append(_("Goes through the spots once, sharing out the day's drop time."))
    elif several:
        lines.append(_("Goes round the spots in turn.") if p.get("rotation", "round") == "round"
                     else _("Goes through the spots once."))
    stops: list[str] = []
    if p.get("stop_after_minutes"):
        stops.append(_("after {n} minutes", n=p["stop_after_minutes"]))
    if p.get("stop_at_clock"):
        stops.append(_("at {time}", time=p["stop_at_clock"]))
    if p.get("stop_after_kills"):
        stops.append(_("after {n} kills", n=p["stop_after_kills"]))
    if p.get("stop_when_item"):
        stops.append(_("when {item} is below {n}", item=p["stop_when_item"], n=p.get("stop_when_item_below", 0)))
    if p.get("drop_keep_minutes"):
        stops.append(_("with {n} minutes of drop time saved", n=p["drop_keep_minutes"]))
    if p.get("level_keep_xp"):
        stops.append(_("when the next level needs less than {n} experience", n=p["level_keep_xp"]))
    if stops:
        lines.append(_("Stops {rules}.", rules=", ".join(stops)))
    lines.append(end_text(p.get("end")))
    return "\n".join(lines)


ROTATIONS = ("round", "once")
END_CHOICES = ("start", "place", "hearthstone", "safe", "here")


class PlanDialog(Dialog):
    """A plan in three questions: where to farm, when to stop, where to end."""

    def __init__(self, parent: wx.Window, plan: dict[str, Any], game: Reader,
                 game_pid: Callable[[], int | None] | None = None, follower: lost.Follower | None = None) -> None:
        super().__init__(parent, title=_("Farming plan"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.follower = follower        # the main window: what names this plan follows it when it is renamed
        self.plan: dict[str, Any] = dict(plan)
        spots: list[dict[str, Any]] = plan.get("spots", [])
        self.plan["spots"] = [dict(s) for s in spots]
        self.plan["end"] = dict(plan.get("end") or {"how": "start"})
        self.original_name: str = plan.get("name", "")
        self.game = game
        self.game_pid = game_pid
        p = self.plan
        root = wx.BoxSizer(wx.VERTICAL)
        nb = tabs(self)

        # 1. where to farm
        panel, box = page(nb, _("Where to farm"))
        f = Form(panel)
        self.name = f.text(_("Plan &name:"), p["name"])
        box.Add(f.grid, 0, wx.EXPAND)
        self.steps = labeled(panel, box, _("Farming &spots:"), lambda w: wx.ListBox(w, size=wx.Size(520, 140)), 1)
        buttons(panel, box, (opens(_("&Add")), self.on_add))
        f = Form(panel)
        self.rotation = f.choice(_("With more than one spot:"),
                                 [_("Go round them in turn until the plan stops"),
                                  _("Go through them once, then end")],
                                 ROTATIONS.index(p.get("rotation", "round")) if p.get("rotation") in ROTATIONS else 0)
        box.Add(f.grid, 0, wx.TOP | wx.EXPAND, 10)
        self.one_note = wx.StaticText(panel, label="")
        box.Add(self.one_note, 0, wx.TOP, CONTROL_GAP)

        # 2. when to stop
        panel, box = page(nb, _("When to stop"))
        f = group(panel, box, _("Stop the plan"))
        self.limit_min_on, self.limit_min = f.optional(_("After a &time limit"), bool(p["stop_after_minutes"]),
                                                       _("Minutes:"), p["stop_after_minutes"] or 60, 1, 100000)
        self.clock_on = f.check(_("At a &clock time"), bool(p["stop_at_clock"]))
        self.limit_clock = f.text(_("Time (HH:MM):"), p["stop_at_clock"])
        self.limit_kills_on, self.limit_kills = f.optional(_("After a &kill count"), bool(p["stop_after_kills"]),
                                                           _("Kills:"), p["stop_after_kills"] or 500, 1, 10000000)
        self.item_on = f.check(_("When an &item runs low"), bool(p["stop_when_item"]))
        self.item = f.add(_("Item:"), lambda w: wx.ComboBox(w, value=p["stop_when_item"], choices=self.bag_items()))
        self.item_below = f.number(_("Fewer than:"), p["stop_when_item_below"] or 10, 1, 1000000)
        keep = p.get("drop_keep_minutes", 0)
        self.keep_drop_on, self.keep_drop = f.optional(
            _("&Save some of the day's drop time (instead of the character's setting)"), bool(keep),
            _("Drop time to save (minutes):"), keep or 60, 1, 1440)
        level = p.get("level_keep_xp", 0)
        self.keep_level_on, self.keep_level = f.optional(
            _("Stop before the next &level (instead of the character's setting)"), bool(level),
            _("Stop when the next level needs less than (experience):"), level or 100000, 1,
            settings.LEVEL_KEEP_MOST)
        self.watch(self.clock_on, (self.limit_clock,))
        self.watch(self.item_on, (self.item, self.item_below))
        labeled(panel, box, _("It also stops by itself:"),
                lambda w: wx.TextCtrl(w, value=_(
                    "at the daily stop time, set in File, Settings, Farming day; when the day's drop time is "
                    "used up; before the next level, if you asked for it; when the bag is full of things you "
                    "keep; after the last death you allow; when broken gear can't be repaired. All but the "
                    "daily stop are set per character, in Character, Settings and Bag and supplies."),
                    style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 90)))

        # 3. where to end
        panel, box = page(nb, _("Where to end"))
        f = group(panel, box, _("Every end goes here - time up, drop time, a full bag, the last death"))
        end: dict[str, Any] = p["end"]
        self.end_how = f.choice(_("&End:"), [_("Back where the run started"), _("At a place I choose"),
                                             _("Home, with the hearthstone"), _("On the nearest map without monsters"),
                                             _("Where it is")],
                                END_CHOICES.index(end.get("how")) if end.get("how") in END_CHOICES else 0)
        self.all_maps = atlas.all_maps()
        ids = [m for m, _l in self.all_maps]
        self.end_map = f.choice(_("&Map:"), [lab for _m, lab in self.all_maps],
                                ids.index(end["map"]) if end.get("map") in ids else 0)
        cell: list[int] = end.get("cell") or [0, 0]
        self.end_x = f.number(_("X:"), cell[0], 0, 2000)
        self.end_y = f.number(_("Y:"), cell[1], 0, 2000)
        self.end_buttons = buttons(f.parent, f.box, (_("Use where I &stand now"), self.on_end_here),
                                   (opens(_("A city s&quare")), self.on_end_square))
        self.end_note = wx.StaticText(panel, label="")
        box.Add(self.end_note, 0, wx.TOP, 8)
        self.end_how.Bind(wx.EVT_CHOICE, lambda e: self.sync_end())

        root.Add(nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        row = wx.BoxSizer(wx.HORIZONTAL)
        view = wx.Button(self, label=opens(_("&View as script")))
        view.Bind(wx.EVT_BUTTON, self.on_view)
        export = wx.Button(self, label=opens(_("Save as scri&pt")))
        export.Bind(wx.EVT_BUTTON, self.on_export)
        row.Add(view, 0, wx.RIGHT, 8)
        row.Add(export)
        root.Add(row, 0, wx.LEFT | wx.TOP, 12)
        ok_cancel(self, root, _("Save"))
        self.SetSizerAndFit(root)
        # The keys and the menu every list has (Enter would press Save, so the list takes it): Enter edits
        # the selected spot, Delete removes it, Alt+Up and Down move it, Ctrl+N adds one. Enter with no
        # spot to edit is kept here as it always was, not given to Save.
        self.gestures = ListGestures(self.steps, [
            Act("add", _("&Add"), lambda: self.on_add(), opens=True),
            Act("edit", _("&Edit"), lambda: self.on_edit(), opens=True),
            Act("up", _("Move &up"), lambda: self.move(-1)),
            Act("down", _("Move do&wn"), lambda: self.move(1)),
            Act("remove", _("&Remove"), lambda: self.on_remove()),
        ], size=lambda: len(self.plan["spots"]), hold_enter=True)
        # Bound on the dialog, not the button: Enter in a text box sends OK to the dialog directly,
        # skipping a handler bound on the button (that saved steps with the wrong map).
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        self.refresh()
        self.sync_end()
        self.name.SetFocus()

    def watch(self, check: wx.CheckBox, ctrls: Sequence[wx.Window]) -> None:
        """Fields that are on only while their check box is ticked."""
        check.Bind(wx.EVT_CHECKBOX, lambda e: self.sync(check, ctrls))
        self.sync(check, ctrls)

    @staticmethod
    def sync(check: wx.CheckBox, ctrls: Sequence[wx.Window]) -> None:
        for c in ctrls:
            c.Enable(check.GetValue())
            enable_label(c, check.GetValue())

    def sync_end(self) -> None:
        how = END_CHOICES[max(0, self.end_how.GetSelection())]
        on = how == "place"
        for c in (self.end_map, self.end_x, self.end_y):
            c.Enable(on)
            enable_label(c, on)
        for b in self.end_buttons:
            b.Enable(on)
        self.end_note.SetLabel({
            "start": _("Walks (and rides cable cars and airships) back to where you started the bot. If "
                       "monsters spawn there, it ends on the nearest map without them instead."),
            "place": _("Walks and rides to that map, then to the spot (0,0 = anywhere on the map)."),
            "hearthstone": _("Uses the hearthstone; if it can't, ends on the nearest map without monsters."),
            "safe": _("The nearest map where no monsters spawn."),
            "here": _("Stays where it is when it stops (monsters may still attack)."),
        }[how])
        self.end_note.Wrap(520)

    def on_end_here(self, _evt: wx.Event) -> None:
        here = standing(self.game())
        if here is None:
            error(self, NOT_SEEN)
            return
        mid, x, y = here
        ids = [m for m, _l in self.all_maps]
        if mid not in ids:
            error(self, _("This map can't be an end place. Choose one on the open world, or another end."))
            return
        self.end_map.SetSelection(ids.index(mid))
        self.end_x.SetValue(int(x))
        self.end_y.SetValue(int(y))
        info(self, _("The end place is now where you stand: {map} ({x},{y}).", map=atlas.label(mid),
                     x=int(x), y=int(y)))

    def on_end_square(self, _evt: wx.Event) -> None:
        names = sorted(travel.SQUARES)
        with modal(wx.SingleChoiceDialog(self, _("Choose a city square:"), _("City squares"),
                                   [n[:1].upper() + n[1:] for n in names])) as d:
            if d.ShowModal() != wx.ID_OK:
                return
            mid, x, y = travel.SQUARES[names[d.GetSelection()]]
        ids = [m for m, _l in self.all_maps]
        if mid in ids:
            self.end_map.SetSelection(ids.index(mid))
        self.end_x.SetValue(x)
        self.end_y.SetValue(y)

    def bag_items(self) -> list[str]:
        snap = self.game() or {}
        rows: list[dict[str, Any]] = snap.get("bag", [])
        return sorted({r["name"] for r in rows if r.get("name")})

    def refresh(self, select: int | None = None) -> None:
        spots: list[dict[str, Any]] = self.plan["spots"]
        several = len(spots) > 1
        self.steps.Set(["%d. %s" % (i + 1, step_text(s, several)) for i, s in enumerate(spots)])
        if spots:
            self.steps.SetSelection(select if select is not None else 0)
        self.rotation.Enable(several)
        enable_label(self.rotation, several)
        self.one_note.SetLabel(_("With one spot, the bot farms there until the plan stops (When to stop).")
                               if len(spots) == 1 else "")

    def on_add(self, _evt: wx.Event | None = None) -> None:
        snap = self.game() or {}
        where: dict[str, Any] = snap.get("map") or {}
        mid: int | None = where.get("id")
        default = plans.new_step(mid if mid is not None and atlas.zones(mid) else None)
        with StepDialog(self, default, self.game, self.game_pid) as d:
            if d.ShowModal() == wx.ID_OK:
                self.plan["spots"].append(d.step)
                self.refresh(len(self.plan["spots"]) - 1)
        self.steps.SetFocus()

    def on_edit(self, _evt: wx.Event | None = None) -> None:
        i = self.steps.GetSelection()
        if i < 0:
            return
        with StepDialog(self, self.plan["spots"][i], self.game, self.game_pid) as d:
            if d.ShowModal() == wx.ID_OK:
                self.plan["spots"][i] = d.step
                self.refresh(i)
        self.steps.SetFocus()

    def on_remove(self, _evt: wx.Event | None = None) -> None:
        i = self.steps.GetSelection()
        if i >= 0:
            del self.plan["spots"][i]
            self.refresh(min(i, len(self.plan["spots"]) - 1) if self.plan["spots"] else None)
            self.steps.SetFocus()

    def move(self, d: int) -> None:
        i = self.steps.GetSelection()
        j = i + d
        if i < 0 or not 0 <= j < len(self.plan["spots"]):
            return
        s: list[dict[str, Any]] = self.plan["spots"]
        s[i], s[j] = s[j], s[i]
        self.refresh(j)
        self.steps.SetFocus()

    def collect(self) -> dict[str, Any] | None:
        clock = self.limit_clock.GetValue().strip() if self.clock_on.GetValue() else ""
        if self.clock_on.GetValue() and not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", clock):
            show_control(self.limit_clock)
            error(self, _("Enter the time as HH:MM, for example 22:30."))
            return None
        item = self.item.GetValue().strip() if self.item_on.GetValue() else ""
        if self.item_on.GetValue() and not item:
            show_control(self.item)
            error(self, _("Enter the item to watch."))
            return None
        how = END_CHOICES[max(0, self.end_how.GetSelection())]
        end: dict[str, Any] = {"how": how}
        if how == "place":
            end["map"] = self.all_maps[max(0, self.end_map.GetSelection())][0]
            x, y = self.end_x.GetValue(), self.end_y.GetValue()
            end["cell"] = [x, y] if (x or y) else None
        p = self.plan
        p.update(name=self.name.GetValue().strip(), rotation=ROTATIONS[max(0, self.rotation.GetSelection())],
                 stop_after_minutes=self.limit_min.GetValue() if self.limit_min_on.GetValue() else 0,
                 stop_at_clock=clock,
                 stop_after_kills=self.limit_kills.GetValue() if self.limit_kills_on.GetValue() else 0,
                 stop_when_item=item, stop_when_item_below=self.item_below.GetValue() if item else 0,
                 drop_keep_minutes=self.keep_drop.GetValue() if self.keep_drop_on.GetValue() else 0,
                 level_keep_xp=self.keep_level.GetValue() if self.keep_level_on.GetValue() else 0,
                 end=end)
        return p

    def on_view(self, _evt: wx.Event) -> None:
        p = self.collect()
        if p:
            show_text(self, _("The plan as a script"), plans.to_script(p))

    def on_export(self, _evt: wx.Event) -> None:
        p = self.collect()
        if not p:
            return
        with modal(wx.TextEntryDialog(self, _("Script name:"), _("Save as script"), p["name"])) as d:
            if d.ShowModal() != wx.ID_OK or not d.GetValue().strip():
                return
            path = plans.script_path(d.GetValue().strip())
        if save_file(self, jsonio.save_text, path, plans.to_script(p)):
            info(self, _("Saved. It's in the Plans tab as a script."))

    def on_ok(self, _evt: wx.Event) -> None:
        p = self.collect()
        if not p:
            return
        if not p["name"]:
            show_control(self.name)
            error(self, _("Enter a name for the plan."))
            return
        if not p["spots"]:
            show_control(self.steps)
            error(self, _("Add at least one farming spot."))
            return
        endless = plans.endless_spot(p)
        if endless is not None:
            show_control(self.steps)
            error(self, _("Spot {n} never ends, so the spots after it never come, and they have a share of the "
                          "day's drop time. Give spot {n} minutes, kills or a share of the drop time.", n=endless + 1))
            return
        problem = check_script(plans.to_script(p))
        if problem:
            show_control(self.steps)
            error(self, problem)
            return
        clash = [n for n in plans.names() if n.lower() == p["name"].lower()]
        if p["name"] != self.original_name and clash and \
                not plans.same_file(plans.path(self.original_name or ""), plans.path(p["name"])):
            if not ask(self, _("A plan named {name} already exists. Replace it?", name=p["name"])):
                return
        if not save_file(self, plans.save, p):
            return
        if self.original_name and self.original_name != p["name"] and \
                not plans.same_file(plans.path(self.original_name), plans.path(p["name"])) and \
                self.original_name in plans.names():
            named = self.follower.lost_found(uses.PLAN, self.original_name) if self.follower is not None else None
            try:
                plans.delete(self.original_name)
            except OSError as e:
                error(self, _("The plan was saved, but the old file couldn't be removed: {err}", err=e))
            else:
                # what names the old name follows the new one (the main window does it), else it is only told
                still = (self.follower.lost_after_rename(uses.PLAN, self.original_name, p["name"], named, self)
                         if self.follower is not None and named is not None
                         else uses.renamed(uses.PLAN, self.original_name, p["name"]))
                if still:
                    warn(self, still)
        self.EndModal(wx.ID_OK)
