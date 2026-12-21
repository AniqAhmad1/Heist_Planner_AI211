"""Museum map: a grid of walls and floor cells, plus rooms, doors and zones.

Coordinates are (x, y) with x to the right and y downwards, matching the
screen. A map is built from rectangular rooms joined by doors, which makes
it easy to draw as a blueprint and easy to generate randomly.
"""
from __future__ import annotations

from dataclasses import dataclass, field

Cell = tuple[int, int]


@dataclass
class Room:
    name: str
    x0: int
    y0: int
    x1: int  # inclusive
    y1: int  # inclusive
    kind: str = "room"  # room | rotunda | vault | helipad | entrance | gallery

    def cells(self):
        for y in range(self.y0, self.y1 + 1):
            for x in range(self.x0, self.x1 + 1):
                yield (x, y)

    def contains(self, c: Cell) -> bool:
        return self.x0 <= c[0] <= self.x1 and self.y0 <= c[1] <= self.y1

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)


@dataclass
class MuseumMap:
    name: str
    width: int
    height: int
    rooms: list[Room] = field(default_factory=list)
    doors: set[Cell] = field(default_factory=set)
    obstacles: set[Cell] = field(default_factory=set)   # display cases, pillars
    restricted: set[Cell] = field(default_factory=set)  # laser grids
    shadows: set[Cell] = field(default_factory=set)     # dark alcoves
    exits: list[Cell] = field(default_factory=list)
    artifact: Cell = (0, 0)
    start: Cell = (0, 0)
    floor: set[Cell] = field(default_factory=set)

    # ------------------------------------------------------------------ build
    def rebuild(self) -> None:
        """Recompute the set of walkable cells from rooms, doors and obstacles."""
        floor: set[Cell] = set()
        for r in self.rooms:
            floor.update(r.cells())
        floor.update(self.doors)
        floor.update(self.exits)
        floor.difference_update(self.obstacles)
        self.floor = floor
        self._dist_cache: dict[tuple, dict[Cell, int]] = {}
        self.cone_cache: dict = {}
        self.near_cache: dict = {}

    # ---------------------------------------------------------------- queries
    def in_bounds(self, c: Cell) -> bool:
        return 0 <= c[0] < self.width and 0 <= c[1] < self.height

    def passable(self, c: Cell) -> bool:
        return c in self.floor

    def opaque(self, c: Cell) -> bool:
        """Walls block sight; display cases and pillars block sight too."""
        return c not in self.floor

    def neighbors(self, c: Cell):
        x, y = c
        for n in ((x, y - 1), (x, y + 1), (x + 1, y), (x - 1, y)):
            if n in self.floor:
                yield n

    def room_of(self, c: Cell) -> Room | None:
        for r in self.rooms:
            if r.contains(c):
                return r
        return None

    def line_of_sight(self, a: Cell, b: Cell) -> bool:
        """True if no opaque cell lies strictly between a and b (Bresenham)."""
        x0, y0 = a
        x1, y1 = b
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x1 > x0 else -1
        sy = 1 if y1 > y0 else -1
        err = dx - dy
        x, y = x0, y0
        while (x, y) != (x1, y1):
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy
            if (x, y) != (x1, y1) and self.opaque((x, y)):
                return False
        return True

    # ------------------------------------------------------------------ BFS
    def distance_map(self, sources) -> dict[Cell, int]:
        """BFS distances from the nearest of `sources` to every reachable cell.

        Cached, because the planners ask for the same maps (to the artifact,
        to the exits) many times.
        """
        from heist.search.bfs import bfs_distances

        key = tuple(sorted(sources))
        if key not in self._dist_cache:
            self._dist_cache[key] = bfs_distances(self, list(sources))
        return self._dist_cache[key]

    def to_ascii(self) -> str:
        rows = []
        for y in range(self.height):
            row = []
            for x in range(self.width):
                c = (x, y)
                if c == self.start:
                    row.append("T")
                elif c == self.artifact:
                    row.append("A")
                elif c in self.exits:
                    row.append("X")
                elif c in self.restricted:
                    row.append("R")
                elif c in self.shadows:
                    row.append("s")
                elif c in self.floor:
                    row.append(".")
                else:
                    row.append("#")
            rows.append("".join(row))
        return "\n".join(rows)
