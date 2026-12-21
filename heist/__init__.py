"""HEIST-AI: an adaptive stealth agent for museum infiltration.

Core packages:
    heist.grid       map representation, line of sight, BFS distance maps
    heist.entities   guards and cameras (vision cones, patrols)
    heist.world      the tick-based simulator
    heist.predictor  patrol prediction from the thief's sightings
    heist.search     BFS, space-time A*, minimax with alpha-beta
    heist.agents     the thieves (BFS baseline, greedy baseline, HEIST-AI)
"""
