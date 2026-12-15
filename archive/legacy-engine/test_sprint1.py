import sys
import pygame
from engine import MidnightEngine, MOVE_SPEED, JUMP_FORCE
# uvicorn server:app --reload
# pip freeze > requirements.txt
# venv\Scripts\activate          
class Sprint1BattleTest(MidnightEngine):
    def __init__(self):
        super().__init__()
        pygame.display.set_caption("Project Midnight Syndicate - Sprint 1 Rule-Based Test")

    def process_inputs(self):
        """
        OVERRIDE MANUAL INPUTS.
        We completely ignore the keyboard and let our hardcoded rules
        press the virtual buttons for both bots.
        """
        # Keep window close events working
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.is_running = False

        # --- BOT A LOGIC (Aggressive Attacker) ---
        self.p1_vx = 0
        # Walk toward Bot B
        if self.p1_x < self.p2_x:
            self.p1_vx = MOVE_SPEED
        elif self.p1_x > self.p2_x:
            self.p1_vx = -MOVE_SPEED

        # Distance calculation
        distance_to_b = abs(self.p2_x - self.p1_x)

        # If close enough, strike!
        if distance_to_b < 80 and not self.p1_is_attacking:
            self.p1_is_attacking = True
            self.p1_attack_timer = 10

        # Randomly jump if close to mix it up
        if distance_to_b < 100 and not self.p1_is_jumping and pygame.time.get_ticks() % 100 < 2:
            self.p1_vy = JUMP_FORCE
            self.p1_is_jumping = True


        # --- BOT B LOGIC (Defensive Spacer) ---
        self.p2_vx = 0
        # Try to maintain a specific defensive gap (e.g., 200 pixels away)
        target_defense_x = self.p1_x + 200 if self.p1_x < 640 else self.p1_x - 200
        
        if self.p2_x < target_defense_x:
            self.p2_vx = MOVE_SPEED
        elif self.p2_x > target_defense_x:
            self.p2_vx = -MOVE_SPEED

        # Defensive counter-attack if Bot A breaches the personal space bubble
        if distance_to_b < 60 and not self.p2_is_attacking:
            self.p2_is_attacking = True
            self.p2_attack_timer = 10
            
        # Jump backward defensively if cornered or approached rapidly
        if distance_to_b < 70 and not self.p2_is_jumping:
            self.p2_vy = JUMP_FORCE
            self.p2_is_jumping = True

if __name__ == "__main__":
    # Run our automated simulation battle
    test_match = Sprint1BattleTest()
    test_match.run()