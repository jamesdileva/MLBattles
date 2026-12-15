import argparse

import pygame
from stable_baselines3 import PPO

from arena_env import SyndicateArenaEnv

ACTION_NAMES = {0: "IDLE", 1: "MOVE_LEFT", 2: "MOVE_RIGHT", 3: "JUMP", 4: "ATTACK", 5: "BLOCK", 6: "AIR_DASH"}


def main():
    parser = argparse.ArgumentParser(description="Watch a trained PPO model fight the heuristic gatekeeper.")
    parser.add_argument("--model", default="trained_models/syndicate_ppo_v1")
    parser.add_argument("--episodes", type=int, default=3)
    parser.add_argument("--headless", action="store_true", help="Run without a window (fast-forward sim)")
    args = parser.parse_args()

    print("Loading the Algorithmic Mind...")
    env = SyndicateArenaEnv(render_mode="headless" if args.headless else "human")
    try:
        model = PPO.load(args.model, env=env)
    except FileNotFoundError:
        print(f"Error: could not find '{args.model}.zip'. Run train.py first.")
        return
    print("Brain file loaded successfully!")

    for episode in range(args.episodes):
        obs, _ = env.reset(seed=episode)
        frame = 0
        done = False
        while not done:
            action, _ = model.predict(obs, deterministic=True)
            obs, reward, terminated, truncated, _ = env.step(int(action))
            done = terminated or truncated
            frame += 1
            if frame % 30 == 0:
                print(f"AI Decision -> Action: {ACTION_NAMES.get(int(action), action)} | Reward: {reward:.2f}")
        print(f"Episode {episode + 1} finished after {frame} frames "
              f"(P1 HP={env.player_1.hp}, P2 HP={env.player_2.hp})")

    env.close()
    pygame.quit()


if __name__ == "__main__":
    main()
