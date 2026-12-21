"""The thieves.

BFSThief      naive baseline: shortest path start -> artifact -> exit, ignores guards.
GreedyThief   baseline: shortest path that avoids only the cones it can see right now.
HeistAIThief  the proposed agent: patrol prediction + space-time A* + replanning,
              and minimax with alpha-beta pruning when a guard gets close.
ManualThief   a human plays with the keyboard.

Every agent has decide(world) -> action and keeps the same statistics, so the
experiments can compare them directly.
"""
from __future__ import annotations

import time

from heist import config
from heist.entities import angle_diff
from heist.predictor import PatrolPredictor
from heist.search.astar import RiskModel, space_time_astar
from heist.search.bfs import bfs_path
from heist.search.minimax import LOSS, Encounter, EncounterState
from heist.world import manhattan

DIRS = {(0, -1): "N", (0, 1): "S", (1, 0): "E", (-1, 0): "W", (0, 0): "WAIT"}


def cells_to_actions(cells):
    return [DIRS[(b[0] - a[0], b[1] - a[1])] for a, b in zip(cells, cells[1:])]


class Agent:
    name = "agent"

    def __init__(self):
        self.nodes = 0
        self.replans = 0
        self.think_time = 0.0
        self.mode = ""
        self.planned_cells: list = []   # for drawing the current plan
        self.planned_t0 = 0

    def reset(self, world):
        pass

    def decide(self, world) -> str:
        raise NotImplementedError

    def stats(self) -> dict:
        return {"nodes": self.nodes, "replans": self.replans,
                "think_time": self.think_time, "prediction_accuracy": None}


# ----------------------------------------------------------------------
class BFSThief(Agent):
    name = "BFS"

    def reset(self, world):
        clock = time.perf_counter()
        m = world.museum
        st = {}
        p1 = bfs_path(m, m.start, m.artifact, stats=st)
        d_art = m.distance_map([m.artifact])
        best_exit = min(m.exits, key=lambda e: d_art.get(e, 10 ** 6))
        p2 = bfs_path(m, m.artifact, best_exit, stats=st)
        self.planned_cells = p1 + p2[1:]
        self.actions = cells_to_actions(self.planned_cells)
        self.nodes = st.get("nodes", 0)
        self.think_time = time.perf_counter() - clock
        self.mode = "follow BFS path"

    def decide(self, world):
        return self.actions.pop(0) if self.actions else "WAIT"


# ----------------------------------------------------------------------
class GreedyThief(Agent):
    """Avoids only what it can see at this very tick; never predicts."""
    name = "Greedy"

    def decide(self, world):
        clock = time.perf_counter()
        m = world.museum
        blocked = set(m.restricted)
        for g in world.visible_guards():
            blocked |= g.cone(m)
            x, y = g.pos
            blocked |= {(x, y), (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)}
        for c in world.visible_cameras():
            blocked |= c.cone_at(m, world.t)
        goals = m.exits if world.has_artifact else [m.artifact]
        st = {}
        best = None
        for gcell in goals:
            p = bfs_path(m, world.thief, gcell, blocked=frozenset(blocked), stats=st)
            if p and (best is None or len(p) < len(best)):
                best = p
        self.nodes += st.get("nodes", 0)
        self.replans += 1
        self.think_time += time.perf_counter() - clock
        if not best or len(best) < 2:
            self.mode = "hide (no safe path)"
            self.planned_cells = [world.thief]
            return "WAIT"
        self.mode = "greedy step"
        self.planned_cells = best
        self.planned_t0 = world.t
        return cells_to_actions(best[:2])[0]


# ----------------------------------------------------------------------
class HeistAIThief(Agent):
    name = "HEIST-AI"

    def __init__(self, lam: float = config.DEFAULT_LAMBDA, heuristic: str = "bfs",
                 full_intel: bool = False, casing: int = 0, depth: int = 6,
                 minimax_method: str = "alphabeta_ordered", use_minimax: bool = True):
        super().__init__()
        self.lam = lam
        self.heuristic = heuristic
        self.full_intel = full_intel
        self.casing = casing
        self.depth = depth
        self.minimax_method = minimax_method
        self.use_minimax = use_minimax
        self.minimax_nodes = 0
        self.encounters = 0
        self.log: list[str] = []

    def reset(self, world):
        self.predictor = PatrolPredictor(world.museum, len(world.guards), world.cameras)
        if self.full_intel:
            self.predictor.give_full_intel(world.guards)
        else:
            self.predictor.case_the_joint(world.guards, self.casing,
                                          world.scenario.seed or 0)
        self.plan: list = []
        self.plan_cells: list = []
        self.plan_version = -1
        self.plan_t0 = 0
        self.need_replan = True
        self.since_replan = 0

    # -------------------------------------------------------- perception
    def observe(self, world) -> None:
        surprised = False
        for g in world.visible_guards():
            if self.predictor.observe_guard(g.gid, world.t, g.pos, g.facing):
                surprised = True
        for c in world.visible_cameras():
            if self.predictor.observe_camera(c.cid, world.t, c.angle_at(world.t)):
                surprised = True
                self.log.append(f"t{world.t}: camera {c.cid} period is "
                                f"{self.predictor.camera_period(c.cid)}, not {c.known_period}")
        if surprised:
            self.need_replan = True

    # ---------------------------------------------------------- planning
    def replan(self, world) -> None:
        risk = RiskModel(world.museum, self.predictor, world.cameras, len(world.guards))
        res = space_time_astar(world.museum, world.thief, world.t, world.has_artifact, risk,
                               lam=self.lam, heuristic=self.heuristic)
        self.nodes += res.nodes
        self.think_time += res.seconds
        self.replans += 1
        self.need_replan = False
        self.since_replan = 0
        if res.found:
            self.plan = res.actions
            self.plan_cells = res.cells
        else:
            self.plan = ["WAIT"]
            self.plan_cells = [world.thief, world.thief]
        self.plan_t0 = world.t
        self.planned_cells = self.plan_cells
        self.planned_t0 = world.t
        self.last_risk = risk

    def nearest_threat(self, world):
        """A visible guard close enough that the patrol model can't be trusted.

        That is a guard within ENCOUNTER_RADIUS that is off its patrol
        (suspicious / returning), an erratic guard that is off schedule, or
        one we have no model of at all.
        """
        best = None
        for g in world.visible_guards():
            d = manhattan(g.pos, world.thief)
            if d > config.ENCOUNTER_RADIUS:
                continue
            p = self.predictor.predict(g.gid, world.t + 1)
            # A patrolling guard is handled by the (probabilistic) A* plan. A guard
            # that has reacted to the thief, or one we know nothing about, is not.
            reliable = g.state == "patrol" and p is not None and (p.confident or not p.band)
            if not reliable and (best is None or d < best[0]):
                best = (d, g)
        return best[1] if best else None

    def decide(self, world) -> str:
        self.observe(world)
        guard = self.nearest_threat(world) if self.use_minimax else None
        if guard is not None:
            if self.need_replan or not self.plan:
                self.replan(world)
            return self._encounter(world, guard)
        uncertain_visible = any(
            (p := self.predictor.predict(g.gid, world.t + 1)) is None or not p.confident
            for g in world.visible_guards())
        if uncertain_visible and self.since_replan >= 3:
            self.need_replan = True
        if self.need_replan or not self.plan:
            self.replan(world)
        self.since_replan += 1
        self.mode = "follow A* plan" if self.plan[0] != "WAIT" else "wait in cover"
        # keep the drawn plan in sync with the current tick
        k = world.t - self.plan_t0
        self.planned_cells = self.plan_cells[k:]
        self.planned_t0 = world.t
        return self.plan.pop(0)

    def _encounter(self, world, guard) -> str:
        clock = time.perf_counter()
        risk = RiskModel(world.museum, self.predictor, world.cameras, len(world.guards))
        others = [g for g in range(len(world.guards)) if g != guard.gid]

        def danger_at(t):
            cells = set(world.museum.restricted)
            for cam in world.cameras:
                cells |= cam.cone_at(world.museum, t, self.predictor.camera_period(cam.cid))
            for gid in others:
                p = self.predictor.predict(gid, t)
                if p is not None and p.confident:
                    from heist.entities import vision_cone
                    cells |= vision_cone(world.museum, p.pos, p.facing,
                                         config.GUARD_RANGE, config.GUARD_HALF_FOV)
            return cells

        track = self.predictor.tracks[guard.gid]

        def patrol(pos, facing):
            """Next step on the learned route from (pos, facing), if we know it."""
            if not track.route:
                return None
            idx = [i for i, (c, _f) in enumerate(track.route) if c == pos]
            if not idx:
                return None
            best = min(idx, key=lambda i: angle_diff(track.route[i][1], facing))
            return track.route[(best + 1) % len(track.route)]

        enc = Encounter(world.museum, patrol, danger_at, depth=self.depth,
                        can_approach=guard.state != "patrol", can_pause=True)
        s = EncounterState(world.thief, guard.pos, guard.facing, world.t, world.has_artifact)
        res = enc.decide(s, self.minimax_method)
        # Vet the A* plan: if its next move is not a forced loss against the
        # worst-case guard, keep following the plan; otherwise take the
        # minimax move and replan afterwards.
        planned = self.plan[0] if self.plan else "WAIT"
        before = enc.nodes
        planned_value = enc.action_value(s, planned)
        self.minimax_nodes += res.nodes + (enc.nodes - before)
        self.nodes += res.nodes + (enc.nodes - before)
        self.encounters += 1
        self.think_time += time.perf_counter() - clock
        self.last_risk = risk
        if planned_value > LOSS / 2:
            self.mode = f"minimax ok's plan vs guard {guard.gid}"
            k = world.t - self.plan_t0
            self.planned_cells = self.plan_cells[k:]
            return self.plan.pop(0)
        self.need_replan = True          # we leave the plan to evade
        self.plan = []
        self.mode = f"minimax evades guard {guard.gid}"
        self.planned_cells = [world.thief]
        return res.action

    def stats(self):
        d = super().stats()
        d["prediction_accuracy"] = self.predictor.accuracy
        d["minimax_nodes"] = self.minimax_nodes
        d["encounters"] = self.encounters
        return d


# ----------------------------------------------------------------------
class ManualThief(Agent):
    name = "Manual"

    def __init__(self):
        super().__init__()
        self.next_action = None

    def decide(self, world):
        a = self.next_action or "WAIT"
        self.next_action = None
        self.mode = "you are in control"
        return a


# ----------------------------------------------------------------------
def run_episode(scenario, agent, max_ticks: int = config.MAX_TICKS):
    """Run one heist to the end. Returns (world, result dict)."""
    from heist.world import World

    world = World(scenario)
    agent.reset(world)
    while not world.done and world.t < max_ticks:
        a = agent.decide(world)
        world.step(a, agent.mode)
    st = agent.stats()
    result = {
        "agent": agent.name,
        "scenario": scenario.name,
        "success": world.escaped,
        "detected": world.detected,
        "detected_by": world.detected_by,
        "timeout": not world.escaped and not world.detected,
        "ticks": world.t,
        "path_length": sum(1 for a, b in zip(world.path, world.path[1:]) if a != b),
        **st,
    }
    return world, result
