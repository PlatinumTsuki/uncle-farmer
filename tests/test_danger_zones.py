# pyright: reportPrivateUsage=false
"""The danger zones (the swamp of Margit Rainforest, the volcanic cave's lava lake, the bonfire of
Black Forest): a character in one loses 45 % of its maximum HP per pulse, so the map model counts
them as walls and the bot plans no step in them.

The data tests tie dangerzones.ZONES to today's map table: when an update of the game moves a zone,
they fail first (and the bot, meeting a table that no longer matches, ignores the zone - tested too)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from unclefarmer import atlas, atlaslib, dangerzones
from unclefarmer.atlaslib import MapModel, _big_parts
from unclefarmer.dangerzones import Zone

SWAMP, LAVA, FIRE = 5281, 5242, 5881


@pytest.fixture(scope="module")
def models() -> dict[int, MapModel]:
    return {mid: MapModel(mid) for mid in (SWAMP, LAVA, FIRE)}


def test_the_swamp_is_closed(models: dict[int, MapModel]) -> None:
    m = models[SWAMP]
    assert m.zone.sum() == 1600
    ys, xs = np.nonzero(m.zone)
    assert (xs.min(), ys.min(), xs.max(), ys.max()) == (8, 192, 47, 231)
    assert not m.walk[m.zone].any()
    assert not m.walk[191:233, 7:49].any()                       # the margin of one cell too
    assert m.walk[190, 20] and m.walk[234, 20]                   # the mud beyond it is ground
    assert m.zone_ok and not m.zone_cut and m.has_zones


def test_the_bonfire_is_the_whole_box_and_a_margin(models: dict[int, MapModel]) -> None:
    m = models[FIRE]
    assert m.zone.sum() == 110
    ys, xs = np.nonzero(m.zone)
    assert (xs.min(), ys.min(), xs.max(), ys.max()) == (105, 286, 115, 295)
    assert not m.walk[285:297, 104:117].any()
    assert m.walk[284, 110] and m.walk[298, 110]
    assert m.zone_ok and not m.zone_cut


def test_the_lava_lake_is_as_it_was(models: dict[int, MapModel]) -> None:
    m = models[LAVA]
    assert m.hazard.sum() == 10942 and m.zone.sum() == 10942      # no margin: it is all bridges and islands
    assert (m.hazard == m.zone).all()
    assert not m.walk[m.hazard].any()
    assert m.zone_ok and not m.zone_cut


def test_each_zone_holds_the_cells_the_table_expects(models: dict[int, MapModel]) -> None:
    """The anchor: fails when the game's map table changes a zone (and the table is to be measured again)."""
    for z in dangerzones.ZONES:
        m = models[z.map]
        assert int(m.zone_kind.astype(bool).sum()) == z.expected_cells, z.name
        assert z.name not in m.zone_stale


def test_zone_kinds(models: dict[int, MapModel]) -> None:
    assert models[SWAMP].in_zone(20, 200) == dangerzones.POISON
    assert models[LAVA].in_zone(*np.argwhere(models[LAVA].zone)[0][::-1]) == dangerzones.FIRE
    assert models[FIRE].in_zone(110, 290) == dangerzones.FIRE


def test_in_zone_rounds_like_the_client(models: dict[int, MapModel]) -> None:
    m = models[SWAMP]
    assert m.in_zone(47.4, 200.0) == dangerzones.POISON          # still cell 47
    assert m.in_zone(47.6, 200.0) is None                        # cell 48
    assert m.in_zone(20.0, 231.4) == dangerzones.POISON
    assert m.in_zone(20.0, 231.6) is None
    assert m.in_zone(-5, -5) is None and m.in_zone(9999, 9999) is None


@pytest.mark.parametrize("mid", (SWAMP, LAVA, FIRE))
def test_closing_a_zone_cuts_nothing(mid: int) -> None:
    """One main part of ground before and after, and the same parts as the map with the zone open."""
    closed, opened = MapModel(mid), MapModel(mid, open_kinds={dangerzones.POISON, dangerzones.FIRE})
    assert opened.walk[opened.zone].all() and opened.has_zones      # open: the zone is ground again
    assert len(_big_parts(closed.walk, closed.W)) == len(_big_parts(opened.walk, opened.W)) == 1


def test_the_roads_between_the_ports_keep_out_of_the_zones(models: dict[int, MapModel]) -> None:
    for mid, pairs in ((SWAMP, [((35, 121), (395, 2)), ((35, 121), (7, 398))]),
                       (FIRE, [((224, 116), (20, 398))]),
                       (LAVA, [((80, 177), (80, 4))])):
        m = models[mid]
        for a, b in pairs:
            path = m.route(a, b)
            assert path, (mid, a, b)
            assert not any(m.zone[y, x] for x, y in path)


def test_the_roads_cost_about_what_they_did(models: dict[int, MapModel]) -> None:
    """Closing the swamp lengthens a road by a few steps at most (the plan's 0 to 2)."""
    for a, b, was in (((35, 121), (395, 2), 696), ((35, 121), (7, 398), None)):
        path = models[SWAMP].route(a, b)
        assert path
        if was:
            assert abs(len(path) - was) <= 12      # the table's count is in steps along its own road


def test_nothing_that_matters_stands_in_a_zone(models: dict[int, MapModel]) -> None:
    for z in dangerzones.ZONES:
        m = models[z.map]
        grown = atlaslib._grown(m.zone, z.margin)
        info = atlas.maps()[z.map]
        for e in m.exits:
            assert not m.zone[e["stand"][1], e["stand"][0]], (z.name, e["dest"])
            assert not grown[e["stand"][1], e["stand"][0]], (z.name, e["dest"])
        for a in info["arrivals"]:
            x, y = a["point"]
            assert not grown[y, x], (z.name, a)
        for t in m.towns:
            assert not grown[t["y1"]:t["y2"] + 1, t["x1"]:t["x2"] + 1].any()
        for mk in m.markers:
            if mk["x1"] == mk["x2"] and mk["y1"] == mk["y2"]:
                assert not grown[mk["y1"], mk["x1"]], (z.name, mk["label"])


@pytest.mark.parametrize("mid", (SWAMP, FIRE))
def test_no_elite_or_boss_zone_is_cut_by_a_zone(mid: int) -> None:
    m = MapModel(mid)
    for zone in atlas.zones(mid, ("elite", "boss")):
        x1, y1, x2, y2 = zone["rect"]
        inside = np.zeros(m.zone.shape, dtype=bool)
        inside[y1:y2 + 1, x1:x2 + 1] = True
        assert not (inside & atlaslib._grown(m.zone, 1)).any(), (mid, zone["rect"])


def test_maps_outside_the_table_are_untouched() -> None:
    m = MapModel(1041)                                            # central plains
    assert not m.has_zones and not m.hazard.any() and m.zone_ok
    for mid in (1790, 1793):                                      # lava kept walkable where closing it would cut the map
        m = MapModel(mid)
        assert m.hazard.any() and m.walk[m.hazard].all() and not m.has_zones
    m = MapModel(5243)                                            # a "lava lake" label too, but solid ground
    assert not m.has_zones and not m.walk[m.hazard].any()


def test_the_margin_is_zero_for_lava_and_one_for_the_rest() -> None:
    assert {z.map: z.margin for z in dangerzones.ZONES} == {SWAMP: 1, LAVA: 0, FIRE: 1}
    assert [z.map for z in dangerzones.for_map("5281")] == [SWAMP] and dangerzones.for_map(1041) == ()


def test_atlas_model_keeps_its_signature() -> None:
    assert atlas.model(SWAMP).zone.sum() == 1600 and atlas.model(str(SWAMP)) is atlas.model(SWAMP)


# --- small invented maps ---------------------------------------------------------------------

HEADER = "map_id,map_name,type_id,type_en,type_zh,blocks,x1,y1,x2,y2,label,z\n"
FIELD = "9001,Tiny,105,land,x,no,1,1,30,30,field,0.0\n"
POND = "9001,Tiny,115,swamp,x,no,10,10,14,14,%s,0.0\n"


def _tiny(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str, zone: Zone) -> None:
    """A map of our own (the geometry file of a test) and a table with only this zone."""
    (tmp_path / "map_geometry.csv").write_bytes((HEADER + body).encode("utf-8"))
    monkeypatch.setattr(atlaslib, "GEOMETRY", tmp_path / "map_geometry.csv")
    for attr in ("_index", "_names", "header"):         # (put back as they were when the test ends)
        monkeypatch.setattr(atlaslib._Geometry, attr, getattr(atlaslib._Geometry, attr))
    monkeypatch.setattr(atlaslib._Geometry, "_index", None)
    atlaslib.rows_for.cache_clear()
    monkeypatch.setattr(dangerzones, "ZONES", (zone,))


@pytest.fixture(autouse=True)
def _forget_tiny_maps() -> Iterator[None]:
    yield
    atlaslib.rows_for.cache_clear()


def test_a_zone_grows_by_its_margin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(9001, "Pond", dangerzones.POISON, "pond", None, 2, None, 25, "test")
    _tiny(tmp_path, monkeypatch, FIELD + POND % "Pond", zone)      # (upper case in the table: still found)
    m = MapModel(9001)
    assert m.zone.sum() == 25 and m.zone_ok
    assert not m.walk[8:17, 8:17].any()                            # two cells all round, corners included
    assert m.walk[7, 12] and m.walk[17, 12] and m.walk[12, 7] and m.walk[12, 17] and m.walk[7, 7]
    assert m.hazard.sum() == 81
    assert m.in_zone(12, 12) == dangerzones.POISON and m.in_zone(9, 9) is None


def test_a_rectangle_zone_needs_no_label(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(9001, "Box", dangerzones.FIRE, None, (10, 10, 14, 14), 0, None, 25, "test")
    _tiny(tmp_path, monkeypatch, FIELD + POND % "anything", zone)
    m = MapModel(9001)
    assert m.zone.sum() == 25 and not m.walk[10:15, 10:15].any() and m.walk[9, 9] and m.walk[15, 15]
    assert m.in_zone(10, 10) == dangerzones.FIRE


def test_a_zone_the_map_table_no_longer_matches_is_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(9001, "Pond", dangerzones.POISON, "pond", None, 1, None, 99, "test")
    _tiny(tmp_path, monkeypatch, FIELD + POND % "pond", zone)
    m = MapModel(9001)
    assert not m.zone_ok and m.zone_stale == ("Pond",)
    assert m.walk[10:15, 10:15].all() and not m.has_zones and not m.hazard.any()      # the old behaviour


def test_a_stale_lava_zone_falls_back_to_the_old_rule(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(9001, "lava lake", dangerzones.FIRE, "lava lake", None, 0, None, 99, "test")
    _tiny(tmp_path, monkeypatch, FIELD + POND % "lava lake", zone)
    m = MapModel(9001)
    assert not m.zone_ok and not m.has_zones
    assert not m.walk[10:15, 10:15].any() and m.hazard.sum() == 25    # kept off as before the table existed


def test_a_zone_that_would_cut_the_map_is_left_walkable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(9001, "Pond", dangerzones.POISON, "pond", None, 1, None, 25, "test")
    # a north field and a south field, joined only through the pond
    body = ("9001,Tiny,105,land,x,no,1,1,30,9,field,0.0\n9001,Tiny,105,land,x,no,1,15,30,30,field,0.0\n"
            "9001,Tiny,115,swamp,x,no,10,10,14,14,pond,0.0\n9001,Tiny,115,swamp,x,no,10,9,14,9,pond2,0.0\n"
            "9001,Tiny,115,swamp,x,no,10,15,14,15,pond2,0.0\n")
    _tiny(tmp_path, monkeypatch, body, zone)
    m = MapModel(9001)
    assert m.zone_cut and m.walk[10:15, 10:15].all() and m.hazard[10:15, 10:15].all()
    assert m.has_zones and m.in_zone(12, 12) == dangerzones.POISON     # the exact shape is known anyway


def test_an_open_kind_stays_walkable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(9001, "Pond", dangerzones.POISON, "pond", None, 1, None, 25, "test")
    _tiny(tmp_path, monkeypatch, FIELD + POND % "pond", zone)
    m = MapModel(9001, open_kinds={dangerzones.POISON})
    assert m.walk[10:15, 10:15].all() and m.in_zone(12, 12) == dangerzones.POISON and not m.hazard.any()
    other = MapModel(9001, open_kinds={dangerzones.FIRE})
    assert not other.walk[10:15, 10:15].any()


# --- what the bot says --------------------------------------------------------------------

class Talker:
    def __init__(self) -> None:
        self.said: list[tuple[str, bool]] = []
        self.told_stale_zones: set[tuple[int, str]] = set()

    def log(self, line: str, speak: bool = False) -> None:
        self.said.append((line, speak))


def test_a_stale_zone_is_said_once_a_run_and_a_good_one_never(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine.botparts.farming import _tell_stale_zones
    bot = Talker()
    for mid in (SWAMP, LAVA, FIRE, 1041):
        _tell_stale_zones(bot, mid)
    assert bot.said == []                                          # the table matches today's map
    monkeypatch.setattr(dangerzones, "ZONES", (Zone(SWAMP, "Poison Swamp", dangerzones.POISON, "poison swamp", None, 1,
                                                  None, 1500, "test"),))
    monkeypatch.setattr(atlas, "_models", {})
    for _ in range(3):
        _tell_stale_zones(bot, SWAMP)
    assert len(bot.said) == 1 and bot.said[0][1] is True and "Poison Swamp data" in bot.said[0][0]
    assert "Margit" in bot.said[0][0]                              # the zone and the map are named
    again = Talker()                                               # a new run says it again
    _tell_stale_zones(again, SWAMP)
    assert len(again.said) == 1


def test_a_map_without_geometry_says_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    from unclefarmer.engine.botparts.farming import _tell_stale_zones
    monkeypatch.setattr(dangerzones, "ZONES", (Zone(999999, "Nowhere", dangerzones.FIRE, "x", None, 0, None, 1, "test"),))
    bot = Talker()
    _tell_stale_zones(bot, 999999)
    assert bot.said == []


# --- a small difference, the cut zone, the ready loops ---------------------------------------

def test_a_cell_more_or_less_does_not_drop_the_protection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(9001, "Pond", dangerzones.POISON, "pond", None, 1, None, 26, "test")     # 25 found, 26 measured
    _tiny(tmp_path, monkeypatch, FIELD + POND % "pond", zone)
    m = MapModel(9001)
    assert m.zone_ok and m.has_zones and not m.walk[10:15, 10:15].any()


def test_a_zone_that_vanished_is_stale(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(9001, "Pond", dangerzones.POISON, "pond", None, 1, None, 25, "test")
    _tiny(tmp_path, monkeypatch, FIELD, zone)                     # the label is gone
    assert MapModel(9001).zone_stale == ("Pond",)


def test_a_cut_zone_still_counts_as_a_hazard_for_walk_dist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zone = Zone(9001, "Pond", dangerzones.POISON, "pond", None, 1, None, 25, "test")
    body = ("9001,Tiny,105,land,x,no,1,1,30,9,field,0.0\n9001,Tiny,105,land,x,no,1,15,30,30,field,0.0\n"
            "9001,Tiny,115,swamp,x,no,10,10,14,14,pond,0.0\n9001,Tiny,115,swamp,x,no,10,9,14,9,pond2,0.0\n"
            "9001,Tiny,115,swamp,x,no,10,15,14,15,pond2,0.0\n")
    _tiny(tmp_path, monkeypatch, body, zone)
    m = MapModel(9001)
    assert m.zone_cut and m.hazard[10:15, 10:15].all() and m.walk[10:15, 10:15].all()


@pytest.mark.parametrize("mid,variant", [(5242, "full"), (5242, "quick"), (5281, "full"), (5281, "quick"),
                                         (5881, "full")])
def test_a_ready_loop_is_put_on_the_open_ground(mid: int, variant: str) -> None:
    from unclefarmer.engine.botparts.farming import ground_loop
    loop = atlas.patrol_loop(mid, variant)
    assert loop
    m = atlas.model(mid)
    fixed = ground_loop(mid, loop)
    assert fixed and all(m.ok(*c) for c in fixed)
    assert all(a != b for a, b in zip(fixed, fixed[1:] + fixed[:1])) and len(fixed) <= len(loop)
