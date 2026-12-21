"""Benchmark screen: runs the three thieves on many seeded random museums."""
from __future__ import annotations

import csv
import threading
import time
from pathlib import Path

import pygame

from heist.agents import BFSThief, GreedyThief, HeistAIThief, run_episode
from heist.maps import random_museum
from heist.ui import theme as T
from heist.ui.plan_screen import INTEL
from heist.ui.widgets import Button, Cycler

RESULTS = Path(__file__).resolve().parents[2] / "results"
COLORS = {"BFS": T.RED, "Greedy": T.ORANGE, "HEIST-AI": T.CYAN}


class BenchmarkScreen:
    def __init__(self, app):
        self.app = app
        self.back = Button((1150, 12, 110, 38), "BACK", self.leave, size=17)
        x, w = 60, 330
        self.c_seeds = Cycler((x + 20, 160, w - 40, 26), "SEEDS", [5, 10, 20, 30, 50], 1)
        self.c_guards = Cycler((x + 20, 196, w - 40, 26), "GUARDS", [1, 2, 3, 4], 2)
        self.c_lam = Cycler((x + 20, 232, w - 40, 26), "LAMBDA", [0, 1, 2, 5, 10, 20], 3)
        self.c_intel = Cycler((x + 20, 268, w - 40, 26), "INTEL", list(INTEL), 2)
        self.btn = Button((x + 20, 318, w - 40, 44), "RUN BENCHMARK", self.start, primary=True)
        self.widgets = [self.back, self.c_seeds, self.c_guards, self.c_lam, self.c_intel, self.btn]
        self.rows: list[dict] = []
        self.progress = 0.0
        self.running = False
        self.stop = False
        self.saved = ""

    def leave(self):
        self.stop = True
        self.app.back()

    def start(self):
        if self.running:
            return
        self.rows, self.progress, self.running, self.stop, self.saved = [], 0.0, True, False, ""
        args = (self.c_seeds.value, self.c_guards.value, float(self.c_lam.value),
                INTEL[self.c_intel.value])
        threading.Thread(target=self._work, args=args, daemon=True).start()

    def _work(self, n_seeds, n_guards, lam, intel):
        makers = [BFSThief, GreedyThief, lambda: HeistAIThief(lam=lam, **intel)]
        total = n_seeds * len(makers)
        done = 0
        for seed in range(n_seeds):
            sc = random_museum(seed, n_guards=4, n_cameras=2).with_guard_count(n_guards)
            for mk in makers:
                if self.stop:
                    return
                _w, r = run_episode(sc, mk())
                r["seed"] = seed
                self.rows.append(r)
                done += 1
                self.progress = done / total
        RESULTS.mkdir(exist_ok=True)
        path = RESULTS / f"benchmark_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        with open(path, "w", newline="") as f:
            fields = list(dict.fromkeys(k for r in self.rows for k in r))
            wr = csv.DictWriter(f, fieldnames=fields, restval="")
            wr.writeheader()
            wr.writerows(self.rows)
        self.saved = f"saved {path.relative_to(RESULTS.parent)}"
        self.running = False

    def summary(self):
        out = {}
        for name in ("BFS", "Greedy", "HEIST-AI"):
            rs = [r for r in self.rows if r["agent"] == name]
            if not rs:
                continue
            ok = [r for r in rs if r["success"]]
            out[name] = {
                "runs": len(rs),
                "success": len(ok) / len(rs),
                "detected": sum(r["detected"] for r in rs) / len(rs),
                "path": sum(r["path_length"] for r in ok) / len(ok) if ok else 0,
                "replans": sum(r["replans"] for r in rs) / len(rs),
                "nodes": sum(r["nodes"] for r in rs) / len(rs),
                "ms": sum(r["think_time"] for r in rs) / len(rs) * 1000,
            }
        return out

    def handle(self, ev):
        for w in self.widgets:
            if w.handle(ev):
                return
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.leave()

    def update(self, dt):
        self.btn.enabled = not self.running
        self.btn.label = "RUNNING ..." if self.running else "RUN BENCHMARK"

    def draw(self, surf):
        T.background(surf, rings=False)
        T.header(surf, "BENCHMARK")
        self.back.draw(surf)
        left = pygame.Rect(60, 90, 330, 600)
        T.panel(surf, left, "SETTINGS")
        for w in self.widgets[1:]:
            w.draw(surf)
        notes = ["Random museums from fixed seeds,",
                 "so every thief faces the same maps.",
                 "Only maps an all-knowing planner",
                 "can solve risk-free are used.", "",
                 "BFS     ignores guards",
                 "Greedy  avoids cones it sees now",
                 "HEIST-AI  prediction + A* + minimax"]
        for i, ln in enumerate(notes):
            T.text(surf, ln, (left.x + 20, 390 + i * 20), "mono", 12, T.TEXT_DIM)
        # progress bar
        bar = pygame.Rect(left.x + 20, 640, left.w - 40, 14)
        pygame.draw.rect(surf, T.PANEL_LIGHT, bar)
        pygame.draw.rect(surf, T.CYAN, (bar.x, bar.y, bar.w * self.progress, bar.h))
        pygame.draw.rect(surf, T.BORDER, bar, 1)
        T.text(surf, self.saved or f"{self.progress:.0%}", (bar.x, bar.bottom + 8), "mono", 11,
               T.TEXT_DIM)

        right = pygame.Rect(420, 90, 800, 600)
        T.panel(surf, right, "RESULTS")
        summ = self.summary()
        cols = [("THIEF", 0), ("RUNS", 150), ("SUCCESS", 230), ("DETECTED", 330),
                ("PATH", 440), ("REPLANS", 520), ("NODES", 610), ("THINK MS", 700)]
        y = right.y + 60
        for label, dx in cols:
            T.text(surf, label, (right.x + 24 + dx, y), "mono", 13, T.TEXT_DIM)
        for i, (name, s) in enumerate(summ.items()):
            yy = y + 30 + i * 28
            vals = [name, s["runs"], f"{s['success']:.0%}", f"{s['detected']:.0%}",
                    f"{s['path']:.1f}" if s['path'] else "-", f"{s['replans']:.1f}", f"{s['nodes']:,.0f}", f"{s['ms']:.0f}"]
            for (label, dx), v in zip(cols, vals):
                T.text(surf, v, (right.x + 24 + dx, yy), "mono", 15,
                       COLORS[name] if label == "THIEF" else T.TEXT)
        # success-rate bars
        base = right.y + 260
        T.text(surf, "SUCCESS RATE", (right.x + 24, base), "mono", 13, T.TEXT_DIM)
        for i, name in enumerate(("BFS", "Greedy", "HEIST-AI")):
            yy = base + 36 + i * 72
            T.text(surf, name, (right.x + 24, yy + 14), "mono", 15, COLORS[name], "midleft")
            full = pygame.Rect(right.x + 150, yy, 600, 28)
            pygame.draw.rect(surf, T.PANEL_LIGHT, full)
            pygame.draw.rect(surf, T.BORDER, full, 1)
            if name in summ:
                v = summ[name]["success"]
                pygame.draw.rect(surf, COLORS[name], (full.x, full.y, full.w * v, full.h))
                T.text(surf, f"{v:.0%}", (full.x + full.w * v + 8, full.centery), "mono", 14,
                       T.TEXT, "midleft")
