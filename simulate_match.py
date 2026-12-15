import argparse

import numpy as np
import pygame
import sys
import time
from queue_manager import arena_queue
from fighter import EngineFighter
from progression import create_scheduled_match, get_match, resolve_scheduled_match, start_match
from match_runner import MatchRunner, MatchState, RunnerConfig, brain_for_profile, brain_from_spec, choose_action


def run_production_arena_loop(brain_p1=None, brain_p2=None, speedup=1, demo_mode=False):
    """Live streamed loop on MatchRunner (window rendering + queue + settlement).

    Must run off the asyncio/chat thread: pygame display/event calls block.
    bot.py launches this on a daemon thread; the queue and progression
    (single-writer DB transactions) are safe to touch from here.
    """
    from factory import baseline_stats

    pygame.init()
    WIDTH, HEIGHT = 800, 400
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Syndicate Arena - Core Engine")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("Consolas", 14)

    print("Pygame Simulation Core Initialized. Awaiting combatants...")

    def _on_betting_close(match_id):
        if match_id:
            start_match(match_id)
            print("BETTING CLOSED - fight starting!")

    def _on_match_end(result, match_id):
        # Runner gives a winner *index*; settlement needs the fighter id (read off the live fighters).
        if not match_id:
            return
        winner_id = None
        if result.winner_index == 0:
            winner_id = runner.p1.fighter_id if runner.p1 else None
        elif result.winner_index == 1:
            winner_id = runner.p2.fighter_id if runner.p2 else None
        try:
            summary = resolve_scheduled_match(
                match_id, winner_id=winner_id,
                damage_a=result.damage_by_p1, damage_b=result.damage_by_p2, frames=result.frames,
            )
            print(f"MATCH SETTLED: wagers={summary['wager_count']} payouts={summary['payout_total']} refunds={summary['refund_total']}")
        except Exception as exc:
            print(f"WARNING: could not settle match {match_id} ({exc})")

    def _on_error(exc, event):
        if event.match_id:
            try:
                from progression import cancel_match

                if cancel_match(event.match_id):
                    print(f"Cancelled orphaned scheduled match {event.match_id} after runner crash.")
            except Exception as cancel_exc:
                print(f"WARNING: could not cancel orphaned match {event.match_id} ({cancel_exc})")

    runner = MatchRunner(
        RunnerConfig(),
        on_betting_close=_on_betting_close,
        on_match_end=_on_match_end,
        on_error=_on_error,
    )

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

        # --- MATCH SCHEDULER (STANDBY) ---
        if runner.state == MatchState.STANDBY:
            pair = arena_queue.get_next_match()
            is_demo = False
            if pair is None and demo_mode:
                pair = (baseline_stats("Demo Striker"), baseline_stats("Demo Skirmisher"))
                is_demo = True
            if pair is not None:
                p1_stats, p2_stats = pair
                brain_1 = brain_for_profile(p1_stats, brain_p1)
                brain_2 = brain_for_profile(p2_stats, brain_p2)
                if brain_2.get("kind") == "ppo":
                    brain_2 = {**brain_2, "mirror": True}
                match_id = None
                fid_1 = p1_stats.get("fighter_id")
                fid_2 = p2_stats.get("fighter_id")
                if fid_1 and fid_2 and fid_1 != fid_2 and not is_demo:
                    try:
                        match_id = create_scheduled_match(fid_1, fid_2)
                        match_row = get_match(match_id)
                        print(f"BETTING OPEN for {p1_stats['fighter_name']} (a) vs {p2_stats['fighter_name']} (b): "
                              f"odds {match_row['odds_fighter_a']} / {match_row['odds_fighter_b']} - !bet a|b <amount>")
                    except Exception as exc:
                        print(f"WARNING: could not open betting for this match ({exc}); fighting without wagers.")
                        match_id = None
                runner.load_match(p1_stats, p2_stats, brain1=brain_1, brain2=brain_2,
                                  match_id=match_id, is_demo=is_demo)
                print(f"MATCH LAUNCHED: {runner.p1.name} VS {runner.p2.name}{' (DEMO)' if is_demo else ''}")
        elif runner.is_demo and arena_queue.peek_best_pair_ids() is not None:
            # Real challengers arrived: yield the stage immediately.
            print("Demo match aborted - real challengers queued.")
            runner.abort()

        # --- ADVANCE SIMULATION ---
        if runner.state != MatchState.STANDBY:
            runner.tick(speedup)

        # --- RENDER ---
        screen.fill((15, 15, 22))
        pygame.draw.line(screen, (35, 38, 48), (0, 264), (WIDTH, 264), 2)

        if runner.state != MatchState.STANDBY and runner.p1 is not None:
            runner.sprites.draw(screen)
            p1_lbl = font.render(f"{runner.p1.name} (HP: {runner.p1.hp})", True, runner.p1.color)
            p2_lbl = font.render(f"{runner.p2.name} (HP: {runner.p2.hp})", True, runner.p2.color)
            screen.blit(p1_lbl, (int(runner.p1.pos_x) - 10, int(runner.p1.pos_y) - 25))
            screen.blit(p2_lbl, (int(runner.p2.pos_x) - 10, int(runner.p2.pos_y) - 25))
            if runner.state == MatchState.BETTING:
                bet_lbl = font.render("BETTING OPEN: !bet a|b <amount>", True, (0, 255, 255))
                screen.blit(bet_lbl, (250, 40))
            elif runner.state in (MatchState.KO, MatchState.RESULT) and runner.result is not None:
                banner = runner.result.winner_label or "DRAW"
                banner_text = f"{banner} WINS!" if runner.result.winner_index is not None else "DRAW!"
                if runner.result.timeout:
                    banner_text = "DRAW! (timeout)"
                banner_lbl = font.render(banner_text, True, (255, 215, 0))
                screen.blit(banner_lbl, (320, 60))
        else:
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
    parser.add_argument("--speedup", type=int, default=1, help="Sim frames per rendered frame (fast-forward)")
    parser.add_argument("--demo", action="store_true", help="Attract/demo matches vs heuristic filler while the queue is empty")
    cli_args = parser.parse_args()
    run_production_arena_loop(brain_p1=cli_args.p1, brain_p2=cli_args.p2,
                              speedup=max(1, cli_args.speedup), demo_mode=cli_args.demo)
