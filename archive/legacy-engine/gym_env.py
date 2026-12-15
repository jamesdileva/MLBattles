import gymnasium as gym
from gymnasium import spaces
import numpy as np
from engine import MidnightEngine, GROUND_Y

class MidnightGymEnv(gym.Env):
    """A Gymnasium wrapper for the Midnight Syndicate vector engine."""
    metadata = {"render_modes": ["headless"]}

    def __init__(self):
        super(MidnightGymEnv, self).__init__()
        
        # Instantiate our Sprint 1 engine in a headless capacity (no visuals during raw training)
        self.engine = MidnightEngine()
        
        # Define Action Space: 5 discrete choices for the AI
        # 0: Idle, 1: Left, 2: Right, 3: Jump, 4: Attack
        self.action_space = spaces.Discrete(5)
        
        # Define Observation Space: 12 flat float metrics matching our Sprint 1 vector layout
        self.observation_space = spaces.Box(
            low=-np.inf, high=np.inf, shape=(12,), dtype=np.float32
        )

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)
        
        # Reset engine positions back to default matrix bounds
        self.engine.p1_x, self.engine.p1_y = 300, GROUND_Y - self.engine.h
        self.engine.p1_vx, self.engine.p1_vy = 0, 0
        self.engine.p1_is_jumping = False
        self.engine.p1_is_attacking = False
        self.engine.p1_attack_timer = 0
        
        self.engine.p2_x, self.engine.p2_y = 930, GROUND_Y - self.engine.h
        self.engine.p2_vx, self.engine.p2_vy = 0, 0
        self.engine.p2_is_jumping = False
        self.engine.p2_is_attacking = False
        self.engine.p2_attack_timer = 0
        
        observation = self.engine.get_observation_vector()
        info = {}
        return observation, info

    def step(self, action):
        """Executes one single atomic frame of logic decided by the AI."""
        # --- 1. Map AI Action Integer to Physics Modifiers ---
        self.engine.p1_vx = 0
        if action == 1:   # Move Left
            self.engine.p1_vx = -7
        elif action == 2: # Move Right
            self.engine.p1_vx = 7
        elif action == 3 and not self.engine.p1_is_jumping: # Jump
            self.engine.p1_vy = -18
            self.engine.p1_is_jumping = True
        elif action == 4 and not self.engine.p1_is_attacking: # Attack
            self.engine.p1_is_attacking = True
            self.engine.p1_attack_timer = 10

        # --- 2. Execute a Dumb Rule Set for Bot B (Opponent Target Dummy) ---
        # Bot B will just slowly track toward Bot A for training purposes
        self.engine.p2_vx = -3 if self.engine.p2_x > self.engine.p1_x else 3

        # --- 3. Step the Physics Engine Frame ---
        # Cache old conditions to calculate reward differentials
        old_distance = abs(self.engine.p2_x - self.engine.p1_x)
        
        self.engine.update_physics()
        
        new_distance = abs(self.engine.p2_x - self.engine.p1_x)
        new_obs = self.engine.get_observation_vector()

        # --- 4. The Core Reward Matrix ---
        reward = 0.0
        
        # Reward structural proximity (encourage it to close gaps instead of endless vertical jumps)
        if new_distance < old_distance:
            reward += 0.1
        else:
            reward -= 0.1

        # Check for successful hitbox overlaps (Massive Reinforcement)
        # We check Fighter A's active hit state
        if self.engine.p1_is_attacking and self.engine.p1_attack_timer == 9:
            p1_dir = 1 if self.engine.p1_x <= self.engine.p2_x else -1
            p1_hitbox = (self.engine.p1_x + (self.engine.w * p1_dir), self.engine.p1_y + 10, 40, 30)
            p2_hurtbox = (self.engine.p2_x, self.engine.p2_y, self.engine.w, self.engine.h)
            
            if self.engine.check_aabb_collision(p1_hitbox, p2_hurtbox):
                reward += 15.0  # Jackpot reward for landing an attack swipe!

        # Check if dummy bot hit us
        if self.engine.p2_is_attacking and self.engine.p2_attack_timer == 9:
            p2_dir = 1 if self.engine.p2_x <= self.engine.p1_x else -1
            p2_hitbox = (self.engine.p2_x + (self.engine.w * p2_dir), self.engine.p2_y + 10, 40, 30)
            p1_hurtbox = (self.engine.p1_x, self.engine.p1_y, self.engine.w, self.engine.h)
            
            if self.engine.check_aabb_collision(p2_hitbox, p1_hurtbox):
                reward -= 10.0  # Penalty for getting hit

        # Terminate match if someone wanders too far or timer ticks down (simplified for MVP step)
        truncated = False
        terminated = False

        return new_obs, reward, terminated, truncated, {}