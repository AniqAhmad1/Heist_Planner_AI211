"""Depth-limited minimax with alpha-beta pruning for close encounters.

When a guard is within a few cells the patrol model is unreliable (the
guard may notice the thief and react), so the encounter is treated as a
two-player zero-sum game:

    MAX = the thief: N, S, E, W or WAIT
    MIN = the guard: follow its patrol, pause, or (once suspicious) step towards the thief

Turns alternate thief, guard, thief, guard ... exactly like the simulator.
After each guard move the position is checked: if the thief is inside the
guard's vision cone (or they touch), MIN wins. If the thief reaches an exit
holding the artifact, MAX wins. Other dangers (other guards' predicted
cones, cameras, lasers) count as a loss as well.

Leaves at the depth limit are scored by `evaluate`:
    - distance (BFS) to the current goal       (closer is better)
    + distance to the guard (capped)          (further is better)
    - being in the guard's line of sight       (bad)
    - distance to the nearest hiding spot     (closer is better)

Three variants are provided so they can be compared in the experiments:
plain minimax, alpha-beta, and alpha-beta with move ordering. All three
return the same value; pruning only reduces the number of nodes.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from heist import config
from heist.entities import angle_of, vision_cone

WIN = 100_000
LOSS = -100_000

W_GOAL = 3.0
W_GUARD = 6.0
W_SEEN = 40.0
W_HIDE = 1.0
GUARD_CAP = 6


@dataclass
class EncounterState:
    thief: tuple
    guard: tuple
    facing: float
    t: int
    has: bool


@dataclass
class SearchResult:
    value: float
    action: str
    nodes: int


class Encounter:
    """Everything the game tree needs that does not change during the search."""

    def __init__(self, museum, guard_patrol, danger_at, depth: int = 6,
                 can_approach: bool = True, can_pause: bool = True):
        """
        guard_patrol(pos, facing) -> (pos, facing) or None: the guard's next patrol step.
        danger_at(t) -> set of cells that are dangerous at t for other reasons.
        can_approach: the guard may step towards the thief (it is suspicious).
        can_pause: the guard may stand still (an erratic guard).
        """
        self.can_approach = can_approach
        self.can_pause = can_pause
        self.m = museum
        self.guard_patrol = guard_patrol
        self.danger_at = danger_at
        self.depth = depth
        self.exits = set(museum.exits)
        self.d_art = museum.distance_map([museum.artifact])
        self.d_exit = museum.distance_map(museum.exits)
        hide = set(museum.shadows) | set(museum.exits)
        self.d_hide = museum.distance_map(list(hide)) if hide else {}
        self.nodes = 0

    # ------------------------------------------------------------ moves
    def thief_moves(self, s: EncounterState):
        out = []
        for name, (dx, dy) in config.MOVES.items():
            nc = (s.thief[0] + dx, s.thief[1] + dy)
            if self.m.passable(nc):
                out.append((name, nc))
        return out

    def guard_moves(self, s: EncounterState):
        """MIN's options.

        A patrolling guard that is merely unpredictable (it pauses at random)
        can take its next patrol step or pause. A guard that has noticed the
        thief can also take any step that does not move away from the thief.
        """
        opts = []
        pat = self.guard_patrol(s.guard, s.facing)
        if pat is not None and _manhattan(pat[0], s.guard) <= 1:
            opts.append(pat)
        if self.can_pause or pat is None:
            opts.append((s.guard, s.facing))
        if self.can_approach or pat is None:
            cur = _manhattan(s.guard, s.thief)
            x, y = s.guard
            for nc in ((x, y - 1), (x, y + 1), (x + 1, y), (x - 1, y)):
                if self.m.passable(nc) and _manhattan(nc, s.thief) <= cur:
                    f = angle_of(nc[0] - x, nc[1] - y)
                    if all(nc != o[0] for o in opts):
                        opts.append((nc, f))
        return opts

    # --------------------------------------------------------- terminal
    def outcome(self, s: EncounterState, prev_thief, prev_guard):
        """WIN / LOSS / None after a full round (thief + guard moved)."""
        if s.thief == s.guard or (s.thief == prev_guard and s.guard == prev_thief):
            return LOSS
        if s.thief in vision_cone(self.m, s.guard, s.facing,
                                  config.GUARD_RANGE, config.GUARD_HALF_FOV):
            return LOSS
        if s.thief in self.danger_at(s.t):
            return LOSS
        if s.has and s.thief in self.exits:
            return WIN
        return None

    def evaluate(self, s: EncounterState) -> float:
        big = 999
        goal = self.d_exit.get(s.thief, big) if s.has else \
            self.d_art.get(s.thief, big) + self.d_exit.get(self.m.artifact, 0)
        gd = min(_manhattan(s.thief, s.guard), GUARD_CAP)
        seen = (math.dist(s.thief, s.guard) <= config.GUARD_RANGE + 1
                and self.m.line_of_sight(s.guard, s.thief))
        hide = self.d_hide.get(s.thief, 10)
        return -W_GOAL * goal + W_GUARD * gd - W_SEEN * seen - W_HIDE * hide

    # ----------------------------------------------------- the searches
    def _thief_step(self, s, nc):
        return EncounterState(nc, s.guard, s.facing, s.t, s.has or nc == self.m.artifact)

    def _guard_step(self, s, g):
        return EncounterState(s.thief, g[0], g[1], s.t + 1, s.has)

    def minimax(self, s, depth, prev_thief=None):
        """Plain minimax. depth counts plies (one thief or guard move each)."""
        self.nodes += 1
        if depth == 0:
            return self.evaluate(s), None
        if prev_thief is None:                       # MAX to move
            best, best_a = -math.inf, None
            for a, nc in self.thief_moves(s):
                v, _ = self.minimax(self._thief_step(s, nc), depth - 1, s.thief)
                if v > best:
                    best, best_a = v, a
            return best, best_a
        best = math.inf                              # MIN to move
        for g in self.guard_moves(s):
            ns = self._guard_step(s, g)
            out = self.outcome(ns, prev_thief, s.guard)
            v = (out + (self.depth - depth) if out == LOSS else out + depth) if out is not None \
                else self.minimax(ns, depth - 1)[0]
            best = min(best, v)
        return best, None

    def alphabeta(self, s, depth, alpha, beta, prev_thief=None, ordering=False):
        self.nodes += 1
        if depth == 0:
            return self.evaluate(s), None
        if prev_thief is None:                       # MAX
            moves = self.thief_moves(s)
            if ordering:
                moves.sort(key=lambda m: -self.evaluate(self._thief_step(s, m[1])))
            best, best_a = -math.inf, None
            for a, nc in moves:
                v, _ = self.alphabeta(self._thief_step(s, nc), depth - 1, alpha, beta,
                                      s.thief, ordering)
                if v > best:
                    best, best_a = v, a
                alpha = max(alpha, best)
                if alpha >= beta:
                    break
            return best, best_a
        moves = self.guard_moves(s)                  # MIN
        if ordering:
            moves.sort(key=lambda g: self.evaluate(self._guard_step(s, g)))
        best = math.inf
        for g in moves:
            ns = self._guard_step(s, g)
            out = self.outcome(ns, prev_thief, s.guard)
            v = (out + (self.depth - depth) if out == LOSS else out + depth) if out is not None \
                else self.alphabeta(ns, depth - 1, alpha, beta, None, ordering)[0]
            best = min(best, v)
            beta = min(beta, best)
            if alpha >= beta:
                break
        return best, None

    def action_value(self, s: EncounterState, action: str) -> float:
        """Minimax value of one specific thief move (used to vet the A* plan)."""
        dx, dy = config.MOVES[action]
        nc = (s.thief[0] + dx, s.thief[1] + dy)
        if not self.m.passable(nc):
            nc = s.thief
        return self.alphabeta(self._thief_step(s, nc), self.depth - 1, -math.inf, math.inf,
                              s.thief, ordering=True)[0]

    def decide(self, s: EncounterState, method: str = "alphabeta_ordered") -> SearchResult:
        self.nodes = 0
        if method == "minimax":
            v, a = self.minimax(s, self.depth)
        elif method == "alphabeta":
            v, a = self.alphabeta(s, self.depth, -math.inf, math.inf)
        else:
            v, a = self.alphabeta(s, self.depth, -math.inf, math.inf, ordering=True)
        return SearchResult(v, a or "WAIT", self.nodes)


def _manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])
