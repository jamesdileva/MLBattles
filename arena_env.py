import gymnasium as gym
from gymnasium import spaces
import numpy as np
import pygame
import time

from fighter import EngineFighter

class SyndicateArenaEnv(gym.Env):
    """
    Task 4.2: Farama Gymnasium Wrapper for Syndicate Arena.
    Neural Net plays as Player 1 against the Heuristic Gatekeeper (Player 2).
    """
    metadata = {"render_modes": ["human", "headless"], "render_fps": 60}

    def __init__(self, render_mode="headless"):
        super().__init__()
        self.render_mode = render_mode
        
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

    def reset(self, seed=None, options=None):
        """Resets the environment state to initiate a brand new training round."""
        super().reset(seed=seed)
        
        # Generate mock stat profiles for instantiation templates
        p1_stats = {"owner_id": 1, "fighter_name": "AI_Challenger", "hp": 100, "attack_power": 15, "defense": 5, "speed": 6.0, "scale_multiplier": 1.0, "color_palette": "CYBER"}
        p2_stats = {"owner_id": 2, "fighter_name": "Heuristic_Gatekeeper", "hp": 100, "attack_power": 15, "defense": 5, "speed": 6.0, "scale_multiplier": 1.0, "color_palette": "GOLDEN_CYBER"}
        
        # Spawn them back at opposite corners
        self.player_1 = EngineFighter(p1_stats, spawn_x=150, spawn_y=200)
        self.player_2 = EngineFighter(p2_stats, spawn_x=600, spawn_y=200)
        
        self.all_sprites = pygame.sprite.Group(self.player_1, self.player_2)
        self.frame_count = 0
        
        if self.render_mode == "human" and self.screen is None:
            pygame.init()
            self.screen = pygame.display.set_mode((self.WIDTH, self.HEIGHT))
            pygame.display.set_caption("🧠 ML Training Arena Pipeline")
            self.clock = pygame.time.Clock()
            self.font = pygame.font.SysFont("Consolas", 12)

        return self._get_obs(), {}

    def step(self, action: int):
        """Ticks exactly one singular physics frame interaction."""
        self.frame_count += 1
        
        # 1. Fetch our opponent's heuristic action choice automatically
        p2_action = self.player_2.get_heuristic_action(self.player_1)
        
        # Cache HP values before processing frame changes to calculate reward deltas
        p1_hp_before = self.player_1.hp
        p2_hp_before = self.player_2.hp
        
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

        # 6. CRITICAL ML HIGH-VALUE REWARD SHAPING SYSTEM
        reward = 0.0
        
        # Calculate health changes
        damage_dealt = p2_hp_before - self.player_2.hp
        damage_taken = p1_hp_before - self.player_1.hp
        
        # Quantifiable Reward Additions
        reward += damage_dealt * 1.0   # Reward heavily for landing attacks
        reward -= damage_taken * 0.8   # Penalize for taking damage
        
        # Small penalty per frame to incentivize aggressive finishes instead of passive stalling
        reward -= 0.01 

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