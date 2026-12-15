import hmac
import os
import re
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

import factory
import progression
from database import init_db

# Initialize database tables on server spin-up
init_db()
if not os.getenv("DONATION_WEBHOOK_SECRET"):
    print("WARNING: DONATION_WEBHOOK_SECRET is not set - the donation webhook accepts unauthenticated requests (localhost dev only).")

MAX_CONCURRENT_TRAINING_JOBS = 2


def _require_api_token(request):
    """Optional API_TOKEN guard for write endpoints (unset = open localhost dev mode)."""
    token = os.getenv("API_TOKEN", "")
    if not token:
        return
    provided = request.headers.get("x-api-token", "") if request is not None else ""
    if not hmac.compare_digest(provided, token):
        raise HTTPException(status_code=401, detail="invalid or missing API token (x-api-token header)")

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


class FighterWeights(BaseModel):
    weights: dict


class FighterTrain(BaseModel):
    timesteps: int = 20000
    out: str | None = None


def _fighter_summary(stats):
    return {
        "fighter_id": stats["fighter_id"],
        "fighter_name": stats["fighter_name"],
        "owner_id": stats["owner_id"],
        "chassis_type": stats["chassis_type"],
        "gem_motif": stats.get("gem_motif"),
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
def create_fighter_endpoint(payload: FighterCreate, request: Request = None):
    """Create a persisted fighter profile (same service the CLI/chat use)."""
    _require_api_token(request)
    try:
        stats = factory.create_fighter(
            payload.owner_id, payload.fighter_name,
            chassis_type=payload.chassis_type, gem_motif=payload.gem_motif,
            weights=payload.weights,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return {"status": "QUEUED_FOR_TRAINING", **_fighter_summary(stats)}


@app.get("/api/v1/fighters")
def list_fighters_endpoint(owner_id: str | None = None):
    """List persisted fighters (optionally one owner's), dashboard/CLI parity."""
    return {"fighters": [_fighter_summary(f) for f in factory.list_fighters(owner_id)]}


@app.get("/api/v1/fighters/{fighter_id}")
def fighter_detail_endpoint(fighter_id: str):
    stats = progression.fighter_stats(fighter_id)
    if stats is None:
        raise HTTPException(status_code=404, detail="fighter not found")
    return {
        **_fighter_summary(stats),
        "total_wins": stats["total_wins"],
        "total_losses": stats["total_losses"],
        "matches_played": stats["matches_played"],
        "matches_won": stats["matches_won"],
        "matches_drawn": stats["matches_drawn"],
        "brain_model": stats["brain_model"],
        "status": stats["status"],
    }


@app.put("/api/v1/fighters/{fighter_id}/weights")
def update_fighter_weights_endpoint(fighter_id: str, payload: FighterWeights, request: Request = None):
    """Replace a fighter's style weights (dashboard sliders)."""
    _require_api_token(request)
    try:
        stats = factory.update_fighter_weights(fighter_id, payload.weights)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if stats is None:
        raise HTTPException(status_code=404, detail="fighter not found")
    return _fighter_summary(stats)


# --- Background training jobs (dashboard Train button) ---
_training_jobs = {}
_training_lock = threading.Lock()


def _run_training_job(job):
    job["status"] = "running"
    try:
        # Frozen (PyInstaller exe): sys.executable is MLBattles.exe, whose launcher
        # routes a leading "train.py" argument to train.main(); cwd must be the
        # app folder (where the DB lives), not the bundle's _internal dir.
        cwd = os.getcwd() if getattr(sys, "frozen", False) else str(Path(__file__).resolve().parent)
        result = subprocess.run(
            [sys.executable, "train.py", "--fighter", job["fighter_id"],
             "--timesteps", str(job["timesteps"]), "--out", job["out"]],
            cwd=cwd,
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise RuntimeError((result.stderr or result.stdout or "training failed")[-2000:])
        job["status"] = "completed"
    except Exception as exc:  # noqa: BLE001 - recorded on the job for polling
        job["status"] = "failed"
        job["error"] = str(exc)


def _start_training_job(job):
    threading.Thread(target=_run_training_job, args=(job,), daemon=True).start()


def _train_out_path(fighter):
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", fighter["fighter_name"]).strip("_").lower()[:24] or "fighter"
    return f"trained_models/{slug}_{fighter['fighter_id'][:8]}"


@app.post("/api/v1/fighters/{fighter_id}/train", status_code=202)
def train_fighter_endpoint(fighter_id: str, payload: FighterTrain, request: Request = None):
    """Start background PPO training for a persisted fighter (poll GET /training/{job_id})."""
    _require_api_token(request)
    fighter = factory.get_fighter_profile(fighter_id)
    if fighter is None:
        raise HTTPException(status_code=404, detail="fighter not found")
    if not 1000 <= payload.timesteps <= 500000:
        raise HTTPException(status_code=422, detail="timesteps must be between 1000 and 500000")
    out = payload.out or _train_out_path(fighter)
    out_path = Path(out)
    if out_path.is_absolute() or ".." in out_path.parts or not out_path.parts or out_path.parts[0] != "trained_models":
        raise HTTPException(status_code=422, detail="out must be a relative path under trained_models/")
    job = {
        "job_id": str(uuid.uuid4()),
        "status": "queued",
        "fighter_id": fighter_id,
        "timesteps": payload.timesteps,
        "out": "/".join(out_path.parts),
    }
    with _training_lock:
        active = sum(1 for j in _training_jobs.values() if j["status"] in ("queued", "running"))
        if active >= MAX_CONCURRENT_TRAINING_JOBS:
            raise HTTPException(status_code=429, detail=f"too many training jobs already running (max {MAX_CONCURRENT_TRAINING_JOBS})")
        _training_jobs[job["job_id"]] = job
    _start_training_job(job)
    return dict(job)


@app.get("/api/v1/training/{job_id}")
def training_job_endpoint(job_id: str):
    with _training_lock:
        job = _training_jobs.get(job_id)
        snapshot = dict(job) if job else None
    if snapshot is None:
        raise HTTPException(status_code=404, detail="training job not found")
    return snapshot


@app.get("/dashboard")
def dashboard():
    """Fighter Creator dashboard (single-file page, no external assets)."""
    return FileResponse(Path(__file__).resolve().parent / "templates" / "dashboard.html")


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
