"""Breadth-first search.

Used for: reachability checks on a map, the nearest exit from any cell,
distance maps for the heuristic and the minimax evaluation, and as the
naive baseline planner that ignores guards.
"""
from __future__ import annotations

from collections import deque


def bfs_distances(museum, sources) -> dict:
    """Multi-source BFS. Returns {cell: steps to nearest source}."""
    dist = {}
    q = deque()
    for s in sources:
        if museum.passable(s):
            dist[s] = 0
            q.append(s)
    while q:
        c = q.popleft()
        for n in museum.neighbors(c):
            if n not in dist:
                dist[n] = dist[c] + 1
                q.append(n)
    return dist


def bfs_path(museum, start, goal, blocked=frozenset(), stats=None):
    """Shortest path from start to goal avoiding `blocked` cells.

    Returns the list of cells from start to goal (inclusive) or None.
    If `stats` is a dict, the number of expanded nodes is added to it.
    """
    if start == goal:
        return [start]
    parent = {start: None}
    q = deque([start])
    expanded = 0
    while q:
        c = q.popleft()
        expanded += 1
        for n in museum.neighbors(c):
            if n in parent or (n in blocked and n != goal):
                continue
            parent[n] = c
            if n == goal:
                path = [n]
                while parent[path[-1]] is not None:
                    path.append(parent[path[-1]])
                if stats is not None:
                    stats["nodes"] = stats.get("nodes", 0) + expanded
                return path[::-1]
            q.append(n)
    if stats is not None:
        stats["nodes"] = stats.get("nodes", 0) + expanded
    return None


def heist_reachable(museum) -> bool:
    """True if the artifact is reachable from the start and an exit from it."""
    d = bfs_distances(museum, [museum.start])
    if museum.artifact not in d:
        return False
    return any(e in d for e in museum.exits)


def nearest_exit(museum, cell):
    """The exit closest to `cell` by walking distance (or None)."""
    d = bfs_distances(museum, [cell])
    best = None
    for e in museum.exits:
        if e in d and (best is None or d[e] < d[best]):
            best = e
    return best
