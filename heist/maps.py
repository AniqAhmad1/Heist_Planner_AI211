"""Scenarios: the hand-built Grand Museum and a seeded random generator.

A scenario is a museum map plus guard patrols and cameras. Scenarios can be
saved to and loaded from JSON files in the `scenarios/` folder.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from heist.entities import Camera, Guard, expand_route
from heist.grid import MuseumMap, Room
from heist.search.bfs import bfs_distances, heist_reachable


@dataclass
class GuardSpec:
    waypoints: list
    offset: int = 0
    pause_prob: float = 0.0   # >0 makes the guard erratic (random pauses)


@dataclass
class CameraSpec:
    pos: tuple
    angle_a: float
    angle_b: float
    period: int
    known_period: int | None = None


@dataclass
class Scenario:
    name: str
    museum: MuseumMap
    guards: list[GuardSpec] = field(default_factory=list)
    cameras: list[CameraSpec] = field(default_factory=list)
    seed: int | None = None

    def build_guards(self) -> list[Guard]:
        return [Guard(i, expand_route(self.museum, [tuple(w) for w in g.waypoints]), g.offset,
                      pause_prob=g.pause_prob)
                for i, g in enumerate(self.guards)]

    def build_cameras(self) -> list[Camera]:
        return [Camera(i, tuple(c.pos), c.angle_a, c.angle_b, c.period, c.known_period)
                for i, c in enumerate(self.cameras)]

    def with_guard_count(self, n: int) -> "Scenario":
        return Scenario(self.name, self.museum, self.guards[:n], self.cameras, self.seed)

    # --------------------------------------------------------------- JSON io
    def to_dict(self) -> dict:
        m = self.museum
        return {
            "name": self.name, "seed": self.seed,
            "width": m.width, "height": m.height,
            "rooms": [[r.name, r.x0, r.y0, r.x1, r.y1, r.kind] for r in m.rooms],
            "doors": sorted(m.doors), "obstacles": sorted(m.obstacles),
            "restricted": sorted(m.restricted), "shadows": sorted(m.shadows),
            "exits": m.exits, "artifact": m.artifact, "start": m.start,
            "guards": [{"waypoints": g.waypoints, "offset": g.offset, "pause_prob": g.pause_prob}
                       for g in self.guards],
            "cameras": [{"pos": c.pos, "angle_a": c.angle_a, "angle_b": c.angle_b,
                         "period": c.period, "known_period": c.known_period}
                        for c in self.cameras],
        }

    @staticmethod
    def from_dict(d: dict) -> "Scenario":
        t = lambda seq: {tuple(c) for c in seq}  # noqa: E731
        m = MuseumMap(d["name"], d["width"], d["height"],
                      rooms=[Room(*r) for r in d["rooms"]],
                      doors=t(d["doors"]), obstacles=t(d["obstacles"]),
                      restricted=t(d["restricted"]), shadows=t(d["shadows"]),
                      exits=[tuple(e) for e in d["exits"]],
                      artifact=tuple(d["artifact"]), start=tuple(d["start"]))
        m.rebuild()
        return Scenario(d["name"], m,
                        [GuardSpec([tuple(w) for w in g["waypoints"]], g.get("offset", 0),
                                   g.get("pause_prob", 0.0))
                         for g in d["guards"]],
                        [CameraSpec(tuple(c["pos"]), c["angle_a"], c["angle_b"], c["period"],
                                    c.get("known_period")) for c in d["cameras"]],
                        d.get("seed"))

    def save(self, path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=1))

    @staticmethod
    def load(path) -> "Scenario":
        return Scenario.from_dict(json.loads(Path(path).read_text()))


# ======================================================================
# The Grand Museum (hand-built, modelled on the sample floor plan)
# ======================================================================
def grand_museum_map() -> MuseumMap:
    m = MuseumMap("GRAND_MUSEUM_VAULT", 25, 20)
    m.rooms = [
        Room("ENTRANCE", 1, 14, 3, 18, "entrance"),
        Room("WEST GALLERY", 5, 10, 10, 17, "gallery"),
        Room("NORTH WING", 2, 2, 7, 8, "room"),
        Room("ARCHIVE", 9, 1, 15, 4, "room"),
        Room("ROTUNDA", 12, 6, 17, 13, "rotunda"),
        Room("SOUTH HALL", 12, 15, 17, 18, "room"),
        Room("VAULT", 19, 8, 23, 13, "vault"),
        Room("HELIPAD", 19, 1, 23, 6, "helipad"),
        Room("SERVICE", 19, 15, 23, 18, "room"),
    ]
    m.doors = {(4, 16), (6, 9), (11, 12), (8, 3), (14, 5), (14, 14),
               (18, 10), (21, 7), (21, 14), (18, 17)}
    m.obstacles = {(7, 12), (9, 12), (7, 15), (9, 15),        # gallery cases
                   (13, 7), (16, 7), (13, 12), (16, 12),      # rotunda pillars
                   (20, 9), (22, 9), (20, 12), (22, 12),      # vault cases
                   (4, 5), (5, 5),                            # north wing statues
                   (11, 2), (13, 2)}                          # archive shelves
    m.restricted = {(14, 9), (15, 9), (14, 10), (15, 10)}    # rotunda laser grid
    m.shadows = {(5, 17), (10, 10), (12, 6), (17, 13), (23, 13), (19, 13),
                 (1, 14), (12, 18), (23, 15), (2, 8), (9, 4)}
    m.exits = [(0, 16), (21, 2)]
    m.artifact = (21, 10)
    m.start = (2, 17)
    m.rebuild()
    return m


def grand_museum(pattern: str = "A") -> Scenario:
    """The signature demo map with different patrol patterns.

    A and B are the two patterns of the signature demo. C is pattern A with
    an erratic vault guard that pauses at random, so its timing can't be
    predicted exactly and minimax is used when it gets close.
    """
    m = grand_museum_map()
    if pattern == "C":
        sc = grand_museum("A")
        sc.guards[2].pause_prob = 0.25
        sc.name = "GRAND_MUSEUM_VAULT (erratic guard)"
        sc.seed = 1
        return sc
    if pattern == "A":
        guards = [
            GuardSpec([(5, 10), (10, 10), (10, 17), (5, 17)], 0),      # gallery loop
            GuardSpec([(12, 6), (17, 6), (17, 13), (12, 13)], 4),      # rotunda loop
            GuardSpec([(19, 8), (23, 8), (23, 13), (19, 13)], 2),      # vault loop
            GuardSpec([(3, 4), (14, 3)], 0),                           # north patrol
        ]
        cams = [
            CameraSpec((4, 11), 0, 80, 12),
            CameraSpec((18, 3), 330, 60, 10),
            CameraSpec((18, 12), 160, 230, 14),
        ]
        name = "GRAND_MUSEUM_VAULT (patrol A)"
    else:
        guards = [
            GuardSpec([(5, 11), (10, 11)], 3),                         # gallery sweep
            GuardSpec([(14, 7), (14, 17)], 0),                         # rotunda <-> south
            GuardSpec([(21, 13), (21, 3)], 5),                         # vault <-> helipad
            GuardSpec([(12, 6), (12, 13), (17, 13), (17, 6)], 7),      # rotunda reversed
        ]
        cams = [
            CameraSpec((4, 11), 0, 80, 9, known_period=12),           # intel is wrong!
            CameraSpec((18, 3), 330, 60, 10),
            CameraSpec((18, 12), 160, 230, 14),
        ]
        name = "GRAND_MUSEUM_VAULT (patrol B)"
    return Scenario(name, m, guards, cams)


# ======================================================================
# Random museum generator (seeded, for the benchmarks)
# ======================================================================
ROOM_NAMES = ["GALLERY", "ARCHIVE", "ATRIUM", "SCULPTURE HALL", "ANNEX", "STUDIO",
              "LIBRARY", "CORRIDOR", "EAST WING", "WEST WING", "CRYPT", "LOUNGE"]


def random_museum(seed: int, n_guards: int = 3, n_cameras: int = 2,
                  width: int = 25, height: int = 20, require_solvable: bool = True) -> Scenario:
    """Generate a museum of rooms on a jittered 3x3 layout, joined by doors.

    With require_solvable, only museums where an all-knowing planner finds a
    completely risk-free route are kept, so every benchmark seed is fair.
    """
    rng = random.Random(seed)
    for _attempt in range(300):
        sc = _try_random(rng, seed, n_guards, n_cameras, width, height)
        if sc is not None and (not require_solvable or is_solvable(sc)):
            return sc
    raise RuntimeError(f"could not generate a museum for seed {seed}")


def _try_random(rng, seed, n_guards, n_cameras, W, H):
    m = MuseumMap(f"RANDOM_MUSEUM_{seed}", W, H)
    cols, rows = 3, 3
    xs = [1, 9, 17, W - 1]           # column boundaries (wall at each)
    ys = [1, 7, 13, H - 1]
    grid = {}
    names = ROOM_NAMES[:]
    rng.shuffle(names)
    for j in range(rows):
        for i in range(cols):
            x0 = xs[i] + rng.randint(0, 1)
            x1 = xs[i + 1] - 2 - rng.randint(0, 1)
            y0 = ys[j] + rng.randint(0, 1)
            y1 = ys[j + 1] - 2 - rng.randint(0, 1)
            if i == cols - 1:
                x1 = W - 2 - rng.randint(0, 1)
            if j == rows - 1:
                y1 = H - 2 - rng.randint(0, 1)
            grid[(i, j)] = Room(names.pop(), x0, y0, x1, y1, "room")
    # spanning tree over the 3x3 room grid + a few extra links
    cells = list(grid)
    visited = {cells[0]}
    edges = []
    while len(visited) < len(cells):
        a = rng.choice(sorted(visited))
        nbrs = [(a[0] + dx, a[1] + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
        nbrs = [n for n in nbrs if n in grid and n not in visited]
        if not nbrs:
            continue
        b = rng.choice(nbrs)
        visited.add(b)
        edges.append((a, b))
    all_links = [((i, j), (i + 1, j)) for i in range(cols - 1) for j in range(rows)] + \
                [((i, j), (i, j + 1)) for i in range(cols) for j in range(rows - 1)]
    for e in all_links:
        if e not in edges and (e[1], e[0]) not in edges and rng.random() < 0.35:
            edges.append(e)

    for a, b in edges:
        ra, rb = grid[a], grid[b]
        if a[1] == b[1]:  # horizontal neighbours
            left, right = (ra, rb) if ra.x0 < rb.x0 else (rb, ra)
            lo, hi = max(left.y0, right.y0), min(left.y1, right.y1)
            if lo > hi:
                return None
            y = rng.randint(lo, hi)
            for x in range(left.x1 + 1, right.x0):
                m.doors.add((x, y))
        else:
            top, bot = (ra, rb) if ra.y0 < rb.y0 else (rb, ra)
            lo, hi = max(top.x0, bot.x0), min(top.x1, bot.x1)
            if lo > hi:
                return None
            x = rng.randint(lo, hi)
            for y in range(top.y1 + 1, bot.y0):
                m.doors.add((x, y))
    m.rooms = list(grid.values())

    start_room = grid[(0, rng.randint(0, 2))]
    start_room.name, start_room.kind = "ENTRANCE", "entrance"
    vault_room = grid[(2, rng.randint(0, 2))]
    vault_room.name, vault_room.kind = "VAULT", "vault"
    # entrance exit on the west wall
    ey = rng.randint(start_room.y0, start_room.y1)
    for x in range(0, start_room.x0):
        m.doors.add((x, ey))
    m.exits = [(0, ey)]
    m.start = (start_room.x0, ey)
    # second exit (roof) in a room that is neither entrance nor vault
    others = [r for r in grid.values() if r is not start_room and r is not vault_room]
    roof = rng.choice(others)
    roof.name, roof.kind = "HELIPAD", "helipad"
    m.exits.append((int(roof.center[0]), int(roof.center[1])))
    m.artifact = (int(vault_room.center[0]), int(vault_room.center[1]))
    m.rebuild()

    # decor: a few obstacles and shadows inside rooms
    protected = {m.start, m.artifact, *m.exits}
    for r in grid.values():
        inner = [c for c in r.cells() if r.x0 < c[0] < r.x1 and r.y0 < c[1] < r.y1]
        rng.shuffle(inner)
        for c in inner[: rng.randint(0, 2)]:
            if c not in protected and all(abs(c[0] - p[0]) + abs(c[1] - p[1]) > 1 for p in protected):
                m.obstacles.add(c)
        corners = [(r.x0, r.y0), (r.x1, r.y0), (r.x0, r.y1), (r.x1, r.y1)]
        m.shadows.add(rng.choice(corners))
    m.rebuild()
    if not heist_reachable(m):
        return None
    # every room must still be connected
    d = bfs_distances(m, [m.start])
    if any(m.passable(c) and c not in d for r in m.rooms for c in r.cells()):
        return None

    # guards: loops around room perimeters, or back-and-forth between rooms
    guards = []
    rooms = [r for r in grid.values() if r is not start_room]
    rng.shuffle(rooms)
    for k in range(n_guards):
        r = rooms[k % len(rooms)]
        if rng.random() < 0.6:
            wps = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
            if rng.random() < 0.5:
                wps.reverse()
        else:
            r2 = rooms[(k + 1) % len(rooms)]
            wps = [(int(r.center[0]), int(r.center[1])), (int(r2.center[0]), int(r2.center[1]))]
        wps = [w for w in wps if m.passable(w)]
        if len(wps) < 2:
            continue
        guards.append(GuardSpec(wps, rng.randint(0, 20)))
    # cameras: on a wall cell next to a room, looking in
    cams = []
    for _ in range(n_cameras):
        r = rng.choice(list(grid.values()))
        side = rng.choice("NSEW")
        if side == "N":
            pos, base = (rng.randint(r.x0, r.x1), r.y0 - 1), 90
        elif side == "S":
            pos, base = (rng.randint(r.x0, r.x1), r.y1 + 1), 270
        elif side == "W":
            pos, base = (r.x0 - 1, rng.randint(r.y0, r.y1)), 0
        else:
            pos, base = (r.x1 + 1, rng.randint(r.y0, r.y1)), 180
        if m.passable(pos):
            continue
        cams.append(CameraSpec(pos, (base - 40) % 360, (base + 40) % 360, rng.randint(8, 16)))
    sc = Scenario(f"RANDOM_MUSEUM_{seed}", m, guards, cams, seed)
    # the thief must not start inside a guard's patrol
    try:
        gs = sc.build_guards()
    except ValueError:
        return None
    for g in gs:
        if m.start in g.route or any(abs(c[0] - m.start[0]) + abs(c[1] - m.start[1]) < 3 for c in g.route):
            return None
    for c in sc.build_cameras():
        if m.start in c.cone_at(m, 0):
            return None
    return sc


def is_solvable(scenario) -> bool:
    """True if a planner that knows every patrol finds a zero-risk heist."""
    from heist.predictor import PatrolPredictor
    from heist.search.astar import RiskModel, space_time_astar

    m = scenario.museum
    guards, cams = scenario.build_guards(), scenario.build_cameras()
    pred = PatrolPredictor(m, len(guards), cams)
    pred.give_full_intel(guards)
    risk = RiskModel(m, pred, cams, len(guards))
    res = space_time_astar(m, m.start, 0, False, risk, lam=1000.0)
    return res.found and res.risk == 0
