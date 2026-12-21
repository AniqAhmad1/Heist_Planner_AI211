"""Guards and cameras.

Both see with a vision cone: a cell is seen when it is within range, inside
the field of view around the facing angle, and in line of sight. Angles are
in degrees on screen axes (0 = east, 90 = south, 180 = west, 270 = north).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from heist import config

Cell = tuple[int, int]


def angle_of(dx: int, dy: int) -> float:
    return math.degrees(math.atan2(dy, dx)) % 360


def angle_diff(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def vision_cone(museum, origin: Cell, facing: float, rng: int, half_fov: float) -> frozenset:
    """All floor cells seen from `origin` looking towards `facing` degrees.

    Cached per (map, origin, angle, range, fov) because guards repeat their
    patrols and the planners query the same cones many times.
    """
    cache = museum.cone_cache          # lives on the map, cleared on rebuild()
    key = (origin, round(facing) % 360, rng, half_fov)
    hit = cache.get(key)
    if hit is not None:
        return hit
    ox, oy = origin
    seen = set()
    if museum.passable(origin):
        seen.add(origin)
    for y in range(oy - rng, oy + rng + 1):
        for x in range(ox - rng, ox + rng + 1):
            c = (x, y)
            if c == origin or not museum.passable(c):
                continue
            dx, dy = x - ox, y - oy
            dist = math.hypot(dx, dy)
            if dist > rng + 0.25:
                continue
            # Cells right next to the observer are always noticed.
            if dist > 1.5 and angle_diff(angle_of(dx, dy), facing) > half_fov:
                continue
            if c in museum.shadows and dist > 1.5:
                continue
            if museum.line_of_sight(origin, c):
                seen.add(c)
    result = frozenset(seen)
    cache[key] = result
    return result


def expand_route(museum, waypoints: list[Cell]) -> list[Cell]:
    """Turn a closed list of waypoints into a cell-by-cell cyclic route."""
    from heist.search.bfs import bfs_path

    route: list[Cell] = []
    n = len(waypoints)
    if n == 1:
        return [waypoints[0]]
    for i in range(n):
        a, b = waypoints[i], waypoints[(i + 1) % n]
        seg = bfs_path(museum, a, b)
        if seg is None:
            raise ValueError(f"patrol waypoints {a} -> {b} are not connected")
        route.extend(seg[:-1])
    return route


def route_facings(route: list[Cell], default: float = 90.0) -> list[float]:
    """Facing angle at each route index: towards the next different cell."""
    n = len(route)
    facings = []
    for k in range(n):
        ang = None
        for j in range(1, n + 1):
            nxt = route[(k + j) % n]
            if nxt != route[k]:
                ang = angle_of(nxt[0] - route[k][0], nxt[1] - route[k][1])
                break
        facings.append(default if ang is None else ang)
    return facings


@dataclass
class Guard:
    gid: int
    route: list[Cell]
    offset: int = 0                      # starting index into the route
    pause_prob: float = 0.0              # chance per tick to pause (erratic guard)
    # runtime state (set by reset)
    pos: Cell = (0, 0)
    facing: float = 90.0
    index: int = 0
    state: str = "patrol"                # patrol | suspicious | returning
    memory: int = 0
    target: Cell | None = None
    return_path: list[Cell] = field(default_factory=list)

    def __post_init__(self):
        self.facings = route_facings(self.route)
        self.reset()

    def reset(self):
        self.index = self.offset % len(self.route)
        self.pos = self.route[self.index]
        self.facing = self.facings[self.index]
        self.state = "patrol"
        self.memory = 0
        self.target = None
        self.return_path = []

    @property
    def period(self) -> int:
        return len(self.route)

    def patrol_pos(self, t: int) -> Cell:
        """Where the guard would be at tick t if it never left its patrol."""
        return self.route[(self.offset + t) % len(self.route)]

    def patrol_facing(self, t: int) -> float:
        return self.facings[(self.offset + t) % len(self.route)]

    def cone(self, museum) -> frozenset:
        return vision_cone(museum, self.pos, self.facing,
                           config.GUARD_RANGE, config.GUARD_HALF_FOV)


@dataclass
class Camera:
    cid: int
    pos: Cell
    angle_a: float
    angle_b: float
    period: int          # real sweep period (ticks for a full back-and-forth)
    known_period: int | None = None   # what the thief's intel says
    rng: int = config.CAMERA_RANGE
    half_fov: float = config.CAMERA_HALF_FOV

    def __post_init__(self):
        if self.known_period is None:
            self.known_period = self.period

    @staticmethod
    def sweep_angle(a: float, b: float, period: int, t: int) -> float:
        """Triangle wave between angles a and b with the given period."""
        if period <= 1:
            return a
        phase = (t % period) / period
        frac = 2 * phase if phase < 0.5 else 2 * (1 - phase)
        # sweep through the smaller arc between a and b
        diff = ((b - a + 540) % 360) - 180
        return (a + diff * frac) % 360

    def angle_at(self, t: int, period: int | None = None) -> float:
        return self.sweep_angle(self.angle_a, self.angle_b,
                                self.period if period is None else period, t)

    def cone_at(self, museum, t: int, period: int | None = None) -> frozenset:
        ang = round(self.angle_at(t, period) / 4) * 4
        return vision_cone(museum, self.pos, ang, self.rng, self.half_fov)
