from collections import deque
from itertools import combinations

import factory
from factory import spawn_fighter_profile


class ArenaQueueManager:
    def __init__(self):
        # Using a double-ended queue (deque) for thread-safe FIFO operations
        self.lobby = deque()

    def add_to_queue(self, twitch_id: str) -> tuple[bool, str]:
        """Adds a player to the matchmaking queue if they aren't already in it."""
        if twitch_id in self.lobby:
            return False, "You are already standing in the matchmaking queue lobby!"

        self.lobby.append(twitch_id)
        return True, f"Position {len(self.lobby)} in the battle queue secured."

    def remove_from_queue(self, twitch_id: str):
        """Allows a user to manually back out of the queue via chat."""
        if twitch_id in self.lobby:
            self.lobby.remove(twitch_id)
            return True
        return False

    # --- Sprint 2 pairing: closest ELO in the lobby, FIFO as tiebreak ---

    def _persisted_fighter(self, user_id):
        """A queued user's highest-rated persisted fighter, or None."""
        fighters = factory.list_fighters(str(user_id))
        if not fighters:
            return None
        return max(fighters, key=lambda f: f["tier_rating"])

    def _profile_for_user(self, user_id):
        persisted = self._persisted_fighter(user_id)
        if persisted is not None:
            return persisted
        return spawn_fighter_profile(user_id)

    def _elo_for_user(self, user_id):
        persisted = self._persisted_fighter(user_id)
        return persisted["tier_rating"] if persisted else 1000

    def _best_pair_ids(self):
        """The two queued user ids with the closest ELOs (earliest in queue wins ties)."""
        ids = list(self.lobby)
        if len(ids) < 2:
            return None
        elos = {uid: self._elo_for_user(uid) for uid in ids}
        best_pair, best_diff = None, None
        for i, j in combinations(range(len(ids)), 2):
            diff = abs(elos[ids[i]] - elos[ids[j]])
            if best_diff is None or diff < best_diff:
                best_pair, best_diff = (ids[i], ids[j]), diff
        return best_pair

    def peek_best_pair_ids(self):
        """Best pair's user ids without removing anyone (used to open betting)."""
        return self._best_pair_ids()

    def peek_next_match(self):
        """Best pair's resolved profiles without removing anyone (demo-abort checks)."""
        pair = self._best_pair_ids()
        if pair is None:
            return None
        return self._profile_for_user(pair[0]), self._profile_for_user(pair[1])

    def get_next_match(self):
        """
        Pulls the closest-ELO pair from the lobby and resolves their live
        factory configuration profiles. Falls back to plain FIFO order when
        ratings tie (new fighters all start at 1000). Persisted fighters are
        used when the queued user owns one; otherwise an ephemeral spawn
        profile is generated as before.
        """
        pair = self._best_pair_ids()
        if pair is None:
            return None

        for uid in pair:
            self.lobby.remove(uid)

        p1_profile = self._profile_for_user(pair[0])
        p2_profile = self._profile_for_user(pair[1])
        return p1_profile, p2_profile

    def get_status_string(self) -> str:
        """Returns a snapshot of the current line for logging/chat."""
        return f"Active Queue Size: {len(self.lobby)} fighters waiting."


# Global instance to be imported by bot.py
arena_queue = ArenaQueueManager()
