# Heist Planner (HEIST-AI)

Heist Planner is a game in which an AI thief must reach an artifact and escape past patrolling guards, cameras and restricted zones. The agent uses BFS, risk-aware A* over space and time for stealth routing with replanning when patrols change, and minimax with alpha-beta pruning for close encounters with reactive guards.

AI-211 course project, Fall 2026, AI track. Group: Aniq Ahmad (2025139), Abdul Rehman (2025022), Mian Abdul Rehman (2025401), GIK Institute.

**Report:** [`report.pdf`](report.pdf) (IEEE double-column; the editable Word version is [`docs/report.docx`](docs/report.docx)).

![Plan screen](docs/screenshot_compare.png)

## Setup

Python 3.10 or newer.

```bash
pip install -r requirements.txt
python main.py                              # the game
python -m pytest -q                          # correctness tests
python experiments/run_experiments.py        # all experiments (about 3 minutes)
python experiments/run_experiments.py --quick
python experiments/run_experiments.py --only alphabeta
```

No dataset is needed. Every museum is either hand-built (`heist/maps.py`) or generated from a seed, so all results can be reproduced exactly.

## What's in the game

| Screen | What it does |
|---|---|
| **Play** | The plan screen. **Auto-Plan** runs the chosen thief and replays the heist on the blueprint with guard cones, camera sweeps, the current plan (dashed), the walked path (solid), the risk map and a tick timeline you can scrub. **Compare** runs BFS, Greedy and HEIST-AI on the same map. **Play Manual** lets you try the heist yourself with the arrow keys. |
| **Compare Demo** | The signature demo: open it, then switch MAP between GRAND A and GRAND B (same museum, two patrol patterns) and press COMPARE. |
| **Benchmark** | Runs all three thieves on seeded random museums and shows success rate, detections, path length, replans, nodes and think time. Saves a CSV in `results/`. |
| **Security Chief** | Design the security yourself: place guard patrols and cameras, check whether a risk-free route still exists, save the scenario to `scenarios/custom.json`, then let HEIST-AI try to beat it. |
| **How It Works** | A one-page summary of the algorithms and the map legend. |

Controls on the plan screen: `SPACE` run or pause, `←`/`→` step, `+`/`-` speed, `ESC` back.

Maps: **GRAND A** and **GRAND B** are the two patrol patterns of the signature demo. In B, the published period of the west-gallery camera is wrong, so the thief has to notice it and replan. **GRAND C** has an erratic vault guard that pauses at random, which is where minimax takes over. **RANDOM** is a seeded museum generator.

## Key results (30 seeded museums, 3 guards)

| Thief | Success | Mean path | Replans | Nodes | Time per run |
|---|---|---|---|---|---|
| BFS | 23% | 44.4 | 0 | 288 | 0.2 ms |
| Greedy | 27% | 44.8 | 66.9 | 11,566 | 7 ms |
| HEIST-AI (no casing) | 43% | 53.3 | 2.8 | 54,101 | 290 ms |
| HEIST-AI | 100% | 56.4 | 1.1 | 4,780 | 23 ms |

Alpha-beta with move ordering expands 201 nodes at depth 8, against 5,204 for plain minimax, and always returns the same value. See `results/` and the report for all tables and plots.

## Problem formulation

- **Grid:** 25 × 20 cells made of rooms, doors, display cases and pillars, shadows (cover), laser zones and exits.
- **State:** `(x, y, t, has_artifact)`. **Actions:** N, S, E, W, WAIT. Each action takes one tick.
- **Goal:** pick up the artifact, then stand on an exit.
- **Detection:** the thief is caught if it is inside a guard's vision cone (range 4, 100° field of view, line of sight) or a camera's sweep, if it enters a laser zone, or if a guard walks into it. A guard within 2 cells that can see the thief becomes *suspicious* and moves towards it.
- **Partial observability:** the thief only sees guards that are in its line of sight (range 8).

## Methods (`heist/search/`, `heist/predictor.py`, `heist/agents.py`)

1. **BFS** (`bfs.py`) checks that the artifact and an exit are reachable, finds the nearest exit, builds the distance maps used by the A* heuristic and the minimax evaluation, and is the naive baseline thief that ignores guards.
2. **Space-time A\*** (`astar.py`) searches `(x, y, t, has_artifact)` with step cost `g = 1 + λ·risk(x, y, t)`. Risk comes from predicted guard cones and camera sweeps at time `t`, cells near a predicted guard, and laser zones. The heuristic is the BFS distance to the artifact plus the artifact-to-exit distance (or Manhattan distance, for comparison). Both are admissible and consistent because every step costs at least 1. WAIT lets the thief hide until a guard passes.
3. **Patrol prediction and replanning** (`predictor.py`). Sightings `(t, position, facing)` are stored per guard. The smallest period `p` that explains all sightings is the patrol period, and future positions are read from a sighting with the same `t mod p`. Before a period is known, the guard could be anywhere it could have walked since it was last seen, extrapolated along its heading. Before the heist the thief can *case the joint*: it watches the museum for a number of ticks and learns the periods the same way. A surprise invalidates the plan and A* runs again. Surprises include a guard that isn't where it was predicted, a new guard, or a camera whose period differs from the intel.
4. **Erratic guards.** For a guard that pauses at random, the thief learns its route and pause rate and predicts the probability of each position along the route (binomial number of pauses). The A* risk is then the probability that a cell is seen.
5. **Minimax with alpha-beta** (`minimax.py`). When a guard within 5 cells can't be trusted to follow the model, the encounter becomes a two-player zero-sum game. That means a guard that is suspicious, off schedule, or unknown. MAX is the thief and MIN is the guard: patrol step, pause, or approach once suspicious. The search is depth-limited (4 to 8 plies) with alpha-beta pruning and move ordering. Leaves are scored by goal distance, guard distance, visibility and distance to cover. Minimax vets the A* plan's next move: it is kept unless it is a forced loss, in which case the minimax move is played and the thief replans. Plain minimax, alpha-beta and alpha-beta with ordering always return the same value (tested).

Baselines: **BFS** ignores guards. **Greedy** follows the shortest path that avoids the cones it can see right now, with no prediction.

## Experiments (`experiments/run_experiments.py` → `results/`)

| Name | Question |
|---|---|
| `baselines` | Success, detections, path length, replans, nodes and time for BFS, Greedy, HEIST-AI and HEIST-AI without casing, with 1 to 4 guards on 30 seeded museums |
| `lambda` | How caution (λ) trades success against path length |
| `casing` | How prediction accuracy and success depend on how long the museum was watched |
| `heuristic` | Nodes expanded by A* with the zero, Manhattan and BFS heuristics (same optimal cost) |
| `alphabeta` | Nodes and time for minimax, alpha-beta and alpha-beta with ordering at depths 4 to 8, plus a check that the values are identical |
| `demo` | The same museum under patrol patterns A and B: the HEIST-AI route changes, while BFS and Greedy are caught |
| `erratic` | Erratic vault guard: HEIST-AI with and without minimax |

Random museums are kept only if a planner with full knowledge of the patrols finds a completely risk-free route, so every benchmark map is fair.

## Project layout

```
main.py                     start the game
heist/
  config.py                 all tunable constants
  grid.py                   map, line of sight, cached BFS distance maps
  entities.py               guards, cameras, vision cones
  maps.py                   Grand Museum (patterns A, B, C), random generator, JSON scenarios
  world.py                  tick-based simulator and detection rules
  predictor.py              patrol prediction from sightings, casing, camera intel
  agents.py                 BFS, Greedy, HEIST-AI and manual thieves; run_episode()
  search/bfs.py             BFS
  search/astar.py           risk model + space-time A*
  search/minimax.py         minimax, alpha-beta, move ordering
  ui/                       Pygame screens (menu, plan, benchmark, security chief)
experiments/                experiment script
docs/                       report (Word) and screenshots
report.pdf                  the final report
tests/                      pytest checks
assets/fonts/               Barlow, Barlow Condensed, IBM Plex Mono (SIL Open Font License)
scenarios/                  saved custom scenarios
results/                    experiment CSVs and plots
```

## Limitations

- The map is known and the world is a grid, so motion is discrete, every action takes one tick and guards are always in a cell.
- Detection is deterministic. A real stealth model would use probabilities and noise.
- Without casing, the thief knows nothing about guards it hasn't seen, so success drops sharply (see `casing`).
- The minimax guard model (patrol, pause or approach) and the evaluation weights are hand-designed.
- Erratic guards are much harder than periodic ones, and some seeds are still lost.

## Credits

Fonts: Barlow and Barlow Condensed (Jeremy Tribby) and IBM Plex Mono (IBM), all under the SIL Open Font License. The license texts are in `assets/fonts/`.

References: Russell & Norvig, *AIMA* 4th ed. Hart, Nilsson & Raphael (1968), A*. Knuth & Moore (1975), alpha-beta pruning.
