import os
import sqlite3

DB_FILE = "project_data.db"

def get_db_connection():
    """Establishes a raw connection to our single-file local database."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row  # Allows us to access columns by name like a dictionary
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

_initialized_dbs = set()


def init_db():
    """Creates the structural tables on launch if they don't exist yet (once per DB file per process)."""
    if DB_FILE in _initialized_dbs and os.path.exists(DB_FILE):
        return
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

    # Match history + wagering + points audit ledger (Sprint 2).
    # All point mutations go through progression.py, which writes a
    # ledger_transactions row in the same transaction as the balance update.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS matches (
            match_id TEXT PRIMARY KEY,
            fighter_a_id TEXT,
            fighter_b_id TEXT,
            arena_type TEXT NOT NULL DEFAULT 'CYBER_DOCK',
            winner_id TEXT,
            match_status TEXT DEFAULT 'SCHEDULED',
            odds_fighter_a REAL,
            odds_fighter_b REAL,
            damage_a INTEGER DEFAULT 0,
            damage_b INTEGER DEFAULT 0,
            frames INTEGER DEFAULT 0,
            scheduled_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            resolved_at DATETIME,
            FOREIGN KEY (fighter_a_id) REFERENCES fighters(fighter_id),
            FOREIGN KEY (fighter_b_id) REFERENCES fighters(fighter_id),
            FOREIGN KEY (winner_id) REFERENCES fighters(fighter_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS wagers (
            wager_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            match_id TEXT NOT NULL,
            predicted_winner_id TEXT NOT NULL,
            wager_amount INTEGER NOT NULL CHECK (wager_amount > 0),
            payout_amount INTEGER DEFAULT 0,
            wager_status TEXT DEFAULT 'PENDING',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id),
            FOREIGN KEY (match_id) REFERENCES matches(match_id),
            FOREIGN KEY (predicted_winner_id) REFERENCES fighters(fighter_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ledger_transactions (
            transaction_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            amount_change INTEGER NOT NULL,
            transaction_type TEXT NOT NULL,
            external_reference_id TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        )
    """)

    for stmt in (
        "CREATE INDEX IF NOT EXISTS idx_fighters_owner ON fighters(owner_id)",
        "CREATE INDEX IF NOT EXISTS idx_fighters_tier ON fighters(tier_rating DESC)",
        "CREATE INDEX IF NOT EXISTS idx_matches_status ON matches(match_status)",
        "CREATE INDEX IF NOT EXISTS idx_wagers_match ON wagers(match_id)",
        "CREATE INDEX IF NOT EXISTS idx_wagers_user ON wagers(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_ledger_user ON ledger_transactions(user_id)",
    ):
        cursor.execute(stmt)
    
    conn.commit()
    conn.close()
    _initialized_dbs.add(DB_FILE)
    print("Local SQLite Database Initialized Successfully!")

if __name__ == "__main__":
    init_db()