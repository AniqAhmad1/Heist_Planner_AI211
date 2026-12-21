"""Security Chief: design the security yourself, then let HEIST-AI try to beat it."""
from __future__ import annotations

from pathlib import Path

import pygame

from heist.entities import Camera, angle_of, expand_route
from heist.maps import CameraSpec, GuardSpec, Scenario, grand_museum, is_solvable, random_museum
from heist.ui import theme as T
from heist.ui.renderer import MapRenderer
from heist.ui.widgets import Button, Cycler

SCEN_DIR = Path(__file__).resolve().parents[2] / "scenarios"
GUARD_COLS = [T.RED, (255, 110, 170), (255, 170, 90), (200, 120, 255), (120, 200, 255)]

class EditorScreen:
    def __init__(self, app):
        self.app = app
        self.back = Button((1150, 12, 110, 38), "BACK", app.back, size=17)
        px, w = 960, 290
        self.c_base = Cycler((px + 16, 136, w - 32, 24), "BASE MAP",
                             ["GRAND A", "GRAND B", "EMPTY GRAND", "RANDOM"], 0, self.load_base)
        self.c_seed = Cycler((px + 16, 166, w - 32, 24), "SEED", list(range(100)), 0, self.load_base)
        bw = (w - 40) // 2
        self.t_guard = Button((px + 16, 206, bw, 34), "GUARD", lambda: self.set_tool("guard"), size=15)
        self.t_cam = Button((px + 24 + bw, 206, bw, 34), "CAMERA", lambda: self.set_tool("camera"), size=15)
        self.t_erase = Button((px + 16, 246, bw, 34), "ERASE", lambda: self.set_tool("erase"), size=15)
        self.b_finish = Button((px + 24 + bw, 246, bw, 34), "FINISH GUARD", self.finish_guard, size=14)
        self.b_clear = Button((px + 16, 286, w - 32, 32), "CLEAR ALL SECURITY", self.clear, size=15)
        self.b_check = Button((px + 16, 326, w - 32, 32), "CHECK FAIRNESS", self.check, size=15)
        self.b_save = Button((px + 16, 366, bw, 32), "SAVE", self.save, size=15)
        self.b_load = Button((px + 24 + bw, 366, bw, 32), "LOAD", self.load, size=15)
        self.b_test = Button((px + 16, 410, w - 32, 44), "TEST WITH HEIST-AI", self.test, primary=True)
        self.widgets = [self.back, self.c_base, self.c_seed, self.t_guard, self.t_cam, self.t_erase,
                        self.b_finish, self.b_clear, self.b_check, self.b_save, self.b_load, self.b_test]
        self.tool = "guard"
        self.pending: list = []      # waypoints of the guard being placed
        self.status = "Click floor cells to set a guard's patrol waypoints."
        self.load_base(None)
        self.set_tool("guard")

    # ------------------------------------------------------------- state
    def load_base(self, _v):
        ch = self.c_base.value
        if ch == "RANDOM":
            sc = random_museum(self.c_seed.value)
        else:
            sc = grand_museum("B" if ch == "GRAND B" else "A")
            if ch == "EMPTY GRAND":
                sc.guards, sc.cameras = [], []
        self.scenario = Scenario("CUSTOM_" + sc.museum.name, sc.museum, list(sc.guards),
                                 list(sc.cameras))
        self.renderer = MapRenderer(sc.museum, pygame.Rect(20, 74, 920, 600))
        self.pending = []
        self.routes_cache = None

    def set_tool(self, tool):
        self.tool = tool
        self.t_guard.active = tool == "guard"
        self.t_cam.active = tool == "camera"
        self.t_erase.active = tool == "erase"
        self.status = {"guard": "Click floor cells to set patrol waypoints, then FINISH GUARD.",
                       "camera": "Click a wall cell to mount a camera. Click it again to rotate.",
                       "erase": "Click a guard's route or a camera to remove it."}[tool]

    def routes(self):
        if self.routes_cache is None:
            out = []
            for g in self.scenario.guards:
                try:
                    out.append(expand_route(self.scenario.museum, [tuple(w) for w in g.waypoints]))
                except ValueError:
                    out.append([])
            self.routes_cache = out
        return self.routes_cache

    def finish_guard(self):
        if len(self.pending) >= 1:
            try:
                expand_route(self.scenario.museum, self.pending)
            except ValueError:
                self.status = "Those waypoints are not connected."
                return
            self.scenario.guards.append(GuardSpec(list(self.pending), 0))
            self.status = f"Guard {len(self.scenario.guards) - 1} added."
        self.pending = []
        self.routes_cache = None

    def clear(self):
        self.scenario.guards, self.scenario.cameras, self.pending = [], [], []
        self.routes_cache = None

    def check(self):
        m = self.scenario.museum
        if m.start in {c for r in self.routes() for c in r}:
            self.status = "A guard patrols the thief's start cell: unfair."
            return
        ok = is_solvable(self.scenario)
        self.status = ("Fair: a risk-free route exists for a thief who knows the patrols."
                       if ok else "Airtight: even a perfect-knowledge thief must take a risk.")

    def save(self):
        SCEN_DIR.mkdir(exist_ok=True)
        path = SCEN_DIR / "custom.json"
        self.scenario.save(path)
        self.app.custom_scenario = self.scenario
        self.status = f"Saved to scenarios/{path.name}."

    def load(self):
        path = SCEN_DIR / "custom.json"
        if not path.exists():
            self.status = "No scenarios/custom.json yet. SAVE one first."
            return
        sc = Scenario.load(path)
        self.scenario = sc
        self.renderer = MapRenderer(sc.museum, pygame.Rect(20, 74, 920, 600))
        self.routes_cache = None
        self.status = "Loaded scenarios/custom.json."

    def test(self):
        from heist.ui.plan_screen import PlanScreen
        self.finish_guard()
        self.app.custom_scenario = self.scenario
        scr = PlanScreen(self.app, self.scenario)
        self.app.push(scr)
        scr.auto_plan()

    # ------------------------------------------------------------ events
    def handle(self, ev):
        for w in self.widgets:
            if w.handle(ev):
                return
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE:
                self.app.back()
            elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.finish_guard()
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button in (1, 3):
            c = self.renderer.cell_at(ev.pos)
            if c is None:
                return
            if ev.button == 3:
                self.finish_guard()
                return
            getattr(self, "click_" + self.tool)(c)

    def click_guard(self, c):
        m = self.scenario.museum
        if not m.passable(c):
            self.status = "Guards walk on floor cells only."
            return
        if self.pending and self.pending[-1] == c:
            return
        self.pending.append(c)
        self.status = f"{len(self.pending)} waypoint(s). FINISH GUARD (or right-click / Enter)."

    def click_camera(self, c):
        m = self.scenario.museum
        for cs in self.scenario.cameras:
            if tuple(cs.pos) == c:
                cs.angle_a = (cs.angle_a + 45) % 360
                cs.angle_b = (cs.angle_b + 45) % 360
                return
        if m.passable(c):
            self.status = "Mount cameras on wall cells (next to a room)."
            return
        floor_n = [(c[0] + dx, c[1] + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                   if m.passable((c[0] + dx, c[1] + dy))]
        if not floor_n:
            self.status = "That wall cell doesn't face any room."
            return
        n = floor_n[0]
        base = angle_of(n[0] - c[0], n[1] - c[1])
        self.scenario.cameras.append(CameraSpec(c, (base - 40) % 360, (base + 40) % 360, 12))
        self.status = "Camera added (sweeps 80°, period 12). Click it to rotate."

    def click_erase(self, c):
        for i, cs in enumerate(self.scenario.cameras):
            if tuple(cs.pos) == c:
                self.scenario.cameras.pop(i)
                return
        for i, r in enumerate(self.routes()):
            if c in r:
                self.scenario.guards.pop(i)
                self.routes_cache = None
                return

    def update(self, dt):
        pass

    # -------------------------------------------------------------- draw
    def draw(self, surf):
        T.background(surf, rings=False, seed_marks=False)
        T.header(surf, "SECURITY CHIEF — DESIGN THE DEFENCE")
        self.back.draw(surf)
        R = self.renderer
        R.draw_static(surf)
        m = self.scenario.museum
        R.draw_artifact(surf, m.artifact)
        t = pygame.time.get_ticks() // 250
        for i, route in enumerate(self.routes()):
            col = GUARD_COLS[i % len(GUARD_COLS)]
            if not route:
                continue
            R.draw_path(surf, route + [route[0]], col, 2, dashed=True)
            g = self.scenario.guards[i]
            k = (g.offset + t) % len(route)
            pos = route[k]
            nxt = route[(k + 1) % len(route)]
            f = angle_of(nxt[0] - pos[0], nxt[1] - pos[1]) if nxt != pos else 90
            R.draw_cone(surf, pos, f, 4, 50, col, 50)
            R.draw_guard(surf, pos, f, "patrol", i)
            for w in g.waypoints:
                pygame.draw.circle(surf, col, R.px(tuple(w)), 4, 1)
        for cs in self.scenario.cameras:
            cam = Camera(0, tuple(cs.pos), cs.angle_a, cs.angle_b, cs.period)
            ang = cam.angle_at(t)
            R.draw_cone(surf, cam.pos, round(ang / 4) * 4, cam.rng, cam.half_fov, T.ORANGE, 60)
            R.draw_camera(surf, cam.pos, ang)
        for i, c in enumerate(self.pending):
            pygame.draw.circle(surf, T.YELLOW, R.px(c), 6, 2)
            T.text(surf, str(i + 1), R.px(c), "mono", 10, T.YELLOW, "center")
        if len(self.pending) > 1:
            pygame.draw.lines(surf, T.YELLOW, False, [R.px(c) for c in self.pending], 1)
        R.draw_thief(surf, m.start, False)
        hover = R.cell_at(pygame.mouse.get_pos())
        if hover:
            pygame.draw.rect(surf, T.CYAN, R.cell_rect(hover), 1)

        rect = pygame.Rect(960, 84, 290, 622)
        T.panel(surf, rect, "SECURITY CONTROLS")
        for w in self.widgets[1:]:
            w.draw(surf)
        box = pygame.Rect(rect.x + 16, 470, rect.w - 32, 110)
        pygame.draw.rect(surf, T.PANEL_LIGHT, box)
        pygame.draw.rect(surf, T.BORDER, box, 1)
        self._wrap(surf, self.status, box.inflate(-16, -16))
        info = [f"GUARDS   {len(self.scenario.guards)}", f"CAMERAS  {len(self.scenario.cameras)}"]
        for i, ln in enumerate(info):
            T.text(surf, ln, (rect.x + 24, 598 + i * 20), "mono", 13, T.CYAN)
        T.text(surf, "Right-click / Enter = finish guard", (rect.x + 24, 650), "mono", 11, T.TEXT_FAINT)

    def _wrap(self, surf, msg, rect):
        f = T.font("mono", 13)
        line, y = "", rect.y
        for wd in msg.split():
            test = (line + " " + wd).strip()
            if f.size(test)[0] > rect.w:
                T.text(surf, line, (rect.x, y), "mono", 13, T.TEXT)
                y += 19
                line = wd
            else:
                line = test
        if line:
            T.text(surf, line, (rect.x, y), "mono", 13, T.TEXT)

