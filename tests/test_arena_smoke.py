"""Headless smoke tests for the canonical arena (Sprint 0).

No display, no Twitch, no network: SDL dummy driver + UTF-8 stdout keep
Pygame/cp1252 out of the picture. Run: python -m pytest tests/ -q
"""

import os
import sqlite3

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

import numpy as np

import database
import factory
import pytest
from arena_env import SyndicateArenaEnv
from match_runner import run_match
from simulate_match import brain_for_profile, brain_from_spec, choose_action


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

    factory.record_match_result(winner_id=created["fighter_id"], loser_id=None)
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
