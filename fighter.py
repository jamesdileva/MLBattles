import os

import numpy as np
import pygame


def _log_hit(message):
    """Hit/block/dash combat logging; set MLBATTLES_QUIET_HITS=1 to silence (training/eval)."""
    if os.getenv("MLBATTLES_QUIET_HITS", "").strip().lower() not in ("1", "true", "yes"):
        print(message)


def normalize_style_weights(weights=None):
    """Normalize {aggression, evasion, defense} weights to sum to 1.0.

    Missing/invalid input falls back to balanced thirds. Negative values are
    rejected by factory.create_fighter before persistence; here they are
    clamped to 0 so a malformed stats dict can never crash the arena.
    """
    keys = ("aggression", "evasion", "defense")
    try:
        values = [max(0.0, float((weights or {}).get(k, 1.0 / 3.0))) for k in keys]
    except (TypeError, ValueError):
        values = [1.0 / 3.0] * 3
    total = sum(values)
    if total <= 0:
        values = [1.0 / 3.0] * 3
        total = 1.0
    return {k: v / total for k, v in zip(keys, values)}


def mirror_state(state):
    """Mirror a 7-dim fighter state left<->right (x 800-x, vx negated).

    Canonicalizes a right-side (P2) fighter into the left-spawn orientation
    policies are trained in; shared by arena/battle self-play observations.
    """
    mirrored = np.array(state, dtype=np.float32)
    mirrored[0] = 800.0 - mirrored[0]
    mirrored[2] = -mirrored[2]
    return mirrored


class EngineFighter(pygame.sprite.Sprite):
    def __init__(self, factory_stats: dict, spawn_x: int, spawn_y: int):
        super().__init__()
        
        # Meta & Stats Mapping
        self.owner_id = factory_stats["owner_id"]
        self.name = factory_stats["fighter_name"]
        self.hp = factory_stats["hp"]
        self.max_hp = factory_stats["hp"]
        self.attack_power = factory_stats["attack_power"]
        self.defense = factory_stats["defense"]
        self.speed_stat = factory_stats["speed"]
        self.scale = factory_stats["scale_multiplier"]
        self.palette = factory_stats["color_palette"]
        self.fighter_id = factory_stats.get("fighter_id")
        self.chassis_type = factory_stats.get("chassis_type", "STRIKER")
        self.style_weights = normalize_style_weights(factory_stats.get("style_weights"))
        self.brain = factory_stats.get("brain", "heuristic")
        self.brain_model = factory_stats.get("brain_model")
        
        # Kinematics Float Vectors
        self.pos_x = float(spawn_x)
        self.pos_y = float(spawn_y)
        self.vx = 0.0
        self.vy = 0.0
        
        # Core Physics Constants
        self.gravity = 0.8
        self.friction = 0.85
        self.accel = 1.2
        self.jump_power = -14.0
        
        # State Flags & System Cooldowns
        self.is_grounded = False
        self.floor_y = 264
        self.facing_right = True
        self.attack_cooldown = 0
        self.dash_cooldown = 0
        self.is_blocking = False
        
        # Visual Asset Configuration
        self.width = int(32 * self.scale)
        self.height = int(64 * self.scale)
        self.image = pygame.Surface((self.width, self.height))
        palette_colors = {
            "GOLDEN_CYBER": (255, 215, 0),
            "CRIMSON": (220, 60, 80),
            "VIOLET": (150, 100, 255),
        }
        self.color = palette_colors.get(self.palette, (0, 255, 255))
        self.image.fill(self.color)
        self.rect = self.image.get_rect()
        self.rect.topleft = (int(self.pos_x), int(self.pos_y))

   # Inside EngineFighter class within fighter.py

    def update(self):
        """Processes environment kinematics ONLY. Cooldown and block resets move out of here!"""
        if not self.is_grounded:
            self.vy += self.gravity
            
        self.vx *= self.friction
        if abs(self.vx) < 0.05: self.vx = 0.0
        
        self.pos_x += self.vx
        self.pos_y += self.vy
        
        if self.pos_y + self.height >= self.floor_y:
            self.pos_y = float(self.floor_y - self.height)
            self.vy = 0.0
            self.is_grounded = True
        else:
            self.is_grounded = False
            
        if self.pos_x < 0:
            self.pos_x = 0.0
            self.vx = 0.0
        elif self.pos_x + self.width > 800:
            self.pos_x = float(800 - self.width)
            self.vx = 0.0
            
        self.rect.x = int(self.pos_x)
        self.rect.y = int(self.pos_y)

# Ensure these are indented exactly 4 spaces inside your EngineFighter class:

    def move_left(self):
        """Applies leftward acceleration up to maximum speed."""
        self.vx -= self.accel
        if self.vx < -self.speed_stat: 
            self.vx = -self.speed_stat

    def move_right(self):
        """Applies rightward acceleration up to maximum speed."""
        self.vx += self.accel
        if self.vx > self.speed_stat: 
            self.vx = self.speed_stat

    def jump(self):
        """Triggers upward velocity impulse if grounded."""
        if self.is_grounded:
            self.vy = self.jump_power
            self.is_grounded = False

    def apply_movement_and_defense(self, action_id: int):
        """PHASE 1: Universal state declaration. Everyone sets their defense and positions FIRST."""
        if self.attack_cooldown > 0: self.attack_cooldown -= 1
        if self.dash_cooldown > 0:  self.dash_cooldown -= 1
        
        self.is_blocking = False
        self.image.fill(self.color)

        if self.vx > 0.1:     self.facing_right = True
        elif self.vx < -0.1:  self.facing_right = False

        # These will route perfectly now!
        if action_id == 1:    self.move_left()
        elif action_id == 2:  self.move_right()
        elif action_id == 3:  self.jump()
        elif action_id == 5:  self.trigger_block()
        elif action_id == 6:  self.trigger_air_dash()

    def resolve_combat(self, action_id: int, opponent: 'EngineFighter' = None):
        """PHASE 2: Hitbox intersections occur only AFTER everyone's shields are verified."""
        if action_id == 4 and opponent:
            self.trigger_attack(opponent)

    def trigger_block(self):
        self.is_blocking = True
        self.vx *= 0.5 
        self.image.fill((140, 140, 160) if self.palette != "GOLDEN_CYBER" else (190, 160, 40))

    def trigger_air_dash(self):
        if not self.is_grounded and self.dash_cooldown == 0:
            self.dash_cooldown = 45 
            dash_force = self.speed_stat * 3.0
            self.vx = dash_force if self.facing_right else -dash_force
            self.vy = -1.5 
            _log_hit(f"AIR DASH ENGAGED: {self.name} zipped through the atmosphere!")

    def trigger_attack(self, opponent: 'EngineFighter'):
        if self.attack_cooldown == 0:
            self.attack_cooldown = 25 
            
            hitbox_width = 40
            hitbox_height = 20
            hitbox_x = self.rect.right if self.facing_right else self.rect.left - hitbox_width
            hitbox_y = self.rect.centery - (hitbox_height // 2)
            
            attack_rect = pygame.Rect(hitbox_x, hitbox_y, hitbox_width, hitbox_height)
            
            if attack_rect.colliderect(opponent.rect):
                base_damage = max(1, self.attack_power - opponent.defense)
                
                if opponent.is_blocking:
                    final_damage = max(1, int(base_damage * 0.25))
                    _log_hit(f"BLOCKED! {opponent.name} absorbed the hit! Took only {final_damage} DMG.")
                else:
                    final_damage = base_damage
                    _log_hit(f"DIRECT HIT! {self.name} struck {opponent.name} for {final_damage} DMG!")
                    
                opponent.hp -= final_damage
                if opponent.hp < 0: opponent.hp = 0

    def get_heuristic_action(self, opponent: 'EngineFighter') -> int:
        """Heuristic calculation mapping."""
        if not opponent or opponent.hp <= 0: return 0
        import random

        dx = opponent.pos_x - self.pos_x
        attack_range = 45.0

        # Reactive Counter-Shielding:
        # If the enemy is in range and their weapon is ready, predict a incoming strike!
# AI    LOGIC BRANCH: POSITIONING & GROUND COMBAT
        if abs(dx) <= attack_range:
            if self.attack_cooldown == 0:
                return 4 # Strike!
            else:
                # MIXED STRATEGY (No more infinite turtle loops!)
                # Style weights tilt the odds: defense -> more blocking,
                # evasion -> more tactical retreats. Balanced weights
                # (thirds) reproduce the original ~30/40/30 mix.
                w = self.style_weights
                block_p = min(0.60, 0.9 * w["defense"])
                retreat_p = (1.0 - block_p) * min(0.80, 1.2 * w["evasion"])
                roll = random.random()
                if roll < block_p: return 5
                elif roll < block_p + retreat_p: return 1 if dx > 0 else 2
                else:             return 0

        if not self.is_grounded and abs(dx) > 120 and self.dash_cooldown == 0:
            if (dx > 0 and self.facing_right) or (dx < 0 and not self.facing_right):
                return 6

        if abs(dx) <= attack_range:
            return 4 if self.attack_cooldown == 0 else 5
            
        # Aggressive fighters jump in more often while closing distance.
        if random.random() < 0.02 + 0.09 * self.style_weights["aggression"]:
            return 3

        return 2 if dx > 0 else 1

    def export_to_numpy_state(self):
        return np.array([
            self.pos_x, self.pos_y, self.vx, self.vy, float(self.hp),
            1.0 if self.is_grounded else 0.0, 1.0 if self.is_blocking else 0.0
        ], dtype=np.float32)