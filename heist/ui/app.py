"""Pygame application: screen stack, main menu and the help screen."""
from __future__ import annotations

import pygame

from heist.ui import theme as T
from heist.ui.widgets import Button


class App:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Heist Planner — HEIST-AI")
        flags = pygame.SCALED | pygame.RESIZABLE
        self.surface = pygame.display.set_mode((T.WIDTH, T.HEIGHT), flags)
        self.clock = pygame.time.Clock()
        self.stack = [MenuScreen(self)]
        self.custom_scenario = None
        self.running = True

    def push(self, screen):
        self.stack.append(screen)

    def back(self):
        if len(self.stack) > 1:
            self.stack.pop()
        else:
            self.running = False

    def quit(self):
        self.running = False

    def run(self):
        while self.running:
            dt = self.clock.tick(60) / 1000
            screen = self.stack[-1]
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    self.running = False
                else:
                    screen.handle(ev)
            screen = self.stack[-1]
            screen.update(dt)
            screen.draw(self.surface)
            pygame.display.flip()
        pygame.quit()


class MenuScreen:
    def __init__(self, app):
        self.app = app
        w, h = 228, 40
        x = (T.WIDTH - w) // 2
        y0 = 266
        items = [("PLAY", self.play, True), ("COMPARE DEMO", self.demo, False),
                 ("BENCHMARK", self.bench, False), ("SECURITY CHIEF", self.chief, False),
                 ("HOW IT WORKS", self.help, False), ("QUIT", app.quit, False)]
        self.buttons = [Button((x, y0 + i * 49, w, h), label, fn, primary=p, size=18)
                        for i, (label, fn, p) in enumerate(items)]

    def play(self):
        from heist.ui.plan_screen import PlanScreen
        self.app.push(PlanScreen(self.app, self.app.custom_scenario))

    def demo(self):
        from heist.ui.plan_screen import PlanScreen
        s = PlanScreen(self.app)
        self.app.push(s)
        s.do_compare()

    def bench(self):
        from heist.ui.benchmark_screen import BenchmarkScreen
        self.app.push(BenchmarkScreen(self.app))

    def chief(self):
        from heist.ui.editor_screen import EditorScreen
        self.app.push(EditorScreen(self.app))

    def help(self):
        self.app.push(HelpScreen(self.app))

    def handle(self, ev):
        for b in self.buttons:
            if b.handle(ev):
                return
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.app.quit()

    def update(self, dt):
        pass

    def draw(self, surf):
        T.background(surf, centre=(T.WIDTH // 2, T.HEIGHT // 2 + 31))
        T.header(surf, "HEIST PLANNER", "AI-211  ·  HEIST-AI")
        box = pygame.Rect(0, 0, 272, 380)
        box.midtop = (T.WIDTH // 2, 182)
        pygame.draw.rect(surf, T.PANEL, box)
        pygame.draw.rect(surf, T.BORDER, box, 1)
        T.corner_brackets(surf, box, T.BORDER_LIGHT, 8, 1)
        T.text(surf, "MAIN MENU", (box.centerx, box.y + 34), "title", 30, T.TEXT, "center")
        pygame.draw.line(surf, T.BORDER, (box.x, box.y + 64), (box.right, box.y + 64))
        for b in self.buttons:
            b.draw(surf)
        T.text(surf, "An adaptive stealth agent: BFS · space-time A* · minimax with alpha-beta",
               (T.WIDTH // 2, T.HEIGHT - 28), "mono", 13, T.TEXT_FAINT, "center")


HELP = [
    ("THE PROBLEM", [
        "A thief must reach the artifact and then an exit without being detected.",
        "State (x, y, t, has_artifact). Actions N, S, E, W, WAIT. Guards walk cyclic",
        "patrols with vision cones, cameras sweep with fixed periods, lasers are restricted.",
    ]),
    ("BFS", [
        "Reachability checks, nearest exit, distance maps for the heuristic and the",
        "minimax evaluation, and the naive baseline thief that ignores guards.",
    ]),
    ("SPACE-TIME A*", [
        "Searches (x, y, t, has_artifact) with step cost g = 1 + λ·risk(x, y, t). Risk is high",
        "in predicted guard cones and camera sweeps at time t, and very high in lasers.",
        "Heuristic: BFS distance to the artifact plus artifact-to-exit (admissible).",
        "WAIT lets the thief hide in cover until a guard has passed.",
    ]),
    ("PATROL PREDICTION + REPLANNING", [
        "The thief only sees guards in line of sight. From sightings it finds each patrol's",
        "period and extrapolates. A surprise (guard not where predicted, camera period",
        "different from intel) invalidates the plan and A* runs again.",
    ]),
    ("MINIMAX + ALPHA-BETA", [
        "When an unpredictable guard is within 3 cells the encounter is a zero-sum game:",
        "MAX = thief, MIN = guard (patrol or approach). Depth-limited, alpha-beta pruning",
        "with move ordering. Leaves: goal distance, guard distance, visibility, cover.",
    ]),
    ("LEGEND", [
        "cyan triangle = thief   red dot + cone = guard   orange square = camera",
        "pink gem = artifact   cyan box = exit   red hatching = laser   dark cells = shadow",
        "dashed cyan = current plan   pink/purple cells = risk map at this tick",
    ]),
]


class HelpScreen:
    def __init__(self, app):
        self.app = app
        self.back = Button((1150, 12, 110, 38), "BACK", app.back, size=17)

    def handle(self, ev):
        if self.back.handle(ev):
            return
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.app.back()

    def update(self, dt):
        pass

    def draw(self, surf):
        T.background(surf, rings=False)
        T.header(surf, "HOW IT WORKS")
        self.back.draw(surf)
        box = pygame.Rect(120, 86, 1040, 610)
        T.panel(surf, box, brackets=True)
        y = box.y + 20
        for title, lines in HELP:
            T.text(surf, title, (box.x + 30, y), "title", 22, T.PINK)
            y += 28
            for ln in lines:
                T.text(surf, ln, (box.x + 30, y), "mono", 14, T.TEXT)
                y += 19
            y += 8
