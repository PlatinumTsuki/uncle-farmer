# pyright: reportPrivateUsage=false
"""The ready patrol loops walk on ground the map model lets us walk.

The model keeps off lava and the like (the cells it takes out of the walkable ground when the rest
stays whole). A loop built before that has waypoints in it: walk_to moves each to the nearest
walkable cell, so the lap is longer than the one that was worked out. Maps with such ground are
looked at here - loading every map's model would take minutes."""

from __future__ import annotations

import pytest

from unclefarmer import atlas, shortloop

HAZARD_MAPS = (1745, 2003, 4691, 5242, 5281, 5881)

# Loops still holding closed waypoints in farms.json (built before the zones; farming.ground_loop moves them
# onto open ground when a farm starts). The test says so when one is built again: take it off this list.
WAITING = {(5242, "full"), (5242, "quick"), (5281, "full"), (5281, "quick"), (5881, "full")}


@pytest.mark.parametrize("mid", HAZARD_MAPS)
@pytest.mark.parametrize("variant", ["full", "quick", "short"])
def test_a_ready_loop_has_no_waypoint_on_ground_the_model_keeps_off(mid: int, variant: str) -> None:
    loop = atlas.patrol_loop(mid, variant)
    if loop is None:
        pytest.skip("no %s loop for map %d" % (variant, mid))
    m = atlas.model(mid)
    off = [c for c in loop if not m.ok(*c) or m.portal[c[1], c[0]]]
    assert bool(off) == ((mid, variant) in WAITING), "%s loop of %d: %d of %d waypoints off the ground" % (
        variant, mid, len(off), len(loop))


def test_the_short_loop_of_the_volcanic_cave_keeps_the_map_within_chasing_distance() -> None:
    mid = 5242
    m = atlas.model(mid)
    _start, _walkable, cells = shortloop.ground(m, mid, atlas.farms()[mid]["variants"])
    loop = atlas.patrol_loop(mid, "short")
    assert loop is not None
    laps = shortloop._Laps(m, cells)
    path: list[tuple[int, int]] = []
    for a, b in zip(loop, loop[1:] + loop[:1]):
        leg = m.gated_route(a, b)
        assert leg, "no way from %s to %s" % (a, b)
        path += leg[1:] if path else leg
    assert laps.covered(path) >= shortloop.COVER
