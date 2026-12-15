"""Self-play league training (Sprint 6 item 4).

Iterative generational training:
  gen 0   fresh PPO vs the mixed heuristic/passive/runner opponents
  gen k   continue training the current model vs a FROZEN snapshot of the
          previous generation (env opponent_mode="policy")

Each generation is checkpointed to <out-dir>/gen{k}.zip and evaluated
headlessly both vs the previous snapshot and vs the heuristic
baseline, so progression (or regression) is visible per generation.

Examples:
    python league.py --generations 3 --timesteps-per-gen 50000
    python league.py --init-model trained_models/syndicate_ppo_v1 --generations 2 --timesteps-per-gen 20000
    python league.py --fighter <fighter_id> --generations 2 --timesteps-per-gen 20000
"""

import argparse
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from stable_baselines3 import PPO

from arena_env import SyndicateArenaEnv
from factory import baseline_stats
from match_runner import brain_from_spec, run_match


def _new_ppo(env):
    return PPO("MlpPolicy", env, verbose=0, learning_rate=0.0003, n_steps=2048, batch_size=64)


def evaluate_pair(path_a, path_b, matches=5, seed=0):
    """Headless evaluation: model A (P1) vs model B (P2, mirrored) sampled brains."""
    brain_a = brain_from_spec(f"ppo:{path_a}")
    brain_b = brain_from_spec(f"ppo:{path_b}")
    if brain_b.get("kind") == "ppo":
        brain_b = {**brain_b, "mirror": True}
    stats_a = baseline_stats(name=os.path.basename(str(path_a)))
    stats_b = baseline_stats(name=os.path.basename(str(path_b)))
    wins_a = wins_b = draws = 0
    damage_a = damage_b = 0
    for i in range(matches):
        result = run_match(stats_a, stats_b, brain1=brain_a, brain2=brain_b, seed=seed + i)
        damage_a += result.damage_by_p1
        damage_b += result.damage_by_p2
        if result.winner_index == 0:
            wins_a += 1
        elif result.winner_index == 1:
            wins_b += 1
        else:
            draws += 1
    return {"wins_a": wins_a, "wins_b": wins_b, "draws": draws,
            "damage_a": damage_a, "damage_b": damage_b}


def evaluate_vs_heuristic(path, matches=5, seed=100):
    brain = brain_from_spec(f"ppo:{path}")
    stats_a = baseline_stats(name=os.path.basename(str(path)))
    stats_b = baseline_stats(name="Heuristic")
    wins = losses = draws = 0
    for i in range(matches):
        result = run_match(stats_a, stats_b, brain1=brain, brain2={"kind": "heuristic"}, seed=seed + i)
        if result.winner_index == 0:
            wins += 1
        elif result.winner_index == 1:
            losses += 1
        else:
            draws += 1
    return {"wins": wins, "losses": losses, "draws": draws}


def train_league(generations=3, timesteps_per_gen=50_000, init_model=None,
                 out_dir="trained_models/league", fighter_id=None, eval_matches=5, seed=0):
    """Run the generation loop. Returns the list of checkpoint paths (no .zip suffix)."""
    os.makedirs(out_dir, exist_ok=True)
    fighter = None
    if fighter_id:
        from factory import get_fighter_profile, set_fighter_status

        fighter = get_fighter_profile(fighter_id)
        if fighter is None:
            raise SystemExit(f"fighter not found: {fighter_id}")
        set_fighter_status(fighter_id, "TRAINING")
        print(f"League training for fighter {fighter['fighter_name']} weights={fighter['style_weights']}")

    checkpoints = []
    model = None
    current_path = None
    try:
        if init_model:
            current_path = str(init_model).removesuffix(".zip")
            checkpoints.append(current_path)
            print(f"Gen 0 (init): {current_path}")
            ev = evaluate_vs_heuristic(current_path, matches=eval_matches, seed=seed)
            print(f"  eval vs heuristic: {ev}")
        else:
            env = SyndicateArenaEnv(render_mode="headless", p1_config=fighter)
            model = _new_ppo(env)
            print(f"Gen 0: training {timesteps_per_gen} steps vs mixed opponents...")
            model.learn(total_timesteps=timesteps_per_gen)
            env.close()
            current_path = os.path.join(out_dir, "gen0")
            model.save(current_path)
            checkpoints.append(current_path)
            print(f"  saved {current_path}.zip")
            ev = evaluate_vs_heuristic(current_path, matches=eval_matches, seed=seed)
            print(f"  eval vs heuristic: {ev}")

        for gen in range(1, generations + 1):
            opponent = PPO.load(current_path, device="cpu")  # frozen snapshot
            env = SyndicateArenaEnv(
                render_mode="headless", p1_config=fighter,
                opponent_mode="policy", opponent_policy=opponent,
            )
            if model is None:
                model = PPO.load(current_path, env=env)
            else:
                model.set_env(env)
            print(f"Gen {gen}: continuing {timesteps_per_gen} steps vs frozen {os.path.basename(current_path)}...")
            model.learn(total_timesteps=timesteps_per_gen)
            env.close()
            next_path = os.path.join(out_dir, f"gen{gen}")
            model.save(next_path)
            print(f"  saved {next_path}.zip")

            ev_league = evaluate_pair(next_path, current_path, matches=eval_matches, seed=seed + gen * 100)
            print(f"  eval vs previous gen: {ev_league}")
            ev_heur = evaluate_vs_heuristic(next_path, matches=eval_matches, seed=seed + gen * 100)
            print(f"  eval vs heuristic: {ev_heur}")
            checkpoints.append(next_path)
            current_path = next_path
    finally:
        if fighter is not None:
            from factory import set_fighter_status

            set_fighter_status(fighter_id, "IDLE")

    if fighter is not None and current_path:
        from factory import update_fighter_brain

        update_fighter_brain(fighter_id, "ppo", brain_model=current_path, status="IDLE")
        print(f"Fighter profile updated: brain=ppo model={current_path}")
    return checkpoints


def main():
    parser = argparse.ArgumentParser(description="Self-play league training (generational snapshots).")
    parser.add_argument("--generations", type=int, default=3, help="Self-play generations after gen 0/init")
    parser.add_argument("--timesteps-per-gen", type=int, default=50_000)
    parser.add_argument("--init-model", default=None, help="Existing PPO zip (without extension ok) to start from")
    parser.add_argument("--out-dir", default="trained_models/league")
    parser.add_argument("--fighter", default=None, help="Persisted fighter id (weights/chassis from profile)")
    parser.add_argument("--eval-matches", type=int, default=5)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    checkpoints = train_league(
        generations=args.generations, timesteps_per_gen=args.timesteps_per_gen,
        init_model=args.init_model, out_dir=args.out_dir, fighter_id=args.fighter,
        eval_matches=args.eval_matches, seed=args.seed,
    )
    print("Checkpoints:")
    for path in checkpoints:
        print(f"  {path}.zip")


if __name__ == "__main__":
    main()
