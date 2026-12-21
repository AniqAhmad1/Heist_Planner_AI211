"""Basic correctness checks. Run with:  python -m pytest -q"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from heist.agents import BFSThief, HeistAIThief, run_episode  # noqa: E402
from heist.maps import Scenario, grand_museum, random_museum  # noqa: E402
from heist.predictor import PatrolPredictor  # noqa: E402
from heist.search.astar import RiskModel, space_time_astar  # noqa: E402
from heist.search.bfs import bfs_path, heist_reachable  # noqa: E402
from heist.search.minimax import Encounter, EncounterState  # noqa: E402
from heist.world import World  # noqa: E402


def test_grand_museum_reachable():
    for p in "AB":
        assert heist_reachable(grand_museum(p).museum)


def test_bfs_path_is_shortest_and_connected():
    m = grand_museum().museum
    path = bfs_path(m, m.start, m.artifact)
    assert path[0] == m.start and path[-1] == m.artifact
    for a, b in zip(path, path[1:]):
        assert abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1
    assert len(path) - 1 == m.distance_map([m.start])[m.artifact]


def test_astar_heuristics_agree_on_cost():
    """Admissible heuristics must give the same optimal cost (only nodes differ)."""
    sc = grand_museum("A")
    w = World(sc)
    pred = PatrolPredictor(w.museum, len(w.guards), w.cameras)
    pred.give_full_intel(w.guards)
    costs = {}
    for h in ("zero", "manhattan", "bfs"):
        risk = RiskModel(w.museum, pred, w.cameras, len(w.guards))
        res = space_time_astar(w.museum, w.thief, 0, False, risk, heuristic=h)
        assert res.found
        costs[h] = res.cost
    assert costs["zero"] == costs["manhattan"] == costs["bfs"]


def test_minimax_and_alphabeta_return_same_value():
    m = grand_museum().museum
    for depth in (2, 4, 6):
        for thief, guard in [((7, 13), (10, 13)), ((13, 9), (13, 11)), ((6, 16), (8, 16))]:
            enc = Encounter(m, lambda p, f: None, lambda t: set(), depth=depth)
            s = EncounterState(thief, guard, 180.0, 0, False)
            values = {meth: enc.decide(s, meth) for meth in ("minimax", "alphabeta", "alphabeta_ordered")}
            v = {k: r.value for k, r in values.items()}
            assert math.isclose(v["minimax"], v["alphabeta"]) and math.isclose(v["minimax"], v["alphabeta_ordered"])
            assert values["alphabeta"].nodes <= values["minimax"].nodes


def test_period_detection_from_casing():
    sc = grand_museum("A")
    w = World(sc)
    pred = PatrolPredictor(w.museum, len(w.guards), w.cameras)
    pred.case_the_joint(w.guards, 60)
    for g in w.guards:
        assert pred.tracks[g.gid].period == g.period
        for t in range(0, 50, 7):
            assert pred.predict(g.gid, t).pos == g.patrol_pos(t)


def test_heist_ai_beats_both_patrols_with_casing():
    for p in "AB":
        _w, r = run_episode(grand_museum(p), HeistAIThief(casing=60))
        assert r["success"], r


def test_bfs_baseline_gets_caught_on_demo_map():
    _w, r = run_episode(grand_museum("A"), BFSThief())
    assert r["detected"]


def test_random_museum_is_deterministic_and_roundtrips(tmp_path):
    a = random_museum(7)
    b = random_museum(7)
    assert a.museum.to_ascii() == b.museum.to_ascii()
    f = tmp_path / "s.json"
    a.save(f)
    c = Scenario.load(f)
    assert c.museum.to_ascii() == a.museum.to_ascii()
    assert len(c.guards) == len(a.guards)
