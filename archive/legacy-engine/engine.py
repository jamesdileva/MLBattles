import sys
import numpy as np
import pygame

# Initialize Pygame CE
pygame.init()

# --- CONFIGURATION CONSTANTS ---
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 720
GROUND_Y = 600  # Floor line
FPS = 60

# Physics Parameters
GRAVITY = 0.8
JUMP_FORCE = -18
MOVE_SPEED = 7

# Aesthetics
COLOR_BG = (10, 10, 14)
COLOR_FIGHTER_A = (0, 255, 200)   # Teal
COLOR_FIGHTER_B = (255, 0, 128)   # Hot Pink
COLOR_HITBOX = (255, 255, 0)      # Yellow for active attacks

class MidnightEngine:
    def __init__(self):
        self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
        pygame.display.set_caption("Project Midnight Syndicate - Sprint 1 Vector Logic")
        self.clock = pygame.time.Clock()
        self.is_running = True
        
        # Fighter Dimension Specs
        self.w = 50
        self.h = 80
        
        # Fighter A Vector States (X, Y, Vx, Vy, Is_Jumping, Is_Attacking, Attack_Cooldown)
        self.p1_x, self.p1_y = 300, GROUND_Y - self.h
        self.p1_vx, self.p1_vy = 0, 0
        self.p1_is_jumping = False
        self.p1_is_attacking = False
        self.p1_attack_timer = 0
        
        # Fighter B Vector States
        self.p2_x, self.p2_y = 930, GROUND_Y - self.h
        self.p2_vx, self.p2_vy = 0, 0
        self.p2_is_jumping = False
        self.p2_is_attacking = False
        self.p2_attack_timer = 0

    def process_inputs(self):
        """Standard keyboard wrapper to simulate manual actions for Sprint 1 testing."""
        keys = pygame.key.get_pressed()
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.is_running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.is_running = False
                
                # Fighter A Input Actions
                if event.key == pygame.K_w and not self.p1_is_jumping:
                    self.p1_vy = JUMP_FORCE
                    self.p1_is_jumping = True
                if event.key == pygame.K_f and not self.p1_is_attacking:
                    self.p1_is_attacking = True
                    self.p1_attack_timer = 10 # Attack state stays active for 10 frames
                
                # Fighter B Input Actions
                if event.key == pygame.K_UP and not self.p2_is_jumping:
                    self.p2_vy = JUMP_FORCE
                    self.p2_is_jumping = True
                if event.key == pygame.K_KP_ENTER and not self.p2_is_attacking:
                    self.p2_is_attacking = True
                    self.p2_attack_timer = 10

        # Fighter A Continuous Horizontal Velocities (A / D)
        self.p1_vx = 0
        if keys[pygame.K_a]: self.p1_vx = -MOVE_SPEED
        if keys[pygame.K_d]: self.p1_vx = MOVE_SPEED

        # Fighter B Continuous Horizontal Velocities (Left / Right Arrows)
        self.p2_vx = 0
        if keys[pygame.K_LEFT]: self.p2_vx = -MOVE_SPEED
        if keys[pygame.K_RIGHT]: self.p2_vx = MOVE_SPEED

    def check_aabb_collision(self, rect1, rect2):
        """Core mathematical box boundary evaluation."""
        x1, y1, w1, h1 = rect1
        x2, y2, w2, h2 = rect2
        return (x1 < x2 + w2 and 
                x1 + w1 > x2 and 
                y1 < y2 + h2 and 
                y1 + h1 > y2)

    def update_physics(self):
        """Applies acceleration vectors, gravity constraints, and resolves damage overlaps."""
        # --- Apply Gravity to Fall Vectors ---
        self.p1_vy += GRAVITY
        self.p2_vy += GRAVITY
        
        # --- Mutate Positions via Velocity Modifiers ---
        self.p1_x += self.p1_vx
        self.p1_y += self.p1_vy
        self.p2_x += self.p2_vx
        self.p2_y += self.p2_vy

        # --- Arena Stage Boundary Constraints (Floor & Walls) ---
        # Fighter A Floor Lock
        if self.p1_y >= GROUND_Y - self.h:
            self.p1_y = GROUND_Y - self.h
            self.p1_vy = 0
            self.p1_is_jumping = False
        # Fighter B Floor Lock
        if self.p2_y >= GROUND_Y - self.h:
            self.p2_y = GROUND_Y - self.h
            self.p2_vy = 0
            self.p2_is_jumping = False
            
        # Left/Right Screen Walls Bounds
        self.p1_x = max(0, min(self.p1_x, SCREEN_WIDTH - self.w))
        self.p2_x = max(0, min(self.p2_x, SCREEN_WIDTH - self.w))

        # --- Attack Lifecycles & Hitbox Calculations ---
        if self.p1_is_attacking:
            self.p1_attack_timer -= 1
            if self.p1_attack_timer <= 0: self.p1_is_attacking = False
            
        if self.p2_is_attacking:
            self.p2_attack_timer -= 1
            if self.p2_attack_timer <= 0: self.p2_is_attacking = False

        # Evaluate Hit Success
        self.process_combat_collisions()

    def process_combat_collisions(self):
        """Determines if an offensive hitbox intersects a competitor's defensive hurtbox."""
        # Define base body hurtboxes
        p1_hurtbox = (self.p1_x, self.p1_y, self.w, self.h)
        p2_hurtbox = (self.p2_x, self.p2_y, self.w, self.h)

        # If Fighter A attacks, extend a box forward 40 pixels in front of their current direction
        if self.p1_is_attacking:
            # Simple facing logic based on relative positions
            direction = 1 if self.p1_x <= self.p2_x else -1
            p1_hitbox = (self.p1_x + (self.w * direction), self.p1_y + 10, 40, 30)
            
            if self.check_aabb_collision(p1_hitbox, p2_hurtbox):
                print("💥 Fighter A landed a hit on Fighter B!")

        # If Fighter B attacks
        if self.p2_is_attacking:
            direction = 1 if self.p2_x <= self.p1_x else -1
            p2_hitbox = (self.p2_x + (self.w * direction), self.p2_y + 10, 40, 30)
            
            if self.check_aabb_collision(p2_hitbox, p1_hurtbox):
                print("💥 Fighter B landed a hit on Fighter A!")

    def get_observation_vector(self):
        """
        The Holy Grail of Sprint 1: Compiles all data points into a single, flat
        NumPy vector tracking array. This is exactly what the RL network digests.
        """
        obs = np.array([
            self.p1_x / SCREEN_WIDTH,  # Normalized position coordinates between 0.0 and 1.0
            self.p1_y / SCREEN_HEIGHT,
            self.p1_vx / MOVE_SPEED,   # Normalized speed ratios
            self.p1_vy / 20.0,
            1.0 if self.p1_is_attacking else 0.0,
            
            self.p2_x / SCREEN_WIDTH,
            self.p2_y / SCREEN_HEIGHT,
            self.p2_vx / MOVE_SPEED,
            self.p2_vy / 20.0,
            1.0 if self.p2_is_attacking else 0.0,
            
            (self.p2_x - self.p1_x) / SCREEN_WIDTH, # Relative distance tracker vector
            1.0 if (self.p1_y < self.p2_y) else 0.0  # Vertical elevation advantage indicator
        ], dtype=np.float32)
        return obs

    def render_frame(self):
        """Draws the current vector space bounding limits."""
        self.screen.fill(COLOR_BG)
        
        # Draw Floor Line
        pygame.draw.line(self.screen, (40, 40, 50), (0, GROUND_Y), (SCREEN_WIDTH, GROUND_Y), 2)
        
        # Draw Fighter A (Teal Body)
        pygame.draw.rect(self.screen, COLOR_FIGHTER_A, (self.p1_x, self.p1_y, self.w, self.h), 2)
        if self.p1_is_attacking:
            dir_1 = 1 if self.p1_x <= self.p2_x else -1
            pygame.draw.rect(self.screen, COLOR_HITBOX, (self.p1_x + (self.w * dir_1), self.p1_y + 10, 40, 30))
            
        # Draw Fighter B (Pink Body)
        pygame.draw.rect(self.screen, COLOR_FIGHTER_B, (self.p2_x, self.p2_y, self.w, self.h), 2)
        if self.p2_is_attacking:
            dir_2 = 1 if self.p2_x <= self.p1_x else -1
            pygame.draw.rect(self.screen, COLOR_HITBOX, (self.p2_x + (self.w * dir_2), self.p2_y + 10, 40, 30))
        
        pygame.display.flip()

    def run(self):
        """Master execution engine frame pacer loop."""
        while self.is_running:
            self.process_inputs()
            self.update_physics()
            self.render_frame()
            
            # Print out the vector matrix to the console to confirm tracking functionality
            if pygame.time.get_ticks() % 500 < 16:  # Print roughly every half-second
                print(f"Matrix Output Array Sample:\n{self.get_observation_vector()}\n")
                
            self.clock.tick(FPS)
            
        pygame.quit()
        sys.exit()

if __name__ == "__main__":
    game = MidnightEngine()
    game.run()