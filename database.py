import sqlite3
import os

DB_FILE = "project_data.db"

def get_db_connection():
    """Establishes a raw connection to our single-file local database."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row  # Allows us to access columns by name like a dictionary
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    """Creates the structural tables on launch if they don't exist yet."""
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Create a simplified version of our core User table for local testing
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            points_balance INTEGER DEFAULT 500,
            is_premium INTEGER DEFAULT 0
        )
    """)

    # Persisted fighter profiles (Sprint 1): identity + style weights + brain + record.
    # Points/premium stay a stat modifier (factory.py), not the fighter's identity.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS fighters (
            fighter_id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            fighter_name TEXT NOT NULL,
            chassis_type TEXT NOT NULL DEFAULT 'STRIKER',
            gem_motif TEXT NOT NULL DEFAULT 'NEBULA_QUARTZ',
            weight_aggression REAL NOT NULL DEFAULT 0.33,
            weight_evasion REAL NOT NULL DEFAULT 0.33,
            weight_defense REAL NOT NULL DEFAULT 0.34,
            brain TEXT NOT NULL DEFAULT 'heuristic',
            brain_model TEXT,
            total_wins INTEGER DEFAULT 0,
            total_losses INTEGER DEFAULT 0,
            tier_rating INTEGER DEFAULT 1000,
            status TEXT DEFAULT 'IDLE',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (owner_id) REFERENCES users(user_id) ON DELETE CASCADE
        )
    """)
    
    conn.commit()
    conn.close()
    print("Local SQLite Database Initialized Successfully!")

if __name__ == "__main__":
    init_db()