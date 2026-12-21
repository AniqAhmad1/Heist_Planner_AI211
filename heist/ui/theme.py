"""Colours, fonts and background drawing for the blueprint look."""
from __future__ import annotations

import math
from pathlib import Path

import pygame

WIDTH, HEIGHT = 1280, 720

BG = (20, 12, 34)
BG_GRID = (36, 24, 56)
BG_GRID_MAJOR = (46, 31, 70)
RING = (88, 56, 122)
PANEL = (29, 19, 46)
PANEL_LIGHT = (40, 27, 62)
BORDER = (104, 70, 142)
BORDER_LIGHT = (150, 110, 190)
PINK = (255, 45, 122)
PINK_DARK = (150, 30, 80)
CYAN = (46, 222, 208)
CYAN_DIM = (30, 130, 125)
ORANGE = (255, 140, 60)
RED = (232, 62, 92)
YELLOW = (255, 210, 80)
GREEN = (80, 230, 140)
TEXT = (242, 228, 246)
TEXT_DIM = (160, 140, 182)
TEXT_FAINT = (110, 92, 136)
FLOOR = (27, 17, 44)
FLOOR_LINE = (38, 26, 60)
WALL = (150, 100, 200)
WALL_DIM = (98, 64, 138)
SHADOW = (14, 8, 24)

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
_fonts: dict = {}


def font(kind: str, size: int) -> pygame.font.Font:
    """kind: title (condensed bold), body, mono."""
    key = (kind, size)
    if key not in _fonts:
        name = {"title": "BarlowCondensed-Bold.ttf",
                "semi": "BarlowCondensed-SemiBold.ttf",
                "body": "Barlow-Medium.ttf",
                "mono": "IBMPlexMono-Medium.ttf"}[kind]
        path = FONT_DIR / name
        try:
            _fonts[key] = pygame.font.Font(str(path), size)
        except (FileNotFoundError, OSError):
            _fonts[key] = pygame.font.SysFont("consolas" if kind == "mono" else "arial", size,
                                              bold=kind == "title")
    return _fonts[key]


def text(surf, s, pos, kind="body", size=18, color=TEXT, anchor="topleft"):
    img = font(kind, size).render(str(s), True, color)
    r = img.get_rect(**{anchor: pos})
    surf.blit(img, r)
    return r


def corner_brackets(surf, rect, color, length=12, width=2):
    """The little corner marks used around panels in the sample design."""
    x0, y0, x1, y1 = rect.left, rect.top, rect.right - 1, rect.bottom - 1
    for (cx, cy, dx, dy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        pygame.draw.line(surf, color, (cx, cy), (cx + dx * length, cy), width)
        pygame.draw.line(surf, color, (cx, cy), (cx, cy + dy * length), width)


def panel(surf, rect, title=None, brackets=False, fill=PANEL):
    pygame.draw.rect(surf, fill, rect)
    pygame.draw.rect(surf, BORDER, rect, 1)
    if brackets:
        corner_brackets(surf, rect.inflate(6, 6), BORDER_LIGHT)
    if title:
        text(surf, title, (rect.x + 16, rect.y + 14), "mono", 14, TEXT_DIM)
        pygame.draw.line(surf, BORDER, (rect.x + 16, rect.y + 40), (rect.right - 16, rect.y + 40))


_bg_cache: dict = {}


def background(surf, rings=True, centre=None, seed_marks=True):
    """Dark blueprint grid with radar rings and crosshair, cached per size."""
    key = (surf.get_size(), rings, centre)
    if key not in _bg_cache:
        w, h = surf.get_size()
        bg = pygame.Surface((w, h))
        bg.fill(BG)
        for x in range(0, w, 32):
            pygame.draw.line(bg, BG_GRID_MAJOR if x % 128 == 0 else BG_GRID, (x, 0), (x, h))
        for y in range(0, h, 32):
            pygame.draw.line(bg, BG_GRID_MAJOR if y % 128 == 0 else BG_GRID, (0, y), (w, y))
        if rings:
            cx, cy = centre or (w // 2, h // 2)
            for r in range(120, int(math.hypot(w, h) / 1.4), 70):
                pygame.draw.circle(bg, RING, (cx, cy), r, 1)
            for ang in (45, 135, 225, 315):
                a = math.radians(ang)
                pygame.draw.line(bg, (40, 110, 115), (cx, cy),
                                 (cx + math.cos(a) * w, cy + math.sin(a) * w), 1)
            pygame.draw.line(bg, RING, (0, cy), (w, cy), 1)
            pygame.draw.line(bg, RING, (cx, 0), (cx, h), 1)
            for k in range(-12, 13):
                if abs(k) < 2:
                    continue
                x = cx + k * 26
                pygame.draw.line(bg, RING, (x, cy - 7), (x, cy + 7), 1)
                y = cy + k * 26
                pygame.draw.line(bg, RING, (cx - 7, y), (cx + 7, y), 1)
        if seed_marks:
            for x in range(84, w, 252):
                for y in range(84, h, 252):
                    pygame.draw.line(bg, ORANGE, (x - 6, y), (x + 6, y), 1)
                    pygame.draw.line(bg, ORANGE, (x, y - 6), (x, y + 6), 1)
        _bg_cache[key] = bg
    surf.blit(_bg_cache[key], (0, 0))


def header(surf, title, right_text=None, icon=True):
    r = pygame.Rect(0, 0, surf.get_width(), 62)
    pygame.draw.rect(surf, PANEL, r)
    pygame.draw.line(surf, BORDER, (0, 61), (r.w, 61))
    x = 24
    if icon:
        ic = pygame.Rect(24, 17, 28, 28)
        pygame.draw.rect(surf, BORDER, ic, 1)
        pygame.draw.rect(surf, BORDER, (ic.x + 4, ic.y + 4, 10, 8), 1)
        pygame.draw.rect(surf, BORDER, (ic.x + 4, ic.y + 15, 20, 9), 1)
        x = 64
    text(surf, title, (x, 31), "title", 34, TEXT, "midleft")
    if right_text:
        text(surf, right_text, (r.w - 24, 31), "body", 16, TEXT_DIM, "midright")
