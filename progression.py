"""Progression services (Sprint 2): ledger, ELO, matches, wagers.

This module is the single writer for points balances, match results, and
fighter ratings. Every balance change writes a ledger_transactions row in
the same transaction. Chat/API adapters call these functions; they never
UPDATE balances or ratings themselves.
"""

import math
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from database import get_db_connection, init_db

ELO_K = 32
DEFAULT_ELO = 1000
DAILY_GRANT_AMOUNT = 500
DONATION_BONUS_POINTS = 5000


@contextmanager
def _tx():
    """One BEGIN IMMEDIATE transaction on a fresh connection (single writer)."""
    init_db()
    conn = get_db_connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _now_date(now=None):
    return (now or datetime.now(timezone.utc)).date().isoformat()


def ensure_user(conn, user_id, username=None):
    conn.execute(
        "INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)",
        (str(user_id), username or str(user_id)),
    )


def register_user(user_id, username=None):
    """Create a user with the default balance if absent. Returns True if created."""
    with _tx() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)",
            (str(user_id), username or str(user_id)),
        )
        return cur.rowcount > 0


def _credit(conn, user_id, amount_change, transaction_type, external_reference_id=None, created_at=None):
    """Apply a points delta + ledger row inside an open transaction. Returns new balance."""
    cur = conn.execute(
        "UPDATE users SET points_balance = points_balance + ? WHERE user_id = ?",
        (int(amount_change), str(user_id)),
    )
    if cur.rowcount == 0:
        raise ValueError(f"user not found: {user_id}")
    if created_at:
        conn.execute(
            """
            INSERT INTO ledger_transactions (transaction_id, user_id, amount_change, transaction_type, external_reference_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (str(uuid.uuid4()), str(user_id), int(amount_change), transaction_type, external_reference_id, created_at),
        )
    else:
        conn.execute(
            """
            INSERT INTO ledger_transactions (transaction_id, user_id, amount_change, transaction_type, external_reference_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (str(uuid.uuid4()), str(user_id), int(amount_change), transaction_type, external_reference_id),
        )
    return conn.execute("SELECT points_balance FROM users WHERE user_id = ?", (str(user_id),)).fetchone()[0]


def get_balance(user_id):
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT points_balance FROM users WHERE user_id = ?", (str(user_id),)).fetchone()
        return row[0] if row else None
    finally:
        conn.close()


def spend_points(user_id, amount, transaction_type, external_reference_id=None):
    """Debit points atomically if the balance covers it. Returns the new balance."""
    amount = int(amount)
    if amount <= 0:
        raise ValueError("spend amount must be positive")
    with _tx() as conn:
        row = conn.execute("SELECT points_balance FROM users WHERE user_id = ?", (str(user_id),)).fetchone()
        if row is None:
            raise ValueError(f"user not found: {user_id}")
        if row[0] < amount:
            raise ValueError(f"insufficient balance: have {row[0]}, need {amount}")
        return _credit(conn, user_id, -amount, transaction_type, external_reference_id)


def grant_points(user_id, amount, transaction_type, external_reference_id=None):
    """Credit points with a ledger row. Returns the new balance."""
    with _tx() as conn:
        return _credit(conn, user_id, int(amount), transaction_type, external_reference_id)


def set_premium(user_id):
    with _tx() as conn:
        cur = conn.execute("UPDATE users SET is_premium = 1 WHERE user_id = ?", (str(user_id),))
        if cur.rowcount == 0:
            raise ValueError(f"user not found: {user_id}")


def apply_donation_bonus(user_id, points=DONATION_BONUS_POINTS, external_reference_id=None):
    """Donation webhook path: premium + bonus points, ledgered atomically.

    Idempotent on external_reference_id: a second call with the same provider
    transaction id credits nothing. Returns (new_balance, already_processed).
    """
    with _tx() as conn:
        row = conn.execute("SELECT points_balance FROM users WHERE user_id = ?", (str(user_id),)).fetchone()
        if row is None:
            raise ValueError(f"user not found: {user_id}")
        if external_reference_id:
            dup = conn.execute(
                """
                SELECT 1 FROM ledger_transactions
                WHERE user_id = ? AND transaction_type = 'DONATION_BONUS' AND external_reference_id = ?
                LIMIT 1
                """,
                (str(user_id), str(external_reference_id)),
            ).fetchone()
            if dup:
                return row[0], True
        conn.execute("UPDATE users SET is_premium = 1 WHERE user_id = ?", (str(user_id),))
        return _credit(conn, user_id, int(points), "DONATION_BONUS", external_reference_id), False


def grant_daily_if_due(user_id, amount=DAILY_GRANT_AMOUNT, now=None):
    """Grant the daily points allowance once per UTC day. Returns (granted, balance)."""
    today = _now_date(now)
    with _tx() as conn:
        row = conn.execute("SELECT points_balance FROM users WHERE user_id = ?", (str(user_id),)).fetchone()
        if row is None:
            raise ValueError(f"user not found: {user_id}")
        last = conn.execute(
            """
            SELECT substr(created_at, 1, 10) FROM ledger_transactions
            WHERE user_id = ? AND transaction_type = 'DAILY_GRANT'
            ORDER BY created_at DESC LIMIT 1
            """,
            (str(user_id),),
        ).fetchone()
        if last and last[0] == today:
            return False, row[0]
        stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S") if now else None
        return True, _credit(conn, user_id, int(amount), "DAILY_GRANT", created_at=stamp)


def ledger_history(user_id, limit=20):
    conn = get_db_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM ledger_transactions WHERE user_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (str(user_id), int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# --- ELO -------------------------------------------------------------------

def expected_score(elo_a, elo_b):
    return 1.0 / (1.0 + 10 ** ((elo_b - elo_a) / 400.0))


def decimal_odds(probability):
    """Decimal odds with a 5% margin, clamped to a sane range."""
    p = min(max(float(probability), 0.01), 0.99)
    return round(max(1.05, min(10.0, 0.95 / p)), 4)


def _elo_for_odds(conn, fighter_id):
    if not fighter_id:
        return DEFAULT_ELO
    row = conn.execute("SELECT tier_rating FROM fighters WHERE fighter_id = ?", (str(fighter_id),)).fetchone()
    return int(row[0]) if row else DEFAULT_ELO


def _apply_result(conn, fighter_a_id, fighter_b_id, winner_id):
    """Update W/L + ELO for both fighters inside an open transaction."""
    if not fighter_a_id or not fighter_b_id or str(fighter_a_id) == str(fighter_b_id):
        return
    rows = {}
    for fid in (fighter_a_id, fighter_b_id):
        row = conn.execute(
            "SELECT tier_rating, total_wins, total_losses FROM fighters WHERE fighter_id = ?",
            (str(fid),),
        ).fetchone()
        if row is None:
            return  # ephemeral/no-db fighter: nothing to update
        rows[str(fid)] = row

    elo_a, elo_b = int(rows[str(fighter_a_id)][0]), int(rows[str(fighter_b_id)][0])
    exp_a = expected_score(elo_a, elo_b)
    exp_b = 1.0 - exp_a
    if winner_id and str(winner_id) == str(fighter_a_id):
        score_a, score_b = 1.0, 0.0
    elif winner_id and str(winner_id) == str(fighter_b_id):
        score_a, score_b = 0.0, 1.0
    else:  # draw
        score_a = score_b = 0.5

    new_a = round(elo_a + ELO_K * (score_a - exp_a))
    new_b = round(elo_b + ELO_K * (score_b - exp_b))
    wins_a = rows[str(fighter_a_id)][1] + (1 if score_a == 1.0 else 0)
    losses_a = rows[str(fighter_a_id)][2] + (1 if score_a == 0.0 else 0)
    wins_b = rows[str(fighter_b_id)][1] + (1 if score_b == 1.0 else 0)
    losses_b = rows[str(fighter_b_id)][2] + (1 if score_b == 0.0 else 0)
    conn.execute(
        "UPDATE fighters SET tier_rating = ?, total_wins = ?, total_losses = ? WHERE fighter_id = ?",
        (new_a, wins_a, losses_a, str(fighter_a_id)),
    )
    conn.execute(
        "UPDATE fighters SET tier_rating = ?, total_wins = ?, total_losses = ? WHERE fighter_id = ?",
        (new_b, wins_b, losses_b, str(fighter_b_id)),
    )


# --- Matches & wagers -------------------------------------------------------

def _match_dict(row):
    return dict(row) if row else None


def get_match(match_id):
    conn = get_db_connection()
    try:
        row = conn.execute("SELECT * FROM matches WHERE match_id = ?", (str(match_id),)).fetchone()
        return _match_dict(row)
    finally:
        conn.close()


def latest_scheduled_match():
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT * FROM matches WHERE match_status = 'SCHEDULED' ORDER BY scheduled_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
        return _match_dict(row)
    finally:
        conn.close()


def create_scheduled_match(fighter_a_id, fighter_b_id, arena_type="CYBER_DOCK"):
    """Create (or reuse the open one for this pair) a SCHEDULED match with ELO odds."""
    if not fighter_a_id or not fighter_b_id or str(fighter_a_id) == str(fighter_b_id):
        raise ValueError("a scheduled match needs two distinct fighters")
    with _tx() as conn:
        existing = conn.execute(
            """
            SELECT match_id FROM matches
            WHERE fighter_a_id = ? AND fighter_b_id = ? AND match_status = 'SCHEDULED'
            ORDER BY scheduled_at DESC LIMIT 1
            """,
            (str(fighter_a_id), str(fighter_b_id)),
        ).fetchone()
        if existing:
            return existing[0]
        elo_a = _elo_for_odds(conn, fighter_a_id)
        elo_b = _elo_for_odds(conn, fighter_b_id)
        match_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO matches (match_id, fighter_a_id, fighter_b_id, arena_type, odds_fighter_a, odds_fighter_b)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (match_id, str(fighter_a_id), str(fighter_b_id), arena_type,
             decimal_odds(expected_score(elo_a, elo_b)), decimal_odds(expected_score(elo_b, elo_a))),
        )
        return match_id


def cancel_match(match_id):
    """Cancel an open (SCHEDULED/LIVE) match without settling (crash recovery)."""
    with _tx() as conn:
        cur = conn.execute(
            "UPDATE matches SET match_status = 'CANCELLED' WHERE match_id = ? AND match_status IN ('SCHEDULED', 'LIVE')",
            (str(match_id),),
        )
        return cur.rowcount > 0


def start_match(match_id):
    """Close betting and mark a match LIVE. No-op if already LIVE; completed stays completed."""
    with _tx() as conn:
        cur = conn.execute(
            "UPDATE matches SET match_status = 'LIVE' WHERE match_id = ? AND match_status = 'SCHEDULED'",
            (str(match_id),),
        )
        return cur.rowcount > 0


def place_wager(user_id, match_id, predicted_winner_id, amount):
    """Escrow a bet on a SCHEDULED match. Returns the wager dict.

    The amount is deducted immediately (ledger BET_PLACE); a winning bet is
    paid `floor(amount * decimal_odds)` at resolution (stake + profit).
    """
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        # Accept digit strings from chat parsing by converting in the adapter;
        # the service itself requires a positive int.
        raise ValueError("wager amount must be a positive integer")
    with _tx() as conn:
        ensure_user(conn, user_id)
        match = conn.execute("SELECT * FROM matches WHERE match_id = ?", (str(match_id),)).fetchone()
        if match is None:
            raise ValueError(f"match not found: {match_id}")
        if match["match_status"] != "SCHEDULED":
            raise ValueError("betting is closed for this match")
        if str(predicted_winner_id) not in (str(match["fighter_a_id"]), str(match["fighter_b_id"])):
            raise ValueError("predicted winner must be one of the two fighters in this match")
        balance = conn.execute("SELECT points_balance FROM users WHERE user_id = ?", (str(user_id),)).fetchone()[0]
        if amount > balance:
            raise ValueError(f"insufficient balance: have {balance}, tried to bet {amount}")

        wager_id = str(uuid.uuid4())
        _credit(conn, user_id, -amount, "BET_PLACE", wager_id)
        conn.execute(
            """
            INSERT INTO wagers (wager_id, user_id, match_id, predicted_winner_id, wager_amount)
            VALUES (?, ?, ?, ?, ?)
            """,
            (wager_id, str(user_id), str(match_id), str(predicted_winner_id), amount),
        )
        row = conn.execute("SELECT * FROM wagers WHERE wager_id = ?", (wager_id,)).fetchone()
        return dict(row)


def resolve_scheduled_match(match_id, winner_id=None, damage_a=0, damage_b=0, frames=0):
    """Settle a match: payouts/refunds, W/L, ELO. Idempotent once COMPLETED.

    winner_id=None means draw/timeout: all pending wagers are refunded.
    """
    with _tx() as conn:
        match = conn.execute("SELECT * FROM matches WHERE match_id = ?", (str(match_id),)).fetchone()
        if match is None:
            raise ValueError(f"match not found: {match_id}")
        if match["match_status"] == "COMPLETED":
            return _settlement_summary(conn, match)
        if match["match_status"] == "CANCELLED":
            raise ValueError("cannot resolve a cancelled match")
        if winner_id is not None and str(winner_id) not in (str(match["fighter_a_id"]), str(match["fighter_b_id"])):
            raise ValueError("winner must be one of the two fighters in this match")

        conn.execute(
            """
            UPDATE matches SET match_status = 'COMPLETED', winner_id = ?, damage_a = ?, damage_b = ?,
                   frames = ?, resolved_at = CURRENT_TIMESTAMP
            WHERE match_id = ?
            """,
            (str(winner_id) if winner_id else None, int(damage_a or 0), int(damage_b or 0), int(frames or 0), str(match_id)),
        )

        pending = conn.execute(
            "SELECT * FROM wagers WHERE match_id = ? AND wager_status = 'PENDING'", (str(match_id),)
        ).fetchall()
        for wager in pending:
            if winner_id is None:
                conn.execute(
                    "UPDATE wagers SET wager_status = 'REFUNDED', payout_amount = 0 WHERE wager_id = ?",
                    (wager["wager_id"],),
                )
                _credit(conn, wager["user_id"], wager["wager_amount"], "BET_REFUND", wager["wager_id"])
            elif str(wager["predicted_winner_id"]) == str(winner_id):
                odds = match["odds_fighter_a"] if str(winner_id) == str(match["fighter_a_id"]) else match["odds_fighter_b"]
                payout = int(math.floor(wager["wager_amount"] * float(odds)))
                conn.execute(
                    "UPDATE wagers SET wager_status = 'WON', payout_amount = ? WHERE wager_id = ?",
                    (payout, wager["wager_id"]),
                )
                _credit(conn, wager["user_id"], payout, "BET_WIN", wager["wager_id"])
            else:
                conn.execute(
                    "UPDATE wagers SET wager_status = 'LOST', payout_amount = 0 WHERE wager_id = ?",
                    (wager["wager_id"],),
                )

        _apply_result(conn, match["fighter_a_id"], match["fighter_b_id"], winner_id)
        settled = conn.execute("SELECT * FROM matches WHERE match_id = ?", (str(match_id),)).fetchone()
        return _settlement_summary(conn, settled)


def _settlement_summary(conn, match):
    wagers = conn.execute("SELECT * FROM wagers WHERE match_id = ?", (match["match_id"],)).fetchall()
    return {
        "match_id": match["match_id"],
        "status": match["match_status"],
        "winner_id": match["winner_id"],
        "wager_count": len(wagers),
        "payout_total": sum(w["payout_amount"] for w in wagers if w["wager_status"] == "WON"),
        "refund_total": sum(w["wager_amount"] for w in wagers if w["wager_status"] == "REFUNDED"),
    }


def record_completed_match(fighter_a_id, fighter_b_id, winner_id=None,
                           damage_a=0, damage_b=0, frames=0, arena_type="CYBER_DOCK"):
    """Write a finished match directly (battle CLI path): row + W/L + ELO, no wagers."""
    if winner_id is not None:
        if str(winner_id) not in (str(fighter_a_id), str(fighter_b_id)):
            raise ValueError("winner must be one of the two fighters (or None for a draw)")
    with _tx() as conn:
        for fid in (fighter_a_id, fighter_b_id):
            if fid and conn.execute("SELECT 1 FROM fighters WHERE fighter_id = ?", (str(fid),)).fetchone() is None:
                raise ValueError(f"fighter not found: {fid}")
        elo_a = _elo_for_odds(conn, fighter_a_id)
        elo_b = _elo_for_odds(conn, fighter_b_id)
        match_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO matches (match_id, fighter_a_id, fighter_b_id, arena_type, winner_id, match_status,
                                 odds_fighter_a, odds_fighter_b, damage_a, damage_b, frames, resolved_at)
            VALUES (?, ?, ?, ?, ?, 'COMPLETED', ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (match_id,
             str(fighter_a_id) if fighter_a_id else None,
             str(fighter_b_id) if fighter_b_id else None,
             arena_type,
             str(winner_id) if winner_id else None,
             decimal_odds(expected_score(elo_a, elo_b)), decimal_odds(expected_score(elo_b, elo_a)),
             int(damage_a or 0), int(damage_b or 0), int(frames or 0)),
        )
        _apply_result(conn, fighter_a_id, fighter_b_id, winner_id)
        return match_id


# --- Leaderboard / stats (CLI first; chat commands in Sprint 5) ------------

def leaderboard(limit=5):
    """Top fighters by ELO (then wins). Returns factory stats dicts."""
    from factory import list_fighters

    fighters = list_fighters()
    fighters.sort(key=lambda f: (-f["tier_rating"], -f["total_wins"], f["total_losses"], f["fighter_name"]))
    return fighters[:max(0, int(limit))]


def fighter_stats(fighter_id):
    """Profile stats plus match-history aggregates, or None."""
    from factory import get_fighter_profile

    profile = get_fighter_profile(fighter_id)
    if profile is None:
        return None
    conn = get_db_connection()
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS played,
                   SUM(CASE WHEN winner_id = ? THEN 1 ELSE 0 END) AS won
            FROM matches
            WHERE match_status = 'COMPLETED' AND (fighter_a_id = ? OR fighter_b_id = ?)
            """,
            (str(fighter_id), str(fighter_id), str(fighter_id)),
        ).fetchone()
    finally:
        conn.close()
    played = int(row["played"] or 0)
    won = int(row["won"] or 0)
    profile["matches_played"] = played
    profile["matches_won"] = won
    profile["matches_drawn"] = max(0, played - profile["total_wins"] - profile["total_losses"])
    return profile
