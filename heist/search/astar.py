"""Risk-aware A* over space and time.

State:   (x, y, t, has_artifact)
Actions: N, S, E, W, WAIT  (every action takes one tick)
Cost:    g += 1 + lambda * risk(x', y', t+1)
Goal:    has_artifact and (x, y) is an exit

risk(cell, t) comes from a RiskModel: it is high inside a predicted guard
cone or camera sweep at time t, next to a predicted guard, inside the region
an out-of-sight guard could have reached, and very high in restricted zones.

Heuristic (before pickup): dist(cell, artifact) + dist(artifact, nearest exit)
Heuristic (after pickup):  dist(cell, nearest exit)
With "manhattan" distances or exact BFS "distance maps". Both are
admissible and consistent because every step costs at least 1 and both
distances are lower bounds on the number of steps left.
"""
from __future__ import annotations

import heapq
import itertools
import time
from dataclasses import dataclass, field

from heist import config
from heist.entities import vision_cone


@dataclass
class PlanResult:
    actions: list = field(default_factory=list)
    cells: list = field(default_factory=list)     # cell at t0, t0+1, ...
    cost: float = float("inf")
    risk: float = 0.0
    nodes: int = 0
    seconds: float = 0.0
    found: bool = False


class RiskModel:
    """Turns the thief's beliefs (predictor + camera intel) into risk(cell, t)."""

    def __init__(self, museum, predictor, cameras, n_guards: int):
        self.museum = museum
        self.predictor = predictor
        self.cameras = cameras
        self.n_guards = n_guards
        self._cache: dict[int, dict] = {}

    def at(self, t: int) -> dict:
        """{cell: risk} for tick t (only cells with non-zero risk)."""
        hit = self._cache.get(t)
        if hit is not None:
            return hit
        m = self.museum
        risk: dict = {}

        def add(cells, value):
            for c in cells:
                if risk.get(c, 0.0) < value:
                    risk[c] = value

        for gid in range(self.n_guards):
            pred = self.predictor.predict(gid, t)
            if pred is None:
                continue
            if pred.confident:
                add(vision_cone(m, pred.pos, pred.facing, config.GUARD_RANGE,
                                config.GUARD_HALF_FOV), config.RISK_CONE)
                # Cells close enough to make the guard suspicious. The simulator
                # checks this before the guard moves, so use its position at t-1 too.
                prev = self.predictor.predict(gid, t - 1)
                centres = {pred.pos}
                if prev is not None and prev.confident:
                    centres.add(prev.pos)
                for c in centres:
                    add(_near_cells(m, c), config.RISK_GUARD_ADJ)
            elif pred.band:
                # An off-schedule guard is somewhere on a stretch of its route.
                # Risk of a cell = RISK_CONE x (probability that the guard's cone
                # covers it): an expected-detection estimate.
                cover: dict = {}
                for (pos, f), w in pred.band:
                    seen = set(vision_cone(m, pos, f, config.GUARD_RANGE, config.GUARD_HALF_FOV))
                    seen.update(_near_cells(m, pos))
                    for c in seen:
                        cover[c] = cover.get(c, 0.0) + w
                for c, w in cover.items():
                    add([c], config.RISK_CONE * min(1.0, w))
            else:
                # an unknown guard could be anywhere it could have walked to
                add(pred.region, config.RISK_UNCERTAIN)
                if pred.extrapolated:
                    add(vision_cone(m, pred.pos, pred.facing, config.GUARD_RANGE,
                                    config.GUARD_HALF_FOV), config.RISK_GUESS)
                    add(_near_cells(m, pred.pos), config.RISK_GUESS)
        for cam in self.cameras:
            add(cam.cone_at(m, t, self.predictor.camera_period(cam.cid)), config.RISK_CONE)
        add(m.restricted, config.RISK_RESTRICTED)
        self._cache[t] = risk
        return risk

    def risk(self, cell, t) -> float:
        return self.at(t).get(cell, 0.0)


def _near_cells(m, centre):
    """Cells within SUSPICION_RADIUS of `centre` and in its line of sight."""
    cache = m.near_cache
    key = centre
    if key not in cache:
        x, y = centre
        r = config.SUSPICION_RADIUS
        cache[key] = [(x + dx, y + dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1)
                            if abs(dx) + abs(dy) <= r and m.passable((x + dx, y + dy))
                            and m.line_of_sight(centre, (x + dx, y + dy))]
    return cache[key]


def _manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def make_heuristic(museum, kind: str = "bfs"):
    art, exits = museum.artifact, museum.exits
    if kind == "manhattan":
        leg2 = min(_manhattan(art, e) for e in exits)

        def h(cell, has):
            if has:
                return min(_manhattan(cell, e) for e in exits)
            return _manhattan(cell, art) + leg2
        return h
    if kind == "zero":
        return lambda cell, has: 0
    d_art = museum.distance_map([art])
    d_exit = museum.distance_map(exits)
    leg2 = d_exit.get(art, 0)
    big = 10 ** 6

    def h(cell, has):
        if has:
            return d_exit.get(cell, big)
        return d_art.get(cell, big) + leg2
    return h


def space_time_astar(museum, start, t0: int, has_artifact: bool, risk_model,
                     lam: float = config.DEFAULT_LAMBDA, heuristic: str = "bfs",
                     horizon: int = config.PLAN_HORIZON, node_limit: int = 250_000
                     ) -> PlanResult:
    """Plan from (start, t0, has_artifact) to an exit holding the artifact."""
    clock = time.perf_counter()
    h = make_heuristic(museum, heuristic)
    exits = set(museum.exits)
    art = museum.artifact
    moves = list(config.MOVES.items())
    tie = itertools.count()

    s0 = (start, t0, has_artifact or start == art)
    g = {s0: 0.0}
    parent = {s0: (None, None)}
    frontier = [(h(start, s0[2]), next(tie), s0)]
    closed = set()
    nodes = 0
    goal = None
    while frontier:
        _f, _k, s = heapq.heappop(frontier)
        if s in closed:
            continue
        closed.add(s)
        nodes += 1
        cell, t, has = s
        if has and cell in exits:
            goal = s
            break
        if nodes >= node_limit or t - t0 >= horizon:
            continue
        nt = t + 1
        rmap = risk_model.at(nt)
        for name, (dx, dy) in moves:
            nc = (cell[0] + dx, cell[1] + dy)
            if not museum.passable(nc):
                continue
            nh = has or nc == art
            ns = (nc, nt, nh)
            if ns in closed:
                continue
            ng = g[s] + 1.0 + lam * rmap.get(nc, 0.0)
            if ng < g.get(ns, float("inf")):
                g[ns] = ng
                parent[ns] = (s, name)
                heapq.heappush(frontier, (ng + h(nc, nh), next(tie), ns))

    res = PlanResult(nodes=nodes, seconds=time.perf_counter() - clock)
    if goal is None:
        return res
    actions, cells = [], []
    s = goal
    while s is not None:
        cells.append(s[0])
        prev, act = parent[s]
        if act is not None:
            actions.append(act)
        s = prev
    res.actions = actions[::-1]
    res.cells = cells[::-1]
    res.cost = g[goal]
    res.risk = sum(risk_model.risk(c, t0 + i) for i, c in enumerate(res.cells) if i > 0)
    res.found = True
    return res
