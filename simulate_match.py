import argparse

import numpy as np
import pygame
import sys
import time
from queue_manager import arena_queue
from fighter import EngineFighter


def _load_ppo_brain(path):
    from stable_baselines3 import PPO

    return {"kind": "ppo", "model": PPO.load(path), "path": path}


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
    print(f"WARNING: unknown brain spec {spec!r}; falling back to heuristic.")
    return {"kind": "heuristic"}


def brain_for_profile(stats, override_spec=None):
    """Brain for a fighter profile: CLI/spec override wins, else profile fields."""
    if override_spec:
        return brain_from_spec(override_spec)
    kind = (stats or {}).get("brain", "heuristic")
    if kind == "ppo":
        path = (stats or {}).get("brain_model")
        if path:
            return brain_from_spec(f"ppo:{path}")
        print("WARNING: profile brain=ppo but no brain_model path; falling back to heuristic.")
    return {"kind": "heuristic"}


def choose_action(fighter, opponent, brain=None):
    """Pick an action id (0-6) from a fighter's brain: heuristic or loaded PPO policy."""
    if brain and brain.get("kind") == "ppo":
        obs = np.concatenate([
            fighter.export_to_numpy_state(),
            opponent.export_to_numpy_state(),
        ]).astype(np.float32)
        action, _ = brain["model"].predict(obs, deterministic=True)
        return int(np.asarray(action).reshape(-1)[0]) % 7
    return fighter.get_heuristic_action(opponent)


def run_production_arena_loop(brain_p1=None, brain_p2=None):
    pygame.init()
    WIDTH, HEIGHT = 800, 400
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Syndicate Arena - Core Engine")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("Consolas", 14)

    print("Pygame Simulation Core Initialized. Awaiting combatants...")

    running = True
    active_match = False
    player_1 = None
    player_2 = None
    brain_1 = {"kind": "heuristic"}
    brain_2 = {"kind": "heuristic"}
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
                brain_1 = brain_for_profile(p1_stats, brain_p1)
                brain_2 = brain_for_profile(p2_stats, brain_p2)
                all_sprites.empty()
                all_sprites.add(player_1, player_2)
                active_match = True
                print(f"MATCH LAUNCHED: {player_1.name} VS {player_2.name}")

        # --- GRAPHICS CLEANSE CANVAS TICK ---
        screen.fill((15, 15, 22)) 
        pygame.draw.line(screen, (35, 38, 48), (0, 264), (WIDTH, 264), 2)

        if active_match:
            # 1. COLLECT INTENTIONS FROM BRAINS
            p1_action = choose_action(player_1, player_2, brain_1)
            p2_action = choose_action(player_2, player_1, brain_2)
            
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
                print(f"MATCH DETERMINED! KO Winner: {winner}")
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
    parser = argparse.ArgumentParser(description="Run the live arena loop (window).")
    parser.add_argument("--p1", default=None, help="Player 1 brain: heuristic | ppo:<model-path>")
    parser.add_argument("--p2", default=None, help="Player 2 brain: heuristic | ppo:<model-path>")
    cli_args = parser.parse_args()
    run_production_arena_loop(brain_p1=cli_args.p1, brain_p2=cli_args.p2)