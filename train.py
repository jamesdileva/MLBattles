import os
from stable_baselines3 import PPO
from gym_env import MidnightGymEnv

def main():
    print("Initializing the Algorithmic Underworld Gym...")
    env = MidnightGymEnv()

    # Instantiate the Proximal Policy Optimization (PPO) model
    # We use 'MlpPolicy' because our data is a flat vector array, not pixels.
    model = PPO(
        "MlpPolicy", 
        env, 
        verbose=1, 
        learning_rate=0.0003,
        n_steps=2048,
        batch_size=64
    )

    print("Training started. The model is exploring the vector space... Please stand by.")
    # Train for 50,000 steps
    model.learn(total_timesteps=50000)

    # Save the trained model weights locally for free
    model_dir = "trained_models"
    os.makedirs(model_dir, exist_ok=True)
    model.save(f"{model_dir}/syndicate_agent_v1")
    print(f"Success! Model weights saved securely to ./{model_dir}/syndicate_agent_v1.zip")

if __name__ == "__main__":
    main()