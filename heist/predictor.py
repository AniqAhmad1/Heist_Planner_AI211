"""Patrol prediction from the thief's own sightings.

The thief sees a guard only when it is in line of sight. Every sighting
(t, position, facing) is stored. Guards walk cyclic routes, so the predictor
looks for the smallest period p such that every two sightings whose times
are equal modulo p show the guard in the same place. Once a period is
known, the guard's position at any future tick t can be read off from a
sighting at a tick t' with t' = t (mod p).

When the period is not known yet (or no sighting matches t mod p), the
predictor falls back to an uncertain region: every cell the guard could
have walked to since it was last seen. The planner treats that region as
mildly risky.

Cameras have published sweep periods, but the intel can be wrong. When the
thief sees a camera pointing somewhere other than expected, it re-estimates
the period from its observations.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from heist import config
from heist.entities import Camera, angle_diff

MAX_PERIOD = 90
UNCERTAIN_TICKS = 8     # how long after a sighting the uncertain region is used


@dataclass
class Prediction:
    pos: tuple
    facing: float
    confident: bool
    region: frozenset = frozenset()   # used when not confident
    extrapolated: bool = False        # pos/facing is a straight-line guess
    band: tuple = ()                  # off-schedule guard: ((pos, facing), probability) on its route


@dataclass
class GuardTrack:
    obs: dict = field(default_factory=dict)  # t -> (pos, facing)
    period: int | None = None
    last_t: int | None = None
    route: list | None = None      # one full cycle [(pos, facing)], index = t mod period
    anchor: tuple | None = None    # (t, route index) for a guard that went off schedule
    pause_rate: float = 0.0        # how often this guard was seen pausing


class PatrolPredictor:
    def __init__(self, museum, n_guards: int, cameras: list[Camera]):
        self.museum = museum
        self.tracks = [GuardTrack() for _ in range(n_guards)]
        # belief about each camera's sweep period, and what we've seen of it
        self.cam_period = {c.cid: c.known_period for c in cameras}
        self.cam_obs = {c.cid: [] for c in cameras}
        self.cameras = {c.cid: c for c in cameras}
        self.version = 0          # bumps whenever beliefs change materially
        self.correct = 0          # prediction accuracy bookkeeping
        self.checked = 0

    # ----------------------------------------------------------- full intel
    def give_full_intel(self, guards) -> None:
        """Seed the predictor with one full period of every patrol (oracle)."""
        for g in guards:
            tr = self.tracks[g.gid]
            # two full periods, so the period check sees every phase repeat
            for t in range(2 * g.period):
                tr.obs[t] = (g.patrol_pos(t), g.patrol_facing(t))
            tr.period = g.period
            tr.route = self._build_route(tr)
            tr.last_t = 0
        self.version += 1

    def case_the_joint(self, guards, ticks: int, seed: int = 0) -> None:
        """Pre-heist casing: watch every patrol for `ticks` ticks before t=0.

        The observations are stored at negative times and the period is then
        learned from them exactly as it is during the heist, so prediction
        quality depends on how long the museum was watched. Erratic guards
        (random pauses) are watched pausing too, so the thief learns their
        route but knows it can't trust their timing.
        """
        if ticks <= 0:
            return
        import random
        rng = random.Random(seed * 7919 + 1)
        for g in guards:
            tr = self.tracks[g.gid]
            if g.pause_prob > 0:
                idx = g.offset % g.period
                for t in range(-1, -ticks - 1, -1):
                    if rng.random() >= g.pause_prob:
                        idx = (idx - 1) % g.period
                    tr.obs[t] = (g.route[idx], g.facings[idx])
                tr.last_t = -1
                self._learn_erratic_route(tr)
                continue
            for t in range(-ticks, 0):
                tr.obs[t] = (g.patrol_pos(t), g.patrol_facing(t))
            tr.last_t = -1
            tr.period = self._find_period(tr)
            if tr.period:
                tr.route = self._build_route(tr)
        self.version += 1

    def _learn_erratic_route(self, tr: GuardTrack) -> None:
        """Route of a guard that pauses: drop repeated cells, find the cycle."""
        seq = []
        times = sorted(tr.obs)
        for t in times:
            if not seq or seq[-1] != tr.obs[t]:
                seq.append(tr.obs[t])
        tr.pause_rate = 1 - (len(seq) - 1) / max(1, len(times) - 1)
        for L in range(2, len(seq) // 2 + 1):
            if all(seq[i][0] == seq[i + L][0] for i in range(len(seq) - L)):
                tr.period = L
                tr.route = seq[-L:]               # ends with the latest sighting
                tr.anchor = (tr.last_t, L - 1)
                return

    # --------------------------------------------------------- observation
    def observe_guard(self, gid: int, t: int, pos, facing: float) -> bool:
        """Record a sighting. Returns True if it contradicted the prediction."""
        tr = self.tracks[gid]
        pred = self.predict(gid, t)
        surprise = False
        if pred is None:
            surprise = True                      # first sighting / lost track
        elif pred.confident or tr.anchor:
            self.checked += 1
            if pred.pos == pos:
                self.correct += 1
            else:
                surprise = True
        elif pos not in pred.region:
            surprise = True
        tr.obs[t] = (pos, facing)
        tr.last_t = t

        if tr.route is not None and (surprise or tr.anchor):
            # We know the route, but the guard is off schedule (it paused or was
            # chasing someone). Re-anchor its phase on the route instead of
            # forgetting everything: a delayed guard is still on its route.
            idx = self._locate_on_route(tr, t, pos)
            if idx is not None:
                tr.anchor = (t, idx)
                if surprise:
                    self.version += 1
                return surprise
        old = tr.period
        tr.period = self._find_period(tr)
        if tr.period is None and old is not None:
            # The guard broke its pattern and isn't on a known route: forget
            # old sightings and start learning again.
            tr.obs = {t: (pos, facing)}
            tr.route = None
        if tr.period and tr.period != old:
            tr.route = self._build_route(tr)
        if tr.period != old:
            surprise = True
        if surprise:
            self.version += 1
        return surprise

    @staticmethod
    def _build_route(tr: GuardTrack):
        """One full cycle of the patrol, if every phase has been seen."""
        p = tr.period
        route = [None] * p
        for t, v in tr.obs.items():
            route[t % p] = v
        return route if all(v is not None for v in route) else None

    @staticmethod
    def _locate_on_route(tr: GuardTrack, t: int, pos):
        """Route index of `pos`, preferring the one just behind schedule."""
        p = tr.period
        expected = (tr.anchor[1] + t - tr.anchor[0]) % p if tr.anchor else t % p
        best = None
        for i, (c, _f) in enumerate(tr.route):
            if c == pos:
                behind = (expected - i) % p
                if best is None or behind < best[0]:
                    best = (behind, i)
        return None if best is None else best[1]

    def observe_camera(self, cid: int, t: int, angle: float) -> bool:
        """Record a camera angle. Returns True if the believed period changed."""
        cam = self.cameras[cid]
        self.cam_obs[cid].append((t, angle))
        believed = cam.angle_at(t, self.cam_period[cid])
        if angle_diff(believed, angle) <= 6:
            return False
        for p in range(4, 41):
            if all(angle_diff(cam.angle_at(tt, p), a) <= 6 for tt, a in self.cam_obs[cid]):
                if p != self.cam_period[cid]:
                    self.cam_period[cid] = p
                    self.version += 1
                    return True
                return False
        return False

    @staticmethod
    def _find_period(tr: GuardTrack):
        if len(tr.obs) < 3:
            return None
        times = sorted(tr.obs)
        if len({v[0] for v in tr.obs.values()}) == 1 and times[-1] - times[0] >= 3:
            return 1                       # a stationary guard
        span = times[-1] - times[0]
        for p in range(2, min(MAX_PERIOD, span) + 1):
            seen = {}
            ok = True
            repeat = False
            for t in times:
                k = t % p
                if k in seen:
                    if seen[k] != tr.obs[t][0]:
                        ok = False
                        break
                    repeat = True
                else:
                    seen[k] = tr.obs[t][0]
            # require at least one confirmed repeat, and the guard to actually move
            if ok and repeat and len(set(seen.values())) > 1:
                return p
        return None

    # ----------------------------------------------------------- prediction
    def predict(self, gid: int, t: int) -> Prediction | None:
        tr = self.tracks[gid]
        if not tr.obs:
            return None
        if t in tr.obs:
            pos, f = tr.obs[t]
            return Prediction(pos, f, True)
        if tr.anchor is not None and t > tr.anchor[0]:
            # Off-schedule guard: it walks on along its route from where we last
            # saw it, but pauses with probability q each tick. After dt ticks it
            # is k steps behind schedule with Binomial(dt, q) probability.
            t0, i0 = tr.anchor
            p = tr.period
            dt = min(t - t0, 60)
            q = min(max(tr.pause_rate, 0.05), 0.9)
            probs: dict = {}
            for k in range(dt + 1):
                w = math.comb(dt, k) * q ** k * (1 - q) ** (dt - k)
                if w < 0.01:
                    continue
                key = tr.route[(i0 + dt - k) % p]
                probs[key] = probs.get(key, 0.0) + w
            pos, f = max(probs, key=probs.get)
            band = tuple(probs.items())
            return Prediction(pos, f, False, frozenset(c for (c, _), _w in band),
                              extrapolated=True, band=band)
        if tr.period:
            p = tr.period
            # any sighting at the same phase tells us where the guard will be
            for t2 in (t - p * k for k in range(1, 50)):
                if t2 < 0:
                    break
                if t2 in tr.obs:
                    pos, f = tr.obs[t2]
                    return Prediction(pos, f, True)
            for t2, (pos, f) in tr.obs.items():
                if (t2 - t) % p == 0:
                    return Prediction(pos, f, True)
        # uncertain: anywhere the guard could have walked since last seen
        # After UNCERTAIN_TICKS the region stops growing but does not vanish:
        # "we don't know where it is" must never look safer than "it's near".
        dt = min(abs(t - tr.last_t), UNCERTAIN_TICKS)
        pos, f = tr.obs[tr.last_t]
        guess = self._extrapolate(tr, t)
        dist = self.museum.distance_map([pos])
        # where it could be, plus a margin for what it could see from there
        region = frozenset(c for c, d in dist.items() if d <= dt + config.GUARD_RANGE)
        if guess is not None:
            return Prediction(guess[0], guess[1], False, region, extrapolated=True)
        return Prediction(pos, f, False, region)

    def _extrapolate(self, tr: GuardTrack, t: int):
        """Guess a position by assuming the guard keeps walking in a straight
        line and turns back when it hits a wall (a back-and-forth patrol)."""
        last = tr.last_t
        if last - 1 not in tr.obs or t <= last:
            return None
        (x1, y1), _ = tr.obs[last - 1]
        (x, y), f = tr.obs[last]
        vx, vy = x - x1, y - y1
        if abs(vx) + abs(vy) != 1:
            return None
        for _ in range(t - last):
            nxt = (x + vx, y + vy)
            if not self.museum.passable(nxt):
                vx, vy = -vx, -vy
                nxt = (x + vx, y + vy)
            x, y = nxt
        from heist.entities import angle_of
        return (x, y), angle_of(vx, vy)

    def camera_period(self, cid: int) -> int:
        return self.cam_period[cid]

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.checked if self.checked else None
