"""Headless-friendly match execution returning a structured result.

This is the Sprint 1 core the battle CLI and tests drive without Twitch,
a window, or the live queue loop. `simulate_match.py` remains the streamed
window loop for now; Sprint 3 folds it onto this runner.
"""

import random
from dataclasses import dataclass

import pygame

from fighter import EngineFighter
from simulate_match import choose_action

DEFAULT_MAX_FRAMES = 2000  # mirror arena_env truncation (~33s at 60fps)


@dataclass
class MatchResult:
    p1_label: str
    p2_label: str
    winner_index: int | None  # 0 = p1, 1 = p2, None = draw/timeout/double-KO
    winner_label: str | None
    frames: int
    duration_s: float
    damage_by_p1: int
    damage_by_p2: int
    timeout: bool
    p1_hp: int
    p2_hp: int


def run_match(p1_stats, p2_stats, brain1=None, brain2=None,
              max_frames=DEFAULT_MAX_FRAMES, seed=None):
    """Run one full match headlessly and return a MatchResult.

    Brains are the dicts from simulate_match.brain_from_spec/brain_for_profile
    ({"kind": "heuristic"} or {"kind": "ppo", "model": ...}); None = heuristic.
    """
    if seed is not None:
        random.seed(seed)
        try:
            import numpy as np
            import torch

            np.random.seed(seed % (2**32))
            torch.manual_seed(seed)
        except Exception:
            pass  # seeded heuristic/random paths still apply

    p1 = EngineFighter(p1_stats, spawn_x=200, spawn_y=200)
    p2 = EngineFighter(p2_stats, spawn_x=550, spawn_y=200)
    sprites = pygame.sprite.Group(p1, p2)

    p1_label = str(p1_stats.get("fighter_name") or "P1")
    p2_label = str(p2_stats.get("fighter_name") or "P2")
    damage_by_p1 = 0
    damage_by_p2 = 0
    frames = 0
    winner_index = None
    timeout = True

    for frames in range(1, max_frames + 1):
        p1_action = choose_action(p1, p2, brain1)
        p2_action = choose_action(p2, p1, brain2)

        p1_hp_before, p2_hp_before = p1.hp, p2.hp

        p1.apply_movement_and_defense(p1_action)
        p2.apply_movement_and_defense(p2_action)
        sprites.update()
        p1.resolve_combat(p1_action, opponent=p2)
        p2.resolve_combat(p2_action, opponent=p1)

        damage_by_p1 += max(0, p2_hp_before - p2.hp)
        damage_by_p2 += max(0, p1_hp_before - p1.hp)

        if p1.hp <= 0 or p2.hp <= 0:
            timeout = False
            if p1.hp > 0 and p2.hp <= 0:
                winner_index = 0
            elif p2.hp > 0 and p1.hp <= 0:
                winner_index = 1
            break

    winner_label = None
    if winner_index == 0:
        winner_label = p1_label
    elif winner_index == 1:
        winner_label = p2_label

    return MatchResult(
        p1_label=p1_label,
        p2_label=p2_label,
        winner_index=winner_index,
        winner_label=winner_label,
        frames=frames,
        duration_s=frames / 60.0,
        damage_by_p1=damage_by_p1,
        damage_by_p2=damage_by_p2,
        timeout=timeout,
        p1_hp=p1.hp,
        p2_hp=p2.hp,
    )
