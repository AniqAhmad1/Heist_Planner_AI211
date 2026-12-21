"""Tunable constants shared by the simulator and the planners."""

# Grid directions: N, S, E, W and wait.
MOVES = {
    "N": (0, -1),
    "S": (0, 1),
    "E": (1, 0),
    "W": (-1, 0),
    "WAIT": (0, 0),
}
ACTIONS = list(MOVES.keys())

# Guard vision cone.
GUARD_RANGE = 4          # cells
GUARD_HALF_FOV = 50      # degrees either side of the facing direction

# Camera vision cone.
CAMERA_RANGE = 6
CAMERA_HALF_FOV = 28

# How far the thief can see guards (line of sight is still required).
THIEF_SIGHT = 8          # euclidean

# A guard becomes suspicious when the thief is this close and in line of sight.
SUSPICION_RADIUS = 2
# Ticks a suspicious guard keeps chasing after losing sight of the thief.
CHASE_MEMORY = 3

# Minimax is used when a guard is within this many cells (Manhattan).
ENCOUNTER_RADIUS = 5

# Risk values used by the A* cost g = 1 + lambda * risk.
RISK_CONE = 10.0         # cell inside a predicted guard cone / camera sweep
RISK_GUARD_ADJ = 10.0    # cell occupied by / next to a predicted guard
RISK_UNCERTAIN = 3.0     # cell a guard that is out of sight could have reached
RISK_BAND = 1.0          # cell on the stretch of route an off-schedule guard may be on
RISK_GUESS = 8.0         # cone of a guard extrapolated along its last heading
RISK_RESTRICTED = 50.0   # restricted zone (laser grid)

DEFAULT_LAMBDA = 5.0
PLAN_HORIZON = 250       # max ticks A* looks ahead
MAX_TICKS = 400          # hard limit for one heist
