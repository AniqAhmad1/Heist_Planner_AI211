"""Tick-based heist simulator.

One tick: the thief moves (N, S, E, W or WAIT), then every guard moves, then
detection is checked. The thief is detected if it stands in a guard's vision
cone or a camera's sweep, walks into a restricted zone (laser grid), or a
guard steps onto it. The heist succeeds when the thief has the artifact and
stands on an exit.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from heist import config
from heist.search.bfs import bfs_path

Cell = tuple[int, int]


def manhattan(a: Cell, b: Cell) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


@dataclass
class Frame:
    """Snapshot of one tick, used for the replay timeline."""
    t: int
    thief: Cell
    has_artifact: bool
    guards: list            # [(pos, facing, state)]
    camera_angles: list
    detected: bool
    escaped: bool
    mode: str = ""          # what the thief was doing (plan / minimax / wait ...)


class World:
    def __init__(self, scenario):
        self.scenario = scenario
        self.museum = scenario.museum
        self.guards = scenario.build_guards()
        self.cameras = scenario.build_cameras()
        self.reset()

    def reset(self):
        self.rng = random.Random(self.scenario.seed or 0)   # erratic guards only
        for g in self.guards:
            g.reset()
        self.t = 0
        self.thief = self.museum.start
        self.has_artifact = False
        self.detected = False
        self.detected_by = None
        self.escaped = False
        self.path = [self.thief]
        self.frames = [self._frame("start")]

    # -------------------------------------------------------------- queries
    @property
    def done(self) -> bool:
        return self.detected or self.escaped or self.t >= config.MAX_TICKS

    def guard_cones(self) -> set:
        seen = set()
        for g in self.guards:
            seen |= g.cone(self.museum)
        return seen

    def camera_cones(self, t: int | None = None) -> set:
        t = self.t if t is None else t
        seen = set()
        for c in self.cameras:
            seen |= c.cone_at(self.museum, t)
        return seen

    def visible_guards(self, from_cell: Cell | None = None):
        """Guards the thief can currently see (range + line of sight)."""
        p = self.thief if from_cell is None else from_cell
        out = []
        for g in self.guards:
            if (math.dist(p, g.pos) <= config.THIEF_SIGHT
                    and self.museum.line_of_sight(p, g.pos)):
                out.append(g)
        return out

    def visible_cameras(self):
        p = self.thief
        return [c for c in self.cameras
                if math.dist(p, c.pos) <= config.THIEF_SIGHT + 1
                and self.museum.line_of_sight(p, c.pos)]

    # ---------------------------------------------------------------- step
    def step(self, action: str, mode: str = "") -> None:
        if self.done:
            return
        old_thief = self.thief
        dx, dy = config.MOVES[action]
        nxt = (self.thief[0] + dx, self.thief[1] + dy)
        if self.museum.passable(nxt):
            self.thief = nxt
        if self.thief == self.museum.artifact:
            self.has_artifact = True

        old_guard_pos = [g.pos for g in self.guards]
        for g in self.guards:
            self._move_guard(g)
        self.t += 1

        # detection
        if self.thief in self.museum.restricted:
            self._detect("laser grid")
        for g, old in zip(self.guards, old_guard_pos):
            if g.pos == self.thief or (g.pos == old_thief and old == self.thief):
                self._detect(f"guard {g.gid} (contact)")
            elif self.thief in g.cone(self.museum):
                self._detect(f"guard {g.gid}")
        for c in self.cameras:
            if self.thief in c.cone_at(self.museum, self.t):
                self._detect(f"camera {c.cid}")

        if self.has_artifact and self.thief in self.museum.exits and not self.detected:
            self.escaped = True
        self.path.append(self.thief)
        self.frames.append(self._frame(mode))

    def _detect(self, who: str) -> None:
        if not self.detected:
            self.detected = True
            self.detected_by = who

    def _move_guard(self, g) -> None:
        m = self.museum
        # Suspicion: the thief is very close and in line of sight.
        if (manhattan(g.pos, self.thief) <= config.SUSPICION_RADIUS
                and m.line_of_sight(g.pos, self.thief)):
            g.state = "suspicious"
            g.target = self.thief
            g.memory = config.CHASE_MEMORY

        if g.state == "suspicious":
            path = bfs_path(m, g.pos, g.target) if g.target else None
            if path and len(path) > 1:
                nxt = path[1]
                g.facing = _facing(g.pos, nxt, g.facing)
                g.pos = nxt
            else:
                g.memory -= 1
            if g.pos == g.target:
                g.memory -= 1
            if g.memory <= 0:
                g.state = "returning"
                back = bfs_path(m, g.pos, g.route[g.index]) or [g.pos]
                g.return_path = back[1:]
            return

        if g.state == "returning":
            if g.return_path:
                nxt = g.return_path.pop(0)
                g.facing = _facing(g.pos, nxt, g.facing)
                g.pos = nxt
                return
            g.state = "patrol"

        if g.pause_prob and self.rng.random() < g.pause_prob:
            return                       # erratic guard stops for a moment
        g.index = (g.index + 1) % len(g.route)
        g.pos = g.route[g.index]
        g.facing = g.facings[g.index]

    def _frame(self, mode: str) -> Frame:
        return Frame(self.t, self.thief, self.has_artifact,
                     [(g.pos, g.facing, g.state) for g in self.guards],
                     [c.angle_at(self.t) for c in self.cameras],
                     self.detected, self.escaped, mode)


def _facing(a: Cell, b: Cell, default: float) -> float:
    from heist.entities import angle_of
    if a == b:
        return default
    return angle_of(b[0] - a[0], b[1] - a[1])
