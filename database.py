import sqlite3
import os

DB_FILE = "project_data.db"

def get_db_connection():
    """Establishes a raw connection to our single-file local database."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row  # Allows us to access columns by name like a dictionary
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
    
    conn.commit()
    conn.close()
    print("✨ Local SQLite Database Initialized Successfully!")

if __name__ == "__main__":
    init_db()