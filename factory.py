import math
import uuid

from database import get_db_connection, init_db
from fighter import normalize_style_weights

# Chassis base stats. Points/premium (below) are modifiers on top of these;
# a persisted fighter's identity is its row (name/chassis/weights/brain), not its owner's balance.
CHASSIS = {
    "STRIKER": {"hp": 100, "speed": 5.2, "attack": 14, "defense": 4, "scale": 1.0, "palette": "STANDARD_NEON"},
    "JUGGERNAUT": {"hp": 130, "speed": 4.2, "attack": 11, "defense": 8, "scale": 1.15, "palette": "CRIMSON"},
    "SKIRMISHER": {"hp": 90, "speed": 6.5, "attack": 12, "defense": 3, "scale": 0.95, "palette": "VIOLET"},
}

WEIGHT_KEYS = ("aggression", "evasion", "defense")
BALANCED_WEIGHTS = {"aggression": 1 / 3, "evasion": 1 / 3, "defense": 1 / 3}


def _validated_weights(weights):
    if weights is None:
        return dict(BALANCED_WEIGHTS)
    if not isinstance(weights, dict):
        raise ValueError("weights must be a dict like {'aggression': 0.5, 'evasion': 0.2, 'defense': 0.3}")
    unknown = set(weights) - set(WEIGHT_KEYS)
    if unknown:
        raise ValueError(f"unknown style weights: {sorted(unknown)} (allowed: {list(WEIGHT_KEYS)})")
    values = {}
    for key in WEIGHT_KEYS:
        raw = weights.get(key, 1 / 3)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ValueError(f"style weight {key!r} must be a number, got {raw!r}")
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"style weight {key!r} must be between 0.0 and 1.0, got {value}")
        values[key] = value
    return normalize_style_weights(values)


def _build_stats(*, owner_id, fighter_name, balance=0, is_premium=0,
                 chassis_type="STRIKER", gem_motif="NEBULA_QUARTZ", style_weights=None,
                 brain="heuristic", brain_model=None, fighter_id=None,
                 total_wins=0, total_losses=0, tier_rating=1000, status="IDLE"):
    """Compile a full EngineFighter stats dict from identity + modifiers."""
    base = CHASSIS.get((chassis_type or "").upper(), CHASSIS["STRIKER"])
    balance = max(0, int(balance or 0))

    hp = base["hp"]
    scale = base["scale"]
    palette = base["palette"]
    if is_premium:
        hp += 20
        scale = round(scale * 1.15, 3)
        palette = "GOLDEN_CYBER"

    # Dynamic point-balance scaling (diminishing returns), as before.
    attack_bonus = int(math.sqrt(balance) * 0.15)
    defense_bonus = int(math.log1p(balance) * 0.8)

    return {
        "owner_id": owner_id,
        "fighter_id": fighter_id,
        "fighter_name": fighter_name,
        "chassis_type": (chassis_type or "STRIKER").upper(),
        "gem_motif": gem_motif,
        "hp": hp,
        "speed": base["speed"],
        "attack_power": base["attack"] + attack_bonus,
        "defense": base["defense"] + defense_bonus,
        "scale_multiplier": scale,
        "color_palette": palette,
        "ledger_balance": balance,
        "style_weights": normalize_style_weights(style_weights) if style_weights else dict(BALANCED_WEIGHTS),
        "brain": brain or "heuristic",
        "brain_model": brain_model,
        "total_wins": int(total_wins or 0),
        "total_losses": int(total_losses or 0),
        "tier_rating": int(tier_rating or 1000),
        "status": status or "IDLE",
    }


def baseline_stats(name="Heuristic", owner_id="local"):
    """Ephemeral balanced stats (no DB owner/balance) for local battles/tests."""
    return _build_stats(owner_id=owner_id, fighter_name=name)


def spawn_fighter_profile(twitch_id: str):
    """
    Reads a user's database footprint and generates a baseline
    configuration dictionary with dynamic stat scaling based on points.
    (Ephemeral profile used by the Twitch queue flow; persisted fighters
    created via create_fighter() are the Sprint 1+ identity path.)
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
    fighter_name = f"VIP_{username.upper()}" if is_premium else f"{username}_Agent"
    return _build_stats(owner_id=twitch_id, fighter_name=fighter_name,
                        balance=balance, is_premium=is_premium)


# --- Persisted fighter profiles (Sprint 1) ---------------------------------

def _row_to_stats(row):
    return _build_stats(
        owner_id=row["owner_id"],
        fighter_name=row["fighter_name"],
        balance=row["points_balance"] if row["points_balance"] is not None else 0,
        is_premium=row["is_premium"] or 0,
        chassis_type=row["chassis_type"],
        gem_motif=row["gem_motif"],
        style_weights={
            "aggression": row["weight_aggression"],
            "evasion": row["weight_evasion"],
            "defense": row["weight_defense"],
        },
        brain=row["brain"],
        brain_model=row["brain_model"],
        fighter_id=row["fighter_id"],
        total_wins=row["total_wins"],
        total_losses=row["total_losses"],
        tier_rating=row["tier_rating"],
        status=row["status"],
    )


_PROFILE_SELECT = """
    SELECT f.*, u.points_balance AS points_balance, u.is_premium AS is_premium
    FROM fighters f LEFT JOIN users u ON u.user_id = f.owner_id
"""


def create_fighter(owner_id, fighter_name, chassis_type="STRIKER", gem_motif="NEBULA_QUARTZ",
                   weights=None, brain="heuristic", brain_model=None):
    """Persist a new fighter profile and return its full stats dict.

    owner_id may be a Twitch user id or any local id ("alice"); a missing
    owner user row is created with 500 starting points so local CLI play
    never needs registration. Raises ValueError on invalid input.
    """
    owner_id = str(owner_id).strip()
    fighter_name = str(fighter_name).strip()
    if not owner_id:
        raise ValueError("owner_id must not be empty")
    if not fighter_name:
        raise ValueError("fighter_name must not be empty")
    chassis_type = (chassis_type or "STRIKER").upper()
    if chassis_type not in CHASSIS:
        raise ValueError(f"unknown chassis_type {chassis_type!r} (allowed: {sorted(CHASSIS)})")
    brain = (brain or "heuristic").lower()
    if brain not in ("heuristic", "ppo"):
        raise ValueError(f"unknown brain {brain!r} (allowed: heuristic, ppo)")
    weights = _validated_weights(weights)

    init_db()
    fighter_id = str(uuid.uuid4())
    conn = get_db_connection()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)",
            (owner_id, owner_id),
        )
        conn.execute(
            """
            INSERT INTO fighters (fighter_id, owner_id, fighter_name, chassis_type, gem_motif,
                                  weight_aggression, weight_evasion, weight_defense,
                                  brain, brain_model)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (fighter_id, owner_id, fighter_name, chassis_type, gem_motif,
             weights["aggression"], weights["evasion"], weights["defense"],
             brain, brain_model),
        )
        conn.commit()
    finally:
        conn.close()
    return get_fighter_profile(fighter_id)


def get_fighter_profile(fighter_id):
    """Return the stats dict for a persisted fighter, or None if not found."""
    init_db()
    conn = get_db_connection()
    try:
        row = conn.execute(
            _PROFILE_SELECT + " WHERE f.fighter_id = ?", (str(fighter_id),)
        ).fetchone()
    finally:
        conn.close()
    return _row_to_stats(row) if row else None


def list_fighters(owner_id=None):
    """List persisted fighter profiles (optionally only one owner's). Stats dicts."""
    init_db()
    conn = get_db_connection()
    try:
        if owner_id is None:
            rows = conn.execute(_PROFILE_SELECT + " ORDER BY f.created_at, f.fighter_name").fetchall()
        else:
            rows = conn.execute(
                _PROFILE_SELECT + " WHERE f.owner_id = ? ORDER BY f.created_at, f.fighter_name",
                (str(owner_id),),
            ).fetchall()
    finally:
        conn.close()
    return [_row_to_stats(r) for r in rows]


def set_fighter_status(fighter_id, status):
    """Set a fighter's status (IDLE/QUEUED/TRAINING). Returns updated profile or None."""
    status = (status or "").upper()
    if status not in ("IDLE", "QUEUED", "TRAINING"):
        raise ValueError(f"unknown status {status!r} (allowed: IDLE, QUEUED, TRAINING)")
    init_db()
    conn = get_db_connection()
    try:
        cur = conn.execute("UPDATE fighters SET status = ? WHERE fighter_id = ?", (status, str(fighter_id)))
        conn.commit()
        changed = cur.rowcount
    finally:
        conn.close()
    return get_fighter_profile(fighter_id) if changed else None


def update_fighter_brain(fighter_id, brain, brain_model=None, status=None):
    """Point a fighter at a (new) brain/model, optionally setting status too."""
    brain = (brain or "").lower()
    if brain not in ("heuristic", "ppo"):
        raise ValueError(f"unknown brain {brain!r} (allowed: heuristic, ppo)")
    init_db()
    conn = get_db_connection()
    try:
        if status is None:
            cur = conn.execute(
                "UPDATE fighters SET brain = ?, brain_model = ? WHERE fighter_id = ?",
                (brain, brain_model, str(fighter_id)),
            )
        else:
            cur = conn.execute(
                "UPDATE fighters SET brain = ?, brain_model = ?, status = ? WHERE fighter_id = ?",
                (brain, brain_model, (status or "").upper(), str(fighter_id)),
            )
        conn.commit()
        changed = cur.rowcount
    finally:
        conn.close()
    return get_fighter_profile(fighter_id) if changed else None


def record_match_result(winner_id=None, loser_id=None):
    """Increment W/L counters for a finished match (ELO arrives in Sprint 2)."""
    if not winner_id and not loser_id:
        return
    if winner_id and loser_id and str(winner_id) == str(loser_id):
        return
    conn = get_db_connection()
    try:
        if winner_id:
            conn.execute(
                "UPDATE fighters SET total_wins = total_wins + 1 WHERE fighter_id = ?",
                (str(winner_id),),
            )
        if loser_id:
            conn.execute(
                "UPDATE fighters SET total_losses = total_losses + 1 WHERE fighter_id = ?",
                (str(loser_id),),
            )
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        data = spawn_fighter_profile(sys.argv[1])
        if data:
            print(f"Name: {data['fighter_name']}")
            print(f"Wallet Size: {data['ledger_balance']} pts")
            print(f"Attack: {data['attack_power']} | Defense: {data['defense']}")
    else:
        print("Usage: python factory.py <twitch_user_id>  (ephemeral spawn profile)")
        print("Persisted fighters: see scripts/fighters.py create/list")
