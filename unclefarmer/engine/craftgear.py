"""Tools, Craft equipment: a list of pieces made at the gang's Equipment Maker or a city blacksmith.

What the game does (recorded by hand, 2026-12-01, at Blacksmith Marisol and a gang's Equipment
Maker; every step is a menu whose entries carry commands, so nothing here reads the game's words):
  - the blacksmith's menu: [1] Repair, [2] Craft Equipment, [3] Breakdown; the Equipment Maker's
    (22,93 in every gang base's outer hall): [1] Craft equipment, [2] breakdown equipment;
  - then the levels, [1, n] (n = 3..9 for 30, 45, 60, 70, 80, 90, 100; the gang's adds 1 and 2),
    the classes, [2, n, 0..7] (Warrior, Orc, Assassin, Hunter, Mage, Elf, Priest, Sorcerer), the
    recipes, [3, R] with R = the piece's item type x 10 + the recipe's quality (0 normal,
    3 sophisticated, 4 perfect, 5 rare) and the text "Crafting <piece> | needs10 <material> |
    10 <material> | warrior level 30 can use", and last "Are you sure you want to Craft ..., it
    will costs F arnebia?" with [4, R, F] confirm. Each step closes the menu and opens the next;
  - confirm takes the fee and the materials at once and the piece comes into the bag about 2 s
    later (a new uid in `mem equipment`, of type R // 10, its rarity in "o"); the game says
    nothing when it works, "not enough materials", "Not enough Arnebia" or "overweight" when not;
  - a recipe of quality always makes that quality; a normal one makes any, crude to legendary
    (players make normal pieces over and over for a legendary one). Any piece may have a bonus
    ("plus:" in its details). A crafted piece is not bound;
  - every gang has its own fees, a share of a city's set per gang for its members, its allies and
    everyone else (857 against 1800 for one piece; seen 2026-12-11: equipment 48%, 50% and 54% in one
    gang, but gems 170% for others there - a gang's isn't always the cheaper).

The bot walks the menus by their commands, finds the recipe by its id when it is known and else by
its quality and materials (the names in a player's notes were wrong for 8 pieces), reads the fee
before spending, and judges each piece by its own row: kept, thrown away (the qualities ticked,
never a piece whose bonus can't be read when bonuses are kept) or put into the town storehouse.
Materials come from the bag, then the storehouse and the market, a bagful at a time.
"""

from __future__ import annotations

import copy
import os
import re
import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .. import applog, atlas, knowledge, paths
from .. import jsonio as json
from ..i18n import N_, _
from . import bagrules, chores, crafting, gearthrow, menus, potionmaker, town, transfer
from .bot import Bot, Stopped
from .botparts.base import DayOver

GANG_ROLE = "equipment_maker"
EQUIPMENT_MAKER = ("Equipment Maker", (22, 93))      # the same cell in every gang base (seen 2026-12-01)
crafting.GANG_SPOTS.setdefault(GANG_ROLE, EQUIPMENT_MAKER)
CITY_ROLE = "blacksmith"
GREETING = {"gang": (1,), "city": (2,)}              # "Craft equipment" on each artisan's first menu
LEVELS = (30, 45, 60, 70, 80, 90, 100)
LEVEL_CODES = {lv: i + 3 for i, lv in enumerate(LEVELS)}
CLASSES = ("Warrior", "Orc", "Assassin", "Hunter", "Mage", "Elf", "Priest", "Sorcerer")
QUALITIES = ("normal", "sophisticated", "perfect", "rare")
QUALITY_CODES = {"normal": 0, "sophisticated": 3, "perfect": 4, "rare": 5}
QUALITY_LABELS = {"normal": N_("Normal (any grade, crude to legendary)"),
                  "sophisticated": N_("Sophisticated"), "perfect": N_("Perfect"), "rare": N_("Rare")}
ASKS = 3                 # a menu that doesn't come is asked for this many times in all (2026-11-29)
MENU_WAIT = 3.0          # seconds each menu is given to come up
SETTLE = 6.0             # seconds a piece is given to come into the bag (about 2 s, live)
MOST_PIECES = 2000       # a safety net for "as many as it can" in one line
FIRST_FETCH = 5          # pieces' worth of materials fetched while their weight isn't known yet
HEAVY_TRIES = 3          # "overweight" this many times in a row ends the run
NO_MATERIALS = re.compile(r"not enough materials", re.I)
NO_MONEY = re.compile(r"not enough arnebia", re.I)
OVERWEIGHT = re.compile(r"\boverweight\b", re.I)
LEARNED = os.path.join(paths.PROFILES, "_learned_craft_recipes.json")
WEIGHT = re.compile(r";\s*weight\s+(\d+)", re.I)
BONUS = re.compile(r"plus:\s*([^;>|]+)", re.I)
_lock = threading.Lock()
_catalogue: list[Recipe] | None = None

DEFAULTS: dict[str, Any] = {
    "where": "gang",             # "gang" (your own gang's Equipment Maker), "other_gang" or "city"
    "gang_name": "",
    "lines": [],                 # [{"level", "class", "piece", "quality", "count", "id"}], made top to bottom
    "storage": True,             # take missing materials out of the town storehouse
    "buy": False,                # buy what is still missing at the market
    "prices": {},                # material -> the most gold coins a piece (0 or none: any price)
    "gold_cap": 0,               # the most gold coins spent on materials in one run (0: no limit)
    "throw": [],                 # grades thrown away as they come (gearthrow.RARITIES)
    "keep_bonus": True,          # never throw away a piece with a bonus
    "store": False,              # put the pieces kept into the town storehouse
    "stop_grades": [],           # a line ends as soon as one of these grades comes
    "stop_bonus": False,         # the whole run ends at the first piece with a bonus
}


def config(p: Mapping[str, Any]) -> dict[str, Any]:
    return {**copy.deepcopy(DEFAULTS), **(p.get("craft_equipment") or {})}


# ---------------------------------------------------------------------------------------- recipes
def squeeze(s: str) -> str:
    """One spelling for a name: the game's own text has a space before an apostrophe."""
    return re.sub(r"\s+'", "'", " ".join(str(s).split()))


def _key(s: str) -> str:
    return squeeze(s).lower()


@dataclass(frozen=True)
class Recipe:
    level: int
    cls: str
    piece: str
    quality: str
    needs: Mapping[str, int]
    id: int | None = None        # the menu's [3, id]: None until the game's menu has been read
    weight: int | None = None    # the piece's weight (the game's description)
    seen: bool = False
    aka: str = ""                # the name the notes gave it, when the game's is another (lines saved with it)

    @property
    def type(self) -> int | None:
        return self.id // 10 if self.id is not None else None

    def same_needs(self, needs: Mapping[str, int]) -> bool:
        return {_key(m): k for m, k in self.needs.items()} == {_key(m): k for m, k in needs.items()}


def _recipe(row: Mapping[str, Any]) -> Recipe | None:
    try:
        needs = {squeeze(str(m)): int(k) for m, k in dict(row["needs"]).items()}
        rid = row.get("id")
        weight = row.get("weight")
        return Recipe(int(row["level"]), str(row["class"]), squeeze(str(row["piece"])), str(row["quality"]), needs,
                      int(rid) if isinstance(rid, int) else None, int(weight) if isinstance(weight, int) else None,
                      bool(row.get("seen")))
    except (KeyError, TypeError, ValueError):
        return None


def _read_learned() -> list[Recipe]:
    with json.lock_for(LEARNED):
        try:
            raw: object = json.read(LEARNED, {})
        except (OSError, ValueError) as e:
            applog.write("couldn't read %s: %s" % (LEARNED, e), "WARNING")
            return []
    rows: list[Any] = raw.get("recipes", []) if json.is_object(raw) else []
    return [r for x in rows if json.is_object(x) and (r := _recipe(x)) is not None and r.id is not None]


def _merge(base: list[Recipe], learned: Iterable[Recipe]) -> list[Recipe]:
    """The catalogue with what the game's menus showed in its place: by id, else by level, class,
    quality and materials (the notes' name may be wrong); a recipe the catalogue lacks is added."""
    out = list(base)
    for r in learned:
        at = next((i for i, x in enumerate(out) if x.id == r.id), None)
        if at is None:
            same = [i for i, x in enumerate(out) if x.id is None and (x.level, x.cls, x.quality) ==
                    (r.level, r.cls, r.quality) and x.same_needs(r.needs)]
            at = same[0] if len(same) == 1 else None
        if at is None:
            out.append(r)
        else:
            was = out[at]
            aka = was.piece if _key(was.piece) != _key(r.piece) else was.aka
            out[at] = Recipe(r.level, r.cls, r.piece, r.quality, r.needs, r.id, was.weight or r.weight, True, aka)
    return out


def catalogue() -> list[Recipe]:
    """Every recipe: the shipped list (data/craft_gear.json) and what this PC's runs read."""
    global _catalogue
    with _lock:
        if _catalogue is None:
            try:
                raw: object = json.read(os.path.join(paths.DATA, "craft_gear.json"), {})
            except (OSError, ValueError):
                raw = {}
            rows: list[Any] = raw.get("recipes", []) if json.is_object(raw) else []
            _catalogue = [r for x in rows if json.is_object(x) and (r := _recipe(x)) is not None]
        base = list(_catalogue)
    return _merge(base, _read_learned())


def learn(r: Recipe) -> None:
    """Keep a recipe the game's menu showed (its id, its real name and materials) for the next runs."""
    with json.lock_for(LEARNED):
        try:
            raw: object = json.read(LEARNED, {})
        except ValueError:
            json.copy_aside(LEARNED)       # broken: kept as .corrupt, started again
            raw = {}
        except OSError as e:
            applog.write("couldn't read %s, not learning: %s" % (LEARNED, e), "WARNING")
            return
        doc: dict[str, Any] = raw if json.is_object(raw) else {}
        row = {"id": r.id, "level": r.level, "class": r.cls, "piece": r.piece, "quality": r.quality,
               "needs": dict(r.needs), "weight": r.weight}
        old: list[Any] = doc.get("recipes", [])
        if row in old:
            return                         # known already: no write for every piece
        rows: list[Any] = [x for x in old if json.is_object(x) and x.get("id") != r.id]
        rows.append(row)
        doc["recipes"] = rows
        try:
            json.save(LEARNED, doc)
        except OSError as e:
            applog.write("couldn't save %s: %s" % (LEARNED, e), "WARNING")


def find(book: Sequence[Recipe], line: Mapping[str, Any]) -> Recipe | None:
    """A list line's recipe: by its id when the line has one, else by level, class, piece and quality."""
    rid = line.get("id")
    if isinstance(rid, int):
        got = next((r for r in book if r.id == rid), None)
        if got is not None:
            return got
    head = (line.get("level"), line.get("class"), line.get("quality"))
    name = _key(str(line.get("piece") or ""))
    return next((r for r in book if (r.level, r.cls, r.quality) == head and name in (_key(r.piece), _key(r.aka))),
                None)


def pieces_of(book: Sequence[Recipe], level: int, cls: str) -> list[str]:
    """The pieces of one level and class, in the catalogue's order, each once."""
    out: list[str] = []
    for r in book:
        if r.level == level and r.cls == cls and r.piece not in out:
            out.append(r.piece)
    return out


def qualities_of(book: Sequence[Recipe], level: int, cls: str, piece: str) -> list[str]:
    got = {r.quality for r in book if r.level == level and r.cls == cls and _key(r.piece) == _key(piece)}
    return [q for q in QUALITIES if q in got]


# ---------------------------------------------------------------------------------------- the game's rows
_HEAD = re.compile(r"^\s*crafting\s+(?:(sophisticated|perfect|rare)\s+quality\s*'\s*s\s+)?(.+?)\s*$", re.I)
_NEED = re.compile(r"^\s*(?:needs)?\s*(\d+)\s*(.+?)\s*$", re.I)
_CAN = re.compile(r"level\s+\d+\s+can\s+use", re.I)


def parse_row(texts: Sequence[str]) -> tuple[str, str, dict[str, int]] | None:
    """A recipe entry's words ("Crafting <q> quality 's <piece>", "needs10 <material>", "10 <material>",
    "<class> level N can use"), one per part: (piece, quality, materials), or None."""
    parts = [p for t in texts for p in str(t).split("|") if p.strip()]
    if not parts:
        return None
    head = _HEAD.match(parts[0])
    if head is None:
        return None
    needs: dict[str, int] = {}
    for p in parts[1:]:
        if _CAN.search(p):
            continue
        m = _NEED.match(p)
        if m is None:
            return None
        needs[squeeze(m.group(2))] = int(m.group(1))
    return squeeze(head.group(2)), (head.group(1) or "normal").lower(), needs


@dataclass(frozen=True)
class Live:
    """A recipe as the open menu shows it."""
    id: int
    piece: str
    quality: str
    needs: Mapping[str, int]


def live_rows(b: Bot, top: Mapping[str, Any]) -> list[tuple[Live, tuple[int, int]]]:
    """The recipes of an open recipe list, with where each stands."""
    out: list[tuple[Live, tuple[int, int]]] = []
    for r, c, e in transfer.cells(top):
        cmd = transfer.cmd_of(e)
        if cmd is None or len(cmd) != 2 or cmd[0] != 3:
            continue
        got = parse_row(b.entry_texts(e))
        if got is None:
            continue
        piece, quality, needs = got
        if QUALITY_CODES.get(quality) != cmd[1] % 10:
            continue                        # the id's last digit is its quality: a row it disagrees with is no recipe
        out.append((Live(cmd[1], piece, quality, needs), (r, c)))
    return out


def match(r: Recipe, rows: Sequence[Live]) -> Live | None:
    """The open list's row for r: by id, else the one row of r's quality with r's materials."""
    if r.id is not None:
        got = [x for x in rows if x.id == r.id]
        if got:
            return got[0]
    same = [x for x in rows if x.quality == r.quality and r.same_needs(x.needs)]
    if len(same) == 1:
        return same[0]
    named = [x for x in same if _key(x.piece) == _key(r.piece)]
    return named[0] if len(named) == 1 else None


# ---------------------------------------------------------------------------------------- at the artisan
def where_of(cfg: Mapping[str, Any]) -> str:
    """"gang", "gang:<name>" or "city"."""
    return crafting.place(dict(cfg))


def _open_artisan(b: Bot, where: str) -> str:
    """Open the Equipment Maker of the gang `where` names, or the nearest city blacksmith (also when
    the gang's can't be reached, said). Returns "gang" or "city"."""
    if where.startswith("gang"):
        gang = where[5:] or None
        try:
            if crafting.enter_gang(b, gang, GANG_ROLE) and b.talk(*EQUIPMENT_MAKER):
                return "gang"
        except Stopped as e:
            if b.stop_event.is_set() or getattr(e, "final", False):
                raise
        b.log(_("couldn't reach the gang's Equipment Maker; going to the nearest city's blacksmith"), speak=True)
    city = [n for n in knowledge.service_npcs(CITY_ROLE) if atlas.kind(n[0]) != "gang"]
    town.visit(b, CITY_ROLE, candidates=city or None)
    return "city"


@dataclass
class Step:
    """Where a walk down the artisan's menus got to."""
    at: str = ""                          # "gang" or "city"
    top: dict[str, Any] | None = None     # the menu that is open
    why: str = ""                         # why it stopped short (said)


def _pick(b: Bot, top: dict[str, Any], want: tuple[int, ...]) -> bool:
    cell = transfer.find_cmd(top, lambda c: c == want)
    return cell is not None and menus.choose_at(b, top, cell[0], cell[1])


def _next(b: Bot, before: dict[str, Any], want: Callable[[tuple[int, ...]], bool]) -> dict[str, Any] | None:
    return transfer.wait_for(b, lambda t: transfer.has_cmd(t, want), MENU_WAIT, before=before)


def _walk_to_recipes(b: Bot, where: str, level: int, cls: str) -> Step:
    """Down to the recipe list of one level and class. The menus are asked for ASKS times in all
    (one that didn't come is closed and the walk starts again); nothing is ever spent here."""
    code, k = LEVEL_CODES[level], CLASSES.index(cls)
    st = Step()
    for ask in range(ASKS):
        if b.stop_event.is_set():
            raise Stopped(_("stopped"))
        if ask:
            b.close_dialogs()
            b.sleep(2.0)
        st.at = _open_artisan(b, where)
        greet = GREETING[st.at]
        home = transfer.wait_for(b, lambda t, g=greet: transfer.has_cmd(t, lambda c: c == g), MENU_WAIT)
        if home is None or not _pick(b, home, greet):
            st.why = _("the {who} didn't offer to craft equipment", who=_artisan(st.at))
            continue
        levels = _next(b, home, lambda c: c == (1, code))
        if levels is None or not _pick(b, levels, (1, code)):
            st.why = _("the level {level} list didn't come up", level=level)
            continue
        classes = _next(b, levels, lambda c: c == (2, code, k))
        if classes is None or not _pick(b, classes, (2, code, k)):
            st.why = _("the {cls} list didn't come up", cls=cls)
            continue
        recipes = _next(b, classes, lambda c: len(c) == 2 and c[0] == 3)
        if recipes is None:
            st.why = _("the {cls} recipes didn't come up", cls=cls)
            continue
        st.top, st.why = recipes, ""
        return st
    b.close_dialogs()
    return st


def _artisan(at: str) -> str:
    return _("Equipment Maker") if at == "gang" else _("blacksmith")


@dataclass
class Offer:
    """A recipe's confirmation page, open: what it costs."""
    live: Live
    fee: int
    top: dict[str, Any]


def open_offer(b: Bot, where: str, r: Recipe) -> tuple[Offer | None, str, str]:
    """Down to r's confirmation page (its fee read, nothing spent): (the offer, "", where it went) or
    (None, why, where it went) - "gang" or "city"."""
    st = _walk_to_recipes(b, where, r.level, r.cls)
    if st.top is None:
        return None, st.why, st.at
    rows = [x for x, _at in live_rows(b, st.top)]
    live = match(r, rows)
    if live is None:
        b.note_dialog({"open": 1, "top": st.top}, "craft equipment: no row for %s" % r.piece)
        b.close_dialogs()
        return None, _("the {who} doesn't list {piece} ({quality}) for {cls} at level {level}", who=_artisan(st.at),
                       piece=r.piece, quality=r.quality, cls=r.cls, level=r.level), st.at
    if r.id != live.id or not r.seen or _key(r.piece) != _key(live.piece):
        learn(Recipe(r.level, r.cls, live.piece, live.quality, live.needs, live.id, r.weight, True))
    if not r.same_needs(live.needs):
        b.log(_("the game asks other materials for {piece} than the bot's list: {needs}", piece=live.piece,
                needs=describe_needs(live.needs)))
    if not _pick(b, st.top, (3, live.id)):
        b.close_dialogs()
        return None, _("couldn't choose {piece} on the {who}'s list", piece=live.piece, who=_artisan(st.at)), st.at
    page = _next(b, st.top, lambda c: len(c) == 3 and c[:2] == (4, live.id))
    if page is None:
        b.close_dialogs()
        return None, _("the page to confirm {piece} didn't come up", piece=live.piece), st.at
    cmd = next(c for _r, _c, e in transfer.cells(page) if (c := transfer.cmd_of(e)) is not None
               and len(c) == 3 and c[:2] == (4, live.id))
    return Offer(live, cmd[2], page), "", st.at


def describe_needs(needs: Mapping[str, int]) -> str:
    return ", ".join("%d %s" % (k, m) for m, k in needs.items())


# ---------------------------------------------------------------------------------------- one piece
@dataclass
class Made:
    outcome: str                  # "made", "materials", "arnebia", "heavy", "failed", "unsure"
    uid: int | None = None
    fee: int = 0
    live: Live | None = None
    why: str = ""
    at: str = ""                  # "gang" or "city": where it went
    told: bool = False            # the game itself refused ("not enough materials"), not the bag's count


def _wait_piece(b: Bot, kind: int, before: Mapping[int, Any], since: int) -> tuple[int | None, str]:
    """The uid of the new piece of that type, or (None, the game's refusal: "materials", "arnebia",
    "heavy", or "")."""
    end = b.clock.time() + SETTLE
    while True:
        new = [u for u, row in transfer.pieces(b).items() if u not in before and row.get("type") == kind]
        if new:
            return min(new), ""
        said = chores.said_since(b, since)
        for rx, why in ((NO_MATERIALS, "materials"), (NO_MONEY, "arnebia"), (OVERWEIGHT, "heavy")):
            if any(rx.search(t) for t in said):
                return None, why
        if b.clock.time() >= end:
            return None, ""
        b.sleep(0.25)


def craft_one(b: Bot, where: str, r: Recipe, keep: int) -> Made:
    """One piece: down the menus, the fee read and checked against the arnebia kept back (keep), the
    materials checked in the bag, confirm, and the new piece waited for. Never confirmed twice."""
    offer, why, at = open_offer(b, where, r)
    if offer is None:
        return Made("failed", why=why, at=at)
    live = offer.live
    have = town.counts(b)
    short = {m: k - have.get(_key(m), 0) for m, k in live.needs.items() if have.get(_key(m), 0) < k}
    if short:
        b.close_dialogs()
        return Made("materials", fee=offer.fee, live=live, why=_("short of {what}", what=describe_needs(short)),
                    at=at)
    if have.get("arnebia", 0) - keep < offer.fee:
        b.close_dialogs()
        return Made("arnebia", fee=offer.fee, live=live, at=at)
    before = transfer.pieces(b)
    money = have.get("arnebia", 0)
    since = chores.said_mark(b)
    if not _pick(b, offer.top, (4, live.id, offer.fee)):
        b.close_dialogs()
        return Made("failed", live=live, why=_("couldn't confirm {piece}", piece=live.piece), at=at)
    uid, refused = _wait_piece(b, live.id // 10, before, since)
    b.close_dialogs()
    if uid is not None:
        return Made("made", uid, offer.fee, live, at=at)
    if refused:
        return Made(refused, fee=offer.fee, live=live, at=at, told=True)
    now = town.counts(b)
    if now.get("arnebia", 0) < money or any(now.get(_key(m), 0) < have.get(_key(m), 0) for m in live.needs):
        return Made("unsure", fee=offer.fee, live=live, at=at)
    return Made("failed", live=live, why=_("{piece} didn't come and nothing was taken", piece=live.piece), at=at)


# ---------------------------------------------------------------------------------------- after a piece
@dataclass
class Judged:
    grade: str | None             # crude ... legendary (None: unreadable)
    bonus: bool | None            # None: the game didn't say
    bonus_text: str = ""
    weight: int | None = None


def judge(b: Bot, uid: int) -> Judged:
    row = transfer.pieces(b).get(uid) or {"uid": uid}
    grade = gearthrow.rarity_of(row)
    text = gearthrow.details(b, row) if int(getattr(b, "agent_version", 0) or 0) >= gearthrow.GEAR_DISCARD_AGENT \
        else None
    if text is None:
        return Judged(grade, None)
    bonus = BONUS.search(text)
    weight = WEIGHT.search(text)
    return Judged(grade, bonus is not None, bonus.group(1).strip() if bonus else "",
                  int(weight.group(1)) if weight else None)


def throw_away(b: Bot, uid: int, name: str) -> bool:
    """One piece thrown away (the bag's equipment tab's own way, agent 79). True once it's gone."""
    if int(getattr(b, "agent_version", 0) or 0) < gearthrow.GEAR_DISCARD_AGENT:
        return False
    reply = b.a.send("discardgear %d" % uid)
    if not reply.startswith("sent all "):
        b.log(_("the game didn't take {name} to throw away: {why}", name=name, why=reply))
        return False
    return transfer._gone(b, uid)  # pyright: ignore[reportPrivateUsage]


# ---------------------------------------------------------------------------------------- the storehouse
DEPOSITED = re.compile(r"\bdeposited\b", re.I)


def _deposit_list(b: Bot, uid: int) -> tuple[dict[str, Any] | None, str]:
    """The storehouse's "deposit equipment" list showing that piece, asked for ASKS times in all:
    (the list, "") or (None, "menu": the storehouse offered no equipment deposit, "piece": the list
    never showed it)."""
    why = "menu"
    for ask in range(ASKS):
        if ask:
            b.close_dialogs()
            b.sleep(2.0)
        town.visit(b, "storehouse")
        home = transfer.wait_for(b, lambda t: transfer.has_cmd(t, lambda c: c == (4,)), MENU_WAIT)
        if home is None or not _pick(b, home, (4,)):
            why = "menu"
            continue
        listed = _next(b, home, lambda c, u=uid: c == (4, u))
        if listed is not None:
            return listed, ""
        why = "piece"
    return None, why


def store_pieces(b: Bot, uids: Sequence[int]) -> tuple[list[int], bool]:
    """Put pieces into the town storehouse, one each time its menu is opened ([4] deposit equipment,
    then [4, uid]). (those that went in, whether it said it was full)."""
    went: list[int] = []
    for uid in uids:
        if b.stop_event.is_set():
            break
        if uid not in transfer.pieces(b):
            continue
        try:
            listed, why = _deposit_list(b, uid)
            if listed is None:
                if why == "menu":
                    b.log(_("the storehouse didn't offer to take equipment"), speak=True)
                    break
                b.log(_("the storehouse didn't list the piece to put in - kept in the bag"))
                continue
            since = chores.said_mark(b)
            if not _pick(b, listed, (4, uid)):
                continue
        finally:
            b.close_dialogs()
        heard = transfer.said_after(b, since, DEPOSITED, town.STOREHOUSE_FULL)
        if heard and town.STOREHOUSE_FULL.search(heard):
            return went, True
        if transfer._gone(b, uid):  # pyright: ignore[reportPrivateUsage]
            went.append(uid)
    return went, False


# ---------------------------------------------------------------------------------------- materials
def doable(needs: Mapping[str, int], have: Mapping[str, int]) -> int:
    """Pieces the bag's materials make."""
    return min((have.get(_key(m), 0) // k for m, k in needs.items() if k > 0), default=0)


def piece_load(needs: Mapping[str, int]) -> float | None:
    """What one piece's materials weigh (None: a weight not learned yet)."""
    weights = bagrules.weights()
    total = 0.0
    for m, k in needs.items():
        w = weights.get(_key(m))
        if not w:
            return None
        total += w * k
    return total


def _how_many(b: Bot, needs: Mapping[str, int], weight: float, want: int, fee: int | None, st: Run) -> int:
    """Pieces' worth of materials to bring: what the bag's free room holds at its fullest (each piece
    swaps its materials for itself, so the bag peaks at the heavier of the two a piece), and no more
    than the arnebia above the reserve pays the fees of. FIRST_FETCH while a weight isn't known."""
    k = want
    if fee:
        k = min(k, max(0, (town.counts(b).get("arnebia", 0) - st.keep) // fee))
    load = piece_load(needs)
    sheet: dict[str, Any] = (b.refresh_sheet(force=True) or {}) if load else {}
    if load and sheet.get("maxload"):
        free = sheet["maxload"] * float(b.p.get("bag_full_at", 100)) / 100.0 - sheet.get("load", 0)
        return min(k, max(1, int(free // max(load, weight))))
    return min(k, FIRST_FETCH)


def fetch_for(b: Bot, r: Recipe, needs: Mapping[str, int], want: int, cfg: Mapping[str, Any], st: Run) -> int:
    """Bring the materials for up to `want` more pieces of r, from the storehouse then the market as
    cfg allows (_how_many). How many pieces the bag makes then."""
    supply = "both" if cfg.get("storage") and cfg.get("buy") else "storage" if cfg.get("storage") else \
        "buy" if cfg.get("buy") else "bag"
    have = town.counts(b)
    if supply == "bag":
        return doable(needs, have)
    k = _how_many(b, needs, float(st.weights.get(r.id or 0) or r.weight or 0), want, st.fee.get(r.id or 0), st)
    if k <= 0:
        return doable(needs, have)
    missing = {m: n * k - have.get(_key(m), 0) for m, n in needs.items() if have.get(_key(m), 0) < n * k}
    if missing:
        # each price under the very name asked for (the game's spelling may differ from the window's)
        kept: Mapping[str, Any] = cfg.get("prices") or {}
        prices = {m: v for m in missing for p, v in kept.items() if _key(p) == _key(m)}
        settings: dict[str, Any] = {"supply": supply, "prices": prices, "gold_cap": int(cfg.get("gold_cap") or 0)}
        still, st.spent = potionmaker.fetch_materials(b, missing, settings, st.spent, st)
        for m, n in still.items():
            b.log(_("{n} {item} still missing", n=n, item=m))
    return doable(needs, town.counts(b))


# ---------------------------------------------------------------------------------------- the run
class Unsure(Stopped):
    """The fee or the materials went and no piece showed: nothing more is done, not even tidying."""


@dataclass
class Run:
    where: str
    keep: int                                  # arnebia never spent
    start_bag: dict[str, int] | None           # the bag at the start (None: unread): what is above it came this run
    spent: int = 0                             # gold coins on materials
    fees: int = 0                              # arnebia on fees
    market_unsure: bool = False                # a purchase's outcome was unknown: no more buying
    made: dict[str, int] = field(default_factory=lambda: {})       # grade -> pieces made
    thrown: int = 0
    stored: int = 0
    kept_bonus: list[str] = field(default_factory=lambda: [])      # "<piece> (<grade>): <bonus>"
    to_store: list[int] = field(default_factory=lambda: [])        # kept pieces made this run, not stored yet
    heavy: int = 0                             # "overweight" in a row
    store_full: bool = False
    fee: dict[int, int] = field(default_factory=lambda: {})        # recipe id -> its fee, as read
    weights: dict[int, int] = field(default_factory=lambda: {})    # recipe id -> its piece's weight, as read
    mats: set[str] = field(default_factory=lambda: set[str]())     # every material asked for this run
    told_city: bool = False


def lines_of(cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[Any] = cfg.get("lines") or []
    return [dict(x) for x in rows if json.is_object(x)]


def count_of(line: Mapping[str, Any]) -> int:
    """A line's number of pieces (0: as many as it can); one that can't be read, or below 0, is 1:
    never "as many"."""
    try:
        n = int(line.get("count") or 0)
    except (TypeError, ValueError):
        return 1
    return n if n >= 0 else 1


def _grades(cfg: Mapping[str, Any], key: str) -> set[str]:
    got: list[Any] = cfg.get(key) or []
    return {str(g).lower() for g in got if str(g).lower() in gearthrow.RARITIES}


def _after_piece(b: Bot, cfg: Mapping[str, Any], st: Run, made: Made) -> str:
    """Judge a new piece: thrown away, kept (and its bonus said), stored later. "" to go on, "line"
    when a grade asked for came, "stop" when a bonus ends the run."""
    assert made.uid is not None and made.live is not None
    j = judge(b, made.uid)
    if j.weight:
        st.weights[made.live.id] = j.weight
    grade = j.grade or "?"
    st.made[grade] = st.made.get(grade, 0) + 1
    st.fees += made.fee
    name = made.live.piece
    b.log(_("crafted {piece}: {grade} ({fee} arnebia)", piece=name, grade=grade, fee=made.fee))
    keep_it = j.bonus is True and bool(cfg.get("keep_bonus"))
    if j.bonus:
        st.kept_bonus.append("%s (%s): %s" % (name, grade, j.bonus_text))
        b.log(_("{piece} has a bonus: {bonus}", piece=name, bonus=j.bonus_text), speak=True)
    throw = j.grade in _grades(cfg, "throw") and not keep_it and not (cfg.get("keep_bonus") and j.bonus is None)
    if throw and throw_away(b, made.uid, name):
        st.thrown += 1
        from .. import stats
        stats.moved(b, "thrown", name, 1)
    elif cfg.get("store"):
        st.to_store.append(made.uid)
    if j.bonus and cfg.get("stop_bonus"):
        b.log(_("stopping as asked: {piece} came with a bonus", piece=name), speak=True)
        return "stop"
    if j.grade is not None and j.grade in _grades(cfg, "stop_grades"):
        b.log(_("{piece} came {grade}: that line is done", piece=name, grade=grade), speak=True)
        return "line"
    return ""


def _store_now(b: Bot, st: Run) -> None:
    if not st.to_store or st.store_full:
        return
    went, full = store_pieces(b, list(st.to_store))
    st.stored += len(went)
    if went:
        from .. import stats
        stats.moved(b, "stored", _("equipment pieces"), len(went))
    st.to_store = [u for u in st.to_store if u not in went]
    if full:
        st.store_full = True
        b.log(_("the storehouse's equipment storage is full: the pieces stay in the bag"), speak=True)


def _outcome(b: Bot, cfg: Mapping[str, Any], st: Run, made: Made) -> str:
    """What one try at a piece leads to: "" (go on), "fetch" (bring materials), "line" (this line is
    done), "stop" (the whole run)."""
    if made.at == "city" and st.where.startswith("gang"):
        st.where = "city"                  # the gang's Equipment Maker couldn't be reached: not tried again this run
    if made.live is not None and made.fee:
        st.fee[made.live.id] = made.fee
    if made.outcome == "made":
        st.heavy = 0
        return _after_piece(b, cfg, st, made)
    if made.outcome == "materials":
        return "fetch"
    if made.outcome == "arnebia":
        b.log(_("not enough spare arnebia for {piece}: {fee} each, {keep} kept back", piece=made.live.piece if
                made.live else "?", fee=made.fee, keep=st.keep), speak=True)
        return "line"
    if made.outcome == "heavy":
        st.heavy += 1
        if st.heavy >= HEAVY_TRIES or not (cfg.get("store") and st.to_store and not st.store_full):
            b.log(_("the bag is too heavy to craft more"), speak=True)
            return "stop"
        _store_now(b, st)
        return ""
    if made.outcome == "unsure":
        raise Unsure(_("the fee or the materials went but no new piece showed - stopping; look in the bag"))
    b.log(made.why, speak=True)
    return "line"


def craft_line(b: Bot, cfg: Mapping[str, Any], st: Run, r: Recipe, count: int) -> str:
    """One list line: count pieces (0: as many as there are materials for, MOST_PIECES at most in
    this line). "" or "stop"."""
    want = count if count > 0 else MOST_PIECES
    done = 0
    needs: Mapping[str, int] = r.needs
    st.mats.update(needs)
    while done < want:
        if b.stop_event.is_set():
            raise Stopped(_("stopped"))
        if doable(needs, town.counts(b)) < 1:
            fee = st.fee.get(r.id or 0)
            if fee and town.counts(b).get("arnebia", 0) - st.keep < fee:
                b.log(_("not enough spare arnebia for {piece}: {fee} each, {keep} kept back", piece=r.piece, fee=fee,
                        keep=st.keep), speak=True)
                return ""
            if fetch_for(b, r, needs, want - done, cfg, st) < 1:
                b.log(_("no materials left for {piece}: {needs} each", piece=r.piece, needs=describe_needs(needs)),
                      speak=True)
                return ""
        made = craft_one(b, st.where, r, st.keep)
        if made.live is not None:
            needs = made.live.needs
            st.mats.update(needs)
            if r.id is None:
                r = Recipe(r.level, r.cls, made.live.piece, r.quality, needs, made.live.id, r.weight, True, r.aka)
        step = _outcome(b, cfg, st, made)
        if made.outcome == "made":
            done += 1
        if step == "fetch":
            if made.told and doable(needs, town.counts(b)) >= 1:
                # the game said "not enough materials" though the bag holds them: asking again would loop
                b.log(_("the game says the materials are short though the bag has them: that line stops"), speak=True)
                return ""
            continue
        if step:
            return "stop" if step == "stop" else ""
    return ""


def _give_back(b: Bot, cfg: Mapping[str, Any], st: Run) -> None:
    """The materials that came into the bag this run and weren't used go back into the storehouse
    (when it supplied them); a refusal leaves them in the bag. Never with an unread starting bag:
    everything would look new."""
    if not cfg.get("storage") or st.start_bag is None:
        return
    have = town.counts(b)
    for m in sorted(st.mats):
        extra = have.get(_key(m), 0) - st.start_bag.get(_key(m), 0)
        if extra > 0 and _key(m) not in town.refused(b):
            put = int(town.deposit(b, m, extra) or 0)
            if put < extra:
                b.log(_("{n} {item} stay in the bag", n=extra - put, item=m))


def _summary(b: Bot, st: Run) -> None:
    made = sum(st.made.values())
    grades = ", ".join("%d %s" % (st.made[g], g) for g in (*gearthrow.RARITIES, "?") if st.made.get(g))
    b.log(_("craft equipment done: {n} pieces made ({grades}), {fees} arnebia in fees, {gold} gold coins on "
            "materials, {thrown} thrown away, {stored} into the storehouse", n=made, grades=grades or "-",
            fees=st.fees, gold=st.spent, thrown=st.thrown, stored=st.stored), speak=True)
    for line in st.kept_bonus:
        b.log(_("kept for its bonus: {piece}", piece=line), speak=True)


def _check(b: Bot, cfg: Mapping[str, Any], book: Sequence[Recipe], where: str) -> None:
    """Check only: each line's recipe and fee read off the artisan's pages, the materials counted;
    nothing is confirmed, taken or bought."""
    have = town.counts(b)
    for line in lines_of(cfg):
        r = find(book, line)
        if r is None:
            b.log(_("no such recipe in the list: {piece}", piece=line.get("piece") or "?"), speak=True)
            continue
        offer, why, at = open_offer(b, where, r)
        b.close_dialogs()
        if at == "city":
            where = "city"
        if offer is None:
            b.log(why, speak=True)
            continue
        n = doable(offer.live.needs, have)
        b.log(_("{piece} ({quality}): {fee} arnebia; needs {needs}; the bag makes {n}", piece=offer.live.piece,
                quality=offer.live.quality, fee=offer.fee, needs=describe_needs(offer.live.needs), n=n))
    b.log(_("nothing was crafted (check only)"), speak=True)


def _tidy(b: Bot, cfg: Mapping[str, Any], st: Run) -> None:
    """At the end: the kept pieces stored, the materials given back. A failure here is said, never
    put in the place of what ended the run."""
    try:
        _store_now(b, st)
        _give_back(b, cfg, st)
    except Exception as e:      # the run's own outcome stands; this is only tidying
        b.log(_("tidying up after crafting failed: {why}", why=e), speak=True)


def _asked(e: Stopped) -> bool:
    """A player's private "home" or "come" (messages.py)."""
    return bool(getattr(e, "asked", False) or getattr(e, "stay", False))


def run(b: Bot, cfg: Mapping[str, Any], check_only: bool = False) -> None:
    """The list, top to bottom. cfg: config()."""
    lines = lines_of(cfg)
    if not lines:
        raise Stopped(_("set it up first: Tools, {tool}", tool=_("Craft equipment")))
    book = catalogue()
    where = where_of(cfg)
    if check_only:
        _check(b, cfg, book, where)
        return
    start = town.start_counts(b)
    st = Run(where, town.arnebia_reserve(b),
             {k.lower(): v for k, v in start.items()} if start is not None else None)
    ended: BaseException | None = None
    try:
        for line in lines:
            r = find(book, line)
            if r is None:
                b.log(_("no such recipe in the list: {piece}", piece=line.get("piece") or "?"), speak=True)
                continue
            b.log(_("crafting {piece} ({quality}), {count}", piece=r.piece, quality=r.quality,
                    count=count_of(line) or _("as many as it can")))
            if craft_line(b, cfg, st, r, count_of(line)) == "stop":
                break
    except BaseException as e:
        ended = e
        raise
    finally:
        try:
            # the daily stop and a player's "home" or "come" are no trouble: what was made is put away
            calm = ended is None or (isinstance(ended, Stopped) and not isinstance(ended, Unsure)
                                     and (isinstance(ended, DayOver) or _asked(ended) or not ended.final
                                          or getattr(ended, "gear_broken", False)))
            if calm and not b.stop_event.is_set():
                _tidy(b, cfg, st)
        finally:
            _summary(b, st)


def reset_catalogue() -> None:
    """Forget the loaded list (tests)."""
    global _catalogue
    with _lock:
        _catalogue = None
