"""What the bot knows about the game besides the maps: cities and their service NPCs, every NPC we
have seen, items and what they are for. Built from the game's own files into
data/knowledge.json (read-only here)."""

from __future__ import annotations

from typing import Any
import os
import re
import threading

from . import datafile, jsonio as json, paths

_k: dict[str, Any] | None = None
_lock = threading.Lock()
# The data folder each table was read from: read again from another one. The app's never moves, but
# a table read once while a test pointed it elsewhere stayed empty for every test after it.
_k_from = _lists_from = _lacks_from = ""

# Which shop sells what (the potion sellers are called Apothecary / Pharmacist / Potion Merchant,
# role "potions"; everything else everyday comes from the Grocer).
SHOP_FOR_CATEGORY: dict[str, str] = {
    "hp_potion": "potions", "mp_potion": "potions", "pet_hp_potion": "potions", "pet_mp_potion": "potions",
    "potion": "potions", "food": "grocer", "drink": "grocer", "pet_food": "grocer", "pet_drink": "grocer",
    "repair_one": "grocer", "repair_equipped": "grocer", "repair_bag": "grocer", "hearthstone": "grocer",
    "memory_teleport": "grocer", "teleport_stone": "grocer",
}
# Who buys what you sell.
BUYER_FOR_CATEGORY: dict[str, str] = {"fish": "fish_buyer", "shard": "shard_market", "gem": "shard_market"}
# Categories that gathering collects vs categories confirmed never to go to a collection buyer.
COLLECTION_CATEGORIES: frozenset[str] = frozenset({"fish", "herb", "ore"})
NONCOLLECTION_CATEGORIES: frozenset[str] = frozenset({
    *SHOP_FOR_CATEGORY,
    "card", "container", "crystal", "enhance_crystal", "gem",
    "pet_soul_stone", "resurrection", "rune", "shard", "skill_crystal",
})
CURRENCIES: frozenset[str] = frozenset({"arnebia", "gold coin"})
_NONCOLLECTION_DROPS = re.compile(
    r"(?:\b(?:core|blood|pelt|soul orb|soul fragment|fireworks)$|"
    r"^(?:primary|medium|advanced|super) (?:soul turmoil|ferocious|demonize|fury|magic maniac|.+ form)$)"
)


_HOLE = re.compile(r"\$\d")


def _templates(items: dict[str, dict[str, Any]]) -> list[tuple[re.Pattern[str], dict[str, Any]]]:
    """The table's items whose name has a number to fill in ("Level $1 Bash Skill Crystal", "$1x
    experience acceleration card"), each as a pattern that takes any number there (the cards come in
    1.3x, 1.5x, 1.75x ... too)."""
    return [(re.compile("^" + r"\d+(?:\.\d+)?".join(re.escape(part) for part in _HOLE.split(name)) + "$"), i)
            for name, i in items.items() if _HOLE.search(name)]


def data() -> dict[str, Any]:
    global _k, _k_from
    with _lock:
        if _k is None or _k_from != paths.DATA:
            # the one file this module can't do without when it is there: a broken one raises
            # datafile.DataFileError (a copy of the data without it has nothing known)
            k: dict[str, Any] = datafile.read("knowledge.json", dict) if os.path.exists(
                os.path.join(paths.DATA, "knowledge.json")) else {}
            empty: dict[str, Any] = {"npcs": [], "cities": [], "items": [], "maps": [], "squares": {}}
            for table, rows in empty.items():
                k.setdefault(table, rows)
            k["_items"] = {i["name"].lower(): i for i in k.get("items", [])}
            k["_templates"] = _templates(k["_items"])
            _k, _k_from = k, paths.DATA
        return _k


def item(name: str | None) -> dict[str, Any] | None:
    """The table's entry for an item name: by the name itself, else by an entry with a number to
    fill in ("Level 3 Bash Skill Crystal" is "Level $1 Bash Skill Crystal")."""
    key = (name or "").strip().lower()
    k = data()
    got: dict[str, Any] | None = k["_items"].get(key)
    if got is None and any(c.isdigit() for c in key):
        got = next((i for rx, i in k["_templates"] if rx.match(key)), None)
    return got


def category(name: str | None) -> str:
    i = item(name)
    if i and i.get("category") not in (None, "", "other"):
        return i["category"]
    n = (name or "").lower()   # the table says "other" for ores and herbs too: go by the name
    if n.endswith("shard"):
        return "shard"
    if re.match(r"^level \d+ ", n) and not re.search(r"\b(?:gift|pack|bag|box|chest)\b", n):
        return "gem"        # (a "Level 40 upgrade gift bag" opens, it isn't sold to the shard market)
    if re.search(r"(fish|crab|shrimp|lobster|turtle|alligator|barracuda|bullfrog|jellyfish|carp)$", n):
        return "fish"
    if re.search(r"herb|grass|flower|leaf|root", n):
        return "herb"
    if re.search(r"\bore$|crystal ore", n):
        return "ore"
    return "other"


_lists: dict[str, dict[str, int]] | None = None


def shop_lists() -> dict[str, dict[str, int]]:
    """{role: {lower-cased item: unit price}}: what every town shop of that kind sells, read from
    their menus in the game (data/shop_lists.json). A role missing here has no list."""
    global _lists, _lists_from
    with _lock:
        if _lists is None or _lists_from != paths.DATA:
            _lists_from = paths.DATA
            raw: object = datafile.read_or("shop_lists.json", dict, {}, absent_ok=True)
            lists: object = raw.get("lists") if json.is_object(raw) else None
            out: dict[str, dict[str, int]] = {}
            if json.is_object(lists):
                for role, goods in lists.items():
                    if json.is_object(goods):
                        out[role] = {str(k).strip().lower(): v for k, v in goods.items()
                                     if isinstance(v, int) and not isinstance(v, bool)}
            _lists = out
        return _lists


_lacks: dict[tuple[int, str], set[str]] | None = None


def listed_lacks(npc_map: int, npc: str, item: str | None) -> bool:
    """The shop lists name this one town shop as lacking the item although its kind's list has it
    (data/shop_lists.json "except": Sunset City's Pharmacist Dani sells no Large potions)."""
    global _lacks, _lacks_from
    with _lock:
        if _lacks is None or _lacks_from != paths.DATA:
            _lacks_from = paths.DATA
            raw: object = datafile.read_or("shop_lists.json", dict, {}, absent_ok=True)
            rows: object = raw.get("except") if json.is_object(raw) else None
            out: dict[tuple[int, str], set[str]] = {}
            for r in rows if json.is_array(rows) else []:
                if json.is_object(r) and isinstance(r.get("map"), int) and isinstance(r.get("npc"), str):
                    goods: object = r.get("lacks")
                    out[(r["map"], r["npc"].strip().lower())] = {
                        str(g).strip().lower() for g in (goods if json.is_array(goods) else [])}
            _lacks = out
        return (item or "").strip().lower() in _lacks.get((npc_map, npc.strip().lower()), set())


def listed_role(name: str | None) -> str | None:
    """The kind of town shop whose list has this item, or None."""
    want = (name or "").strip().lower()
    return next((role for role, goods in shop_lists().items() if want in goods), None)


def shop_role(name: str | None) -> str | None:
    """Which kind of NPC sells this item (None if no shop is known to). A shop list decides for
    its kind: an item it doesn't have isn't sold there, whatever its category (the grocers sell no
    food or teleport stones, and no shop sells a Super Red Potion - live 2026-11-19)."""
    listed = listed_role(name)
    if listed:
        return listed
    role = SHOP_FOR_CATEGORY.get(category(name))
    return None if role in shop_lists() else role


def buyer_role(name: str | None) -> str | None:
    c = category(name)
    if c in BUYER_FOR_CATEGORY:
        return BUYER_FOR_CATEGORY[c]
    return {"herb": "herb_buyer", "ore": "ore_buyer"}.get(c)


def is_noncollection(name: str | None) -> bool:
    """True only when catalog data confirms the item is not a gathering collection good."""
    want = (name or "").strip().lower()
    if not want or want in CURRENCIES:
        return True
    cat = category(want)
    if cat in COLLECTION_CATEGORIES:
        return False
    if cat in NONCOLLECTION_CATEGORIES:
        return True
    if listed_role(want) is not None or any(t[5] == "arnebia" for t in traders(want, "sell")):
        return True
    return item(want) is not None and bool(_NONCOLLECTION_DROPS.search(want))


def cities() -> list[dict[str, Any]]:
    return data().get("cities", [])


def service_npcs(role: str) -> list[tuple[int, str, float, float]]:
    """Every NPC of that role we know, as (map, name, x, y), city ones first."""
    city_maps = {c["map"] for c in cities()}
    out = [(n["map"], n["name"], n["x"], n["y"]) for n in data().get("npcs", []) if n["role"] == role]
    out.sort(key=lambda t: (t[0] not in city_maps, t[0]))
    return out


def traders(item: str | None, they: str) -> list[tuple[int, str, float, float, int, str]]:
    """NPCs the game has shown trading this item: they="sell" (you can buy it there) or "buy".
    [(map, name, x, y, price, currency)], cheapest first."""
    want = (item or "").strip().lower()
    out: list[tuple[int, str, float, float, int, str]] = []
    for n in data().get("npcs", []):
        for g in n.get("goods", []):
            if g["item"].strip().lower() == want and g["they"] == they:
                out.append((n["map"], n["name"], n["x"], n["y"], g["price"], g["currency"]))
    out.sort(key=lambda t: (t[5] != "arnebia", t[4]))
    return out


def unit_price(name: str | None) -> int | None:
    """What one of the item costs at a shop, in arnebia: the cheapest NPC menu the game has shown
    selling it, else the price its item record holds (the shops' list price, e.g. a grocer's
    toolboxes and hearthstones, whose menus the game data never recorded). None when unknown."""
    sold = [t[4] for t in traders(name, "sell") if t[5] == "arnebia" and t[4] > 0]
    if sold:
        return min(sold)
    role = listed_role(name)
    if role:
        return shop_lists()[role][(name or "").strip().lower()]
    price = (item(name) or {}).get("price")
    return price if isinstance(price, int) and not isinstance(price, bool) and price > 0 else None


def describe_npc(name: str | None) -> dict[str, Any] | None:
    for n in data().get("npcs", []):
        if n["name"].lower() == (name or "").lower():
            return n
    return None
