"""Chaos Director (Sprint 6 item 1): points-priced mid-match interventions.

Chat (or any adapter) queues an intervention; the cost is escrowed from the
buyer's balance at queue time (ledger CHAOS_SPEND). The MatchRunner applies
one pending intervention per LIVE frame via `apply_next`. Anything still
queued when the match ends is refunded (CHAOS_REFUND).

Effects are pure fighter mutations in `apply_chaos_to_fighters`, so the whole
feature is testable headlessly without Twitch or a window.
"""

import threading
import uuid

import progression

CHAOS_ACTIONS = {
    # action: (cost_points, needs_side)
    "heal": (200, True),
    "zap": (300, True),
    "laser": (500, False),
}
HEAL_AMOUNT = 25
ZAP_DAMAGE = 15
LASER_DAMAGE = 12


def parse_side_arg(token):
    """'a'/'1'/'p1' -> 0, 'b'/'2'/'p2' -> 1, anything else -> None."""
    text = (token or "").strip().lower()
    if text in ("a", "1", "p1"):
        return 0
    if text in ("b", "2", "p2"):
        return 1
    return None


def _chaos_damage(target, raw):
    """Apply raw chaos damage to a fighter (blocking reduces it like a hit)."""
    before = target.hp
    damage = max(1, int(raw * 0.25)) if target.is_blocking else raw
    target.hp = max(0, target.hp - damage)
    return before - target.hp


def apply_chaos_to_fighters(action, side_index, p1, p2):
    """Apply one chaos effect. Returns an outcome dict (also fed to the renderer).

    side_index: 0 = P1, 1 = P2 (ignored for laser, which sweeps both).
    """
    if action not in CHAOS_ACTIONS:
        raise ValueError(f"unknown chaos action {action!r} (allowed: {sorted(CHAOS_ACTIONS)})")
    fighters = (p1, p2)
    outcome = {
        "action": action,
        "side_index": side_index if action != "laser" else None,
        "healed": 0,
        "damage_to_p1": 0,
        "damage_to_p2": 0,
    }
    if action == "laser":
        outcome["damage_to_p1"] = _chaos_damage(p1, LASER_DAMAGE)
        outcome["damage_to_p2"] = _chaos_damage(p2, LASER_DAMAGE)
    else:
        if side_index not in (0, 1):
            raise ValueError(f"chaos action {action!r} needs a side: a (=P1) or b (=P2)")
        target = fighters[side_index]
        if action == "heal":
            before = target.hp
            target.hp = min(target.max_hp, target.hp + HEAL_AMOUNT)
            outcome["healed"] = target.hp - before
            outcome["healed_index"] = side_index
        elif action == "zap":
            dealt = _chaos_damage(target, ZAP_DAMAGE)
            outcome["damage_to_p1" if side_index == 0 else "damage_to_p2"] = dealt
            outcome["blocked"] = bool(target.is_blocking)
    outcome["p1_hp"] = p1.hp
    outcome["p2_hp"] = p2.hp
    return outcome


class ChaosDirector:
    """Thread-safe pending-intervention queue bound to the live match.

    The live loop binds a match and toggles acceptance by runner state
    (accepting only during LIVE); the bot thread only calls
    `queue_intervention`, the runner thread calls `apply_next`.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._pending = []
        self.live_match_id = None
        self.accepting = False
        self._bound = False
        self.labels = (None, None)

    # -- match binding (live-loop adapter) -----------------------------------

    def bind_match(self, match_id, p1_label=None, p2_label=None):
        with self._lock:
            self.live_match_id = match_id
            self.labels = (p1_label, p2_label)
            self.accepting = False
            self._bound = True

    def set_accepting(self, accepting):
        with self._lock:
            self.accepting = bool(accepting)

    def clear_match(self):
        with self._lock:
            self.live_match_id = None
            self.accepting = False
            self._bound = False
            self.labels = (None, None)

    @property
    def pending_count(self):
        with self._lock:
            return len(self._pending)

    # -- queueing (chat adapter thread) ---------------------------------------

    def queue_intervention(self, user_id, action, side_index=None):
        """Charge the buyer and enqueue an intervention for the next LIVE frame."""
        action = (action or "").strip().lower()
        if action not in CHAOS_ACTIONS:
            raise ValueError(f"unknown chaos action {action!r} (allowed: {sorted(CHAOS_ACTIONS)})")
        cost, needs_side = CHAOS_ACTIONS[action]
        if needs_side and side_index not in (0, 1):
            raise ValueError(f"chaos action {action!r} needs a side: a (=P1) or b (=P2)")
        with self._lock:
            if not self.accepting or not self._bound:
                raise ValueError("chaos interventions are only open during a live fight")
        intervention_id = str(uuid.uuid4())
        # Charge outside the lock (DB tx); on failure nothing is queued.
        progression.spend_points(user_id, cost, "CHAOS_SPEND", intervention_id)
        intervention = {
            "intervention_id": intervention_id,
            "user_id": str(user_id),
            "action": action,
            "side_index": side_index if needs_side else None,
            "cost": cost,
            "match_id": self.live_match_id,
        }
        with self._lock:
            # Re-check under lock: the match may have ended while charging.
            if not self.accepting:
                refund = True
            else:
                self._pending.append(intervention)
                refund = False
        if refund:
            progression.grant_points(user_id, cost, "CHAOS_REFUND", intervention_id)
            raise ValueError("the fight just ended - chaos intervention refunded")
        return dict(intervention)

    # -- application (runner thread) ------------------------------------------

    def apply_next(self, p1, p2):
        """Pop and apply the oldest pending intervention, or None if the queue is empty."""
        with self._lock:
            if not self._pending:
                return None
            intervention = self._pending.pop(0)
        outcome = apply_chaos_to_fighters(intervention["action"], intervention["side_index"], p1, p2)
        outcome.update({
            "intervention_id": intervention["intervention_id"],
            "user_id": intervention["user_id"],
            "cost": intervention["cost"],
        })
        return outcome

    def refund_pending(self):
        """Refund every queued-but-unapplied intervention (match over/crashed/aborted)."""
        with self._lock:
            pending, self._pending = self._pending, []
        refunded = 0
        for intervention in pending:
            try:
                progression.grant_points(
                    intervention["user_id"], intervention["cost"],
                    "CHAOS_REFUND", intervention["intervention_id"],
                )
                refunded += intervention["cost"]
            except Exception:
                pass  # user row gone etc.: refund is best-effort, never crash the loop
        return refunded
