import gymnasium as gym
from gymnasium import spaces
import numpy as np
import pygame
import random
import time

from fighter import EngineFighter, mirror_state, normalize_style_weights

class SyndicateArenaEnv(gym.Env):
    """
    Task 4.2: Farama Gymnasium Wrapper for Syndicate Arena.
    Neural Net plays as Player 1 against the Heuristic Gatekeeper (Player 2).
    """
    metadata = {"render_modes": ["human", "headless"], "render_fps": 60}

    def __init__(self, render_mode="headless", p1_config=None, p2_config=None, opponent_mode="mixed", opponent_policy=None):
        super().__init__()
        self.render_mode = render_mode
        # Training opponent distribution (Sprint 1): "mixed" picks per-episode
        # heuristic/passive/runner from reset(); a fixed mode string or
        # reset(options={"opponent_mode": ...}) pins it. A gatekeeper who
        # always approaches teaches the agent to camp, never to approach.
        self.opponent_mode_config = opponent_mode
        # Frozen snapshot policy for self-play league training (mode="policy"):
        # any object with SB3-style predict(obs, deterministic=...) -> (action, _).
        self.opponent_policy = opponent_policy
        self.opponent_mode = "heuristic"
        # Optional fighter configs (Sprint 1): full factory stats dicts, or
        # partial dicts like {"weights": {...}, "hp": ...}. reset(options=...)
        # with {"p1_config": ..., "p2_config": ...} overrides per-episode.
        self.p1_config = p1_config
        self.p2_config = p2_config
        self.p1_weights = normalize_style_weights(None)
        
        # 1. Action Space: 7 Discrete Choices
        # 0=Idle, 1=Left, 2=Right, 3=Jump, 4=Attack, 5=Block, 6=Air-Dash
        self.action_space = spaces.Discrete(7)
        
        # 2. Observation Space: 14 Floats tracked simultaneously
        # [P1_x, P1_y, P1_vx, P1_vy, P1_hp, P1_grounded, P1_blocking,
        #  P2_x, P2_y, P2_vx, P2_vy, P2_hp, P2_grounded, P2_blocking]
        low = np.array([0, 0, -20, -20, 0, 0, 0,   0, 0, -20, -20, 0, 0, 0], dtype=np.float32)
        high = np.array([800, 400, 20, 20, 200, 1, 1,   800, 400, 20, 20, 200, 1, 1], dtype=np.float32)
        self.observation_space = spaces.Box(low=low, high=high, dtype=np.float32)
        
        # Pygame Window properties for human rendering visualization
        self.screen = None
        self.clock = None
        self.font = None
        self.WIDTH, self.HEIGHT = 800, 400

    @staticmethod
    def _resolve_config(config, default_stats):
        stats = dict(default_stats)
        if config:
            stats.update(config)
            weights = config.get("style_weights") or config.get("weights")
            if weights:
                stats["style_weights"] = normalize_style_weights(weights)
        return stats

    def _shape_reward(self, damage_dealt, damage_taken, prev_distance, new_distance, is_blocking):
        """Style-weighted reward (Sprint 1). Balanced weights (~1/3 each)
        reproduce the original 1.0x dealt / 0.8x taken coefficients:
          aggression -> damage dealt pays more, closing distance pays
          evasion    -> damage taken costs more, crowding the opponent costs
          defense    -> taking a (reduced) hit while blocking is refunded
        """
        w = self.p1_weights
        reward = 0.0
        reward += damage_dealt * (0.6 + 1.2 * w["aggression"])
        reward -= damage_taken * (0.4 + 1.2 * w["evasion"])
        if is_blocking and damage_taken > 0:
            reward += damage_taken * w["defense"] * 0.5
        reward += (prev_distance - new_distance) * w["aggression"] * 0.01
        if new_distance < 120:
            reward -= (120 - new_distance) * w["evasion"] * 0.001
        reward -= 0.01  # per-frame pressure against passive stalling
        return reward

    def reset(self, seed=None, options=None):
        """Resets the environment state to initiate a brand new training round."""
        super().reset(seed=seed)
        if seed is not None:
            random.seed(seed)
        options = options or {}
        p1_config = options.get("p1_config", self.p1_config)
        p2_config = options.get("p2_config", self.p2_config)

        # Default stat profiles; configs (e.g. a factory fighter profile)
        # override any subset, including style weights for reward shaping.
        p1_default = {"owner_id": 1, "fighter_name": "AI_Challenger", "hp": 100, "attack_power": 15, "defense": 5, "speed": 6.0, "scale_multiplier": 1.0, "color_palette": "CYBER"}
        p2_default = {"owner_id": 2, "fighter_name": "Heuristic_Gatekeeper", "hp": 100, "attack_power": 15, "defense": 5, "speed": 6.0, "scale_multiplier": 1.0, "color_palette": "GOLDEN_CYBER"}
        p1_stats = self._resolve_config(p1_config, p1_default)
        p2_stats = self._resolve_config(p2_config, p2_default)
        self.p1_weights = normalize_style_weights(p1_stats.get("style_weights"))
        
        # Opponent mode for this episode + randomized spawns (seeded via
        # random.seed(seed) above, so seeded resets stay reproducible).
        mode = options.get("opponent_mode", self.opponent_mode_config)
        if "opponent_policy" in options:
            self.opponent_policy = options["opponent_policy"]
        if mode == "mixed":
            mode = random.choices(["heuristic", "passive", "runner"], weights=[0.6, 0.25, 0.15])[0]
        self.opponent_mode = mode
        if options.get("randomize_spawns", True):
            p1_x = random.randint(80, 300)
            p2_x = random.randint(500, 720)
        else:
            p1_x, p2_x = 150, 600

        # Spawn them at opposite corners (positions randomized per episode)
        self.player_1 = EngineFighter(p1_stats, spawn_x=p1_x, spawn_y=200)
        self.player_2 = EngineFighter(p2_stats, spawn_x=p2_x, spawn_y=200)
        
        self.all_sprites = pygame.sprite.Group(self.player_1, self.player_2)
        self.frame_count = 0
        
        if self.render_mode == "human" and self.screen is None:
            pygame.init()
            self.screen = pygame.display.set_mode((self.WIDTH, self.HEIGHT))
            pygame.display.set_caption("ML Training Arena Pipeline")
            self.clock = pygame.time.Clock()
            self.font = pygame.font.SysFont("Consolas", 12)

        return self._get_obs(), {}

    def step(self, action: int):
        """Ticks exactly one singular physics frame interaction."""
        self.frame_count += 1
        
        # 1. Fetch our opponent's action automatically (mode set in reset)
        p2_action = self._opponent_action()
        
        # Cache HP/distance before processing frame changes for reward deltas
        p1_hp_before = self.player_1.hp
        p2_hp_before = self.player_2.hp
        prev_distance = abs(self.player_2.pos_x - self.player_1.pos_x)
        
        # 2. Phase 1: Universal state declaration (Position vectors + Defensive states)
        self.player_1.apply_movement_and_defense(action)
        self.player_2.apply_movement_and_defense(p2_action)
        
        # 3. Apply physics calculations across the canvas
        self.all_sprites.update()
        
        # 4. Phase 2: Combat strike damage resolution
        self.player_1.resolve_combat(action, opponent=self.player_2)
        self.player_2.resolve_combat(p2_action, opponent=self.player_1)
        
        # 5. Handle Visual Renders if in Human Watch mode
        if self.render_mode == "human":
            self._render_frame()

        # 6. Style-weighted reward shaping (see _shape_reward)
        damage_dealt = p2_hp_before - self.player_2.hp
        damage_taken = p1_hp_before - self.player_1.hp
        new_distance = abs(self.player_2.pos_x - self.player_1.pos_x)
        reward = self._shape_reward(damage_dealt, damage_taken, prev_distance,
                                     new_distance, self.player_1.is_blocking)

        # 7. Evaluate Termination Boundaries
        terminated = False
        if self.player_1.hp <= 0 or self.player_2.hp <= 0:
            terminated = True
            if self.player_1.hp > 0:
                reward += 50.0  # Big Victory Bonus!
            else:
                reward -= 50.0  # Knockout Defeat Penalty

        # Timeout safety constraint at 2000 frames (~33 seconds max)
        truncated = self.frame_count >= 2000
        
        return self._get_obs(), reward, terminated, truncated, {}

    def _opponent_action(self) -> int:
        """P2 action by episode mode: heuristic gatekeeper, passive dummy, runner, or frozen policy."""
        if self.opponent_mode == "policy":
            if self.opponent_policy is None:
                return self.player_2.get_heuristic_action(self.player_1)
            # Canonical P1 orientation for the frozen snapshot (it trained as P1).
            obs = np.concatenate([
                mirror_state(self.player_2.export_to_numpy_state()),
                mirror_state(self.player_1.export_to_numpy_state()),
            ]).astype(np.float32)
            try:
                action, _ = self.opponent_policy.predict(obs, deterministic=False)
            except TypeError:
                action, _ = self.opponent_policy.predict(obs)
            action = int(np.asarray(action).reshape(-1)[0]) % 7
            return {1: 2, 2: 1}.get(action, action)  # mirrored frame -> real direction
        if self.opponent_mode == "passive":
            dx = self.player_1.pos_x - self.player_2.pos_x
            if abs(dx) <= 70:
                roll = random.random()
                if roll < 0.40:
                    return 5  # block incoming pressure
                if roll < 0.55:
                    return 4  # occasional counter-swing
            return 0
        if self.opponent_mode == "runner":
            away = 1 if self.player_2.pos_x < self.player_1.pos_x else 2
            if random.random() < 0.05:
                return 3
            return away
        return self.player_2.get_heuristic_action(self.player_1)

    def _get_obs(self) -> np.ndarray:
        """Concats the float states of both combatants into a structured 14-dimensional array."""
        return np.concatenate([
            self.player_1.export_to_numpy_state(),
            self.player_2.export_to_numpy_state()
        ]).astype(np.float32)

    def _render_frame(self):
        """Handles Pygame monitor drawing display."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                
        self.screen.fill((20, 12, 28)) # Dark purple training canvas
        pygame.draw.line(self.screen, (45, 35, 60), (0, 264), (self.WIDTH, 264), 2)
        
        self.all_sprites.draw(self.screen)
        
        p1_lbl = self.font.render(f"P1 Net (HP: {self.player_1.hp})", True, self.player_1.color)
        p2_lbl = self.font.render(f"P2 Bot (HP: {self.player_2.hp})", True, self.player_2.color)
        self.screen.blit(p1_lbl, (int(self.player_1.pos_x), int(self.player_1.pos_y) - 20))
        self.screen.blit(p2_lbl, (int(self.player_2.pos_x), int(self.player_2.pos_y) - 20))
        
        pygame.display.flip()
        self.clock.tick(self.metadata["render_fps"])

    def close(self):
        if self.screen is not None:
            pygame.quit()