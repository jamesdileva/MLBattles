import argparse
import math
import random
import sys
from dataclasses import dataclass

import pygame

from boss import BOSS_MANAGER
from chaos_director import ChaosDirector
from queue_manager import arena_queue
from fighter import EngineFighter  # noqa: F401  (re-exported for compatibility)

# Shared with bot.py (chat thread) while this loop owns the runner (pygame thread).
CHAOS_DIRECTOR = ChaosDirector()
ACTIVE_RUNNER = None  # set by the live loop; bot checks STANDBY before !bossstart
from progression import create_scheduled_match, get_match, resolve_scheduled_match, start_match
from match_runner import MatchRunner, MatchState, RunnerConfig, brain_for_profile, brain_from_spec, choose_action  # noqa: F401

WIDTH, HEIGHT = 800, 400
FLOOR_Y = 264


# --- Renderer-only feedback effects (Sprint 4; fed by runner "hit" events) --

@dataclass
class _Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: int
    color: tuple
    size: int


class HitEffects:
    """Particles, screen shake, and per-fighter hit flash for landed hits."""

    def __init__(self):
        self.particles = []
        self.shake = 0.0
        self.flash = [0, 0]  # frames remaining per fighter (0=P1, 1=P2)
        self.beam_frames = 0  # laser sweep beam linger

    def reset(self):
        self.particles.clear()
        self.shake = 0.0
        self.flash = [0, 0]
        self.beam_frames = 0

    def on_hit(self, attacker_index, defender, damage, blocked=False):
        defender_index = 1 - attacker_index
        self.flash[defender_index] = 3 if blocked else 6
        self.shake = min(9.0, self.shake + (1.5 if blocked else damage * 0.45))
        count = 5 if blocked else 10
        cx = defender.pos_x + defender.width / 2
        cy = defender.pos_y + defender.height / 2
        for i in range(count):
            color = (150, 170, 255) if blocked else ((255, 220, 80) if i % 3 else (255, 120, 60))
            self.particles.append(_Particle(
                x=cx + random.uniform(-6, 6), y=cy + random.uniform(-10, 10),
                vx=random.uniform(-3, 3), vy=random.uniform(-4, 1),
                life=random.randint(10, 22), color=color, size=random.randint(2, 4),
            ))
        self.particles = self.particles[-300:]

    def on_chaos(self, outcome, p1, p2):
        """Renderer feedback for a Chaos Director outcome (heal/zap/laser)."""
        if not outcome:
            return
        fighters = (p1, p2)
        action = outcome.get("action")

        def burst(fighter, color, count, vy_range=(-4, 1)):
            cx = fighter.pos_x + fighter.width / 2
            cy = fighter.pos_y + fighter.height / 2
            for _ in range(count):
                self.particles.append(_Particle(
                    x=cx + random.uniform(-8, 8), y=cy + random.uniform(-12, 12),
                    vx=random.uniform(-3, 3), vy=random.uniform(*vy_range),
                    life=random.randint(12, 26), color=color, size=random.randint(2, 4),
                ))

        if action == "heal" and outcome.get("healed_index") is not None:
            burst(fighters[outcome["healed_index"]], (90, 255, 140), 14, vy_range=(-4, -1))
        elif action == "zap" and outcome.get("side_index") is not None:
            idx = outcome["side_index"]
            burst(fighters[idx], (255, 220, 80), 16)
            self.flash[idx] = 6
            self.shake = min(9.0, self.shake + 5)
        elif action == "laser":
            self.beam_frames = 6
            self.shake = min(9.0, self.shake + 8)
            for f in fighters:
                burst(f, (255, 160, 60), 10)
        self.particles = self.particles[-300:]

    def update(self):
        alive = []
        for p in self.particles:
            p.x += p.vx
            p.y += p.vy
            p.vy += 0.25
            p.life -= 1
            if p.life > 0:
                alive.append(p)
        self.particles = alive
        self.shake *= 0.85
        if self.shake < 0.2:
            self.shake = 0.0
        self.flash = [max(0, f - 1) for f in self.flash]
        self.beam_frames = max(0, self.beam_frames - 1)

    def offset(self):
        if self.shake < 1:
            return 0, 0
        m = int(self.shake)
        return random.randint(-m, m), random.randint(-m, m)

    def draw(self, screen, ox=0, oy=0):
        if self.beam_frames > 0:
            beam_y = 264 - 40 + oy
            pygame.draw.line(screen, (255, 160, 60), (ox, beam_y), (ox + WIDTH, beam_y), 5)
            pygame.draw.line(screen, (255, 255, 220), (ox, beam_y), (ox + WIDTH, beam_y), 2)
        for p in self.particles:
            pygame.draw.rect(screen, p.color, (p.x + ox - p.size / 2, p.y + oy - p.size / 2, p.size, p.size))


def _make_backdrop(width=WIDTH, height=HEIGHT):
    """Pre-rendered static backdrop: vertical gradient, wall panels, emblem, gridded floor."""
    surface = pygame.Surface((width, height))
    top, horizon = (24, 16, 44), (16, 14, 30)
    for y in range(FLOOR_Y):
        t = y / max(1, FLOOR_Y)
        color = tuple(int(top[i] + (horizon[i] - top[i]) * t) for i in range(3))
        pygame.draw.line(surface, color, (0, y), (width, y))
    pygame.draw.rect(surface, (10, 10, 18), (0, FLOOR_Y, width, height - FLOOR_Y))
    # Wall panels + center emblem (parallax-lite dressing)
    for x in (36, 156, 596, 716):
        pygame.draw.rect(surface, (42, 36, 78), (x, 74, 64, 150), 2)
    pygame.draw.circle(surface, (54, 42, 96), (width // 2, 150), 46, 2)
    pygame.draw.circle(surface, (40, 32, 70), (width // 2, 150), 30, 2)
    # Floor grid
    for x in range(0, width + 1, 80):
        pygame.draw.line(surface, (38, 42, 66), (x, FLOOR_Y), (x, height), 1)
    for i, y in enumerate(range(FLOOR_Y + 18, height, 18), 1):
        pygame.draw.line(surface, (30 + i * 2, 32 + i * 2, 52 + i * 2), (0, y), (width, y), 1)
    pygame.draw.line(surface, (70, 90, 140), (0, FLOOR_Y), (width, FLOOR_Y), 2)
    return surface


def _draw_crowd(screen, now_ms):
    """Simple spectator silhouettes along the top strip, gently bobbing."""
    for row, (y, r) in enumerate(((8, 5), (20, 4))):
        step = 24
        offset = 12 if row else 0
        for x in range(offset, WIDTH, step):
            bob = int(math.sin(now_ms / 300.0 + x * 0.3 + row) * 1.5)
            cx, cy = x, y + bob
            pygame.draw.rect(screen, (40, 34, 66), (cx - 6, cy + r, 12, 7))
            pygame.draw.circle(screen, (56, 48, 92), (cx, cy), r)


def _frac_color(frac):
    if frac > 0.5:
        return (60, 220, 90)
    if frac > 0.25:
        return (240, 200, 60)
    return (230, 70, 60)


def _draw_health_bar(screen, x, y, w, h, frac, ghost_frac, anchor_left):
    """Mirrored fighting-game bar: fills from the outer edge, drains toward center.
    The pale segment is the recent-damage 'ghost' that drains after the hit."""
    frac = min(1.0, max(0.0, frac))
    ghost_frac = min(1.0, max(frac, ghost_frac))
    pygame.draw.rect(screen, (25, 25, 40), (x, y, w, h))
    if anchor_left:  # P1: fill grows rightward from the left edge
        if ghost_frac > frac:
            pygame.draw.rect(screen, (235, 220, 200), (x + w * frac, y, w * (ghost_frac - frac), h))
        pygame.draw.rect(screen, _frac_color(frac), (x, y, w * frac, h))
    else:  # P2: fill grows leftward from the right edge
        if ghost_frac > frac:
            pygame.draw.rect(screen, (235, 220, 200), (x + w * (1 - ghost_frac), y, w * (ghost_frac - frac), h))
        pygame.draw.rect(screen, _frac_color(frac), (x + w * (1 - frac), y, w * frac, h))
    pygame.draw.rect(screen, (180, 180, 200), (x, y, w, h), 2)


def _style_chip(fighter):
    w = fighter.style_weights
    return f"{fighter.chassis_type} A{int(w['aggression'] * 100)} E{int(w['evasion'] * 100)} D{int(w['defense'] * 100)}"


def _attack_hitbox_rect(fighter):
    """Same geometry EngineFighter.trigger_attack uses (debug visualisation)."""
    hit_w, hit_h = 40, 20
    x = fighter.rect.right if fighter.facing_right else fighter.rect.left - hit_w
    y = fighter.rect.centery - hit_h // 2
    return pygame.Rect(x, y, hit_w, hit_h)


def _blit_centered(screen, font, text, color, cx, y):
    label = font.render(text, True, color)
    screen.blit(label, label.get_rect(center=(cx, y)))


def run_production_arena_loop(brain_p1=None, brain_p2=None, speedup=1, demo_mode=False, debug_hitboxes=False):
    global ACTIVE_RUNNER
    """Live streamed loop on MatchRunner (window rendering + queue + settlement).

    Must run off the asyncio/chat thread: pygame display/event calls block.
    bot.py launches this on a daemon thread; the queue and progression
    (single-writer DB transactions) are safe to touch from here.
    """
    from factory import baseline_stats

    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Syndicate Arena - Core Engine")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("Consolas", 13)
    font_big = pygame.font.SysFont("Consolas", 44, bold=True)
    backdrop = _make_backdrop()
    effects = HitEffects()

    print("Pygame Simulation Core Initialized. Awaiting combatants...")

    def _on_betting_close(match_id):
        if match_id:
            start_match(match_id)
            print("BETTING CLOSED - fight starting!")

    def _on_match_end(result, match_id):
        # Runner gives a winner *index*; settlement needs the fighter id (read off the live fighters).
        if match_id:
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
        # Any chaos interventions queued but never applied die with the match: refund them.
        CHAOS_DIRECTOR.refund_pending()
        CHAOS_DIRECTOR.clear_match()

    def _on_error(exc, event):
        CHAOS_DIRECTOR.refund_pending()
        CHAOS_DIRECTOR.clear_match()
        if event.match_id:
            try:
                from progression import cancel_match

                if cancel_match(event.match_id):
                    print(f"Cancelled orphaned scheduled match {event.match_id} after runner crash.")
            except Exception as cancel_exc:
                print(f"WARNING: could not cancel orphaned match {event.match_id} ({cancel_exc})")

    def _on_event(event):
        # Chaos acceptance follows the state machine: open only during LIVE.
        CHAOS_DIRECTOR.set_accepting(event.state == MatchState.LIVE)
        if event.kind == "hit" and runner.p1 is not None and runner.p2 is not None:
            defender = runner.p2 if event.attacker_index == 0 else runner.p1
            effects.on_hit(event.attacker_index, defender, event.damage, blocked=event.blocked)
        elif event.kind == "chaos" and runner.p1 is not None and runner.p2 is not None:
            effects.on_chaos(event.chaos_outcome, runner.p1, runner.p2)

    runner = MatchRunner(
        RunnerConfig(),
        on_event=_on_event,
        on_betting_close=_on_betting_close,
        on_match_end=_on_match_end,
        on_error=_on_error,
        chaos_director=CHAOS_DIRECTOR,
    )
    ACTIVE_RUNNER = runner
    # Boss-mode hit feedback shares the same particle/shake system.
    BOSS_MANAGER.on_hit = lambda target, damage, blocked, is_boss: effects.on_hit(
        attacker_index=1 if is_boss else 0, defender=target, damage=damage, blocked=blocked,
    )
    boss_result_frames = 0
    boss_was_finished = False
    ghost_frac = [1.0, 1.0]
    prev_fighters = (None, None)

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

        # --- MATCH SCHEDULER (STANDBY; boss mode takes precedence) ---
        if BOSS_MANAGER.runner is not None:
            if BOSS_MANAGER.finished:
                if not boss_was_finished:
                    boss_was_finished = True
                    boss_result_frames = 0
                    res = BOSS_MANAGER.result
                    print(f"BOSS FIGHT OVER: {res.winner_side} after {res.frames} frames "
                          f"(boss HP {res.boss_hp}/{res.boss_max_hp}, boss damage taken {res.boss_damage_taken})")
                boss_result_frames += 1
                if boss_result_frames > 120:  # ~2s result recap, then back to the queue
                    BOSS_MANAGER.stop()
                    boss_was_finished = False
        elif runner.state == MatchState.STANDBY:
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
                effects.reset()
                CHAOS_DIRECTOR.bind_match(match_id, p1_stats.get("fighter_name"), p2_stats.get("fighter_name"))
                runner.load_match(p1_stats, p2_stats, brain1=brain_1, brain2=brain_2,
                                  match_id=match_id, is_demo=is_demo)
                print(f"MATCH LAUNCHED: {runner.p1.name} VS {runner.p2.name}{' (DEMO)' if is_demo else ''}")
        elif runner.is_demo and arena_queue.peek_best_pair_ids() is not None:
            # Real challengers arrived: yield the stage immediately.
            print("Demo match aborted - real challengers queued.")
            CHAOS_DIRECTOR.refund_pending()
            CHAOS_DIRECTOR.clear_match()
            runner.abort()

        # --- ADVANCE SIMULATION ---
        if BOSS_MANAGER.active:
            for _ in range(speedup):
                BOSS_MANAGER.step()
            effects.update()
        elif runner.state != MatchState.STANDBY:
            runner.tick(speedup)
            effects.update()

        # --- RENDER ---
        ox, oy = effects.offset()
        screen.blit(backdrop, (ox, oy))
        _draw_crowd(screen, pygame.time.get_ticks())

        if BOSS_MANAGER.runner is not None and BOSS_MANAGER.runner.boss is not None:
            br = BOSS_MANAGER.runner
            boss_fighter = br.boss
            grunt_fighters = [e.fighter for e in br.grunts if e.fighter is not None]
            for f in [boss_fighter, *grunt_fighters]:
                screen.blit(f.image, (f.rect.x + ox, f.rect.y + oy))
            if debug_hitboxes:
                for f in [boss_fighter, *grunt_fighters]:
                    if f.attack_cooldown >= 24:
                        r = _attack_hitbox_rect(f)
                        pygame.draw.rect(screen, (255, 255, 0), (r.x + ox, r.y + oy, r.w, r.h), 2)
            if boss_fighter.is_blocking:
                pygame.draw.rect(screen, (160, 180, 255), (boss_fighter.rect.x + ox, boss_fighter.rect.y + oy, boss_fighter.width, boss_fighter.height), 3)
            if effects.flash[0] > 0:
                pygame.draw.rect(screen, (255, 255, 255), (boss_fighter.rect.x + ox - 2, boss_fighter.rect.y + oy - 2, boss_fighter.width + 4, boss_fighter.height + 4), 3)
            for f in grunt_fighters:
                if f.is_blocking:
                    pygame.draw.rect(screen, (160, 180, 255), (f.rect.x + ox, f.rect.y + oy, f.width, f.height), 3)
                if effects.flash[1] > 0:
                    pygame.draw.rect(screen, (255, 255, 255), (f.rect.x + ox - 2, f.rect.y + oy - 2, f.width + 4, f.height + 4), 3)
            effects.draw(screen, ox, oy)

            # Boss HUD: wide health bar + grunt chips along the top.
            boss_frac = max(0.0, boss_fighter.hp / boss_fighter.max_hp) if boss_fighter.max_hp else 0.0
            _blit_centered(screen, font, f"{boss_fighter.name}  HP {boss_fighter.hp}", boss_fighter.color, WIDTH // 2, 24)
            _draw_health_bar(screen, 150, 36, 500, 16, boss_frac, boss_frac, anchor_left=True)
            for i, entry in enumerate(br.grunts[:6]):
                x = 16 + i * 130
                if entry.fighter is None:
                    lbl = font.render(f"{entry.label[:12]} incoming", True, (150, 160, 200))
                    screen.blit(lbl, (x, 62))
                    continue
                g = entry.fighter
                gfrac = max(0.0, g.hp / g.max_hp) if g.max_hp else 0.0
                lbl = font.render(entry.label[:12], True, g.color)
                screen.blit(lbl, (x, 62))
                _draw_health_bar(screen, x, 80, 110, 8, gfrac, gfrac, anchor_left=True)

            if br.ended and br.result is not None:
                res = br.result
                banner = {"boss": "BOSS WINS!", "grunts": "GRUNTS WIN!"}.get(res.winner_side, "DRAW!")
                _blit_centered(screen, font_big, banner, (255, 215, 0), WIDTH // 2, 140)
                _blit_centered(screen, font, f"boss HP {res.boss_hp}/{res.boss_max_hp}  |  {res.frames} frames", (230, 230, 240), WIDTH // 2, 176)
            else:
                alive_count = sum(1 for e in br.grunts if e.fighter is not None and e.fighter.hp > 0)
                _blit_centered(screen, font, f"!bossjoin to enlist  |  {alive_count} grunts alive", (0, 255, 255), WIDTH // 2, 104)
        elif runner.state != MatchState.STANDBY and runner.p1 is not None:
            fighters = (runner.p1, runner.p2)
            if fighters != prev_fighters:
                ghost_frac = [1.0, 1.0]
                prev_fighters = fighters

            # Fighters (manual blit so screen shake offsets them with the world)
            for f in fighters:
                screen.blit(f.image, (f.rect.x + ox, f.rect.y + oy))
            if debug_hitboxes:
                for f in fighters:
                    if f.attack_cooldown >= 24:  # just struck this frame
                        r = _attack_hitbox_rect(f)
                        pygame.draw.rect(screen, (255, 255, 0), (r.x + ox, r.y + oy, r.w, r.h), 2)
            for idx, f in enumerate(fighters):
                if f.is_blocking:
                    pygame.draw.rect(screen, (160, 180, 255), (f.rect.x + ox, f.rect.y + oy, f.width, f.height), 3)
                if effects.flash[idx] > 0:
                    pygame.draw.rect(screen, (255, 255, 255), (f.rect.x + ox - 2, f.rect.y + oy - 2, f.width + 4, f.height + 4), 3)
            effects.draw(screen, ox, oy)

            # HUD: names + mirrored health bars + style chips + timer
            bar_w, bar_h, bar_y = 330, 14, 52
            for idx, f in enumerate(fighters):
                frac = max(0.0, f.hp / f.max_hp) if f.max_hp else 0.0
                ghost_frac[idx] = frac if ghost_frac[idx] < frac else ghost_frac[idx] + (frac - ghost_frac[idx]) * 0.06
                if idx == 0:
                    name_x, bar_x, anchor_left = 16, 16, True
                    name_lbl = font.render(f"{f.name}  HP {f.hp}", True, f.color)
                    screen.blit(name_lbl, (name_x, 34))
                    chip_lbl = font.render(_style_chip(f), True, (150, 160, 200))
                    screen.blit(chip_lbl, (name_x, 70))
                else:
                    bar_x, anchor_left = WIDTH - 16 - bar_w, False
                    name_lbl = font.render(f"HP {f.hp}  {f.name}", True, f.color)
                    screen.blit(name_lbl, name_lbl.get_rect(topright=(WIDTH - 16, 34)))
                    chip_lbl = font.render(_style_chip(f), True, (150, 160, 200))
                    screen.blit(chip_lbl, chip_lbl.get_rect(topright=(WIDTH - 16, 70)))
                _draw_health_bar(screen, bar_x, bar_y, bar_w, bar_h, frac, ghost_frac[idx], anchor_left)

            if runner.state == MatchState.BETTING:
                timer_text = "BETTING"
            else:
                remaining = max(0, math.ceil((runner.config.max_frames - runner.match_frames) / 60))
                timer_text = f"0:{remaining:02d}" if remaining < 60 else str(remaining)
            _blit_centered(screen, font, timer_text, (230, 230, 240), WIDTH // 2, 42)

            if runner.state == MatchState.BETTING:
                _blit_centered(screen, font, "BETTING OPEN: !bet a|b <amount>", (0, 255, 255), WIDTH // 2, 84)
            elif runner.state in (MatchState.KO, MatchState.RESULT) and runner.result is not None:
                res = runner.result
                if res.winner_index is None:
                    banner = "DRAW! (timeout)" if res.timeout else "DRAW!"
                else:
                    banner = "K.O.!"
                _blit_centered(screen, font_big, banner, (255, 215, 0), WIDTH // 2, 140)
                sub = f"{res.winner_label} wins" if res.winner_index is not None else "no winner"
                _blit_centered(screen, font, f"{sub}  |  damage {res.damage_by_p1} - {res.damage_by_p2}  |  {res.frames} frames", (230, 230, 240), WIDTH // 2, 176)
        else:
            queue_status = font.render("AWAITING CHALLENGERS... TYPE !join IN CHAT TO ENTER RING", True, (100, 110, 130))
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
    parser.add_argument("--debug-hitboxes", action="store_true", help="Draw attack hitboxes on the frame they strike")
    cli_args = parser.parse_args()
    run_production_arena_loop(brain_p1=cli_args.p1, brain_p2=cli_args.p2,
                              speedup=max(1, cli_args.speedup), demo_mode=cli_args.demo,
                              debug_hitboxes=cli_args.debug_hitboxes)
