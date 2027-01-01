"""Keeping off a threat on the way somewhere: round a boss or a demonized elite, not past it.

A walk planned on the map alone takes the shortest way, which may run right past what the bot is
walking off from, and a boss's skills reach 15 yards or less. So such a walk is planned on the map
with a circle round each threat walled off (rings): first never closer to it than we stand now (nor
than the steps kept from it), else never within NEAR of it, else within CLOSE; our own cell never.
On the far side of a threat (past the line through it, square to ours: near_side) the circle is as
wide as its level however near we stand: going round it at the few steps we happen to be from it is
no way out. With no way round at all, the caller takes the map as it is: the best way there is.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Callable, Generator, Iterator, Mapping, Sequence
from typing import Any, TYPE_CHECKING

from ..atlaslib import cell_on

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt

    from ..atlaslib import Cell, MapModel

Threat = tuple[float, float, float]      # x, y, the steps kept from it
# (the map, our cell, the cell walked to) -> the map to plan the walk on (WalkingMixin.walk_to)
Planner = Callable[["MapModel", "Cell", "Cell"], "MapModel"]

NEAR = 16.0     # just past the farthest a boss's skills reach (15 yards)
CLOSE = 8.0     # half of that: when there is no way round so wide
LEVELS = (math.inf, NEAR, CLOSE)


@contextlib.contextmanager
def around(bot: object, plan: Planner, only: bool = False) -> Generator[None]:
    """The walks made meanwhile (a fight on the way included) are planned on the map plan gives. With
    no way on that map - someone stands in it - on the map as it is; with only, no way at all."""
    was = bot.__dict__.get("walk_keep_off")
    bot.__dict__["walk_keep_off"] = (plan, only)
    try:
        yield
    finally:
        bot.__dict__["walk_keep_off"] = was


def here_cell(m: MapModel, me: Mapping[str, Any]) -> Cell:
    """Our cell on m, as a walk is planned from it: the nearest walkable one when we stand on a wall."""
    c = cell_on(m, me["x"], me["y"])
    return c if m.ok(*c) else m.nearest_walkable(c[0], c[1], 4) or c


def radii(here: Cell, threats: Sequence[Threat], level: float) -> list[float]:
    """The circle's radius round each threat at this level. Never more than the steps kept from it,
    nor so wide that it takes the ground we stand on (one step short of how far it is from us), and
    at least the threat's own cell."""
    return [max(0.5, min(level, keep, math.hypot(x - here[0], y - here[1]) - 1.0)) for x, y, keep in threats]


def far_radii(here: Cell, threats: Sequence[Threat], level: float) -> list[float]:
    """The circle's radius round each threat on its far side: this level's steps, never more than the
    steps kept from it. A threat on top of us has no far side (near_side)."""
    return [r if math.hypot(x - here[0], y - here[1]) < 1.0 else max(r, min(level, keep))
            for (x, y, keep), r in zip(threats, radii(here, threats, level))]


def near_side(c: Sequence[float], at: Sequence[float], here: Sequence[float]) -> bool:
    """Is c on our side of what stands at `at`: not past the line through it square to the way to us?"""
    return (c[0] - at[0]) * (here[0] - at[0]) + (c[1] - at[1]) * (here[1] - at[1]) > 0


def walled(m: MapModel, here: Cell, circles: Sequence[tuple[float, float, float]],
           far: Sequence[tuple[float, float, float]] = ()) -> MapModel:
    """m with these circles (x, y, radius) as walls, and of the far ones only the half on the far side
    from us; our own cell left open."""
    cells = {c for x, y, r in circles for c in _disc(x, y, r)}
    cells.update(c for x, y, r in far for c in _disc(x, y, r) if not near_side(c, (x, y), here))
    cells.discard(here)
    return m.without(cells)


def _disc(x: float, y: float, r: float) -> Iterator[Cell]:
    for cy in range(math.ceil(y - r), math.floor(y + r) + 1):
        half = math.sqrt(max(0.0, r * r - (cy - y) ** 2))
        for cx in range(math.ceil(x - half), math.floor(x + half) + 1):
            yield cx, cy


def rings(m: MapModel, here: Cell, threats: Sequence[Threat],
          levels: Sequence[float] = LEVELS) -> Iterator[MapModel]:
    """m with a circle round each threat walled off, the widest circles first (at these levels). None
    without a threat."""
    if not threats:
        return
    seen: list[tuple[list[float], list[float]]] = []
    for level in levels:
        wide, far = radii(here, threats, level), far_radii(here, threats, level)
        if (wide, far) in seen:
            continue
        seen.append((wide, far))
        yield walled(m, here, [(x, y, r) for (x, y, _keep), r in zip(threats, wide)],
                     [(x, y, r) for (x, y, _keep), r in zip(threats, far)])


def reached(m: MapModel, field: npt.NDArray[np.int32], c: Cell) -> bool:
    """Is there a way to c, by the steps field from our cell (MapModel.steps_arr)?"""
    return bool(field[c[1] * m.W + c[0]] >= 0)
