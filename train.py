import argparse
import os

from stable_baselines3 import PPO

from arena_env import SyndicateArenaEnv


def main():
    parser = argparse.ArgumentParser(description="Train PPO on the canonical Syndicate arena env.")
    parser.add_argument("--timesteps", type=int, default=50_000)
    parser.add_argument("--out", default="trained_models/syndicate_ppo_v1")
    parser.add_argument("--fighter", default=None,
                        help="Persisted fighter id: train with its chassis/style weights and save the model back to its profile")
    args = parser.parse_args()

    fighter = None
    if args.fighter:
        from factory import get_fighter_profile

        fighter = get_fighter_profile(args.fighter)
        if fighter is None:
            parser.error(f"fighter not found: {args.fighter} (see: python scripts/fighters.py list)")

    print("Initializing the Algorithmic Underworld Gym (arena_env)...")
    if fighter:
        print(f"Training fighter {fighter['fighter_name']} [{fighter['fighter_id']}] "
              f"chassis={fighter['chassis_type']} weights={fighter['style_weights']}")
        from factory import set_fighter_status

        set_fighter_status(fighter["fighter_id"], "TRAINING")
    env = SyndicateArenaEnv(render_mode="headless", p1_config=fighter)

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
    try:
        model.learn(total_timesteps=args.timesteps)
    except Exception:
        if fighter:
            from factory import set_fighter_status

            set_fighter_status(fighter["fighter_id"], "IDLE")
        raise

    model_dir = os.path.dirname(args.out)
    if model_dir:
        os.makedirs(model_dir, exist_ok=True)
    model.save(args.out)
    print(f"Success! Model weights saved to ./{args.out}.zip")

    if fighter:
        from factory import update_fighter_brain

        update_fighter_brain(fighter["fighter_id"], "ppo", brain_model=args.out, status="IDLE")
        print(f"Fighter profile updated: brain=ppo model={args.out} status=IDLE")


if __name__ == "__main__":
    main()
