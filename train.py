import argparse
import os

from stable_baselines3 import PPO

from arena_env import SyndicateArenaEnv


def main():
    parser = argparse.ArgumentParser(description="Train PPO on the canonical Syndicate arena env.")
    parser.add_argument("--timesteps", type=int, default=50_000)
    parser.add_argument("--out", default="trained_models/syndicate_ppo_v1")
    args = parser.parse_args()

    print("Initializing the Algorithmic Underworld Gym (arena_env)...")
    env = SyndicateArenaEnv(render_mode="headless")

    # MlpPolicy: flat 14-dim observation vector, 7 discrete actions.
    model = PPO(
        "MlpPolicy",
        env,
        verbose=1,
        learning_rate=0.0003,
        n_steps=2048,
        batch_size=64,
    )

    print(f"Training started for {args.timesteps} timesteps. The model is exploring the vector space...")
    model.learn(total_timesteps=args.timesteps)

    model_dir = os.path.dirname(args.out)
    if model_dir:
        os.makedirs(model_dir, exist_ok=True)
    model.save(args.out)
    print(f"Success! Model weights saved to ./{args.out}.zip")


if __name__ == "__main__":
    main()
