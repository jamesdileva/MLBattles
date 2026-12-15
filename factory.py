import sqlite3
import math  # <-- Added for advanced stat curves
from database import get_db_connection

def spawn_fighter_profile(twitch_id: str):
    """
    Reads a user's database footprint and generates a baseline 
    configuration dictionary with dynamic stat scaling based on points.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    user = cursor.execute(
        "SELECT username, points_balance, is_premium FROM users WHERE user_id = ?", 
        (twitch_id,)
    ).fetchone()
    
    conn.close()
    
    if not user:
        print(f"Factory Error: User ID {twitch_id} not registered.")
        return None
        
    username, balance, is_premium = user
    
    # Baseline Combat Stats
    base_hp = 100
    base_speed = 5.0
    base_attack = 12
    base_defense = 5
    scale_mult = 1.0
    palette = "STANDARD_NEON"
    
    # 1. Premium VIP Tier Scaling Overrides
    if is_premium:
        username = f"🌟 VIP_{username.upper()}"
        base_hp = 120                  # Structural hull buff
        scale_mult = 1.15               # Physical presence multiplier
        palette = "GOLDEN_CYBER"
        
    # 2. Dynamic Point Balance Mathematical Scaling (Diminishing Returns)
    # Using square roots ensures large balances scale smoothly without ruining game balance
    attack_bonus = int(math.sqrt(balance) * 0.15)
    defense_bonus = int(math.log1p(balance) * 0.8) # Logarithmic scaling for defense caps hard
    
    final_attack = base_attack + attack_bonus
    final_defense = base_defense + defense_bonus
    
    # 3. Compile the Complete Factory Manifest Dict
    stats = {
        "owner_id": twitch_id,
        "fighter_name": username if is_premium else f"🤖 {username}_Agent",
        "hp": base_hp,
        "speed": base_speed,
        "attack_power": final_attack,
        "defense": final_defense,
        "scale_multiplier": scale_mult,
        "color_palette": palette,
        "ledger_balance": balance, # Tracked for engine logging
        # Brain selection consumed by simulate_match: heuristic (default) or PPO zip path.
        "brain": "heuristic",
        "brain_model": None,
    }
    
    return stats

if __name__ == "__main__":
    # Let's see how our formula handles your alt account's balance
    TEST_ID = "276684234" 
    print(f"Simulating Dynamic Factory Run for ID: {TEST_ID}...")
    fighter_data = spawn_fighter_profile(TEST_ID)
    if fighter_data:
        print(f"Name: {fighter_data['fighter_name']}")
        print(f"Wallet Size: {fighter_data['ledger_balance']} pts")
        print(f"Attack: {fighter_data['attack_power']} (Base 12 + {fighter_data['attack_power'] - 12} Point Scaling)")
        print(f"Defense: {fighter_data['defense']} (Base 5 + {fighter_data['defense'] - 5} Point Scaling)")