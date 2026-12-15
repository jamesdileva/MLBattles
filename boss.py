"""Boss Fight mode (Sprint 6 item 2): shared boss vs chat-spawned grunts.

The boss is one overpowered fighter (stat-scaled); grunts drop in from chat
(`!bossjoin`), up to MAX_GRUNTS alive at once, one per chatter. This is a
separate multi-fighter simulation from the 1v1 MatchRunner: boss fights carry
no wagers/ELO (the progression match schema is 1v1), they are a streamed
spectacle layer on the same physics/brains. `BossFightManager` is the shared
singleton the live loop steps and the bot thread queues grunts into.
"""

import math
import random
import threading
from dataclasses import dataclass, field

import pygame

from fighter import EngineFighter
from match_runner import choose_action

MAX_GRUNTS = 6
BOSS_HP_MULTIPLIER = 3.0
BOSS_ATTACK_MULTIPLIER = 1.5
BOSS_DEFENSE_BONUS = 5
BOSS_SPEED_MULTIPLIER = 1.05
BOSS_SCALE_MULTIPLIER = 1.4
DEFAULT_BOSS_MAX_FRAMES = 3000  # 50s at 60fps


def boss_stats(base_stats):
    """Scale a fighter stats dict into boss stats (returns a copy)."""
    stats = dict(base_stats)
    stats["hp"] = int(round(stats["hp"] * BOSS_HP_MULTIPLIER))
    stats["max_hp"] = stats["hp"]
    stats["attack_power"] = int(math.ceil(stats["attack_power"] * BOSS_ATTACK_MULTIPLIER))
    stats["defense"] = int(stats["defense"]) + BOSS_DEFENSE_BONUS
    stats["speed"] = round(float(stats["speed"]) * BOSS_SPEED_MULTIPLIER, 2)
    stats["scale_multiplier"] = round(float(stats["scale_multiplier"]) * BOSS_SCALE_MULTIPLIER, 3)
    name = str(stats.get("fighter_name") or "Boss")
    stats["fighter_name"] = name if name.upper().startswith("BOSS") else f"BOSS {name}"
    stats["color_palette"] = "CRIMSON"
    return stats


@dataclass
class GruntEntry:
    label: str
    user_id: str | None = None
    brain: dict = field(default_factory=lambda: {"kind": "heuristic"})
    fighter: EngineFighter | None = None  # None while pending spawn
    damage_to_boss: int = 0


@dataclass
class GruntResult:
    label: str
    user_id: str | None
    hp: int
    alive: bool
    damage_to_boss: int


@dataclass
class BossResult:
    winner_side: str | None  # "boss" | "grunts" | None (simultaneous wipe)
    boss_label: str
    frames: int
    duration_s: float
    boss_hp: int
    boss_max_hp: int
    boss_damage_taken: int
    timeout: bool
    grunts: list


def _grunt_brain(brain):
    brain = brain or {"kind": "heuristic"}
    if brain.get("kind") == "ppo":
        return {**brain, "mirror": True}  # grunts fight from the P2 side
    return brain


class BossFightRunner:
    """One boss vs up to MAX_GRUNTS grunts. Boss targets the nearest grunt."""

    def __init__(self, max_frames=DEFAULT_BOSS_MAX_FRAMES, on_hit=None):
        self.max_frames = max_frames
        self.on_hit = on_hit  # callable(target_fighter, damage, blocked, target_is_boss)
        self.boss = None
        self.boss_brain = {"kind": "heuristic"}
        self.boss_label = "BOSS"
        self.grunts = []  # list[GruntEntry], includes pending (fighter is None)
        self.sprites = pygame.sprite.Group()
        self.frames = 0
        self.result = None
        self.started = False
        self.ended = False
        self._spawn_count = 0
        self._lock = threading.Lock()

    # -- setup -----------------------------------------------------------------

    def start(self, boss_stats_dict, boss_brain=None, initial_grunts=()):
        if self.started and not self.ended:
            raise RuntimeError("boss fight already in progress")
        self.boss_label = str(boss_stats_dict.get("fighter_name") or "BOSS")
        self.boss_brain = boss_brain or {"kind": "heuristic"}
        self.boss = EngineFighter(boss_stats_dict, spawn_x=400, spawn_y=200)
        self.sprites = pygame.sprite.Group(self.boss)
        self.grunts = []
        self.frames = 0
        self.result = None
        self._spawn_count = 0
        self.started = True
        self.ended = False
        for entry in initial_grunts:
            self.add_grunt(entry["stats"], entry.get("brain"), entry.get("label"),
                           entry.get("user_id"), spawn_now=True)

    def _next_spawn_x(self):
        spots = (80, 720, 140, 660, 230, 570)
        x = spots[self._spawn_count % len(spots)]
        self._spawn_count += 1
        return x

    def _spawn(self, entry):
        entry.fighter = EngineFighter(entry.stats, spawn_x=self._next_spawn_x(), spawn_y=120)
        self.sprites.add(entry.fighter)
        return entry

    def add_grunt(self, stats, brain=None, label=None, user_id=None, spawn_now=False):
        """Register a grunt. Raises ValueError if the fight is over, full, or the user already fights."""
        with self._lock:
            if not self.started or self.ended:
                raise ValueError("no boss fight is running - a moderator needs to !bossstart first")
            label = label or str(stats.get("fighter_name") or "Grunt")
            for existing in self.grunts:
                if user_id and existing.user_id == str(user_id):
                    raise ValueError(f"@{label} already has a grunt in this fight")
            if len(self.grunts) >= MAX_GRUNTS:
                raise ValueError(f"the boss arena is full ({MAX_GRUNTS} grunts max) - next fight!")
            entry = GruntEntry(label=label, user_id=str(user_id) if user_id else None,
                               brain=_grunt_brain(brain))
            entry.stats = stats  # carried until spawn
            self.grunts.append(entry)
        if spawn_now:
            self._spawn(entry)
        return entry

    # -- simulation ------------------------------------------------------------

    def _alive_grunts(self):
        return [e for e in self.grunts if e.fighter is not None and e.fighter.hp > 0]

    def step(self):
        if not self.started or self.ended:
            return
        self.frames += 1

        with self._lock:
            pending = [e for e in self.grunts if e.fighter is None]
        for entry in pending:
            self._spawn(entry)

        boss = self.boss
        alive = self._alive_grunts()

        def nearest_to(fighter, candidates):
            return min(candidates, key=lambda e: abs(e.fighter.pos_x - fighter.pos_x))

        # Boss acts on the nearest grunt; grunts gang up on the boss.
        boss_target = nearest_to(boss, alive) if alive else None
        boss_action = choose_action(boss, boss_target.fighter, self.boss_brain) if boss_target else 0
        grunt_actions = [
            (e, choose_action(e.fighter, boss, e.brain) if boss.hp > 0 else 0) for e in alive
        ]

        for e in list(self.grunts):
            if e.fighter is not None and e.fighter.hp <= 0:
                e.fighter.apply_movement_and_defense(0)
        if boss.hp > 0:
            boss.apply_movement_and_defense(boss_action)
        for entry, action in grunt_actions:
            entry.fighter.apply_movement_and_defense(action)
        self.sprites.update()

        # Combat: boss swings at the nearest grunt first (cooldown then gates the rest).
        if boss.hp > 0 and boss_target is not None:
            ordered = sorted(alive, key=lambda e: abs(e.fighter.pos_x - boss.pos_x))
            for entry in ordered:
                if entry.fighter.hp <= 0:
                    continue
                before = entry.fighter.hp
                boss.resolve_combat(boss_action, opponent=entry.fighter)
                dealt = before - entry.fighter.hp
                if dealt > 0 and self.on_hit:
                    self.on_hit(entry.fighter, dealt, entry.fighter.is_blocking, False)
        if boss.hp > 0:
            for entry, action in grunt_actions:
                if entry.fighter.hp <= 0:
                    continue
                before = boss.hp
                entry.fighter.resolve_combat(action, opponent=boss)
                dealt = before - boss.hp
                entry.damage_to_boss += dealt
                if dealt > 0 and self.on_hit:
                    self.on_hit(boss, dealt, boss.is_blocking, True)

        boss_dead = boss.hp <= 0
        grunts_dead = all(e.fighter is None or e.fighter.hp <= 0 for e in self.grunts) and len(self.grunts) > 0
        # Pending spawns still count as alive for the wipe check.
        grunts_dead = grunts_dead and all(e.fighter is not None for e in self.grunts)
        if boss_dead and grunts_dead:
            self._finish(None, timeout=False)
        elif boss_dead:
            self._finish("grunts", timeout=False)
        elif grunts_dead:
            self._finish("boss", timeout=False)
        elif self.frames >= self.max_frames:
            self._finish("boss", timeout=True)  # boss survived the timer: challenge failed

    def _finish(self, winner_side, timeout):
        self.ended = True
        self.result = BossResult(
            winner_side=winner_side,
            boss_label=self.boss_label,
            frames=self.frames,
            duration_s=self.frames / 60.0,
            boss_hp=self.boss.hp,
            boss_max_hp=self.boss.max_hp,
            boss_damage_taken=sum(e.damage_to_boss for e in self.grunts),
            timeout=timeout,
            grunts=[
                GruntResult(
                    label=e.label, user_id=e.user_id,
                    hp=e.fighter.hp if e.fighter else 0,
                    alive=bool(e.fighter and e.fighter.hp > 0),
                    damage_to_boss=e.damage_to_boss,
                )
                for e in self.grunts
            ],
        )


class BossFightManager:
    """Shared live-fight singleton: chat thread queues grunts, loop thread steps."""

    def __init__(self):
        self.runner = None
        self.on_hit = None  # set by the live-loop renderer

    @property
    def active(self):
        return self.runner is not None and self.runner.started and not self.runner.ended

    @property
    def finished(self):
        return self.runner is not None and self.runner.ended

    @property
    def result(self):
        return self.runner.result if self.runner else None

    def start_fight(self, boss_stats_dict, boss_brain=None, initial_grunts=()):
        if self.active:
            raise ValueError("a boss fight is already running")
        self.runner = BossFightRunner(on_hit=lambda *args: self.on_hit(*args) if self.on_hit else None)
        self.runner.start(boss_stats_dict, boss_brain=boss_brain, initial_grunts=initial_grunts)
        return self.runner

    def request_grunt(self, user_id, stats, brain=None, label=None):
        if not self.active:
            raise ValueError("no boss fight is running - a moderator needs to !bossstart first")
        return self.runner.add_grunt(stats, brain=brain, label=label, user_id=str(user_id))

    def step(self):
        if self.runner:
            self.runner.step()

    def stop(self):
        self.runner = None


BOSS_MANAGER = BossFightManager()


def run_boss_fight(boss_stats_dict, boss_brain=None, grunts=(),
                   max_frames=DEFAULT_BOSS_MAX_FRAMES, seed=None):
    """One-shot headless boss fight. grunts: iterable of {stats, brain, label, user_id} dicts."""
    if seed is not None:
        random.seed(seed)
        try:
            import numpy as np
            import torch

            np.random.seed(seed % (2**32))
            torch.manual_seed(seed)
        except Exception:
            pass
    runner = BossFightRunner(max_frames=max_frames)
    runner.start(boss_stats_dict, boss_brain=boss_brain, initial_grunts=grunts)
    guard = 0
    while not runner.ended and guard < max_frames + 10:
        runner.step()
        guard += 1
    return runner.result
