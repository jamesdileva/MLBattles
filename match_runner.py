"""MatchRunner: the reusable match core (Sprint 3).

One explicit state machine drives both the headless `run_match()` and the
live streamed loop in `simulate_match.py`:

    STANDBY -> BETTING (VS/betting window) -> LIVE -> KO -> RESULT -> STANDBY

The runner owns simulation only (fighters, brains, frames, result). Queue
supply, rendering, and settlement (progression) live in adapters, wired in
through callbacks:

- on_event(event): every state transition (RunnerEvent)
- on_betting_close(match_id): betting window ended (adapter starts the match)
- on_match_end(result, match_id): result is final (adapter settles wagers/ELO)
- on_error(exc, event): a step crashed; the runner logs, drops the match,
  and returns to STANDBY so the queue keeps moving (crash safety)

Render loop contract: call `step()` once per simulated frame (or `tick(n)`
for speedup). Rendering reads `runner.p1` / `runner.p2` / `runner.state`.
"""

import random
from dataclasses import dataclass, field
from enum import Enum

import pygame

import numpy as np

from fighter import EngineFighter, mirror_state


def _load_ppo_brain(path):
    from stable_baselines3 import PPO

    # Sample from the trained policy rather than argmax: greedy PPO-vs-PPO
    # deadlocks (each policy's argmax at spawn is a constant attack/block at
    # range), while the sampled distribution is what training optimized and
    # produces watchable fights. enjoy.py/eval can still force deterministic.
    return {"kind": "ppo", "model": PPO.load(path), "path": path, "deterministic": False}


def brain_from_spec(spec):
    """Parse 'heuristic' or 'ppo:<model-path>' into a brain dict (None -> heuristic)."""
    if not spec or spec == "heuristic":
        return {"kind": "heuristic"}
    if spec.startswith("ppo:"):
        path = spec[4:]
        try:
            return _load_ppo_brain(path)
        except Exception as exc:
            print(f"WARNING: could not load PPO brain {path!r} ({exc}); falling back to heuristic.")
            return {"kind": "heuristic"}
    if spec.startswith("onnx:"):
        path = spec[5:]
        try:
            from onnx_policy import OnnxPolicy

            return {"kind": "onnx", "model": OnnxPolicy(path), "path": path, "deterministic": False}
        except Exception as exc:
            print(f"WARNING: could not load ONNX brain {path!r} ({exc}); falling back to heuristic.")
            return {"kind": "heuristic"}
    print(f"WARNING: unknown brain spec {spec!r}; falling back to heuristic.")
    return {"kind": "heuristic"}


def brain_for_profile(stats, override_spec=None):
    """Brain for a fighter profile: CLI/spec override wins, else profile fields."""
    if override_spec:
        return brain_from_spec(override_spec)
    kind = (stats or {}).get("brain", "heuristic")
    if kind in ("ppo", "onnx"):
        path = (stats or {}).get("brain_model")
        if path:
            if kind == "onnx" or str(path).endswith(".onnx"):
                return brain_from_spec(f"onnx:{path}")
            return brain_from_spec(f"ppo:{path}")
        print(f"WARNING: profile brain={kind} but no brain_model path; falling back to heuristic.")
    return {"kind": "heuristic"}


def _mirrored_state(state):
    """Mirror a 7-dim fighter state (canonical P1 orientation for P2 policies)."""
    return mirror_state(state)


def choose_action(fighter, opponent, brain=None):
    """Pick an action id (0-6) from a fighter's brain: heuristic or loaded PPO policy.

    A PPO brain may set "mirror": True (used for the P2 side) to canonicalize
    its observation; the predicted left/right actions are then swapped back
    into real-world direction (other actions are direction-symmetric; dash
    follows the fighter's real facing, which the mirrored state represents).
    """
    if brain and brain.get("kind") in ("ppo", "onnx"):
        me = fighter.export_to_numpy_state()
        opp = opponent.export_to_numpy_state()
        mirrored = bool(brain.get("mirror"))
        if mirrored:
            me = _mirrored_state(me)
            opp = _mirrored_state(opp)
        obs = np.concatenate([me, opp]).astype(np.float32)
        action, _ = brain["model"].predict(obs, deterministic=brain.get("deterministic", True))
        action = int(np.asarray(action).reshape(-1)[0]) % 7
        if mirrored:
            action = {1: 2, 2: 1}.get(action, action)
        return action
    return fighter.get_heuristic_action(opponent)



DEFAULT_MAX_FRAMES = 2000  # mirror arena_env truncation (~33s at 60fps)


class MatchState(str, Enum):
    STANDBY = "STANDBY"
    BETTING = "BETTING"
    LIVE = "LIVE"
    KO = "KO"
    RESULT = "RESULT"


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


@dataclass
class RunnerConfig:
    max_frames: int = DEFAULT_MAX_FRAMES
    betting_frames: int = 150   # ~2.5s VS/betting window at 60fps
    ko_frames: int = 90         # KO banner pause
    result_frames: int = 60     # RESULT recap pause


@dataclass
class RunnerEvent:
    kind: str  # "state" | "match_end" | "error" | "hit"
    state: MatchState
    match_id: str | None = None
    result: MatchResult | None = None
    error: Exception | None = None
    attacker_index: int | None = None  # "hit" events only: 0 = p1 dealt, 1 = p2 dealt
    damage: int = 0
    blocked: bool = False
    chaos_outcome: dict | None = None  # "chaos" events only (Sprint 6)


class MatchRunner:
    def __init__(self, config=None, on_event=None, on_betting_close=None,
                 on_match_end=None, on_error=None, chaos_director=None):
        self.config = config or RunnerConfig()
        self.on_event = on_event
        self.on_betting_close = on_betting_close
        self.on_match_end = on_match_end
        self.on_error = on_error
        self.chaos_director = chaos_director

        self.state = MatchState.STANDBY
        self.p1 = None
        self.p2 = None
        self.sprites = pygame.sprite.Group()
        self.brain1 = {"kind": "heuristic"}
        self.brain2 = {"kind": "heuristic"}
        self.match_id = None
        self.is_demo = False
        self.result = None
        self.match_frames = 0
        self._state_frames = 0
        self._damage_by_p1 = 0
        self._damage_by_p2 = 0
        self._p1_stats = None
        self._p2_stats = None

    # -- lifecycle -----------------------------------------------------------

    def load_match(self, p1_stats, p2_stats, brain1=None, brain2=None,
                   match_id=None, is_demo=False):
        """Stage a match. Enters BETTING if a scheduled match_id is given, else LIVE."""
        if self.state != MatchState.STANDBY:
            raise RuntimeError(f"cannot load a match while runner is {self.state.value}")
        self._p1_stats, self._p2_stats = p1_stats, p2_stats
        self.brain1 = brain1 or {"kind": "heuristic"}
        self.brain2 = brain2 or {"kind": "heuristic"}
        self.match_id = match_id
        self.is_demo = is_demo
        self.result = None
        self.match_frames = 0
        self._damage_by_p1 = 0
        self._damage_by_p2 = 0
        self.p1 = EngineFighter(p1_stats, spawn_x=200, spawn_y=200)
        self.p2 = EngineFighter(p2_stats, spawn_x=550, spawn_y=200)
        self.sprites = pygame.sprite.Group(self.p1, self.p2)
        enters_betting = match_id is not None and self.config.betting_frames > 0
        self._transition(MatchState.BETTING if enters_betting else MatchState.LIVE)

    def abort(self):
        """Drop the current match (e.g. demo filler yielding to real players) without settling."""
        self._clear_to_standby()
        self._emit(RunnerEvent("state", MatchState.STANDBY, match_id=None))

    def tick(self, frames=1):
        """Advance `frames` simulated frames (speedup lives here; rendering decides cadence)."""
        for _ in range(max(1, int(frames))):
            self.step()
            if self.state == MatchState.STANDBY:
                break

    def step(self):
        """Advance one simulated frame, recovering to STANDBY on any crash."""
        try:
            self._step()
        except Exception as exc:  # crash safety: a bad match must not kill the queue
            print(f"WARNING: match runner crashed in state {self.state.value} ({exc!r}); recovering to STANDBY.")
            failed_match_id = self.match_id
            self._clear_to_standby()
            event = RunnerEvent("error", MatchState.STANDBY, match_id=failed_match_id, error=exc)
            self._emit(event)
            if self.on_error:
                try:
                    self.on_error(exc, event)
                except Exception:
                    pass

    # -- internals ------------------------------------------------------------

    def _step(self):
        if self.state == MatchState.STANDBY:
            return
        self._state_frames += 1

        if self.state == MatchState.BETTING:
            self._idle_physics()
            if self._state_frames >= self.config.betting_frames:
                if self.on_betting_close:
                    self.on_betting_close(self.match_id)
                self._transition(MatchState.LIVE)
            return

        if self.state == MatchState.LIVE:
            self.match_frames += 1

            # Chaos Director: apply at most one queued intervention per frame,
            # before brains act. A lethal zap/laser ends the match right here.
            if self.chaos_director is not None:
                outcome = self.chaos_director.apply_next(self.p1, self.p2)
                if outcome is not None:
                    self._damage_by_p1 += outcome.get("damage_to_p2", 0)
                    self._damage_by_p2 += outcome.get("damage_to_p1", 0)
                    self._emit(RunnerEvent("chaos", MatchState.LIVE, match_id=self.match_id, chaos_outcome=outcome))

            winner_index = None
            timeout = False
            finished = False
            if self.p1.hp <= 0 or self.p2.hp <= 0:
                finished = True
                if self.p1.hp > 0:
                    winner_index = 0
                elif self.p2.hp > 0:
                    winner_index = 1
            else:
                a1 = choose_action(self.p1, self.p2, self.brain1)
                a2 = choose_action(self.p2, self.p1, self.brain2)
                hp1_before, hp2_before = self.p1.hp, self.p2.hp
                self.p1.apply_movement_and_defense(a1)
                self.p2.apply_movement_and_defense(a2)
                self.sprites.update()
                self.p1.resolve_combat(a1, opponent=self.p2)
                self.p2.resolve_combat(a2, opponent=self.p1)
                dealt_by_p1 = max(0, hp2_before - self.p2.hp)
                dealt_by_p2 = max(0, hp1_before - self.p1.hp)
                self._damage_by_p1 += dealt_by_p1
                self._damage_by_p2 += dealt_by_p2
                # Per-hit events drive renderer feedback (particles/shake/flash).
                # Guarded by _emit, so observers can never break the sim.
                if dealt_by_p1 > 0:
                    self._emit(RunnerEvent("hit", MatchState.LIVE, match_id=self.match_id,
                                           attacker_index=0, damage=dealt_by_p1, blocked=self.p2.is_blocking))
                if dealt_by_p2 > 0:
                    self._emit(RunnerEvent("hit", MatchState.LIVE, match_id=self.match_id,
                                           attacker_index=1, damage=dealt_by_p2, blocked=self.p1.is_blocking))
                if self.p1.hp <= 0 or self.p2.hp <= 0:
                    finished = True
                    if self.p1.hp > 0:
                        winner_index = 0
                    elif self.p2.hp > 0:
                        winner_index = 1
                elif self.match_frames >= self.config.max_frames:
                    finished = True
                    timeout = True

            if finished:
                self.result = self._build_result(winner_index, timeout)
                self._transition(MatchState.KO)
                self._emit(RunnerEvent("match_end", MatchState.KO, match_id=self.match_id, result=self.result))
                if self.on_match_end:
                    self.on_match_end(self.result, self.match_id)
            return

        if self.state == MatchState.KO:
            if self._state_frames >= self.config.ko_frames:
                self._transition(MatchState.RESULT)
            return

        if self.state == MatchState.RESULT:
            if self._state_frames >= self.config.result_frames:
                self._clear_to_standby()
                self._emit(RunnerEvent("state", MatchState.STANDBY, match_id=None))
            return

    def _idle_physics(self):
        self.p1.apply_movement_and_defense(0)
        self.p2.apply_movement_and_defense(0)
        self.sprites.update()

    def _build_result(self, winner_index, timeout):
        p1_label = str(self._p1_stats.get("fighter_name") or "P1")
        p2_label = str(self._p2_stats.get("fighter_name") or "P2")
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
            frames=self.match_frames,
            duration_s=self.match_frames / 60.0,
            damage_by_p1=self._damage_by_p1,
            damage_by_p2=self._damage_by_p2,
            timeout=timeout,
            p1_hp=self.p1.hp,
            p2_hp=self.p2.hp,
        )

    def _transition(self, new_state):
        self.state = new_state
        self._state_frames = 0
        self._emit(RunnerEvent("state", new_state, match_id=self.match_id, result=self.result))

    def _clear_to_standby(self):
        self.state = MatchState.STANDBY
        self._state_frames = 0
        self.p1 = None
        self.p2 = None
        self.sprites = pygame.sprite.Group()
        self.match_id = None
        self.is_demo = False
        # self.result intentionally retained (last result readable after standby).

    def _emit(self, event):
        if self.on_event:
            try:
                self.on_event(event)
            except Exception:
                pass  # observers must never break the simulation


def run_match(p1_stats, p2_stats, brain1=None, brain2=None,
              max_frames=DEFAULT_MAX_FRAMES, seed=None):
    """Run one full match headlessly on MatchRunner and return its MatchResult.

    Brains are the dicts from simulate_match.brain_from_spec/brain_for_profile
    ({"kind": "heuristic"} or {"kind": "ppo", "model": ...}); None = heuristic.
    No betting window or settlement DB writes happen here (callers may settle
    via MatchRunner callbacks in the live loop, or record_completed_match).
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

    runner = MatchRunner(RunnerConfig(max_frames=max_frames, betting_frames=0,
                                      ko_frames=0, result_frames=0))
    runner.load_match(p1_stats, p2_stats, brain1=brain1, brain2=brain2)
    # BETTING(0) -> LIVE ... -> KO -> RESULT -> STANDBY; bounded loop as a belt-and-braces guard.
    guard_limit = max_frames + 100
    steps = 0
    while runner.state != MatchState.STANDBY and steps < guard_limit:
        runner.step()
        steps += 1
    if runner.result is None:
        raise RuntimeError("match ended without a result (runner crashed?)")
    return runner.result
