"""Headless smoke tests for the canonical arena (Sprint 0).

No display, no Twitch, no network: SDL dummy driver + UTF-8 stdout keep
Pygame/cp1252 out of the picture. Run: python -m pytest tests/ -q
"""

import os
import sqlite3

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from datetime import datetime, timezone

import numpy as np
import pytest

import database
import factory
import progression
from arena_env import SyndicateArenaEnv
from boss import BossFightRunner, boss_stats, run_boss_fight
from bot import (
    best_fighter_for_owner,
    can_manage_boss,
    find_fighter_by_name_or_id,
    format_leaderboard,
    parse_create_args,
)
from chaos_director import ChaosDirector, apply_chaos_to_fighters, parse_side_arg
from fighter import EngineFighter, _log_hit, mirror_state
from match_runner import MatchRunner, MatchState, RunnerConfig, run_match
from queue_manager import ArenaQueueManager
from simulate_match import (
    HitEffects,
    _attack_hitbox_rect,
    _draw_health_bar,
    _make_backdrop,
    brain_for_profile,
    brain_from_spec,
    choose_action,
)


def test_random_episode_terminates_with_14dim_obs():
    env = SyndicateArenaEnv(render_mode="headless")
    obs, _ = env.reset(seed=0)
    assert obs.shape == (14,)
    assert env.action_space.n == 7

    done = False
    steps = 0
    while not done and steps < 3000:
        obs, _reward, terminated, truncated, _ = env.step(env.action_space.sample())
        done = terminated or truncated
        steps += 1
    assert done, "episode should terminate/truncate within 3000 frames"
    assert obs.shape == (14,)


def test_heuristic_brain_action_in_range():
    env = SyndicateArenaEnv(render_mode="headless")
    env.reset(seed=1)
    action = choose_action(env.player_1, env.player_2, {"kind": "heuristic"})
    assert 0 <= action <= 6


class _StubModel:
    def __init__(self):
        self.seen_shape = None

    def predict(self, obs, deterministic=True):
        self.seen_shape = obs.shape
        return np.array([5]), None


def test_ppo_brain_uses_model_predict_with_14dim_obs():
    env = SyndicateArenaEnv(render_mode="headless")
    env.reset(seed=2)
    stub = _StubModel()
    action = choose_action(env.player_1, env.player_2, {"kind": "ppo", "model": stub})
    assert action == 5
    assert stub.seen_shape == (14,)


def test_ppo_brain_mirror_canonicalizes_p2_obs_and_actions():
    env = SyndicateArenaEnv(render_mode="headless")
    env.reset(seed=2)  # randomized spawns: p1 left side, p2 right side
    p2_x = env.player_2.pos_x

    class LeftModel:
        def predict(self, obs, deterministic=True):
            self.seen = obs
            return np.array([1]), None  # "move left" in canonical frame

    model = LeftModel()
    action = choose_action(env.player_2, env.player_1, {"kind": "ppo", "model": model, "mirror": True})
    # Mirrored: p2's own x appears at 800-x (canonical left), and its
    # canonical "left" maps back to real-world right (2).
    assert model.seen[0] == pytest.approx(800.0 - p2_x)
    assert action == 2


def test_brain_fallbacks_to_heuristic():
    assert brain_for_profile({"brain": "ppo", "brain_model": None})["kind"] == "heuristic"
    assert brain_from_spec("ppo:does/not/exist")["kind"] == "heuristic"
    assert brain_from_spec("heuristic")["kind"] == "heuristic"
    assert brain_from_spec(None)["kind"] == "heuristic"


def test_factory_profile_defaults_to_heuristic_brain(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE users (user_id TEXT PRIMARY KEY, username TEXT, "
        "points_balance INTEGER DEFAULT 500, is_premium INTEGER DEFAULT 0)"
    )
    conn.execute("INSERT INTO users (user_id, username) VALUES ('42', 'tester')")
    conn.commit()
    conn.close()

    def fresh_conn():
        c = sqlite3.connect(db_path)
        c.row_factory = sqlite3.Row
        return c

    monkeypatch.setattr(factory, "get_db_connection", fresh_conn)
    stats = factory.spawn_fighter_profile("42")
    assert stats is not None
    assert stats["brain"] == "heuristic"
    assert stats["brain_model"] is None


def test_create_get_list_persisted_fighter(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "fighters.db"))
    created = factory.create_fighter(
        "alice", "Viper", chassis_type="JUGGERNAUT",
        weights={"aggression": 0.6, "evasion": 0.2, "defense": 0.2},
    )
    assert created["fighter_id"]
    assert created["fighter_name"] == "Viper"
    assert created["chassis_type"] == "JUGGERNAUT"
    assert created["hp"] == 130  # chassis base (owner balance 0 bonus rounds to +3 atk only)
    assert abs(sum(created["style_weights"].values()) - 1.0) < 1e-9
    assert created["style_weights"]["aggression"] == pytest.approx(0.6)

    fetched = factory.get_fighter_profile(created["fighter_id"])
    assert fetched["fighter_id"] == created["fighter_id"]
    assert [f["fighter_id"] for f in factory.list_fighters("alice")] == [created["fighter_id"]]
    assert factory.list_fighters("nobody") == []
    assert factory.get_fighter_profile("missing-id") is None

    opponent = factory.create_fighter("alice", "Opponent")
    progression.record_completed_match(created["fighter_id"], opponent["fighter_id"], winner_id=created["fighter_id"])
    after = factory.get_fighter_profile(created["fighter_id"])
    assert after["total_wins"] == 1 and after["total_losses"] == 0

    trained = factory.update_fighter_brain(created["fighter_id"], "ppo", "models/viper.zip", status="IDLE")
    assert trained["brain"] == "ppo" and trained["brain_model"] == "models/viper.zip"


def test_create_fighter_validation(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "fighters.db"))
    with pytest.raises(ValueError):
        factory.create_fighter("alice", "Bad", chassis_type="NOPE")
    with pytest.raises(ValueError):
        factory.create_fighter("alice", "Bad", weights={"aggression": -0.5})
    with pytest.raises(ValueError):
        factory.create_fighter("alice", "Bad", weights={"speed": 0.5})
    with pytest.raises(ValueError):
        factory.create_fighter("", "Bad")


def _reward_with(weights, dealt=10, taken=4, prev=200, new=180, blocking=False):
    env = SyndicateArenaEnv(render_mode="headless")
    env.p1_weights = weights
    return env._shape_reward(dealt, taken, prev, new, blocking)


def test_reward_shaping_weights_change_reward():
    balanced = {"aggression": 1 / 3, "evasion": 1 / 3, "defense": 1 / 3}
    aggressive = {"aggression": 0.8, "evasion": 0.1, "defense": 0.1}
    evasive = {"aggression": 0.1, "evasion": 0.8, "defense": 0.1}
    # Same combat outcome: aggression pays more for damage/closing, evasion costs more for damage taken.
    assert _reward_with(aggressive) > _reward_with(balanced) > _reward_with(evasive)

    defensive = {"aggression": 0.1, "evasion": 0.1, "defense": 0.8}
    assert _reward_with(defensive, blocking=True) > _reward_with(defensive, blocking=False)


def test_arena_env_config_sets_weights():
    env = SyndicateArenaEnv(render_mode="headless")
    env.reset(seed=0, options={"p1_config": {"weights": {"aggression": 0.7, "evasion": 0.2, "defense": 0.1}}})
    assert env.p1_weights["aggression"] == pytest.approx(0.7)
    assert env.player_1.style_weights["aggression"] == pytest.approx(0.7)


def test_passive_opponent_stays_put_and_seeded_spawns_reproduce():
    env = SyndicateArenaEnv(render_mode="headless")
    env.reset(seed=42, options={"opponent_mode": "passive"})
    first = (env.player_1.pos_x, env.player_2.pos_x)
    env.reset(seed=42, options={"opponent_mode": "passive"})
    assert (env.player_1.pos_x, env.player_2.pos_x) == first  # seeded spawns reproducible

    start_x = env.player_2.pos_x
    for _ in range(60):
        env.step(0)  # P1 idles far away: passive P2 should never chase
    assert env.player_2.pos_x == start_x


def test_run_match_structured_result_and_timeout():
    a = factory.baseline_stats("Alpha")
    b = factory.baseline_stats("Beta")
    result = run_match(a, b, max_frames=200, seed=0)
    assert result.p1_label == "Alpha" and result.p2_label == "Beta"
    assert result.frames <= 200
    assert result.duration_s == result.frames / 60.0
    assert result.damage_by_p1 >= 0 and result.damage_by_p2 >= 0
    if result.winner_index == 0:
        assert result.p2_hp <= 0 and result.winner_label == "Alpha"
    elif result.winner_index == 1:
        assert result.p1_hp <= 0 and result.winner_label == "Beta"

    timed_out = run_match(a, b, max_frames=5, seed=0)
    assert timed_out.timeout is True
    assert timed_out.winner_index is None and timed_out.frames == 5


def _setup_betting(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "sprint2.db"))
    a = factory.create_fighter("owner_a", "Alpha")
    b = factory.create_fighter("owner_b", "Beta")
    conn = database.get_db_connection()
    conn.execute("INSERT INTO users (user_id, username) VALUES ('bettor', 'bettor')")
    conn.execute("INSERT INTO users (user_id, username) VALUES ('bettor2', 'bettor2')")
    conn.commit()
    conn.close()
    return a, b


def _ledger_sum(user_id):
    conn = database.get_db_connection()
    try:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount_change), 0) FROM ledger_transactions WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return row[0]
    finally:
        conn.close()


def test_wager_escrow_payout_elo_and_reconciliation(tmp_path, monkeypatch):
    a, b = _setup_betting(tmp_path, monkeypatch)
    match_id = progression.create_scheduled_match(a["fighter_id"], b["fighter_id"])

    wager = progression.place_wager("bettor", match_id, a["fighter_id"], 100)
    assert wager["wager_status"] == "PENDING"
    assert progression.get_balance("bettor") == 400  # escrowed immediately
    progression.place_wager("bettor2", match_id, b["fighter_id"], 50)

    with pytest.raises(ValueError):
        progression.place_wager("bettor", match_id, a["fighter_id"], 9999)  # insufficient
    with pytest.raises(ValueError):
        progression.place_wager("bettor", match_id, "not-a-fighter", 10)

    summary = progression.resolve_scheduled_match(match_id, winner_id=a["fighter_id"], damage_a=90, damage_b=20, frames=500)
    assert summary["status"] == "COMPLETED" and summary["payout_total"] == 190  # 100 @ 1.90x, equal ELO
    assert progression.get_balance("bettor") == 500 - 100 + 190
    assert progression.get_balance("bettor2") == 450
    # Balances reconcile against the ledger (500 starting points + ledger deltas).
    for user in ("bettor", "bettor2"):
        assert progression.get_balance(user) == 500 + _ledger_sum(user)

    pa = factory.get_fighter_profile(a["fighter_id"])
    pb = factory.get_fighter_profile(b["fighter_id"])
    assert (pa["total_wins"], pa["total_losses"]) == (1, 0)
    assert (pb["total_wins"], pb["total_losses"]) == (0, 1)
    assert pa["tier_rating"] > 1000 > pb["tier_rating"]  # ELO moved both ways

    # Idempotent: resolving again must not double-pay.
    again = progression.resolve_scheduled_match(match_id, winner_id=a["fighter_id"])
    assert again["payout_total"] == 190
    assert progression.get_balance("bettor") == 590


def test_wager_draw_refunds_and_betting_closes_at_start(tmp_path, monkeypatch):
    a, b = _setup_betting(tmp_path, monkeypatch)
    match_id = progression.create_scheduled_match(a["fighter_id"], b["fighter_id"])
    progression.place_wager("bettor", match_id, b["fighter_id"], 100)
    assert progression.start_match(match_id) is True
    with pytest.raises(ValueError, match="closed"):
        progression.place_wager("bettor2", match_id, a["fighter_id"], 10)

    summary = progression.resolve_scheduled_match(match_id, winner_id=None, frames=2000)
    assert summary["refund_total"] == 100
    assert progression.get_balance("bettor") == 500  # stake restored
    pa = factory.get_fighter_profile(a["fighter_id"])
    pb = factory.get_fighter_profile(b["fighter_id"])
    assert pa["total_wins"] == pb["total_wins"] == 0  # draws don't touch W/L...
    assert pa["tier_rating"] == pb["tier_rating"] == 1000  # ...or ELO at equal ratings


def test_record_completed_match_leaderboard_and_stats(tmp_path, monkeypatch):
    a, b = _setup_betting(tmp_path, monkeypatch)
    progression.record_completed_match(a["fighter_id"], b["fighter_id"], winner_id=a["fighter_id"], damage_a=100, damage_b=0, frames=600)
    progression.record_completed_match(a["fighter_id"], b["fighter_id"], winner_id=a["fighter_id"], damage_a=100, damage_b=10, frames=700)

    board = progression.leaderboard(2)
    assert board[0]["fighter_id"] == a["fighter_id"]
    stats = progression.fighter_stats(a["fighter_id"])
    assert stats["matches_played"] == 2 and stats["matches_won"] == 2 and stats["matches_drawn"] == 0


def test_daily_grant_once_per_day(tmp_path, monkeypatch):
    _setup_betting(tmp_path, monkeypatch)
    day1 = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    day2 = datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)
    granted, balance = progression.grant_daily_if_due("bettor", now=day1)
    assert granted is True and balance == 1000
    granted, balance = progression.grant_daily_if_due("bettor", now=day1)
    assert granted is False and balance == 1000
    granted, balance = progression.grant_daily_if_due("bettor", now=day2)
    assert granted is True and balance == 1500


def test_queue_pairs_closest_elo(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "queue.db"))
    fighters = {}
    for owner, elo in (("e1000", 1000), ("e2000", 2000), ("e1200", 1200), ("e1210", 1210)):
        profile = factory.create_fighter(owner, f"Fighter{elo}")
        fighters[owner] = profile
        conn = database.get_db_connection()
        conn.execute("UPDATE fighters SET tier_rating = ? WHERE fighter_id = ?", (elo, profile["fighter_id"]))
        conn.commit()
        conn.close()

    queue = ArenaQueueManager()
    for owner in ("e1000", "e2000", "e1200", "e1210"):
        queue.add_to_queue(owner)

    pair = queue.peek_best_pair_ids()
    assert set(pair) == {"e1200", "e1210"}  # closest ratings, not the front of the queue
    p1, p2 = queue.get_next_match()
    assert {p1["fighter_id"], p2["fighter_id"]} == {fighters["e1200"]["fighter_id"], fighters["e1210"]["fighter_id"]}
    assert list(queue.lobby) == ["e1000", "e2000"]  # everyone else keeps waiting, FIFO intact


def test_runner_state_flow_with_settlement_callback(tmp_path, monkeypatch):
    a, b = _setup_betting(tmp_path, monkeypatch)
    match_id = progression.create_scheduled_match(a["fighter_id"], b["fighter_id"])
    progression.place_wager("bettor", match_id, a["fighter_id"], 100)

    seen_states, betting_closed, ended = [], [], []

    def _settle(result, mid):
        ended.append(result)
        winner = {0: a["fighter_id"], 1: b["fighter_id"]}.get(result.winner_index)
        progression.resolve_scheduled_match(
            mid, winner_id=winner, damage_a=result.damage_by_p1,
            damage_b=result.damage_by_p2, frames=result.frames,
        )

    runner = MatchRunner(
        RunnerConfig(max_frames=2000, betting_frames=3, ko_frames=2, result_frames=2),
        on_event=lambda e: seen_states.append(e.state),
        on_betting_close=lambda mid: (betting_closed.append(mid), progression.start_match(mid)),
        on_match_end=_settle,
    )
    runner.load_match(a, b, match_id=match_id)
    assert runner.state == MatchState.BETTING

    steps = 0
    while runner.state != MatchState.STANDBY and steps < 5000:
        runner.step()
        steps += 1
    assert runner.state == MatchState.STANDBY

    order = [seen_states.index(s) for s in (MatchState.BETTING, MatchState.LIVE, MatchState.KO, MatchState.RESULT)]
    assert order == sorted(order)  # states visited in order

    assert betting_closed == [match_id]
    assert len(ended) == 1 and runner.result is ended[0]
    settled = progression.get_match(match_id)
    assert settled["match_status"] == "COMPLETED"
    expected_balance = {0: 590, 1: 400, None: 500}[ended[0].winner_index]
    assert progression.get_balance("bettor") == expected_balance


def test_runner_crash_recovers_to_standby(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "crash.db"))
    errors = []

    class BoomModel:
        def predict(self, obs, deterministic=True):
            raise RuntimeError("boom")

    runner = MatchRunner(
        RunnerConfig(betting_frames=0, ko_frames=0, result_frames=0),
        on_error=lambda exc, event: errors.append(exc),
    )
    runner.load_match(factory.baseline_stats("Boom"), factory.baseline_stats("Calm"),
                      brain1={"kind": "ppo", "model": BoomModel()})
    runner.step()
    assert runner.state == MatchState.STANDBY
    assert runner.p1 is None
    assert len(errors) == 1 and isinstance(errors[0], RuntimeError)

    # The runner (and therefore the queue) keeps working after a crash.
    runner.load_match(factory.baseline_stats("Calm"), factory.baseline_stats("Boom"))
    for _ in range(10):
        runner.step()
    assert runner.state == MatchState.LIVE


def test_queue_peek_next_match_does_not_pop(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "peek.db"))
    first = factory.create_fighter("q1", "One")
    second = factory.create_fighter("q2", "Two")
    queue = ArenaQueueManager()
    queue.add_to_queue("q1")
    queue.add_to_queue("q2")

    peeked = queue.peek_next_match()
    assert {peeked[0]["fighter_id"], peeked[1]["fighter_id"]} == {first["fighter_id"], second["fighter_id"]}
    assert list(queue.lobby) == ["q1", "q2"]  # peek must not consume the pair

    queue.get_next_match()
    assert list(queue.lobby) == []


def test_runner_emits_hit_events():
    hits = []
    runner = MatchRunner(
        RunnerConfig(betting_frames=0, ko_frames=0, result_frames=0),
        on_event=lambda e: hits.append(e) if e.kind == "hit" else None,
    )
    runner.load_match(factory.baseline_stats("Hitter"), factory.baseline_stats("Target"))
    steps = 0
    while not hits and steps < 1500 and runner.state != MatchState.STANDBY:
        runner.step()
        steps += 1
    assert hits, "heuristic fighters should land at least one hit"
    first = hits[0]
    assert first.attacker_index in (0, 1)
    assert first.damage > 0
    assert isinstance(first.blocked, bool)


def test_hit_effects_spawn_and_decay():
    defender = EngineFighter(factory.baseline_stats("Target"), spawn_x=400, spawn_y=200)
    effects = HitEffects()
    effects.on_hit(attacker_index=0, defender=defender, damage=10, blocked=False)
    assert effects.flash[1] == 6
    assert effects.shake > 0
    assert len(effects.particles) == 10

    import pygame

    screen = pygame.Surface((800, 400))
    effects.draw(screen)  # must not raise
    for _ in range(40):
        effects.update()
    assert effects.particles == []
    assert effects.flash == [0, 0]
    assert effects.shake == 0.0


def test_backdrop_health_bar_and_hitbox_helpers():
    import pygame

    backdrop = _make_backdrop()
    assert backdrop.get_size() == (800, 400)

    screen = pygame.Surface((800, 400))
    _draw_health_bar(screen, 16, 52, 330, 14, frac=0.5, ghost_frac=0.8, anchor_left=True)
    _draw_health_bar(screen, 454, 52, 330, 14, frac=0.25, ghost_frac=0.6, anchor_left=False)

    fighter = EngineFighter(factory.baseline_stats("Striker"), spawn_x=200, spawn_y=200)
    fighter.facing_right = True
    rect = _attack_hitbox_rect(fighter)
    assert rect.x == fighter.rect.right and rect.w == 40


def test_bot_parse_create_args_and_lookup_helpers(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "bot.db"))
    assert parse_create_args("!create Viper") == ("Viper", "STRIKER")
    assert parse_create_args("!create Big Boy JUGGERNAUT") == ("Big Boy", "JUGGERNAUT")
    assert parse_create_args("!create Big Boy") == ("Big Boy", "STRIKER")
    assert parse_create_args("!create") == ("", "STRIKER")

    viper = factory.create_fighter("alice", "Viper")
    factory.create_fighter("bob", "ViperTwo")
    assert find_fighter_by_name_or_id("viper")["fighter_id"] == viper["fighter_id"]
    assert find_fighter_by_name_or_id(viper["fighter_id"])["fighter_name"] == "Viper"
    assert find_fighter_by_name_or_id("nope") is None
    assert best_fighter_for_owner("alice")["fighter_id"] == viper["fighter_id"]
    assert best_fighter_for_owner("ghost") is None

    text = format_leaderboard(progression.leaderboard(2))
    assert "1. Viper" in text and "ELO 1000" in text


def test_server_fighter_and_leaderboard_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "api.db"))
    from fastapi import HTTPException

    import server as api

    created = api.create_fighter_endpoint(
        api.FighterCreate(owner_id="alice", fighter_name="ApiViper", chassis_type="SKIRMISHER",
                          weights={"aggression": 0.5, "evasion": 0.3, "defense": 0.2})
    )
    assert created["status"] == "QUEUED_FOR_TRAINING"
    assert created["fighter_name"] == "ApiViper"
    assert created["style_weights"]["aggression"] == pytest.approx(0.5)

    with pytest.raises(HTTPException) as excinfo:
        api.create_fighter_endpoint(api.FighterCreate(owner_id="alice", fighter_name="Bad", chassis_type="NOPE"))
    assert excinfo.value.status_code == 422

    board = api.leaderboard_endpoint(limit=5)
    assert board["leaders"][0]["fighter_name"] == "ApiViper"


def test_apply_chaos_effects_and_parse_side():
    assert parse_side_arg("a") == 0 and parse_side_arg("B") == 1 and parse_side_arg("p2") == 1
    assert parse_side_arg("middle") is None

    p1 = EngineFighter(factory.baseline_stats("A"), spawn_x=200, spawn_y=200)
    p2 = EngineFighter(factory.baseline_stats("B"), spawn_x=550, spawn_y=200)

    p1.hp = 50
    outcome = apply_chaos_to_fighters("heal", 0, p1, p2)
    assert p1.hp == 75 and outcome["healed"] == 25
    p1.hp = p1.max_hp - 5
    apply_chaos_to_fighters("heal", 0, p1, p2)
    assert p1.hp == p1.max_hp  # capped

    p2.is_blocking = True
    outcome = apply_chaos_to_fighters("zap", 1, p1, p2)
    assert outcome["blocked"] is True and outcome["damage_to_p2"] == 3 and p2.hp == p2.max_hp - 3

    p1.is_blocking = p2.is_blocking = False
    outcome = apply_chaos_to_fighters("laser", None, p1, p2)
    assert outcome["damage_to_p1"] == 12 and outcome["damage_to_p2"] == 12

    with pytest.raises(ValueError):
        apply_chaos_to_fighters("nuke", 0, p1, p2)
    with pytest.raises(ValueError):
        apply_chaos_to_fighters("heal", None, p1, p2)


def test_director_queue_charges_applies_and_refunds(tmp_path, monkeypatch):
    _setup_betting(tmp_path, monkeypatch)
    director = ChaosDirector()
    with pytest.raises(ValueError, match="live fight"):
        director.queue_intervention("bettor", "heal", 0)  # not bound/accepting yet

    director.bind_match("match-1", "Alpha", "Beta")
    director.set_accepting(True)
    queued = director.queue_intervention("bettor", "heal", 0)
    assert queued["cost"] == 200
    assert progression.get_balance("bettor") == 300
    assert director.pending_count == 1

    p1 = EngineFighter(factory.baseline_stats("A"), spawn_x=200, spawn_y=200)
    p2 = EngineFighter(factory.baseline_stats("B"), spawn_x=550, spawn_y=200)
    p1.hp = 50
    outcome = director.apply_next(p1, p2)
    assert outcome["healed"] == 25 and outcome["user_id"] == "bettor"
    assert director.pending_count == 0

    director.queue_intervention("bettor", "heal", 1)  # 200 more -> balance 100
    assert progression.get_balance("bettor") == 100
    assert director.refund_pending() == 200  # match ended before applying: full refund
    assert progression.get_balance("bettor") == 300
    assert director.pending_count == 0


def test_director_insufficient_and_refund(tmp_path, monkeypatch):
    _setup_betting(tmp_path, monkeypatch)
    director = ChaosDirector()
    director.bind_match("match-1", "Alpha", "Beta")
    director.set_accepting(True)

    director.queue_intervention("bettor", "heal", 0)  # 200 spent -> 300 left
    with pytest.raises(ValueError, match="insufficient"):
        director.queue_intervention("bettor", "laser", None)  # 500 > 300
    assert director.pending_count == 1  # failed charge queued nothing

    refunded = director.refund_pending()
    assert refunded == 200
    assert progression.get_balance("bettor") == 500
    assert director.pending_count == 0
    assert any(r["transaction_type"] == "CHAOS_REFUND" for r in progression.ledger_history("bettor", limit=10))


def test_runner_applies_lethal_chaos(tmp_path, monkeypatch):
    _setup_betting(tmp_path, monkeypatch)
    director = ChaosDirector()
    director.bind_match("match-chaos", "Alpha", "Beta")
    director.set_accepting(True)
    director.queue_intervention("bettor", "zap", 1)  # 300 pts, balance 500 -> 200

    events = []
    runner = MatchRunner(
        RunnerConfig(betting_frames=0, ko_frames=5, result_frames=5),
        on_event=lambda e: events.append(e),
        chaos_director=director,
    )
    runner.load_match(factory.baseline_stats("Alpha"), factory.baseline_stats("Beta"))
    runner.p2.hp = 10  # lethal zap range
    runner.step()

    assert runner.state == MatchState.KO
    assert runner.result.winner_index == 0
    chaos_events = [e for e in events if e.kind == "chaos"]
    assert chaos_events and chaos_events[0].chaos_outcome["action"] == "zap"
    assert progression.get_balance("bettor") == 200


def test_boss_stats_scaling():
    scaled = boss_stats(factory.baseline_stats("Champ"))
    assert scaled["hp"] == 300
    assert scaled["attack_power"] == 21
    assert scaled["defense"] == 9
    assert scaled["speed"] == pytest.approx(5.46)
    assert scaled["scale_multiplier"] == pytest.approx(1.4)
    assert scaled["fighter_name"] == "BOSS Champ"
    assert boss_stats(scaled)["fighter_name"] == "BOSS Champ"  # no double prefix


def test_run_boss_fight_outcome_integrity():
    boss = boss_stats(factory.baseline_stats("Champ"))
    grunts = [{"stats": factory.baseline_stats(f"G{i}"), "label": f"G{i}", "user_id": f"u{i}"} for i in range(3)]
    result = run_boss_fight(boss, grunts=grunts, seed=0)
    assert result.winner_side in ("boss", "grunts", None)
    assert result.boss_damage_taken == sum(g.damage_to_boss for g in result.grunts)
    assert result.boss_hp == result.boss_max_hp - result.boss_damage_taken or result.boss_hp == 0
    if result.winner_side == "grunts":
        assert result.boss_hp == 0
    if result.winner_side == "boss" and not result.timeout:
        assert all(not g.alive for g in result.grunts)


def test_boss_grunt_caps_and_uniqueness():
    runner = BossFightRunner()
    runner.start(boss_stats(factory.baseline_stats("Boss")),
                 initial_grunts=[{"stats": factory.baseline_stats("G0"), "label": "G0", "user_id": "u0"}])
    with pytest.raises(ValueError, match="already has a grunt"):
        runner.add_grunt(factory.baseline_stats("G0b"), label="G0b", user_id="u0")
    for i in range(1, 6):
        runner.add_grunt(factory.baseline_stats(f"G{i}"), label=f"G{i}", user_id=f"u{i}")
    with pytest.raises(ValueError, match="full"):
        runner.add_grunt(factory.baseline_stats("G6"), label="G6", user_id="u6")


def test_boss_lethal_grunt_ends_fight():
    runner = BossFightRunner(max_frames=2000)
    runner.start(boss_stats(factory.baseline_stats("Boss")),
                 initial_grunts=[{"stats": factory.baseline_stats("GiantKiller"), "label": "GiantKiller", "user_id": "u1"}])
    runner.boss.hp = 5
    steps = 0
    while not runner.ended and steps < 1500:
        runner.step()
        steps += 1
    assert runner.ended and runner.result.winner_side == "grunts"
    assert runner.result.boss_hp == 0


def test_can_manage_boss_permissions():
    from types import SimpleNamespace

    assert can_manage_boss(SimpleNamespace(id="1", broadcaster=True, moderator=False, badges=[]), "999")
    assert can_manage_boss(SimpleNamespace(id="2", broadcaster=False, moderator=False, badges={"moderator": "1"}), "999")
    assert can_manage_boss(SimpleNamespace(id="999", broadcaster=False, moderator=False, badges=[]), "999")
    assert not can_manage_boss(SimpleNamespace(id="3", broadcaster=False, moderator=False, badges=[]), "999")


def test_mirror_state_helper():
    state = mirror_state([100, 200, 5, -3, 80, 1, 0])
    assert list(state) == [700, 200, -5, -3, 80, 1, 0]


def test_policy_opponent_uses_mirrored_obs_and_swaps_actions():
    class StubPolicy:
        def __init__(self):
            self.seen = None

        def predict(self, obs, deterministic=True):
            self.seen = obs
            return np.array([1]), None  # canonical "move left"

    stub = StubPolicy()
    env = SyndicateArenaEnv(render_mode="headless", opponent_mode="policy", opponent_policy=stub)
    env.reset(seed=2)
    p2_x = env.player_2.pos_x
    action = env._opponent_action()
    assert stub.seen[0] == pytest.approx(800.0 - p2_x)  # canonical P1 orientation
    assert action == 2  # canonical left -> real right for the P2 fighter


def test_onnx_export_and_runtime_match_sb3(tmp_path):
    import pathlib

    pytest.importorskip("onnxruntime")
    pytest.importorskip("onnx")
    model_path = pathlib.Path(__file__).resolve().parent.parent / "trained_models" / "syndicate_ppo_v1.zip"
    if not model_path.exists():
        pytest.skip("no trained model artifact present (gitignored)")

    from onnx_policy import OnnxPolicy, export_onnx

    out = str(tmp_path / "model.onnx")
    export_onnx(str(model_path), out)
    assert pathlib.Path(out).exists()

    policy = OnnxPolicy(out)
    obs = np.random.default_rng(0).normal(size=(14,)).astype(np.float32)
    action, _ = policy.predict(obs, deterministic=True)
    assert 0 <= int(np.asarray(action).reshape(-1)[0]) <= 6

    from stable_baselines3 import PPO

    sb3_action, _ = PPO.load(str(model_path)).predict(obs, deterministic=True)
    assert int(np.asarray(action).reshape(-1)[0]) == int(np.asarray(sb3_action).reshape(-1)[0])


def test_hit_effects_on_chaos():
    p1 = EngineFighter(factory.baseline_stats("A"), spawn_x=200, spawn_y=200)
    p2 = EngineFighter(factory.baseline_stats("B"), spawn_x=550, spawn_y=200)
    effects = HitEffects()
    effects.on_chaos({"action": "laser", "side_index": None}, p1, p2)
    assert effects.beam_frames == 6 and effects.shake > 0 and len(effects.particles) > 0
    effects.update()
    assert effects.beam_frames == 5


def test_donation_webhook_secret_and_idempotency(tmp_path, monkeypatch):
    _setup_betting(tmp_path, monkeypatch)
    from fastapi import HTTPException
    from starlette.requests import Request

    import server as api

    def req(secret=None):
        headers = [(b"x-webhook-secret", secret.encode())] if secret else []
        return Request({"type": "http", "headers": headers})

    monkeypatch.setenv("DONATION_WEBHOOK_SECRET", "testsecret")
    payload = api.DonationWebhook(twitch_id="bettor", amount=5.0, message="hi", external_id="txn-1")

    with pytest.raises(HTTPException) as excinfo:
        api.receive_donation(payload, req("wrong"))
    assert excinfo.value.status_code == 401
    assert progression.get_balance("bettor") == 500

    result = api.receive_donation(payload, req("testsecret"))
    assert result["processed"] is True and result["balance"] == 5500

    conn = database.get_db_connection()
    premium = conn.execute("SELECT is_premium FROM users WHERE user_id = 'bettor'").fetchone()[0]
    conn.close()
    assert premium == 1

    again = api.receive_donation(payload, req("testsecret"))
    assert again["status"] == "DUPLICATE" and again["processed"] is False
    assert progression.get_balance("bettor") == 5500
    assert len([r for r in progression.ledger_history("bettor", limit=50)
                if r["transaction_type"] == "DONATION_BONUS" and r["external_reference_id"] == "txn-1"]) == 1


def test_dashboard_api_list_detail_weights_and_training(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "dash.db"))
    from fastapi import HTTPException

    import server as api

    created = api.create_fighter_endpoint(api.FighterCreate(owner_id="alice", fighter_name="DashViper"))
    fid = created["fighter_id"]

    listed = api.list_fighters_endpoint(owner_id="alice")
    assert [f["fighter_id"] for f in listed["fighters"]] == [fid]
    assert api.list_fighters_endpoint(owner_id="ghost")["fighters"] == []

    detail = api.fighter_detail_endpoint(fid)
    assert detail["fighter_name"] == "DashViper" and detail["matches_played"] == 0
    with pytest.raises(HTTPException) as excinfo:
        api.fighter_detail_endpoint("missing")
    assert excinfo.value.status_code == 404

    updated = api.update_fighter_weights_endpoint(
        fid, api.FighterWeights(weights={"aggression": 0.8, "evasion": 0.1, "defense": 0.1}))
    assert updated["style_weights"]["aggression"] == pytest.approx(0.8)
    with pytest.raises(HTTPException) as excinfo:
        api.update_fighter_weights_endpoint(fid, api.FighterWeights(weights={"aggression": 2.0}))
    assert excinfo.value.status_code == 422
    with pytest.raises(HTTPException) as excinfo:
        api.update_fighter_weights_endpoint("missing", api.FighterWeights(weights={"aggression": 0.5}))
    assert excinfo.value.status_code == 404

    # Fake the background runner: endpoint must register + start the job.
    monkeypatch.setattr(api, "_start_training_job", lambda job: job.update(status="completed"))
    with pytest.raises(HTTPException) as excinfo:
        api.train_fighter_endpoint(fid, api.FighterTrain(timesteps=10))
    assert excinfo.value.status_code == 422

    job = api.train_fighter_endpoint(fid, api.FighterTrain(timesteps=2000))
    assert job["status"] == "completed" and job["fighter_id"] == fid
    assert api.training_job_endpoint(job["job_id"])["status"] == "completed"
    with pytest.raises(HTTPException) as excinfo:
        api.training_job_endpoint("no-such-job")
    assert excinfo.value.status_code == 404


def test_api_token_guard_and_train_path_constraints(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "hardening.db"))
    from types import SimpleNamespace

    from fastapi import HTTPException

    import server as api

    fighter = factory.create_fighter("alice", "Guarded")
    monkeypatch.setenv("API_TOKEN", "s3cret")

    with pytest.raises(HTTPException) as excinfo:
        api.create_fighter_endpoint(api.FighterCreate(owner_id="alice", fighter_name="Nope"),
                                    request=SimpleNamespace(headers={}))
    assert excinfo.value.status_code == 401

    ok = api.create_fighter_endpoint(api.FighterCreate(owner_id="alice", fighter_name="Guarded2"),
                                     request=SimpleNamespace(headers={"x-api-token": "s3cret"}))
    assert ok["fighter_name"] == "Guarded2"

    # Training path must stay under trained_models/
    monkeypatch.setattr(api, "_start_training_job", lambda job: job.update(status="completed"))
    good_req = SimpleNamespace(headers={"x-api-token": "s3cret"})
    for bad_out in ("../evil", "/tmp/evil", "premade/model"):
        with pytest.raises(HTTPException) as excinfo:
            api.train_fighter_endpoint(fighter["fighter_id"],
                                       api.FighterTrain(timesteps=2000, out=bad_out), request=good_req)
        assert excinfo.value.status_code == 422

    job = api.train_fighter_endpoint(fighter["fighter_id"],
                                     api.FighterTrain(timesteps=2000, out="trained_models/ok_model"),
                                     request=good_req)
    assert job["status"] == "completed" and job["out"] == "trained_models/ok_model"

    # Job cap: two fake running jobs block a third.
    fake_ids = []
    try:
        for i in range(2):
            fid = f"fake-job-{i}"
            fake_ids.append(fid)
            api._training_jobs[fid] = {"job_id": fid, "status": "running", "fighter_id": fighter["fighter_id"],
                                       "timesteps": 1000, "out": "trained_models/x"}
        with pytest.raises(HTTPException) as excinfo:
            api.train_fighter_endpoint(fighter["fighter_id"], api.FighterTrain(timesteps=2000), request=good_req)
        assert excinfo.value.status_code == 429
    finally:
        for fid in fake_ids:
            api._training_jobs.pop(fid, None)


def test_quiet_hits_env_gate(capsys, monkeypatch):
    monkeypatch.delenv("MLBATTLES_QUIET_HITS", raising=False)
    _log_hit("loud hit")
    assert "loud hit" in capsys.readouterr().out
    monkeypatch.setenv("MLBATTLES_QUIET_HITS", "1")
    _log_hit("quiet hit")
    assert "quiet hit" not in capsys.readouterr().out


def test_dashboard_route_serves_page():
    import pathlib

    import server as api

    response = api.dashboard()
    path = pathlib.Path(response.path)
    assert path.name == "dashboard.html" and path.exists()
    html = path.read_text(encoding="utf-8")
    assert "Fighter Creator" in html and 'id="wAgg"' in html and 'id="trainBtn"' in html
