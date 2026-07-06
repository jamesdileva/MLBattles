from collections import deque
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

    def get_next_match(self):
        """
        Pulls the next two combatants from the front of the queue 
        and resolves their live factory configuration profiles.
        """
        if len(self.lobby) < 2:
            return None
            
        p1_id = self.lobby.popleft()
        p2_id = self.lobby.popleft()
        
        p1_profile = spawn_fighter_profile(p1_id)
        p2_profile = spawn_fighter_profile(p2_id)
        
        return p1_profile, p2_profile

    def get_status_string(self) -> str:
        """Returns a snapshot of the current line for logging/chat."""
        return f"👥 Active Queue Size: {len(self.lobby)} fighters waiting."

# Global instance to be imported by bot.py
arena_queue = ArenaQueueManager()