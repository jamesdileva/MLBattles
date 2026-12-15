import hmac
import os

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

import factory
import progression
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
    message: str = ""
    external_id: str | None = None  # provider transaction id; makes delivery idempotent


class FighterCreate(BaseModel):
    owner_id: str
    fighter_name: str
    chassis_type: str = "STRIKER"
    gem_motif: str = "NEBULA_QUARTZ"
    weights: dict | None = None


def _fighter_summary(stats):
    return {
        "fighter_id": stats["fighter_id"],
        "fighter_name": stats["fighter_name"],
        "owner_id": stats["owner_id"],
        "chassis_type": stats["chassis_type"],
        "style_weights": stats["style_weights"],
        "brain": stats["brain"],
        "hp": stats["hp"],
        "attack_power": stats["attack_power"],
        "defense": stats["defense"],
        "speed": stats["speed"],
        "tier_rating": stats["tier_rating"],
    }


@app.get("/")
def read_root():
    return {"status": "ONLINE", "system": "Midnight Syndicate Core"}


@app.post("/api/v1/users/register")
def register_user(user: UserRegister):
    """API endpoint that creates a local viewer profile."""
    created = progression.register_user(user.user_id, user.username)
    if created:
        return {"status": "SUCCESS", "message": f"User {user.username} registered!"}
    return {"status": "ALREADY_EXISTS", "message": "User is already logged in system memory."}


@app.post("/api/v1/fighters/create")
def create_fighter_endpoint(payload: FighterCreate):
    """Create a persisted fighter profile (same service the CLI/chat use)."""
    try:
        stats = factory.create_fighter(
            payload.owner_id, payload.fighter_name,
            chassis_type=payload.chassis_type, gem_motif=payload.gem_motif,
            weights=payload.weights,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"status": "QUEUED_FOR_TRAINING", **_fighter_summary(stats)}


@app.get("/api/v1/leaderboard")
def leaderboard_endpoint(limit: int = 5):
    """Top fighters by ELO (same service as CLI/chat)."""
    limit = max(1, min(50, limit))
    return {"leaders": [_fighter_summary(f) for f in progression.leaderboard(limit)]}


@app.post("/api/v1/webhooks/donations")
def receive_donation(payload: DonationWebhook, request: Request):
    """
    Donation webhook: verifies the shared secret (when DONATION_WEBHOOK_SECRET
    is configured) and grants premium + bonus points exactly once per
    provider transaction id (`external_id`). The bonus is a fixed pool
    reward — the payload amount is never trusted as a points value, and no
    identity is parsed out of free-text messages.
    """
    secret = os.getenv("DONATION_WEBHOOK_SECRET", "")
    if secret:
        provided = request.headers.get("x-webhook-secret", "")
        if not hmac.compare_digest(provided, secret):
            raise HTTPException(status_code=401, detail="invalid webhook secret")

    if payload.amount <= 0:
        raise HTTPException(status_code=422, detail="donation amount must be positive")

    if progression.get_balance(payload.twitch_id) is None:
        raise HTTPException(status_code=404, detail="Twitch ID not found in local system database.")

    balance, duplicate = progression.apply_donation_bonus(
        payload.twitch_id, external_reference_id=payload.external_id,
    )
    if duplicate:
        print(f"DUPLICATE donation ignored for Twitch ID {payload.twitch_id} (external_id={payload.external_id}).")
        return {"status": "DUPLICATE", "processed": False, "bonus_points": 0, "balance": balance}

    print(f"SUCCESS: Processed ${payload.amount} donation from Twitch ID {payload.twitch_id}! Premium Unlocked.")
    return {
        "status": "PROCESSED",
        "processed": True,
        "unlocked_premium": True,
        "bonus_points": progression.DONATION_BONUS_POINTS,
        "balance": balance,
    }
