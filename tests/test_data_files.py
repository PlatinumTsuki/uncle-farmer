"""Every shipped data/*.json file must match its schema before a run can use it.

The files are hand-built from the game and drive travel, farming, shards and skills. A typo or a
wrong JSON type used to surface only when a bot reached that map at night; these models make it
fail in CI. Unknown keys are rejected so a misspelled field cannot silently do nothing.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import pytest
from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError, field_validator, model_validator

DATA = Path(__file__).resolve().parents[1] / "data"
OPTIONAL_DATA = {"game_texts.json"}

Cell = tuple[int, int]
Rect = tuple[int, int, int, int]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AtlasExit(Strict):
    dest: int | None = None
    marker: int | None = None
    rect: Rect
    side: str
    stand: Cell | None = None
    comp: int


class AtlasArrival(Strict):
    marker: int
    sources: list[int]
    point: Cell | None = None
    comp: int


class AtlasPort(Strict):
    kind: str
    name: str
    x: int
    y: int
    exit: int | None = None
    dest: int | None = None
    marker: int | None = None
    comp: int


class AtlasRoute(Strict):
    a: int
    b: int
    steps: int
    min_clear: int
    tight: list[tuple[str, str, int]]
    ledge_cells: int
    oneway_cells: int
    steps_without_oneway: int | None
    back_steps: int
    gates_ignored: bool
    fwd: list[str]
    back: list[str]


class AtlasZone(Strict):
    kind: str
    marker: int
    label: str
    gloss: str
    level: int | None
    density: str
    rect: Rect
    walk: int
    reachable: int
    area: str | None


class AtlasPatch(Strict):
    cells: int
    rect: Rect
    spot: Cell
    spot_far: int
    spot_clear: int
    comp: int
    reachable: bool
    area: str | None


class AtlasSpawnPort(Strict):
    name: str
    x: int
    y: int
    kind: int


class AtlasSpawn(Strict):
    zones: list[AtlasZone]
    walkable: int
    hostile: int
    levels: list[int]
    has_elite: bool
    has_boss: bool
    patches: list[AtlasPatch]
    patch_count: int
    ports: list[AtlasSpawnPort]


class AtlasMap(Strict):
    id: int
    name: str
    w: int
    h: int
    reading: str
    walkable: int
    wall_file: str
    obstacles: str
    report: str
    exits: list[AtlasExit]
    arrivals: list[AtlasArrival]
    ports: list[AtlasPort]
    routes: list[AtlasRoute]
    areas: list[tuple[str, int, int, int, int]]
    towns: list[tuple[str, int, int, int, int]]
    directional: list[tuple[int, str, int, int, int, int, int]]
    spawn: AtlasSpawn


class AtlasFile(Strict):
    format: str
    maps: dict[str, AtlasMap]

    @model_validator(mode="after")
    def _keys_are_ids(self) -> AtlasFile:
        for key, atlas_map in self.maps.items():
            if key != str(atlas_map.id):
                raise ValueError("map key %r does not match id %d" % (key, atlas_map.id))
        return self


class Beast(Strict):
    kind: str
    speed: float
    level: int
    free: bool
    no_skills: bool
    hp: int
    mp: int
    attack: int
    magic_attack: int
    defense: int
    magic_defense: int
    radiation_proof: bool
    text: str


class BeastsFile(Strict):
    base_speed: float
    beasts: dict[str, Beast]


class DungeonEntrance(Strict):
    name: str
    dungeon_maps: list[int]
    map: int
    npc: str | None
    at: Cell | None
    spots: list[tuple[int, int, str]]
    team: bool | None
    about: str | None = None


class DungeonNotFound(Strict):
    name: str
    maps: list[int]


class DungeonsFile(Strict):
    format: int
    note: str
    entrances: list[DungeonEntrance]
    not_found: list[DungeonNotFound]


class FarmJoin(Strict):
    name: str
    at: Cell
    wps: list[str]


class FarmLeave(Strict):
    name: str
    dest: int
    side: str
    push: str
    wps: list[str]


class FarmVariant(Strict):
    axis: str
    bad_hops: list[list[str]]
    covered: int
    join: list[FarmJoin]
    leave: list[FarmLeave]
    loop: list[str]
    pct: float
    resume: float
    start: Cell
    steps: int
    trips: int


class Farm(Strict):
    id: int
    targets: int
    unreachable: int
    boss_map: bool
    boss: list[tuple[str, Rect]]
    variants: dict[str, FarmVariant] | None = None
    secs: float
    note: str | None = None


class FarmsFile(RootModel[dict[str, Farm]]):
    @model_validator(mode="after")
    def _keys_are_ids(self) -> FarmsFile:
        for key, farm in self.root.items():
            if key != str(farm.id):
                raise ValueError("farm key %r does not match id %d" % (key, farm.id))
        return self


class GameTextsFile(Strict):
    stamp: int
    texts: list[str]


class KnowledgeSources(Strict):
    surveyed_maps: list[int]
    packet_logs: bool
    language_pack: bool
    help_guide: bool


class NpcGood(Strict):
    item: str
    price: int
    currency: str
    they: str
    description: str | None = None


class KnowledgeNpc(Strict):
    map: int
    map_name: str
    name: str
    x: int
    y: int
    role: str
    kind: str
    description: str
    sources: list[str]
    menus_read: str | None = None
    goods: list[NpcGood] | None = None
    walks: list[float] | None = None


class ServiceNpc(Strict):
    name: str
    x: int
    y: int


class KnowledgeCity(Strict):
    city: str
    map: int
    map_name: str
    square: str
    square_cell: Cell
    town_rect: Rect
    services: dict[str, list[ServiceNpc]]


class ItemPrice(Strict):
    npc: str
    map: int
    they: str
    price: int
    currency: str


class KnowledgeItem(Strict):
    name: str
    category: str
    description: str | None = None
    effect: str | None = None
    prices: list[ItemPrice] | None = None
    price: int | None = Field(default=None, gt=0)      # the shops' list price in arnebia (no menu recorded)


class KnowledgeMap(Strict):
    map: int
    name: str
    levels: list[int]
    has_elite: bool
    has_boss: bool
    towns: list[str]
    walk_exits: int
    surveyed: bool
    drops: list[str] | None = None


class KnowledgeGuide(Strict):
    maps: list[str]
    drops: list[str]


class KnowledgeFile(Strict):
    format: int
    built: str
    sources: KnowledgeSources
    npcs: list[KnowledgeNpc]
    cities: list[KnowledgeCity]
    squares: dict[str, tuple[int, int, int]]
    items: list[KnowledgeItem]
    maps: list[KnowledgeMap]
    guide: KnowledgeGuide


MapKindName = Literal[
    "arena", "dungeon", "dungeon?", "event", "field", "fishing", "gang", "instance",
    "secret_room", "test", "transit", "wedding",
]


class MapKind(Strict):
    name: str
    kind: MapKindName
    why: list[str]
    exits: int
    monsters: bool
    boss: bool
    stage_barriers: int


class MapKindsFile(RootModel[dict[str, MapKind]]):
    pass


class SafeZonesFile(RootModel[dict[str, list[tuple[int, int, int, int, Literal["town", "exit_front", "exit", "other"], str]]]]):
    """data/safe_zones.json (built offline from the map table): every z=-3 row, by map."""

    @model_validator(mode="after")
    def rects_are_ordered(self) -> SafeZonesFile:
        for mid, rows in self.root.items():
            assert mid.isdigit(), "map id %r" % mid
            for x1, y1, x2, y2, _kind, _label in rows:
                assert 0 < x1 <= x2 and 0 < y1 <= y2, "rect %s on map %s" % ((x1, y1, x2, y2), mid)
        return self


class OneWayMap(Strict):
    walls: list[tuple[int, int, int, int, int]] = Field(min_length=1)
    blocked: list[tuple[int, int, int, int]]


class OneWayWallsFile(Strict):
    """data/one_way_walls.json (built offline from the game's map.gz): the walls of its layer 2."""
    about: str = Field(min_length=1)
    maps: dict[str, OneWayMap]

    @model_validator(mode="after")
    def rects_are_ordered_and_sided(self) -> OneWayWallsFile:
        for mid, one in self.maps.items():
            assert mid.isdigit(), "map id %r" % mid
            for x1, y1, x2, y2, sides in one.walls:
                assert 0 < x1 <= x2 and 0 < y1 <= y2 and 0 < sides <= 15, "wall %s on map %s" % ((x1, y1, x2, y2), mid)
            for x1, y1, x2, y2 in one.blocked:
                assert 0 < x1 <= x2 and 0 < y1 <= y2, "rect %s on map %s" % ((x1, y1, x2, y2), mid)
        return self


class Shard(Strict):
    price: int = Field(ge=0)
    makes: str


class ShardsFile(Strict):
    shards: dict[str, Shard]
    markets: dict[str, tuple[float, float]]


class ShopLacks(Strict):
    map: int = Field(ge=1)
    npc: str = Field(min_length=1)
    lacks: list[str] = Field(min_length=1)


class ShopListsFile(Strict):
    note: str
    read: str
    lists: dict[Literal["potions", "grocer"], dict[str, int]]
    # "except" is a Python keyword: the field takes it as its alias
    lacks: list[ShopLacks] = Field(alias="except")


class MerchantGear(Strict):
    type: int = Field(ge=1)
    merchant: Literal["weapon_merchant", "armor_merchant"]
    name: str = Field(min_length=1)
    price: int = Field(ge=1)
    level: int = Field(ge=1, le=100)
    weight: int = Field(ge=0)
    classes: list[Literal["warrior", "orc", "assassin", "hunter", "mage", "elf", "priest", "witcher"]] = Field(min_length=1)


class MerchantGearFile(Strict):
    about: str = Field(alias="_about")
    items: list[MerchantGear] = Field(min_length=1)


class CraftRecipe(Strict):
    id: int | None = Field(default=None, ge=1)
    type: int | None = Field(default=None, ge=1)
    level: Literal[30, 45, 60, 70, 80, 90, 100]
    class_: Literal["Warrior", "Orc", "Assassin", "Hunter", "Mage", "Elf", "Priest", "Sorcerer"] = Field(alias="class")
    piece: str = Field(min_length=1)
    quality: Literal["normal", "sophisticated", "perfect", "rare"]
    needs: dict[str, int] = Field(min_length=1)
    seen: bool
    weight: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def the_id_says_the_quality(self) -> CraftRecipe:
        codes = {"normal": 0, "sophisticated": 3, "perfect": 4, "rare": 5}
        assert all(n > 0 for n in self.needs.values()), "every material is needed at least once"
        if self.id is not None:
            assert self.id % 10 == codes[self.quality], "the id's last digit is the quality"
            assert self.type == self.id // 10, "the piece's type is the id over 10"
        assert self.id is not None or not self.seen, "a recipe read in game has its id"
        return self


class CraftGearFile(Strict):
    """data/craft_gear.json: the blacksmith's and Equipment Maker's recipes (engine/craftgear.py)."""
    about: str = Field(alias="_about")
    levels: dict[str, int]
    classes: list[str] = Field(min_length=8, max_length=8)
    qualities: dict[str, int]
    recipes: list[CraftRecipe] = Field(min_length=1)


class MarketRow(Strict):
    cat: Literal[-1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 100, 101, 102]
    name: str = Field(min_length=1)
    quality: str = ""
    lots: int = Field(ge=1)
    qty: int = Field(ge=1)
    cheapest: int = Field(ge=1)
    usual: int = Field(ge=1)
    opening: int = Field(default=0, ge=0)
    sellers: int | None = Field(default=None, ge=1)
    before: int | None = Field(default=None, ge=1)


class MarketListFile(Strict):
    made: str
    lots: int = Field(ge=1)
    sellers_counted: bool
    note: str = ""
    rows: list[MarketRow] = Field(min_length=1)


class GatheringPlace(Strict):
    skill: Literal["Fishing", "Mining", "Collect Herbs"]
    map: int
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    casts: int | None = Field(default=None, ge=1)   # players seen gathering there; none for a place a player showed
    shown: bool = False                              # a place a player showed (near a map's way in from a town)
    level: int | None = Field(default=None, ge=1)    # the area's level where the map data has none or another


class GatheringFile(Strict):
    format: Literal[1]
    source: str
    places: list[GatheringPlace]


class ShortLoop(Strict):
    covered: float | None
    from_: str | None = Field(default=None, alias="from")
    loop: list[str]
    steps: int
    stops: int | None = None


class ShortLoopsFile(RootModel[dict[str, ShortLoop]]):
    pass


class LevelStats(Strict):
    attack: int | None
    mana: int | None


class Skill(Strict):
    text: str
    range: float | None
    cd: float | None
    cast: float | None
    targets: int | None
    rage_gain: int | None
    rage_cost: int | None
    combo_cost: int | None
    mana: int | None
    mana_pct: int | None
    attack: int | None
    bonus_pct: int | None
    no_gcd: bool
    effects: list[str]
    role: str
    name: str
    order: int
    max_level: int
    by_level: dict[str, LevelStats] | None = None
    when: str | None = None


class Talent(Strict):
    name: str
    order: int
    text: str
    requires: str | None
    excludes: list[str]


class SkillsFile(Strict):
    classes: dict[str, list[Skill]]
    talents: dict[str, list[Talent]]


class TransportLands(Strict):
    map: int
    cell: Cell
    known: bool
    ports: dict[str, int]


class Transport(Strict):
    kind: str
    map: int
    npc: str
    at: Cell
    ride: int | None
    verified: bool | str
    cost: int | str
    note: str
    team: bool
    choose: list[str]
    stand: Cell
    comp: int
    ports: dict[str, int]
    dest: int
    lands: TransportLands
    choose_vip: list[str] | None = None
    level: int | None = None        # the character level the ride needs, where known


class TransportsFile(Strict):
    format: int
    transports: list[Transport]


class BossesFile(Strict):
    source: str
    bosses: dict[str, int]
    others: list[str] = []           # the other super monsters: bosses in a dungeon only
    deaths: dict[str, str] = {}      # each field boss's death line, the killer as {c}

    @model_validator(mode="after")
    def _deaths_are_the_bosses(self) -> BossesFile:
        if len(set(self.others)) != len(self.others) or set(self.others) & set(self.bosses):
            raise ValueError("a super monster listed twice")
        for name, line in self.deaths.items():
            if name not in self.bosses:
                raise ValueError("a death line for no boss: %s" % name)
            if "{c}" not in line:
                raise ValueError("a death line without its killer ({c}): %s" % name)
        return self


class IdName(Strict):
    name: str = Field(min_length=1)
    about: str | None = None


class IdSkill(Strict):
    name: str = Field(min_length=1)
    # every class data/skills.json knows
    class_: Literal["Warrior", "Orc", "Assassin", "Hunter", "Mage", "Elf", "Priest", "Witcher"] | None = Field(
        default=None, alias="class")


class IdsFile(Strict):
    """data/ids.json: the game's numbers (string keys of digits) with their English names."""
    format: Literal[1]
    about: str
    items: dict[str, IdName]
    monsters: dict[str, IdName]
    skills: dict[str, IdSkill]
    professions: dict[str, IdName]

    @field_validator("items", "monsters", "skills", "professions")
    @classmethod
    def numbers(cls, value: dict[str, Any]) -> dict[str, Any]:
        assert all(k.isdigit() and int(k) > 0 for k in value), "every key is a game number"
        return value


MODELS: dict[str, type[BaseModel]] = {
    "atlas.json": AtlasFile,
    "ids.json": IdsFile,
    "bosses.json": BossesFile,
    "craft_gear.json": CraftGearFile,
    "beasts.json": BeastsFile,
    "dungeons.json": DungeonsFile,
    "farms.json": FarmsFile,
    "game_texts.json": GameTextsFile,
    "gathering.json": GatheringFile,
    "knowledge.json": KnowledgeFile,
    "map_kinds.json": MapKindsFile,
    "safe_zones.json": SafeZonesFile,
    "one_way_walls.json": OneWayWallsFile,
    "shards.json": ShardsFile,
    "shop_lists.json": ShopListsFile,
    "merchant_gear.json": MerchantGearFile,
    "market_list.json": MarketListFile,
    "short_loops.json": ShortLoopsFile,
    "skills.json": SkillsFile,
    "transports.json": TransportsFile,
}


@lru_cache(maxsize=None)
def validated(name: str) -> BaseModel:
    with (DATA / name).open(encoding="utf-8") as f:
        raw = json.load(f)
    return MODELS[name].model_validate(raw)


def model(name: str) -> BaseModel:
    path = DATA / name
    if not path.exists():
        if name in OPTIONAL_DATA:
            pytest.skip("%s is built locally, not shipped" % name)
        pytest.fail("missing data file %s" % name)
    return validated(name)


@pytest.mark.parametrize("name", sorted(MODELS))
def test_data_file_matches_model(name: str) -> None:
    assert model(name) is not None


def test_every_data_json_has_a_model() -> None:
    found = {path.name for path in DATA.glob("*.json")}
    assert found <= set(MODELS), "no model for: %s" % sorted(found - set(MODELS))


def test_map_references_exist_in_the_atlas() -> None:
    atlas = model("atlas.json")
    assert isinstance(atlas, AtlasFile)
    ids = {atlas_map.id for atlas_map in atlas.maps.values()}

    exits = {atlas_map.id: [e.dest for e in atlas_map.exits if e.dest is not None]
             for atlas_map in atlas.maps.values()}
    assert not {dest for dests in exits.values() for dest in dests} - ids, "atlas exit destination missing"
    assert not {source for atlas_map in atlas.maps.values() for a in atlas_map.arrivals
                for source in a.sources} - ids, "atlas arrival source missing"
    for atlas_map in atlas.maps.values():
        for port in atlas_map.ports:
            if port.exit is not None:
                assert 0 <= port.exit < len(atlas_map.exits), "port exit index out of range"
                assert port.dest == atlas_map.exits[port.exit].dest, "port destination differs from its exit"
            if port.dest is not None:
                assert port.dest in ids, "port destination missing"
        for route in atlas_map.routes:
            assert 0 <= route.a < len(atlas_map.ports), "route start port out of range"
            assert 0 <= route.b < len(atlas_map.ports), "route end port out of range"

    farms = model("farms.json")
    assert isinstance(farms, FarmsFile)
    assert not {farm.id for farm in farms.root.values()} - ids, "farm map missing"

    kinds = model("map_kinds.json")
    assert isinstance(kinds, MapKindsFile)
    assert not {int(key) for key in kinds.root} - ids, "map kind map missing"

    shards = model("shards.json")
    assert isinstance(shards, ShardsFile)
    assert not {int(key) for key in shards.markets} - ids, "shard market map missing"

    transports = model("transports.json")
    assert isinstance(transports, TransportsFile)
    transport_maps = {t.map for t in transports.transports}
    transport_maps |= {t.dest for t in transports.transports}
    transport_maps |= {t.ride for t in transports.transports if t.ride is not None}
    transport_maps |= {t.lands.map for t in transports.transports}
    assert not transport_maps - ids, "transport map missing"

    dungeons = model("dungeons.json")
    assert isinstance(dungeons, DungeonsFile)
    dungeon_maps = {e.map for e in dungeons.entrances}
    dungeon_maps |= {m for e in dungeons.entrances for m in e.dungeon_maps}
    dungeon_maps |= {m for e in dungeons.not_found for m in e.maps}
    assert not dungeon_maps - ids, "dungeon map missing"

    knowledge = model("knowledge.json")
    assert isinstance(knowledge, KnowledgeFile)
    knowledge_maps = {m.map for m in knowledge.maps}
    knowledge_maps |= {n.map for n in knowledge.npcs}
    knowledge_maps |= {c.map for c in knowledge.cities}
    knowledge_maps |= {square[0] for square in knowledge.squares.values()}
    assert not knowledge_maps - ids, "knowledge map missing"


def test_models_reject_malformed_edits() -> None:
    with pytest.raises(ValidationError):
        ShardsFile.model_validate({"shards": {}, "markets": {}, "shard": {}})
    with pytest.raises(ValidationError):
        ShardsFile.model_validate({"shards": {"Ruby Shard": {"price": "free", "makes": ""}}, "markets": {}})


def test_every_class_has_its_ten_talents() -> None:
    # Two talent paths of five per class, as the game's talent list has them. The Warrior and the
    # Orc share three talent names (Defensive Stance, Sturdy Sentry, Defensive Barrier): each
    # class keeps its own, and each Defensive Stance excludes its own class's other stance.
    talents = json.loads((DATA / "skills.json").read_text(encoding="utf-8"))["talents"]
    classes = json.loads((DATA / "skills.json").read_text(encoding="utf-8"))["classes"]
    for cls in classes:
        assert len(talents[cls]) == 10, cls
    stance = {c: next(t for t in talents[c] if t["name"] == "Defensive Stance") for c in ("Warrior", "Orc")}
    assert stance["Warrior"]["excludes"] == ["Combat Stance"]
    assert stance["Orc"]["excludes"] == ["Rampage Stance"]
    orders = [t["order"] for rows in talents.values() for t in rows]
    assert len(orders) == len(set(orders))


def test_a_talent_that_requires_another_says_so() -> None:
    # "Require Aspect of the Wild" in the text is the talent's requires, in every class.
    talents = json.loads((DATA / "skills.json").read_text(encoding="utf-8"))["talents"]
    for rows in talents.values():
        names = {t["name"].lower(): t["name"] for t in rows}
        for t in rows:
            for low, name in names.items():
                if "require " + low in t["text"].lower():
                    assert t["requires"] == name, t["name"]
