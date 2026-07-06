from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import sqlite3
from database import get_db_connection, init_db

# Initialize database tables on server spin-up
init_db()

app = FastAPI(title="Midnight Syndicate Central Command")

# --- Pydantic Data Validation Models ---
class UserRegister(BaseModel):
    user_id: str
    username: str

class DonationWebhook(BaseModel):
    twitch_id: str
    amount: float
    message: str

@app.get("/")
def read_root():
    return {"status": "ONLINE", "system": "Midnight Syndicate Core"}

@app.post("/api/v1/users/register")
def register_user(user: UserRegister):
    """API endpoint that creates a local viewer profile."""
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO users (user_id, username) VALUES (?, ?)",
            (user.user_id, user.username)
        )
        conn.commit()
        return {"status": "SUCCESS", "message": f"User {user.username} registered!"}
    except sqlite3.IntegrityError:
        return {"status": "ALREADY_EXISTS", "message": "User is already logged in system memory."}
    finally:
        conn.close()

@app.post("/api/v1/webhooks/donations")
def receive_donation(payload: DonationWebhook):
    """
    The Money Loop Webhook: Receives an incoming alert payload
    and instantly mutates the local database state to grant Premium tier.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check if the user exists in our ecosystem first
    user = cursor.execute("SELECT * FROM users WHERE user_id = ?", (payload.twitch_id,)).fetchone()
    
    if not user:
        conn.close()
        raise HTTPException(status_code=404, detail="Twitch ID not found in local system database.")
    
    # Atomic Database Update: Flip premium flag to True (1) and add bonus points!
    cursor.execute(
        "UPDATE users SET is_premium = 1, points_balance = points_balance + 5000 WHERE user_id = ?",
        (payload.twitch_id,)
    )
    conn.commit()
    conn.close()
    
    print(f"💰 SUCCESS: Processed ${payload.amount} donation from Twitch ID {payload.twitch_id}! Premium Unlocked.")
    return {"status": "PROCESSED", "unlocked_premium": True, "bonus_points": 5000}