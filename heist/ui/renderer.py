"""Draws a museum as a dark blueprint floor plan (rooms, doors, decor),
plus guards, cameras, vision cones, paths and the risk overlay."""
from __future__ import annotations

import math

import pygame

from heist.ui import theme as T


class MapRenderer:
    def __init__(self, museum, area: pygame.Rect):
        self.m = museum
        self.cell = max(12, min(area.w // museum.width, area.h // museum.height))
        w, h = self.cell * museum.width, self.cell * museum.height
        self.origin = (area.x + (area.w - w) // 2, area.y + (area.h - h) // 2)
        self.rect = pygame.Rect(self.origin, (w, h))
        self._static = None
        self._cone_poly: dict = {}

    # ------------------------------------------------------------ helpers
    def px(self, c):
        """Centre of a cell in screen pixels."""
        return (self.origin[0] + c[0] * self.cell + self.cell // 2,
                self.origin[1] + c[1] * self.cell + self.cell // 2)

    def cell_rect(self, c):
        return pygame.Rect(self.origin[0] + c[0] * self.cell, self.origin[1] + c[1] * self.cell,
                           self.cell, self.cell)

    def cell_at(self, pos):
        x = (pos[0] - self.origin[0]) // self.cell
        y = (pos[1] - self.origin[1]) // self.cell
        if 0 <= x < self.m.width and 0 <= y < self.m.height:
            return (int(x), int(y))
        return None

    def invalidate(self):
        self._static = None
        self._cone_poly.clear()

    # ------------------------------------------------------------- static
    def draw_static(self, surf):
        if self._static is None:
            self._static = self._build_static(surf.get_size())
        surf.blit(self._static, (0, 0))

    def _build_static(self, size):
        m, cs = self.m, self.cell
        s = pygame.Surface(size, pygame.SRCALPHA)
        floor = m.floor | m.obstacles
        # floor with a faint inner grid
        for c in floor:
            r = self.cell_rect(c)
            pygame.draw.rect(s, T.FLOOR, r)
            pygame.draw.rect(s, T.FLOOR_LINE, r, 1)
        for c in m.shadows:
            r = self.cell_rect(c)
            pygame.draw.rect(s, T.SHADOW, r)
            for k in range(3, cs, 6):
                pygame.draw.line(s, (40, 26, 62), (r.x + k, r.y + 2), (r.x + 2, r.y + k), 1)
        # restricted zone: red hatching (laser grid)
        for c in m.restricted:
            r = self.cell_rect(c)
            pygame.draw.rect(s, (60, 14, 34), r)
            for k in range(0, cs * 2, 6):
                pygame.draw.line(s, (170, 40, 70), (r.x + max(0, k - cs), r.y + min(cs, k)),
                                 (r.x + min(cs, k), r.y + max(0, k - cs)), 1)
        self._draw_room_decor(s)
        # double walls along every floor edge that touches a wall
        for c in floor:
            x, y = c
            r = self.cell_rect(c)
            for (nx, ny), a, b, o in (((x, y - 1), r.topleft, r.topright, (0, -1)),
                                      ((x, y + 1), r.bottomleft, r.bottomright, (0, 1)),
                                      ((x - 1, y), r.topleft, r.bottomleft, (-1, 0)),
                                      ((x + 1, y), r.topright, r.bottomright, (1, 0))):
                if (nx, ny) in floor or (nx, ny) in m.exits:
                    continue
                pygame.draw.line(s, T.WALL, a, b, 2)
                off = (o[0] * 5, o[1] * 5)
                pygame.draw.line(s, T.WALL_DIM, (a[0] + off[0], a[1] + off[1]),
                                 (b[0] + off[0], b[1] + off[1]), 1)
        # doors: red crossed boxes where a door meets a room
        for c in m.doors:
            if c in m.exits:
                continue
            touching = sum(1 for n in m.neighbors(c) if n not in m.doors)
            if touching == 0:
                continue
            r = self.cell_rect(c).inflate(-cs * 0.3, -cs * 0.3)
            pygame.draw.rect(s, (90, 22, 46), r)
            pygame.draw.rect(s, (200, 60, 90), r, 1)
            pygame.draw.line(s, (200, 60, 90), r.topleft, r.bottomright, 1)
            pygame.draw.line(s, (200, 60, 90), r.topright, r.bottomleft, 1)
        # obstacles: display cases and pillars
        for c in m.obstacles:
            room = m.room_of(c)
            r = self.cell_rect(c).inflate(-cs * 0.25, -cs * 0.25)
            if room and room.kind == "rotunda":
                pygame.draw.circle(s, T.FLOOR, r.center, r.w // 2)
                pygame.draw.circle(s, T.WALL, r.center, r.w // 2, 2)
            else:
                pygame.draw.rect(s, (36, 22, 58), r)
                pygame.draw.rect(s, T.WALL, r, 1)
                cx, cy = r.center
                d = r.w // 4
                col = T.PINK if room and room.kind == "vault" else T.TEXT_DIM
                pygame.draw.polygon(s, col, [(cx, cy - d), (cx + d, cy), (cx, cy + d), (cx - d, cy)], 1)
        # exits
        for e in m.exits:
            r = self.cell_rect(e)
            pygame.draw.rect(s, (16, 60, 58), r)
            pygame.draw.rect(s, T.CYAN, r, 1)
        # room labels
        for room in m.rooms:
            if room.kind in ("helipad", "entrance"):
                continue
            cx, cy = room.center
            p = self.px((cx, room.y1 if room.kind == "gallery" else cy))
            if room.kind == "gallery":
                p = (p[0] + cs // 2 * ((room.x1 - room.x0) % 2), p[1] - cs)
            elif (room.x1 - room.x0) % 2:
                p = (p[0] + cs // 2, p[1])
            if room.kind == "vault":
                p = (p[0], p[1] - int(cs * 1.6))
            self._label(s, room.name, p)
        # outside labels (ENTRANCE / HELIPAD), as in the sample
        for room in m.rooms:
            if room.kind == "entrance":
                ex = min(m.exits, key=lambda e: abs(e[0] - room.x0) + abs(e[1] - room.y0))
                self._label(s, "ENTRANCE", (self.px(ex)[0] + cs, self.rect.bottom + 14
                                            if room.y1 >= m.height - 2 else self.px(room.center)[1]))
            if room.kind == "helipad":
                p = self.px(room.center)
                self._label(s, "HELIPAD", (p[0] + (cs // 2 if (room.x1 - room.x0) % 2 else 0),
                                           self.cell_rect((0, room.y0)).top - 12))
        return s

    def _label(self, s, name, centre):
        img = T.font("mono", max(10, self.cell // 2)).render(name, True, T.TEXT)
        r = img.get_rect(center=centre).inflate(10, 6)
        pygame.draw.rect(s, (24, 15, 38), r)
        pygame.draw.rect(s, T.BORDER, r, 1)
        s.blit(img, img.get_rect(center=r.center))

    def _draw_room_decor(self, s):
        cs = self.cell
        for room in self.m.rooms:
            x0, y0 = self.cell_rect((room.x0, room.y0)).topleft
            x1, y1 = self.cell_rect((room.x1, room.y1)).bottomright
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            rad = min(x1 - x0, y1 - y0) // 2
            if room.kind == "rotunda":
                for k, col in ((0, T.WALL_DIM), (cs * 0.8, T.WALL_DIM), (rad - cs * 1.6, T.BORDER)):
                    pygame.draw.circle(s, col, (cx, cy), int(rad - k), 1)
            elif room.kind == "helipad":
                pygame.draw.circle(s, T.WALL_DIM, (cx, cy), int(rad * 0.8), 2)
                d = int(rad * 0.5)
                pygame.draw.line(s, T.WALL_DIM, (cx - d, cy - d), (cx + d, cy + d), 3)
                pygame.draw.line(s, T.WALL_DIM, (cx + d, cy - d), (cx - d, cy + d), 3)
            elif room.kind == "vault":
                c = cs
                pts = [(x0 + c, y0 + 4), (x1 - c, y0 + 4), (x1 - 4, y0 + c), (x1 - 4, y1 - c),
                       (x1 - c, y1 - 4), (x0 + c, y1 - 4), (x0 + 4, y1 - c), (x0 + 4, y0 + c)]
                pygame.draw.polygon(s, T.BORDER, pts, 1)
            elif room.kind == "gallery":
                for x in range(x0 + cs, x1 - cs // 2, cs * 2):
                    pygame.draw.circle(s, T.WALL_DIM, (x, y1 - 6), 2)
                    pygame.draw.circle(s, T.WALL_DIM, (x, y0 + 6), 2)

    # -------------------------------------------------------------- cones
    def cone_polygon(self, origin, facing, rng, half_fov):
        key = (origin, round(facing) % 360, rng, half_fov)
        if key in self._cone_poly:
            return self._cone_poly[key]
        ox, oy = origin[0] + 0.5, origin[1] + 0.5
        pts = [self.px(origin)]
        a0, a1 = facing - half_fov, facing + half_fov
        steps = max(8, int((a1 - a0) / 3))
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            dx, dy = math.cos(a), math.sin(a)
            d = 0.0
            while d < rng + 0.5:
                d += 0.08
                cx, cy = int(ox + dx * d), int(oy + dy * d)
                if (cx, cy) != origin and self.m.opaque((cx, cy)):
                    break
            pts.append((self.origin[0] + (ox + dx * d) * self.cell,
                        self.origin[1] + (oy + dy * d) * self.cell))
        self._cone_poly[key] = pts
        return pts

    def draw_cone(self, surf, origin, facing, rng, half_fov, color, alpha=90):
        pts = self.cone_polygon(origin, facing, rng, half_fov)
        overlay = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        pygame.draw.polygon(overlay, (*color, alpha), pts)
        pygame.draw.polygon(overlay, (*color, min(255, alpha + 90)), pts, 1)
        surf.blit(overlay, (0, 0))

    # ------------------------------------------------------------ actors
    def draw_guard(self, surf, pos, facing, state, gid=None):
        p = self.px(pos)
        r = max(5, self.cell // 3)
        col = {"patrol": T.RED, "suspicious": T.YELLOW, "returning": T.ORANGE}.get(state, T.RED)
        pygame.draw.circle(surf, (*col, 80), p, r + 4)
        pygame.draw.circle(surf, col, p, r)
        a = math.radians(facing)
        pygame.draw.line(surf, (255, 230, 235), p, (p[0] + math.cos(a) * r, p[1] + math.sin(a) * r), 2)
        if state == "suspicious":
            T.text(surf, "!", (p[0], p[1] - r - 2), "title", 18, T.YELLOW, "midbottom")
        if gid is not None:
            T.text(surf, f"G{gid}", (p[0] + r + 1, p[1] + r - 2), "mono", 10, T.TEXT_DIM, "topleft")

    def draw_camera(self, surf, pos, angle):
        p = self.px(pos)
        r = pygame.Rect(0, 0, self.cell * 0.55, self.cell * 0.55)
        r.center = p
        pygame.draw.rect(surf, T.ORANGE, r)
        a = math.radians(angle)
        pygame.draw.line(surf, T.ORANGE, p, (p[0] + math.cos(a) * self.cell * 0.6,
                                             p[1] + math.sin(a) * self.cell * 0.6), 3)

    def draw_thief(self, surf, pos, has_artifact):
        p = self.px(pos)
        r = max(6, self.cell // 3)
        pygame.draw.circle(surf, (*T.CYAN, 60), p, r + 6)
        pts = [(p[0], p[1] - r - 2), (p[0] + r, p[1] + r), (p[0] - r, p[1] + r)]
        pygame.draw.polygon(surf, T.CYAN, pts)
        if has_artifact:
            self._gem(surf, (p[0] + r, p[1] - r), r // 2 + 2)

    def draw_artifact(self, surf, pos):
        self._gem(surf, self.px(pos), max(6, self.cell // 3))

    def _gem(self, surf, p, d):
        pts = [(p[0], p[1] - d), (p[0] + d, p[1]), (p[0], p[1] + d), (p[0] - d, p[1])]
        pygame.draw.polygon(surf, T.PINK, pts)
        pygame.draw.polygon(surf, (255, 200, 225), pts, 1)

    def draw_marker_x(self, surf, pos, color=T.RED, label=None):
        p = self.px(pos)
        d = self.cell // 3
        pygame.draw.line(surf, color, (p[0] - d, p[1] - d), (p[0] + d, p[1] + d), 3)
        pygame.draw.line(surf, color, (p[0] + d, p[1] - d), (p[0] - d, p[1] + d), 3)
        if label:
            img = T.font("mono", 11).render(label, True, T.TEXT)
            r = img.get_rect(midleft=(p[0] + d + 8, p[1])).inflate(8, 4)
            pygame.draw.rect(surf, (24, 15, 38), r)
            pygame.draw.rect(surf, T.BORDER, r, 1)
            surf.blit(img, img.get_rect(center=r.center))

    # -------------------------------------------------------------- paths
    def draw_path(self, surf, cells, color, width=3, dashed=False, tick_labels=None, t0=0):
        if len(cells) < 2:
            return
        pts = [self.px(c) for c in cells]
        if dashed:
            for a, b in zip(pts, pts[1:]):
                if a == b:
                    continue
                mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                pygame.draw.line(surf, color, a, (mx, my), width)
        else:
            pygame.draw.lines(surf, color, False, pts, width)
        if tick_labels:
            last = None
            for i, c in enumerate(cells):
                if i % tick_labels == 0 and c != last:
                    p = self.px(c)
                    pygame.draw.circle(surf, color, p, 5)
                    T.text(surf, f"t{t0 + i}", (p[0] + 6, p[1] + 4), "mono", 11, color)
                    last = c

    def draw_risk(self, surf, risk: dict, max_risk=10.0):
        overlay = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        for c, v in risk.items():
            if v <= 0 or not self.m.passable(c):
                continue
            k = min(1.0, v / max_risk)
            col = (255, 45, 122, int(25 + 45 * k)) if v >= 8 else (190, 90, 255, int(20 + 40 * k))
            pygame.draw.rect(overlay, col, self.cell_rect(c).inflate(-2, -2))
        surf.blit(overlay, (0, 0))
