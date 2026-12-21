"""Minimal widgets: buttons and option cyclers in the sample's style."""
from __future__ import annotations

import pygame

from heist.ui import theme as T


class Button:
    def __init__(self, rect, label, on_click=None, primary=False, size=19, kind="body"):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.on_click = on_click
        self.primary = primary
        self.enabled = True
        self.active = False       # highlighted (e.g. a selected tool)
        self.size = size
        self.kind = kind

    def draw(self, surf):
        hover = self.enabled and self.rect.collidepoint(pygame.mouse.get_pos())
        if self.primary and self.enabled:
            fill = (255, 80, 150) if hover else T.PINK
            pygame.draw.rect(surf, fill, self.rect)
            col = (40, 10, 25)
            T.corner_brackets(surf, self.rect.inflate(-8, -8), (255, 150, 190), 6, 1)
        else:
            fill = T.PANEL_LIGHT if (hover or self.active) else T.PANEL
            pygame.draw.rect(surf, fill, self.rect)
            border = T.PINK if self.active else (T.BORDER_LIGHT if hover else T.BORDER)
            pygame.draw.rect(surf, border, self.rect, 1)
            col = T.TEXT if self.enabled else T.TEXT_FAINT
        T.text(surf, self.label, self.rect.center, self.kind, self.size, col, "center")

    def handle(self, ev) -> bool:
        if (ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and self.enabled
                and self.rect.collidepoint(ev.pos)):
            if self.on_click:
                self.on_click()
            return True
        return False


class Cycler:
    """LABEL   < value >   -- click the arrows (or the value) to change."""

    def __init__(self, rect, label, options, index=0, on_change=None, fmt=str):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.options = list(options)
        self.index = index
        self.on_change = on_change
        self.fmt = fmt
        h = self.rect.h
        self.left = pygame.Rect(self.rect.right - 150, self.rect.y, h, h)
        self.right = pygame.Rect(self.rect.right - h, self.rect.y, h, h)

    @property
    def value(self):
        return self.options[self.index]

    def set_value(self, v):
        if v in self.options:
            self.index = self.options.index(v)

    def draw(self, surf):
        T.text(surf, self.label, (self.rect.x, self.rect.centery), "mono", 14, T.TEXT_DIM, "midleft")
        for r, ch in ((self.left, "<"), (self.right, ">")):
            hover = r.collidepoint(pygame.mouse.get_pos())
            pygame.draw.rect(surf, T.PANEL_LIGHT if hover else T.PANEL, r)
            pygame.draw.rect(surf, T.BORDER_LIGHT if hover else T.BORDER, r, 1)
            T.text(surf, ch, r.center, "mono", 16, T.TEXT, "center")
        mid = (self.left.right + self.right.left) // 2
        T.text(surf, self.fmt(self.value), (mid, self.rect.centery), "mono", 14, T.CYAN, "center")

    def handle(self, ev) -> bool:
        if ev.type != pygame.MOUSEBUTTONDOWN or ev.button not in (1, 4, 5):
            return False
        if not self.rect.collidepoint(ev.pos):
            return False
        step = 0
        if ev.button == 4:
            step = 1
        elif ev.button == 5:
            step = -1
        elif self.left.collidepoint(ev.pos):
            step = -1
        elif self.right.collidepoint(ev.pos) or ev.pos[0] > self.left.right:
            step = 1
        if step:
            self.index = (self.index + step) % len(self.options)
            if self.on_change:
                self.on_change(self.value)
            return True
        return False
