import argparse

import numpy as np
import pygame
import sys
import time
from queue_manager import arena_queue
from fighter import EngineFighter
from progression import create_scheduled_match, get_match, resolve_scheduled_match, start_match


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


def _mirrored_state(state):
    """Mirror a 7-dim fighter state left<->right (x 800-x, vx negated).

    Models are trained as P1 spawning on the left; feeding a P2 model's
    observation mirrored puts it in that canonical orientation regardless
    of which side of the arena it currently occupies.
    """
    mirrored = np.array(state, dtype=np.float32)
    mirrored[0] = 800.0 - mirrored[0]
    mirrored[2] = -mirrored[2]
    return mirrored


def choose_action(fighter, opponent, brain=None):
    """Pick an action id (0-6) from a fighter's brain: heuristic or loaded PPO policy.

    A PPO brain may set "mirror": True (used for the P2 side) to canonicalize
    its observation; the predicted left/right actions are then swapped back
    into real-world direction (other actions are direction-symmetric; dash
    follows the fighter's real facing, which the mirrored state represents).
    """
    if brain and brain.get("kind") == "ppo":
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


def run_production_arena_loop(brain_p1=None, brain_p2=None):
    pygame.init()
    WIDTH, HEIGHT = 800, 400
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Syndicate Arena - Core Engine")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("Consolas", 14)

    print("Pygame Simulation Core Initialized. Awaiting combatants...")

    MAX_MATCH_FRAMES = 2000  # ~33s at 60fps, mirrors arena_env truncation
    BETTING_FRAMES = 150     # ~2.5s VS/betting window before the fight starts
    running = True
    active_match = False
    active_match_id = None
    betting_frames = 0
    match_frames = 0
    player_1 = None
    player_2 = None
    brain_1 = {"kind": "heuristic"}
    brain_2 = {"kind": "heuristic"}
    all_sprites = pygame.sprite.Group()

    def _settle_match(winner_id):
        nonlocal active_match_id
        if not active_match_id:
            return
        try:
            summary = resolve_scheduled_match(
                active_match_id, winner_id=winner_id,
                damage_a=player_2.max_hp - player_2.hp,
                damage_b=player_1.max_hp - player_1.hp,
                frames=match_frames,
            )
            print(f"MATCH SETTLED: wagers={summary['wager_count']} payouts={summary['payout_total']} refunds={summary['refund_total']}")
        except Exception as exc:
            print(f"WARNING: could not settle match {active_match_id} ({exc})")
        active_match_id = None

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
                if brain_2.get("kind") == "ppo":
                    brain_2 = {**brain_2, "mirror": True}
                all_sprites.empty()
                all_sprites.add(player_1, player_2)
                active_match = True
                match_frames = 0
                active_match_id = None
                betting_frames = 0
                fid_1 = p1_stats.get("fighter_id")
                fid_2 = p2_stats.get("fighter_id")
                if fid_1 and fid_2 and fid_1 != fid_2:
                    try:
                        active_match_id = create_scheduled_match(fid_1, fid_2)
                        match_row = get_match(active_match_id)
                        betting_frames = BETTING_FRAMES
                        print(f"BETTING OPEN for {player_1.name} (a) vs {player_2.name} (b): "
                              f"odds {match_row['odds_fighter_a']} / {match_row['odds_fighter_b']} - !bet a|b <amount>")
                    except Exception as exc:
                        print(f"WARNING: could not open betting for this match ({exc}); fighting without wagers.")
                        active_match_id = None
                print(f"MATCH LAUNCHED: {player_1.name} VS {player_2.name}")

        # --- GRAPHICS CLEANSE CANVAS TICK ---
        screen.fill((15, 15, 22)) 
        pygame.draw.line(screen, (35, 38, 48), (0, 264), (WIDTH, 264), 2)

        if active_match:
            match_frames += 1
            if betting_frames > 0:
                # VS/betting window: fighters idle on stage while chat bets.
                betting_frames -= 1
                p1_action = p2_action = 0
                if betting_frames == 0 and active_match_id:
                    start_match(active_match_id)
                    print("BETTING CLOSED - fight starting!")
            else:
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
            if betting_frames > 0:
                bet_lbl = font.render("BETTING OPEN: !bet a|b <amount>", True, (0, 255, 255))
                screen.blit(bet_lbl, (250, 40))
            
            # Evaluate knockout parameters
            if player_1.hp <= 0 or player_2.hp <= 0:
                if player_2.hp <= 0 and player_1.hp > 0:
                    winner_id, winner = player_1.fighter_id, player_1.name
                elif player_1.hp <= 0 and player_2.hp > 0:
                    winner_id, winner = player_2.fighter_id, player_2.name
                else:
                    winner_id, winner = None, "DRAW (double KO)"
                print(f"MATCH DETERMINED! KO Winner: {winner}")
                _settle_match(winner_id)
                active_match = False
                all_sprites.empty()
                time.sleep(1.5)
            elif match_frames >= MAX_MATCH_FRAMES:
                print(f"MATCH DRAW! Timeout after {match_frames} frames (no KO): {player_1.name} vs {player_2.name}")
                _settle_match(None)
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