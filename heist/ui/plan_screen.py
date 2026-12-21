"""The plan screen: map, planning controls, replay timeline (sample image 3)."""
from __future__ import annotations

from dataclasses import dataclass, field

import pygame

from heist import config
from heist.agents import BFSThief, GreedyThief, HeistAIThief, ManualThief
from heist.maps import grand_museum, random_museum
from heist.ui import theme as T
from heist.ui.renderer import MapRenderer
from heist.ui.widgets import Button, Cycler
from heist.world import World

INTEL = {"OBSERVE ONLY": dict(casing=0), "CASING 24": dict(casing=24),
         "CASING 60": dict(casing=60), "FULL INTEL": dict(full_intel=True)}
KEYS = {pygame.K_UP: "N", pygame.K_w: "N", pygame.K_DOWN: "S", pygame.K_s: "S",
        pygame.K_LEFT: "W", pygame.K_a: "W", pygame.K_RIGHT: "E", pygame.K_d: "E",
        pygame.K_SPACE: "WAIT", pygame.K_PERIOD: "WAIT"}


@dataclass
class Run:
    """A finished (or live) heist, recorded tick by tick for the replay."""
    agent_name: str
    world: World
    plans: list = field(default_factory=list)     # planned cells at each tick
    modes: list = field(default_factory=list)
    risks: list = field(default_factory=list)     # {cell: risk} at each tick
    events: list = field(default_factory=list)    # (tick, text)
    stats: dict = field(default_factory=dict)

    @property
    def outcome(self) -> str:
        w = self.world
        if w.escaped:
            return f"ESCAPED AT TICK {w.t}"
        if w.detected:
            return f"CAUGHT AT TICK {w.t}"
        return "IN PROGRESS" if w.t < config.MAX_TICKS else "OUT OF TIME"


def record_run(scenario, agent) -> Run:
    world = World(scenario)
    agent.reset(world)
    run = Run(agent.name, world)
    last_replans, last_log = 0, 0
    while not world.done:
        a = agent.decide(world)
        run.plans.append(list(agent.planned_cells))
        run.modes.append(agent.mode)
        risk = getattr(agent, "last_risk", None)
        run.risks.append(risk.at(world.t) if risk else {})
        if agent.replans > last_replans and isinstance(agent, HeistAIThief):
            if last_replans == 0:
                run.events.append((world.t, "first A* plan"))
            else:
                run.events.append((world.t, "REPLAN (patrol model changed)"))
            last_replans = agent.replans
        if agent.mode.startswith("minimax"):
            run.events.append((world.t, agent.mode.upper()))
        log = getattr(agent, "log", [])
        for line in log[last_log:]:
            run.events.append((world.t, line.split(": ", 1)[-1]))
        last_log = len(log)
        world.step(a, agent.mode)
    if world.detected:
        run.events.append((world.t, f"DETECTED by {world.detected_by}"))
    elif world.escaped:
        run.events.append((world.t, "ESCAPED with the artifact"))
    run.stats = agent.stats()
    return run


class PlanScreen:
    def __init__(self, app, scenario=None, map_choice="GRAND A"):
        self.app = app
        self.custom = scenario
        self.run: Run | None = None
        self.compare: list[Run] = []
        self.tick = 0
        self.playing = False
        self.speed = 6.0
        self.acc = 0.0
        self.show_risk = True
        self.manual = False
        self.message = "Press AUTO-PLAN to let the AI plan the heist."

        px, w = 960, 290
        self.back = Button((1150, 12, 110, 38), "BACK", self.app.back, size=17)
        y = 140
        self.btn_plan = Button((px + 16, y, w - 32, 42), "AUTO-PLAN", self.auto_plan, primary=True)
        self.btn_cmp = Button((px + 16, y + 50, w - 32, 36), "COMPARE", self.do_compare)
        bw = (w - 40) // 2
        self.btn_run = Button((px + 16, y + 94, bw, 32), "RUN", self.toggle_play, size=16)
        self.btn_step = Button((px + 24 + bw, y + 94, bw, 32), "STEP", self.step_once, size=16)
        self.btn_manual = Button((px + 16, y + 132, bw, 32), "PLAY MANUAL", self.start_manual, size=15)
        self.btn_risk = Button((px + 24 + bw, y + 132, bw, 32), "RISK MAP", self.toggle_risk, size=15)
        self.btn_risk.active = True
        maps = ["GRAND A", "GRAND B", "GRAND C", "RANDOM"] + (["CUSTOM"] if scenario else [])
        cy = y + 178
        self.c_map = Cycler((px + 16, cy, w - 32, 24), "MAP", maps,
                            maps.index("CUSTOM") if scenario else maps.index(map_choice),
                            self.on_map)
        self.c_seed = Cycler((px + 16, cy + 30, w - 32, 24), "SEED", list(range(100)), 0, self.on_map)
        self.c_agent = Cycler((px + 16, cy + 60, w - 32, 24), "THIEF", ["HEIST-AI", "GREEDY", "BFS"])
        self.c_intel = Cycler((px + 16, cy + 90, w - 32, 24), "INTEL", list(INTEL), 2)
        self.c_lam = Cycler((px + 16, cy + 120, w - 32, 24), "LAMBDA", [0, 1, 2, 5, 10, 20], 3)
        self.c_depth = Cycler((px + 16, cy + 150, w - 32, 24), "MINIMAX DEPTH", [4, 5, 6, 7, 8], 2)
        self.widgets = [self.back, self.btn_plan, self.btn_cmp, self.btn_run, self.btn_step,
                        self.btn_manual, self.btn_risk, self.c_map, self.c_seed, self.c_agent,
                        self.c_intel, self.c_lam, self.c_depth]
        self.timeline = pygame.Rect(28, 664, 904, 42)
        self.on_map(None)

    # ---------------------------------------------------------- settings
    def scenario_for_choice(self):
        ch = self.c_map.value
        if ch == "GRAND A":
            return grand_museum("A")
        if ch == "GRAND B":
            return grand_museum("B")
        if ch == "GRAND C":
            return grand_museum("C")
        if ch == "CUSTOM" and self.custom is not None:
            return self.custom
        # same generator settings as the benchmark (4 guards generated, 3 used)
        return random_museum(self.c_seed.value, n_guards=4, n_cameras=2).with_guard_count(3)

    def on_map(self, _v):
        self.scenario = self.scenario_for_choice()
        self.renderer = MapRenderer(self.scenario.museum, pygame.Rect(20, 74, 920, 560))
        self.preview = World(self.scenario)
        self.run, self.compare, self.tick, self.playing, self.manual = None, [], 0, False, False
        self.message = "Press AUTO-PLAN to let the AI plan the heist."

    def make_agent(self, kind=None):
        kind = kind or self.c_agent.value
        if kind == "BFS":
            return BFSThief()
        if kind == "GREEDY":
            return GreedyThief()
        return HeistAIThief(lam=float(self.c_lam.value), depth=self.c_depth.value,
                            **INTEL[self.c_intel.value])

    # ----------------------------------------------------------- actions
    def auto_plan(self):
        self._busy("PLANNING ...")
        self.manual = False
        self.compare = []
        self.run = record_run(self.scenario, self.make_agent())
        self.tick, self.playing = 0, True
        self.message = f"{self.run.agent_name}: {self.run.outcome}"

    def do_compare(self):
        self._busy("RUNNING BFS, GREEDY AND HEIST-AI ...")
        self.manual = False
        self.compare = [record_run(self.scenario, BFSThief()),
                        record_run(self.scenario, GreedyThief())]
        self.run = record_run(self.scenario, self.make_agent("HEIST-AI"))
        self.tick, self.playing = 0, True
        self.message = ""

    def start_manual(self):
        self.manual = True
        self.compare = []
        agent = ManualThief()
        w = World(self.scenario)
        agent.reset(w)
        self.run = Run("YOU", w)
        self.manual_agent = agent
        self.tick, self.playing = 0, False
        self.message = "Arrow keys / WASD to move, SPACE to wait."

    def manual_step(self, action):
        w = self.run.world
        if w.done:
            return
        self.run.plans.append([])
        self.run.modes.append("manual")
        self.run.risks.append({})
        w.step(action, "manual")
        self.tick = w.t
        if w.done:
            self.message = f"YOU: {self.run.outcome}" + (f" ({w.detected_by})" if w.detected else "")

    def toggle_play(self):
        if self.run and not self.manual:
            if self.tick >= self.run.world.t:
                self.tick = 0
            self.playing = not self.playing

    def step_once(self):
        if self.run and not self.manual:
            self.playing = False
            self.tick = min(self.tick + 1, self.run.world.t)

    def toggle_risk(self):
        self.show_risk = not self.show_risk
        self.btn_risk.active = self.show_risk

    def _busy(self, msg):
        surf = self.app.surface
        self.draw(surf)
        r = pygame.Rect(0, 0, 420, 70)
        r.center = self.renderer.rect.center
        T.panel(surf, r, brackets=True)
        T.text(surf, msg, r.center, "mono", 16, T.CYAN, "center")
        pygame.display.flip()

    # ------------------------------------------------------------ events
    def handle(self, ev):
        for wdg in self.widgets:
            if wdg.handle(ev):
                return
        if ev.type == pygame.KEYDOWN:
            if self.manual and ev.key in KEYS:
                self.manual_step(KEYS[ev.key])
            elif ev.key == pygame.K_ESCAPE:
                self.app.back()
            elif ev.key in (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
                self.speed = min(30, self.speed * 1.5)
            elif ev.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                self.speed = max(1, self.speed / 1.5)
            elif ev.key == pygame.K_SPACE:
                self.toggle_play()
            elif ev.key == pygame.K_RIGHT and self.run:
                self.step_once()
            elif ev.key == pygame.K_LEFT and self.run:
                self.playing = False
                self.tick = max(0, self.tick - 1)
        if (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and self.run
                and self.timeline.collidepoint(ev.pos)):
            self._scrub(ev.pos[0])
        if ev.type == pygame.MOUSEMOTION and ev.buttons[0] and self.run and \
                self.timeline.collidepoint(ev.pos):
            self._scrub(ev.pos[0])

    def _scrub(self, x):
        bar = self._bar_rect()
        n = max(1, self.run.world.t)
        k = round((x - bar.x) / bar.w * n)
        self.tick = max(0, min(n, k))
        self.playing = False

    def update(self, dt):
        if self.playing and self.run:
            self.acc += dt * self.speed
            while self.acc >= 1:
                self.acc -= 1
                if self.tick < self.run.world.t:
                    self.tick += 1
                else:
                    self.playing = False
        self.btn_run.label = "PAUSE" if self.playing else "RUN"

    # -------------------------------------------------------------- draw
    def draw(self, surf):
        T.background(surf, rings=False, seed_marks=False)
        title = self.scenario.museum.name + " — PLAN"
        T.header(surf, title)
        self.back.draw(surf)
        T.text(surf, "SPACE run · ←/→ step · +/- speed", (1130, 31), "mono", 12, T.TEXT_FAINT,
               "midright")
        R = self.renderer
        R.draw_static(surf)

        world = self.run.world if self.run else self.preview
        frame = world.frames[min(self.tick, len(world.frames) - 1)]
        k = frame.t
        if self.run and self.show_risk and k < len(self.run.risks):
            R.draw_risk(surf, self.run.risks[k])
        # cameras and guards at this tick
        for cam, ang in zip(world.cameras, frame.camera_angles):
            R.draw_cone(surf, cam.pos, round(ang / 4) * 4, cam.rng, cam.half_fov, T.ORANGE, 70)
        for (pos, facing, state) in frame.guards:
            R.draw_cone(surf, pos, facing, config.GUARD_RANGE, config.GUARD_HALF_FOV,
                        T.YELLOW if state == "suspicious" else T.RED, 75)
        if not frame.has_artifact:
            R.draw_artifact(surf, self.scenario.museum.artifact)

        # comparison runs (dashed) with their failure marks
        for run, col in zip(self.compare, (T.RED, T.ORANGE)):
            n = min(k, run.world.t)
            R.draw_path(surf, run.world.path[: n + 1], col, 2, dashed=True)
            if k >= run.world.t and run.world.detected:
                R.draw_marker_x(surf, run.world.path[-1], col,
                                f"{run.agent_name}: CAUGHT AT TICK {run.world.t}")
        # current plan (dashed cyan) and the path walked so far (solid cyan)
        if self.run:
            if k < len(self.run.plans) and self.run.plans[k]:
                R.draw_path(surf, self.run.plans[k], T.CYAN_DIM, 2, dashed=True)
            R.draw_path(surf, self.run.world.path[: k + 1], T.CYAN, 3, tick_labels=10)
            if frame.detected:
                R.draw_marker_x(surf, frame.thief, T.RED, f"CAUGHT AT TICK {frame.t}")
        for i, (pos, facing, state) in enumerate(frame.guards):
            R.draw_guard(surf, pos, facing, state, i)
        for cam, ang in zip(world.cameras, frame.camera_angles):
            R.draw_camera(surf, cam.pos, ang)
        R.draw_thief(surf, frame.thief, frame.has_artifact)

        self._draw_panel(surf, k)
        self._draw_timeline(surf, k)

    def _draw_panel(self, surf, k):
        rect = pygame.Rect(960, 84, 290, 622)
        T.panel(surf, rect, "PLANNING CONTROLS")
        self.btn_run.enabled = self.btn_step.enabled = bool(self.run) and not self.manual
        for wdg in self.widgets[1:]:
            wdg.draw(surf)
        # outcome box
        box = pygame.Rect(rect.x + 16, 516, rect.w - 32, 72)
        pygame.draw.rect(surf, T.PANEL_LIGHT, box)
        pygame.draw.rect(surf, T.BORDER, box, 1)
        lines = []
        if self.compare:
            for run in self.compare + [self.run]:
                lines.append((run.agent_name, run.outcome))
        elif self.run:
            lines.append((self.run.agent_name, self.run.outcome))
        if lines:
            for i, (name, out) in enumerate(lines):
                col = T.GREEN if "ESCAPED" in out else (T.PINK if "CAUGHT" in out else T.TEXT)
                y = box.y + 12 + i * 20
                T.text(surf, f"{name}:", (box.x + 10, y), "mono", 13, T.TEXT)
                T.text(surf, out, (box.right - 10, y), "mono", 13, col, "topright")
        else:
            self._wrap(surf, self.message, box.inflate(-16, -12), 13)

        # statistics of the main run
        st = pygame.Rect(rect.x + 16, 596, rect.w - 32, 102)
        pygame.draw.rect(surf, T.PANEL_LIGHT, st)
        pygame.draw.rect(surf, T.BORDER, st, 1)
        T.text(surf, "AGENT STATS", (st.x + 10, st.y + 8), "mono", 13, T.TEXT)
        if self.run and self.run.stats:
            s = self.run.stats
            acc = s.get("prediction_accuracy")
            rows = [("REPLANS", s.get("replans", 0)), ("NODES", f"{s.get('nodes', 0):,}"),
                    ("MINIMAX CALLS", s.get("encounters", "-")),
                    ("PRED. ACCURACY", "-" if acc is None else f"{acc:.0%}"),
                    ("THINK TIME", f"{s.get('think_time', 0) * 1000:.0f} ms")]
            for i, (a, b) in enumerate(rows):
                y = st.y + 28 + i * 14
                T.text(surf, a, (st.x + 10, y), "mono", 11, T.TEXT_DIM)
                T.text(surf, b, (st.right - 10, y), "mono", 11, T.CYAN, "topright")
        elif self.manual and self.run:
            w = self.run.world
            T.text(surf, f"ARTIFACT: {'YES' if w.has_artifact else 'NO'}", (st.x + 10, st.y + 32),
                   "mono", 12, T.CYAN)
            T.text(surf, "Reach the gem, then an exit.", (st.x + 10, st.y + 52), "mono", 11,
                   T.TEXT_DIM)

    def _wrap(self, surf, msg, rect, size):
        words, line, y = msg.split(), "", rect.y
        f = T.font("mono", size)
        for wd in words:
            test = (line + " " + wd).strip()
            if f.size(test)[0] > rect.w:
                T.text(surf, line, (rect.x, y), "mono", size, T.TEXT_DIM)
                y += size + 5
                line = wd
            else:
                line = test
        if line:
            T.text(surf, line, (rect.x, y), "mono", size, T.TEXT_DIM)

    def _bar_rect(self):
        return pygame.Rect(self.timeline.x + 140, self.timeline.y + 14, 420, 14)

    def _draw_timeline(self, surf, k):
        tl = self.timeline
        pygame.draw.rect(surf, T.PANEL, tl)
        pygame.draw.rect(surf, T.BORDER, tl, 1)
        n = self.run.world.t if self.run else 0
        T.text(surf, f"TICK: {k} / {n}", (tl.x + 14, tl.centery), "mono", 14, T.TEXT_DIM, "midleft")
        bar = self._bar_rect()
        segs = 40
        sw = bar.w / segs
        for i in range(segs):
            r = pygame.Rect(bar.x + i * sw + 1, bar.y, sw - 3, bar.h)
            filled = n and (i + 0.5) / segs <= k / n
            pygame.draw.rect(surf, T.CYAN if filled else T.PANEL_LIGHT, r)
            pygame.draw.rect(surf, T.BORDER, r, 1)
        # latest event
        if self.run:
            evs = [e for e in self.run.events if e[0] <= k]
            mode = self.run.modes[k] if k < len(self.run.modes) else ""
            txt = f"t{evs[-1][0]}  {evs[-1][1]}" if evs else ""
            T.text(surf, txt[:44], (bar.right + 18, tl.y + 8), "mono", 12, T.PINK)
            T.text(surf, mode.upper()[:44], (bar.right + 18, tl.y + 24), "mono", 12, T.CYAN)
