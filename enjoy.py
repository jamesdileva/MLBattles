import sys
import time
import pygame
from stable_baselines3 import PPO
from gym_env import MidnightGymEnv

def main():
    print("Loading the Algorithmic Mind...")
    # Initialize our Gymnasium environment wrapper
    env = MidnightGymEnv()
    
    # Load the trained neural network weights from our zip file
    try:
        model = PPO.load("trained_models/syndicate_agent_v1", env=env)
        print("Brain file loaded successfully!")
    except FileNotFoundError:
        print("Error: Could not find 'trained_models/syndicate_agent_v1.zip'. Please run train.py first.")
        return

    # To visualize the game, we use the engine instance inside our environment
    # and tell it to show the visual desktop window
    game = env.engine
    
    # Reset the environment state to get the initial observation array
    obs, info = env.reset()
    
    print("Opening Arena... Press ESC inside the window to exit.")
    
    # Keep track of simulation frames to occasionally log predictions
    frame_count = 0

    while game.is_running:
        # 1. Process window exit events (ESC or Close button)
        game.process_inputs()
        
        # 2. Hand the observation array to the AI.
        # The model predicts the absolute best action integer [0-4] based on what it learned.
        action, _states = model.predict(obs, deterministic=True)
        
        # 3. Pass that action into our environment's step function
        # This updates the physics, checks collisions, and calculates the next frame matrix
        obs, reward, terminated, truncated, info = env.step(action)
        
        # 4. Render the graphics to your local screen
        game.render_frame()
        
        # Optional: Log the AI's real-time decisions to the console
        frame_count += 1
        if frame_count % 30 == 0:
            action_names = {0: "IDLE", 1: "MOVE_LEFT", 2: "MOVE_RIGHT", 3: "JUMP", 4: "ATTACK"}
            print(f"AI Decision Vector -> Action: {action_names[int(action)]} | Step Reward: {reward:.2f}")

        # Cap the speed at a crisp 60 FPS so your eyes can follow the match comfortably
        game.clock.tick(60)

    pygame.quit()
    sys.exit()

if __name__ == "__main__":
    main()