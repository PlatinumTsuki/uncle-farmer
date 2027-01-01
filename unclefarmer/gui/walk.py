"""The walking assistant's window: pick a dungeon entrance or a map, and the bot takes the character
there on the fastest Swift fusion beast, never stopping to fight (the `go` script command)."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import wx

from .. import atlas, dungeons, settings, speech, travel
from ..engine import tripplan, zonewalk
from ..errors import carry_on
from ..i18n import _, label_name
from .common import Dialog, Form, enable_label, error, labeled, ok_cancel, page, tabs
from .mainparts.base import profile_of

NOT_SEEN = _("The game isn't readable. Is it running, with a character logged in?")
_CITY_SQUARES: dict[int, tuple[int, int]] = {mid: (x, y) for mid, x, y in travel.SQUARES.values()}
STONE_KINDS_SHOWN = 6        # kinds of teleport stone a route's notes name; the rest are counted


def _quote(text: str) -> str:
    return '"%s"' % text.replace('"', "").replace("\r", " ").replace("\n", " ")


def focus_on(*controls: object) -> bool:
    """Is the keyboard focus on one of these controls (a None among them is never it)?"""
    focus = wx.Window.FindFocus()
    return any(control is not None and focus is control for control in controls)


@dataclass(frozen=True)
class RouteGoal:
    """Where "Show the route" plans to: the map and cell the walk's trip plans to (tripplan.go_goal,
    entrance_goal), and the lines for what the walk does after arriving."""

    map: int
    cell: tuple[float, float] | None
    after: tuple[str, ...] = ()


def box_name(label: str) -> str:
    """A tick box's label as a note quotes it: translated, without its Alt mark."""
    return label_name(_(label))


def route_lines(found: tripplan.Trip, here: int, goal: RouteGoal, acct: tripplan.Account, gaps: tripplan.Gaps,
                other: tuple[str, str] | None = None) -> list[str]:
    """The text under "Show the route": whose route it is when not the window's character's, the way (or
    that there is none, or that we are there), what the walk does after arriving, and then what the route
    counted from the game and what the settings left out - told by what the calculation did (acct), not by
    the settings alone."""
    lines: list[str] = []
    if other:
        lines.append(_("The character in the game now is {name}, not {window}. This route is {name}'s, "
                       "with {name}'s settings, bag and teleport skill; Go won't start anything until "
                       "{window} is back in the game.", name=other[0], window=other[1]))
    legs = found.legs
    if legs is None:
        lines.append(_("No way found from {map} - travel part of the way yourself first.", map=atlas.label(here)))
    elif not legs:
        lines.append(_("You are already on {map}.", map=atlas.label(goal.map)))
        return lines + list(goal.after)
    else:
        lines += [*travel.describe(legs), *goal.after]
        if tripplan.leaves_blind(legs):
            lines.append(_("This is only the first step, out of {map}: the rest of the way is planned from "
                           "where it puts you.", map=atlas.label(here)))
    return lines + route_notes(found, acct, gaps)


def route_notes(found: tripplan.Trip, acct: tripplan.Account, gaps: tripplan.Gaps) -> list[str]:
    """What the route counted and what was left out (see route_lines)."""
    if found.how == "walked":
        return [_('"{box}" is ticked and a way on foot was found, so this route takes no ride, stone or skill '
                  'and doesn\'t count your bag, your Arnebia or your teleport skill.',
                  box=box_name(travel.WALK_FIRST_BOX))]
    if found.how != "planned":
        return []
    lines: list[str] = []
    things = counted_things(acct)
    if things:
        lines.append(_("Counted from your game: {things}.", things=", ".join(things)))
    elif not gaps.bag:
        lines.append(_("Counted from your game: nothing that changes the route."))
    lines += not_used_lines(acct)
    if acct.hearth_unknown:
        lines.append(_("The route doesn't use your hearthstone yet: the bot learns where it takes you the "
                       "first time it uses it."))
    if gaps.bag:
        lines.append(_("Your bag couldn't be read, so this route doesn't count your stones or your Arnebia."))
    if gaps.skills:
        lines.append(_("Your class's teleport skill couldn't be read, so this route doesn't count it."))
    if found.legs:
        lines.append(_("Rides that need a higher level than your last character sheet shows are left out, as on "
                       "the trip, when that sheet is recent; a ride, a stone or a skill the game turns you away "
                       "from is only found out on the trip."))
    return lines


def stone_things(stones: Sequence[tuple[str, int]], hearth: tuple[str, int] | None) -> list[str]:
    """The stones and the hearthstone as a note names them: each with how many, the first kinds only."""
    things = [_("{item} x{n}", item=item, n=n) for item, n in stones[:STONE_KINDS_SHOWN]]
    if len(stones) > STONE_KINDS_SHOWN:
        things.append(_("{n} more kinds of stone", n=len(stones) - STONE_KINDS_SHOWN))
    if hearth:
        things.append(_("{item} x{n}", item=hearth[0], n=hearth[1]) if hearth[1] > 0 else hearth[0])
    return things


def counted_things(acct: tripplan.Account) -> list[str]:
    """What the plan could use: the stones and the hearthstone, the teleport skills, the Arnebia."""
    things = stone_things(acct.stones, acct.hearthstone)
    things += acct.skills
    if acct.purse is not None:
        things.append(_("{n} Arnebia", n=acct.purse))
    return things


def not_used_lines(acct: tripplan.Account) -> list[str]:
    """One line for each tick box that left something out of the plan."""
    out: list[str] = []
    if acct.left_stones or acct.left_hearthstone:
        out.append(_('Not used, because "{box}" is unticked: {things}.', box=box_name(travel.STONES_BOX),
                     things=", ".join(stone_things(acct.left_stones, acct.left_hearthstone))))
    if acct.skills_off:
        out.append(_('Not used, because "{box}" is unticked: {things}.', box=box_name(travel.SKILLS_BOX),
                     things=_("your class's teleport skill")))
    if acct.cable_cars_off:
        out.append(_('Not used, because "{box}" is unticked: {things}.', box=box_name(travel.CABLE_CARS_BOX),
                     things=_("cable cars and teleport circles")))
    if acct.airships_off:
        out.append(_('Not used, because "{box}" is unticked: {things}.', box=box_name(travel.AIRSHIPS_BOX),
                     things=_("airships")))
    return out


def entrance_line(e: dict[str, Any]) -> str:
    team = _(", team of 2-3") if e.get("team") else ""
    return _("{name} - {map}{team}", name=e["name"], map=atlas.label(e["map"]), team=team)


class WalkDialog(Dialog):
    """script: the `go` line to run once OK is pressed; title: what the run is called. profile: the
    character's settings, so that "Show the route" plans with its travel choices as the trip will.
    The route is the trip's own calculation (tripplan.trip) over what the game says now: game reads the
    game's state (the bag is in it); state, when that fails, the lean reading without the bag; skills
    the character's teleport skills; character is the profile key the window was opened for (the route
    is that character's, and says so when the game shows another one); talents the activated talents,
    asked on a map poisoned all over and for a way that would cross one; rides its fusion beasts, for
    such a way only. The readers are called on a worker thread (a slow game must
    not freeze the window): they must not touch any window."""

    def __init__(self, parent: wx.Window, game: Callable[[], dict[str, Any] | None],
                 profile: Mapping[str, Any] | None = None, *, character: str | None = None,
                 skills: Callable[[], list[str] | None] | None = None,
                 state: Callable[[], dict[str, Any] | None] | None = None,
                 talents: Callable[[], set[str] | None] | None = None,
                 rides: Callable[[], list[dict[str, Any]] | None] | None = None) -> None:
        super().__init__(parent, title=_("Walk to"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.game = game
        self.profile: Mapping[str, Any] = dict(profile or {})
        self.character = character
        self.read_skills = skills
        self.read_state = state
        self.read_talents = talents
        self.read_rides = rides
        self.skill_names: list[str] | None = None       # the skills read, kept for the window (not a failed read)
        self.skills_of: str | None = None               # whose they are: the character the game showed then
        self.reading: RouteGoal | None = None           # the route being worked out on a worker thread (one at a time)
        self.queued: RouteGoal | None = None            # the place asked for meanwhile, read when that one ends
        self.asked_from: wx.Object | None = None        # the button the route was asked with (focus_on)
        self.script = self.title = ""      # set when OK is pressed
        self.d_items: list[dict[str, Any]] = []
        self.m_items: list[tuple[int, str]] = []
        self.entrances = dungeons.entrances()
        # only the open world: a closed map or one inside a dungeon can't be walked to (dungeons
        # have their own tab, by entrance)
        open_world = travel.open_maps()
        self.all_maps = [(mid, lab) for mid, lab in atlas.all_maps() if mid in open_world]
        root = wx.BoxSizer(wx.VERTICAL)
        self.nb = tabs(self)

        panel, box = page(self.nb, _("Dungeon entrance"))
        self.d_search = labeled(panel, box, _("&Find:"), lambda p: wx.TextCtrl(p))
        self.d_list = labeled(panel, box, _("&Dungeon:"), lambda p: wx.ListBox(p, size=wx.Size(-1, 200)), 1)
        f = Form(panel)
        self.talk = f.check(_("Open its &menu when I get there"), True)
        box.Add(f.grid, 0, wx.TOP, 8)
        self.d_about = labeled(panel, box, _("About this entrance:"),
                               lambda p: wx.TextCtrl(p, style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 90)))

        panel, box = page(self.nb, _("Map"))
        self.m_search = labeled(panel, box, _("&Find:"), lambda p: wx.TextCtrl(p))
        self.m_list = labeled(panel, box, _("&Map:"), lambda p: wx.ListBox(p, size=wx.Size(-1, 200)), 1)
        f = Form(panel)
        self.cell_on = f.check(_("Go to a &cell on the map"), False)
        self.cx = f.number(_("Cell x:"), 0, 0, 2000)
        self.cy = f.number(_("Cell y:"), 0, 0, 2000)
        box.Add(f.grid, 0, wx.TOP, 8)

        root.Add(self.nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 12)
        below = wx.BoxSizer(wx.VERTICAL)
        self.route = labeled(self, below, _("Route from where you are:"),
                             lambda p: wx.TextCtrl(p, style=wx.TE_MULTILINE | wx.TE_READONLY, size=wx.Size(-1, 90)))
        root.Add(below, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        ok_cancel(self, root, _("&Go"), extra=[(_("Show the &route"), self.on_route)])
        self.SetSizerAndFit(root)
        self.SetMinSize(wx.Size(560, 560))

        self.d_search.Bind(wx.EVT_TEXT, lambda e: self.fill_dungeons())
        self.d_list.Bind(wx.EVT_LISTBOX, lambda e: self.describe())
        self.m_search.Bind(wx.EVT_TEXT, lambda e: self.fill_maps())
        self.m_list.Bind(wx.EVT_LISTBOX, lambda e: self.route.SetValue(""))
        self.cell_on.Bind(wx.EVT_CHECKBOX, lambda e: self.sync_cell())
        self.nb.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, lambda e: (self.route.SetValue(""), e.Skip()))
        # Bound on the dialog, not the button: Enter in a text box sends OK to the dialog directly.
        self.Bind(wx.EVT_BUTTON, self.on_ok, id=wx.ID_OK)
        self.fill_dungeons()
        self.fill_maps()
        self.sync_cell()
        self.d_list.SetFocus()

    # ------------------------------------------------------------ lists
    def fill_dungeons(self) -> None:
        q = self.d_search.GetValue().strip().lower()
        self.d_items = [e for e in self.entrances if not q or q in entrance_line(e).lower()
                        or q in (e.get("npc") or "").lower()]
        self.d_list.Set([entrance_line(e) for e in self.d_items])
        if self.d_items:
            self.d_list.SetSelection(0)
        self.describe()

    def fill_maps(self) -> None:
        q = self.m_search.GetValue().strip().lower()
        self.m_items = [(mid, lab) for mid, lab in self.all_maps if not q or q in lab.lower()]
        words = [atlas.kind_words(atlas.kind(mid)) for mid, _l in self.m_items]
        self.m_list.Set(["%s%s" % (lab, (", " + w) if w else "") for (_m, lab), w in zip(self.m_items, words)])
        if self.m_items:
            self.m_list.SetSelection(0)

    def sync_cell(self) -> None:
        on = self.cell_on.GetValue()
        for c in (self.cx, self.cy):
            c.Enable(on)
            enable_label(c, on)

    def entrance(self) -> dict[str, Any] | None:
        i = self.d_list.GetSelection()
        return self.d_items[i] if 0 <= i < len(self.d_items) else None

    def map_choice(self) -> int | None:
        i = self.m_list.GetSelection()
        return self.m_items[i][0] if 0 <= i < len(self.m_items) else None

    def describe(self) -> None:
        self.route.SetValue("")
        e = self.entrance()
        lines: list[str] = []
        if e:
            if e.get("at"):
                lines.append(_("Entrance: {npc}, on {map} at {x},{y}.", npc=e["npc"], map=atlas.label(e["map"]),
                               x=e["at"][0], y=e["at"][1]))
            else:
                spots: list[Any] = e.get("spots") or []
                lines.append(_("Entrance: on {map}, at one of the {n} entrances the game marks there "
                               "({spots}). The bot looks at each until the game shows the {name} circle, "
                               "and remembers it for next time.", map=atlas.label(e["map"]),
                               n=len(spots), name=e["name"],
                               spots="; ".join("%d,%d %s" % (x, y, about) for x, y, about in spots)))
            if e.get("about"):
                lines.append(_("The game's map says: {about}", about=e["about"]))
            if e.get("dungeon_maps"):
                lines.append(_("Leads to: {maps}", maps=", ".join(atlas.label(m) for m in e["dungeon_maps"])))
            if e.get("team"):
                lines.append(_("A team dungeon: the game lets in groups of 2 to 3 players."))
        missing = dungeons.not_found()
        if missing:
            lines.append(_("Dungeons whose entrance the game's files don't show: {names}",
                           names=", ".join(d["name"] for d in missing)))
        self.d_about.SetValue("\n".join(lines))

    # ------------------------------------------------------------ the goal
    def on_dungeon_page(self) -> bool:
        return self.nb.GetSelection() == 0

    def goal(self) -> tuple[int, tuple[int, int] | None, str | None, str] | None:
        """(map, cell, npc, words) for what is chosen, or None."""
        if self.on_dungeon_page():
            e = self.entrance()
            if not e:
                return None
            if e.get("at"):
                cell = (e["at"][0], e["at"][1])
            else:
                spots: list[Any] = e.get("spots") or []
                if not spots:
                    return None
                cell = (spots[0][0], spots[0][1])   # the route shown goes to the first marked spot
            return e["map"], cell, e.get("npc"), e["name"]
        mid = self.map_choice()
        if mid is None:
            return None
        cell = (self.cx.GetValue(), self.cy.GetValue()) if self.cell_on.GetValue() else _CITY_SQUARES.get(mid)
        return mid, cell, None, atlas.label(mid)

    def route_goal(self) -> RouteGoal | None:
        """Where the trip behind "Go" plans to, and what it does after arriving: the same goal the walk
        has (tripplan.entrance_goal for a dungeon, the map and cell for a map). None when nothing is chosen."""
        if not self.on_dungeon_page():
            g = self.goal()
            return RouteGoal(g[0], g[1]) if g else None
        e = self.entrance()
        if not e or not self.goal():
            return None
        mid, cell = tripplan.entrance_goal(e)
        if e.get("at"):
            after = _("Then walk up to {npc} at {x},{y}.", npc=e["npc"], x=e["at"][0], y=e["at"][1])
        else:
            after = _("Then look for the {name} circle at the {n} entrances the game marks on {map}.",
                      name=e["name"], n=len(e.get("spots") or []), map=atlas.label(mid))
        return RouteGoal(mid, cell, (after,))

    def skills_now(self) -> list[str] | None:
        """The character's teleport skills as the game lists them, read once for the window (a read
        that failed is not kept: the next press asks again); None when they can't be read."""
        if self.read_skills is None:
            return None
        if self.skill_names is None:
            self.skill_names = self.read_skills()
        return self.skill_names

    def current_reading(self) -> dict[str, Any] | None:
        """The game's state now: the main window's reading and, when that fails (the full reading is
        refused whole when only the bag can't be read), the lean one without the bag."""
        snap = self.game()
        if snap is None and self.read_state is not None:
            snap = self.read_state()
        return snap

    def in_background(self, work: Callable[[], Any], done: Callable[[Any, Exception | None], None]) -> None:
        """Run work() on a worker thread, then done(its answer, None) - or done(None, the error it raised) -
        on the window's own thread: a slow or hung game (each read of it can wait seconds) must not freeze
        the window, as request_snapshot does for the main window's own reading. work must not touch any
        window."""
        def run() -> None:
            answer: Any = None
            failure: Exception | None = None
            try:
                answer = work()
            except Exception as e:
                failure = e
            try:
                wx.CallAfter(done, answer, failure)
            except (RuntimeError, AssertionError):
                pass                    # the application closed while the game was being read
        threading.Thread(target=run, daemon=True, name="walk-route").start()

    def on_route(self, evt: wx.Event) -> None:
        """Show the route: said aloud, then the game is read and the way planned on a worker thread (the
        window stays usable meanwhile) and the route box filled when that is done. One reading at a time:
        a press for the same place while it is under way only says it again; for another place, that one is
        read as soon as this one ends."""
        goal = self.route_goal()
        if goal is None:
            return
        self.asked_from = evt.GetEventObject()       # the button: where the focus is when the route comes back
        speech.speak(_("Working out the route..."), interrupt=True)     # (the player can't see a busy cursor)
        if self.reading is not None:
            self.queued = goal if goal != self.reading else None
            return
        self.start_route(goal)

    def start_route(self, goal: RouteGoal) -> None:
        """Read the game and plan the way to goal on a worker thread; show_route follows."""
        self.reading, self.queued = goal, None
        self.in_background(lambda: self.route_answer(goal), lambda answer, failure: self.show_route(goal, answer, failure))

    def show_route(self, goal: RouteGoal, answer: str | None, failure: Exception | None) -> None:
        """The end of on_route, on the window's thread: the text in the route box, a failure said, or the
        game said to be unreadable. Nothing is shown when the window has closed meanwhile or when another
        place has been chosen since the press (this route is not the one now asked for)."""
        later, self.reading, self.queued = self.queued, None, None
        if not self or self.IsBeingDeleted():
            return
        if later is not None and later != goal:      # pressed again for another place while this was read
            self.start_route(later)
            return
        if self.route_goal() != goal:
            # the place was changed since the press (the box was emptied with it): the route that was worked out
            # is not for it, and nothing else would tell the player why "Working out the route..." led to none
            speech.speak(_("The place changed while the route was worked out: show the route again."))
            return
        if failure is not None:      # a map the atlas can't read: say so, don't crash the window
            carry_on(failure, "working out a walking route")
            self.give_route(_("Couldn't work out a route: {err}", err=failure))
            return
        if answer is None:
            error(self, NOT_SEEN)
            return
        self.give_route(answer)

    def give_route(self, text: str) -> None:
        """Put the route (or what went wrong) in the route box, and make sure it is heard: a read-only box
        that doesn't have the focus is never read by a screen reader. A player still on the button they
        pressed is taken to the box; one who went elsewhere meanwhile (typing in a Find box, say) stays
        where they are and hears the first line - so does one already in the box, whose text changed
        under the focus."""
        here = focus_on(self.asked_from)
        self.route.SetValue(text)
        if here:
            self.route.SetFocus()
            return
        first = next((line for line in text.splitlines() if line.strip()), "")
        if first:
            speech.speak(first)

    def route_answer(self, goal: RouteGoal) -> str | None:
        """The text for the route box, or None when the game can't be read (no character, no map). It
        reads the game and plans, and runs on a worker thread: it touches no window."""
        snap = self.current_reading()
        me: dict[str, Any] = (snap or {}).get("self") or {}
        where: dict[str, Any] = (snap or {}).get("map") or {}
        here: object = where.get("id")
        if snap is None or not me or not isinstance(here, int) or isinstance(here, bool):
            return None
        if here == 0:                       # the game is changing maps
            return _("You are changing maps right now: wait a moment, then show the route again.")
        if atlas.is_ride(here):             # a ride: the game moves us on by itself
            return _("You are riding now: the walk waits for the ride to end, then plans the way from where it lands.")
        return "\n".join(self.route_text(goal, snap, me, here))

    def route_text(self, goal: RouteGoal, snap: dict[str, Any], me: dict[str, Any], here: int) -> list[str]:
        """The route and its notes for the character the game shows: the window's own, or - when another
        one came into the game since the window opened - that one, with its own settings and bag, and
        the text says so. Planned by the walk's calculation (tripplan.trip) over the reading of the game."""
        observed = profile_of(snap)
        mine = not self.character or not observed or settings.is_profile_of(observed, self.character)
        if mine:
            profile = self.profile
            who = settings.run_key(self.character, observed) if self.character and observed else \
                (self.character or observed or "")
        else:
            profile, who = dict(settings.load_profile(observed or "")), observed or ""
        if observed != self.skills_of:       # another character came into the game: its skills are another list
            self.skill_names, self.skills_of = None, observed
        reading, gaps = tripplan.from_game(profile, snap, who=who, skills=self.skills_now, talents=self.read_talents,
                                           rides=self.read_rides)
        # a cell in a danger zone that Walk to may go into (the box): planned beside it, as the trip
        # does (engine/zonewalk)
        beside = zonewalk.beside(goal.map, goal.cell) if goal.cell and profile.get("hazard_farm") else None
        plan_cell = beside or goal.cell
        found = tripplan.trip(profile, here, me, goal.map, plan_cell, tripplan.start_avoid(profile), lambda: reading)
        zonewalk.aim_back(found.legs or [], plan_cell, goal.cell)
        other = None if mine else (settings.profile_display(observed or ""), settings.profile_display(self.character or ""))
        acct = tripplan.account(profile, reading, found.how, found.skills_weighed)
        return route_lines(found, here, goal, acct, gaps, other)

    def on_ok(self, _evt: wx.Event) -> None:
        g = self.goal()
        if not g:
            error(self, _("Choose where to go first."))
            return
        mid, cell, _npc, words = g
        if self.on_dungeon_page():
            self.script = "go dungeon %s%s\n" % (_quote(words), " talk" if self.talk.GetValue() else "")
        else:
            self.script = "go %d%s\n" % (mid, (" at %d,%d" % cell) if cell else "")
        self.title = _("Walk to {where}", where=words)
        self.EndModal(wx.ID_OK)
