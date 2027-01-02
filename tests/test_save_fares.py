# pyright: reportPrivateUsage=false
# White-box tests of the travel graph's ride edges, on the real map data.
""""Pay a fare only when it saves a long walk": a ride that costs arnebia also weighs its fare in walking
steps. Free rides (VIP, cost 0) and unknown prices weigh nothing; a ride is never left out for it. Off by
default: the plans are then what they were."""

from __future__ import annotations

from typing import Any

import pytest

from unclefarmer import settings, travel
from unclefarmer.engine import tripplan

SHORT_GAIN = (1121, 1041)       # Holy Blood City to Giant Rock City: the airship saves a few hundred steps
LONG_GAIN = (1081, 1101)        # Tulip City to Moon City: it saves about a thousand
SQUARE = {1041: (200, 205), 1081: (338, 165), 1101: (200, 202), 1121: (62, 165)}


def fares_of(legs: travel.Plan) -> list[dict[str, Any]]:
    return [leg for leg in legs or [] if leg["do"] == "npc" and str(leg["cost"]) not in ("0", "unknown", "None")]


def costed(route: tuple[int, int], **kw: Any) -> tuple[travel.Plan, float | None]:
    return travel.plan(route[0], SQUARE[route[0]], route[1], items=False, with_cost=True, **kw)


def test_off_by_default_and_the_plans_are_as_before() -> None:
    assert settings.PROFILE_DEFAULTS["save_fares"] is False
    for route in (SHORT_GAIN, LONG_GAIN):
        here, goal = route
        assert travel.plan_for_profile({}, here, SQUARE[here], goal, with_cost=True) == costed(route)
        assert travel.plan_for_profile({"save_fares": False}, here, SQUARE[here], goal,
                                       with_cost=True) == costed(route)


def test_a_small_gain_is_walked_and_a_long_walk_still_takes_the_ride() -> None:
    # (asked without the weighing first: the cached plan must not answer for the other)
    for route in (SHORT_GAIN, LONG_GAIN):
        assert fares_of(costed(route)[0])
    assert not fares_of(costed(SHORT_GAIN, save_fares=True)[0])
    assert fares_of(costed(LONG_GAIN, save_fares=True)[0])
    plain = costed(LONG_GAIN)[1]
    weighed = costed(LONG_GAIN, save_fares=True)[1]
    assert plain is not None and weighed == plain + 600.0       # one airship of 1000 arnebia


def test_a_vip_rides_free_and_weighs_nothing() -> None:
    for route in (SHORT_GAIN, LONG_GAIN):
        assert costed(route, vip=True, save_fares=True) == costed(route, vip=True)


def test_only_rides_with_a_fare_weigh_and_none_is_left_out() -> None:
    plain = travel._transport_edges(set(), False, team=True)
    weighed = travel._transport_edges(set(), False, team=True, save_fares=True)
    assert set(plain) == set(weighed)
    rows = {t["id"]: t for t in travel.transports()}
    for node, edges in plain.items():
        assert [(to, leg) for _c, to, leg in weighed[node]] == [(to, leg) for _c, to, leg in edges]
        for (before, _to, leg), (after, _to2, _leg) in zip(edges, weighed[node], strict=True):
            price = 0 if leg is None else travel.fare(rows[leg["id"]]) or 0
            assert after - before == pytest.approx(0.6 * price)


def test_what_the_purse_cannot_pay_is_still_left_out() -> None:
    assert not fares_of(costed(LONG_GAIN, arnebia=10, save_fares=True)[0])


def test_walking_first_is_not_touched() -> None:
    p = {"prefer_walking": True}
    here, goal = LONG_GAIN
    assert travel.plan_for_profile({**p, "save_fares": True}, here, SQUARE[here], goal, with_cost=True) \
        == travel.plan_for_profile(p, here, SQUARE[here], goal, with_cost=True)


def test_the_window_shows_the_route_the_trip_takes() -> None:
    here, goal = SHORT_GAIN
    x, y = SQUARE[here]
    for p in ({}, {"save_fares": True}):
        got = tripplan.trip(p, here, {"x": x, "y": y}, goal, None, set(), tripplan.Reading)
        assert got.legs == travel.plan_for_profile(p, here, (x, y), goal)
        assert bool(fares_of(got.legs)) is not bool(p)
