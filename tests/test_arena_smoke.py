"""Headless smoke tests for the canonical arena (Sprint 0).

No display, no Twitch, no network: SDL dummy driver + UTF-8 stdout keep
Pygame/cp1252 out of the picture. Run: python -m pytest tests/ -q
"""

import os
import sqlite3

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

import numpy as np

import factory
from arena_env import SyndicateArenaEnv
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
