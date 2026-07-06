import pygame
import sys
import time
from queue_manager import arena_queue
from fighter import EngineFighter

def run_production_arena_loop():
    pygame.init()
    WIDTH, HEIGHT = 800, 400
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("🤖 Syndicate Arena - Core Engine")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("Consolas", 14)

    print("🤖 Pygame Simulation Core Initialized. Awaiting combatants...")

    running = True
    active_match = False
    player_1 = None
    player_2 = None
    all_sprites = pygame.sprite.Group()

    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

        # --- MATCH SCHEDULER LAYER ---
        if not active_match:
            match_data = arena_queue.get_next_match()
            if match_data:
                p1_stats, p2_stats = match_data
                player_1 = EngineFighter(p1_stats, spawn_x=200, spawn_y=200)
                player_2 = EngineFighter(p2_stats, spawn_x=550, spawn_y=200)
                all_sprites.empty()
                all_sprites.add(player_1, player_2)
                active_match = True
                print(f"🎬 MATCH LAUNCHED: {player_1.name} VS {player_2.name}")

        # --- GRAPHICS CLEANSE CANVAS TICK ---
        screen.fill((15, 15, 22)) 
        pygame.draw.line(screen, (35, 38, 48), (0, 264), (WIDTH, 264), 2)

        if active_match:
            # 1. COLLECT INTENTIONS FROM BRAINS
            p1_action = player_1.get_heuristic_action(player_2)
            p2_action = player_2.get_heuristic_action(player_1)
            
            # 2. PHASE 1: DECLARE MOVEMENT & DEFENSE CODES SIMULTANEOUSLY
            player_1.apply_movement_and_defense(p1_action)
            player_2.apply_movement_and_defense(p2_action)

            # 3. RUN THE PHYSICAL POSITION MATRIX TRANSLATION
            all_sprites.update()

            # 4. PHASE 2: EVALUATE COMBAT HITBOXES AFTER SHIELDS ARE DEPLOYED
            player_1.resolve_combat(p1_action, opponent=player_2)
            player_2.resolve_combat(p2_action, opponent=player_1)
            
            # 5. DRAW ACTIVE GRAPHICS CANVAS ELEMENTS
            all_sprites.draw(screen)
            
            # 6. ENFORCE HUD TEXT LAYER RENDERING FIRMLY ON TOP
            p1_lbl = font.render(f"{player_1.name} (HP: {player_1.hp})", True, player_1.color)
            p2_lbl = font.render(f"{player_2.name} (HP: {player_2.hp})", True, player_2.color)
            screen.blit(p1_lbl, (int(player_1.pos_x) - 10, int(player_1.pos_y) - 25))
            screen.blit(p2_lbl, (int(player_2.pos_x) - 10, int(player_2.pos_y) - 25))
            
            # Evaluate knockout parameters
            if player_1.hp <= 0 or player_2.hp <= 0:
                winner = player_1.name if player_1.hp > 0 else player_2.name
                print(f"🏆 MATCH DETERMINED! KO Winner: {winner}")
                active_match = False
                all_sprites.empty()
                time.sleep(1.5)
                
        else:
            # Standby Interface Mode Display 
            queue_status = font.render("📡 AWAITING CHALLENGERS... TYPE !join IN CHAT TO ENTER RING", True, (100, 110, 130))
            count_status = font.render(arena_queue.get_status_string(), True, (0, 255, 255))
            screen.blit(queue_status, (180, 180))
            screen.blit(count_status, (280, 210))

        pygame.display.flip()
        clock.tick(60)

    pygame.quit()
    sys.exit()

if __name__ == "__main__":
    run_production_arena_loop()