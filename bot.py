from twitchio.ext import commands
from twitchio import eventsub  # <-- New required module for v3.x chat tracking
import sqlite3
from factory import CHASSIS, baseline_stats, spawn_fighter_profile, list_fighters, get_fighter_profile
from boss import BOSS_MANAGER, boss_stats
from match_runner import brain_for_profile, brain_from_spec
import progression
import simulate_match
from database import get_db_connection, init_db
from queue_manager import arena_queue
import os
import threading  # <-- Add this at the top of bot.py if not there

def _load_dotenv(path=".env"):
    """Minimal .env loader (KEY=VALUE per line) so no extra dependency is needed."""
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

def _require_env(name):
    _load_dotenv()
    val = os.getenv(name)
    if not val or val == "REPLACE_ME":
        raise RuntimeError(f"Missing required env var {name!r}. Copy .env.example to .env and fill it in (never commit .env).")
    return val
from chaos_director import CHAOS_ACTIONS, parse_side_arg
from simulate_match import CHAOS_DIRECTOR, run_production_arena_loop # <-- Import your pygame function

class MidnightBot(commands.Bot):

    def __init__(self):
        init_db()
        # Credentials come from .env / environment — never hard-code them (see .env.example)
        self.oauth_token = _require_env("TWITCH_OAUTH_TOKEN")
        self.refresh_token = _require_env("TWITCH_REFRESH_TOKEN")
        
        # OWNER_ID must be the numeric ID of your main stream account (westwavegem)
        # BOT_ID is the numeric ID of the bot account sending the messages
        # If your main account IS the bot account, these two numbers will be identical!
        self.streamer_id = _require_env("TWITCH_STREAMER_ID")
        self.bot_account_id = os.getenv("TWITCH_BOT_ID") or self.streamer_id

        super().__init__(
            client_id=_require_env('TWITCH_CLIENT_ID'),
            client_secret=_require_env('TWITCH_CLIENT_SECRET'),
            bot_id=self.bot_account_id, 
            prefix='!'
        )
    async def setup_hook(self):
        """Runs asynchronously right before login to bind modern WebSockets."""
        # Register our operational access keys
        await self.add_token(self.oauth_token, self.refresh_token)
        print("Tokens injected successfully into local memory.")

        # Register our chat command component cleanly
        await self.add_component(SyndicateCommands(self))
        print("Syndicate chat commands registered cleanly via component mapping.")

        # Subscribe to the live EventSub chat stream
        chat_subscription = eventsub.ChatMessageSubscription(
            broadcaster_user_id=self.streamer_id, 
            user_id=self.bot_account_id
        )
        await self.subscribe_websocket(payload=chat_subscription)
        print(f"WebSocket Subscription established for channel ID: {self.streamer_id}")

    async def event_ready(self):
        """Triggered once the bot securely logs into Twitch servers."""
        print("Syndicate Bot is active | Securely connected to Twitch Gateway!")

    async def event_message(self, payload: eventsub.ChatMessage):
        """Intercepts chat messages and processes potential commands."""
        if payload.chatter.id == self.bot_account_id:
            return
            
        print(f"Chat Heard: {payload.chatter.name}: {payload.text}")
        
        ctx = self.get_context(payload)
        await self.invoke(ctx)


# ==========================================
# 2. THE CHAT COMMAND ARCHITECTURE
# ==========================================

def parse_create_args(message_text):
    """'!create Viper JUGGERNAUT' -> ('Viper', 'JUGGERNAUT'); chassis token optional/last."""
    tokens = message_text.split()[1:]
    if tokens and tokens[-1].upper() in CHASSIS:
        return " ".join(tokens[:-1]), tokens[-1].upper()
    return " ".join(tokens), "STRIKER"


def best_fighter_for_owner(owner_id):
    fighters = list_fighters(str(owner_id))
    return max(fighters, key=lambda f: f["tier_rating"]) if fighters else None


def find_fighter_by_name_or_id(query):
    """Exact fighter_id match, else case-insensitive fighter_name match (first hit)."""
    query = (query or "").strip()
    if not query:
        return None
    by_id = get_fighter_profile(query)
    if by_id:
        return by_id
    for fighter in list_fighters():
        if fighter["fighter_name"].lower() == query.lower():
            return fighter
    return None


def format_leaderboard(entries):
    lines = []
    for i, f in enumerate(entries, 1):
        lines.append(f"{i}. {f['fighter_name']} - ELO {f['tier_rating']} (W{f['total_wins']}/L{f['total_losses']})")
    return "\n".join(lines)


def can_manage_boss(chatter, streamer_id):
    """!bossstart/!bossend gate: broadcaster, moderator, or the streamer account itself."""
    try:
        if getattr(chatter, "broadcaster", False) or getattr(chatter, "moderator", False):
            return True
    except Exception:
        pass
    badges = getattr(chatter, "badges", None) or []
    try:
        names = set(badges.keys()) if isinstance(badges, dict) else {
            str(getattr(b, "set_name", None) or getattr(b, "name", None) or b).lower() for b in badges
        }
    except Exception:
        names = set()
    if names & {"broadcaster", "moderator"}:
        return True
    return str(getattr(chatter, "id", "")) == str(streamer_id)


class SyndicateCommands(commands.Component):
    def __init__(self, bot: MidnightBot) -> None:
        self.bot = bot

    @commands.command(name='register')
    async def register_command(self, ctx: commands.Context):
        """Command: !register - Create a profile (500 starting points). Idempotent."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name
        if progression.register_user(twitch_id, username):
            await ctx.reply(f"✅ @{username} registered! You start with 500 points. Type !join to enter the queue.")
        else:
            await ctx.reply(f"👋 @{username}, you're already registered. Type !balance to check your points.")

    @commands.command(name='balance')
    async def balance_command(self, ctx: commands.Context):
        """Command: !balance - Check current points and status (grants the daily allowance if due)."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name

        if progression.get_balance(twitch_id) is None:
            await ctx.reply("⚠️ You haven't initialized your profile yet! Type !register first.")
            return

        granted, balance = progression.grant_daily_if_due(twitch_id)
        conn = get_db_connection()
        try:
            row = conn.execute("SELECT is_premium FROM users WHERE user_id = ?", (twitch_id,)).fetchone()
        finally:
            conn.close()
        is_premium = row[0] if row else 0
        status_tier = "💎 Premium VIP" if is_premium else "Member"
        bonus = " (+500 daily bonus claimed!)" if granted else ""
        await ctx.reply(f"📊 [{status_tier}] Current Balance: {balance} points.{bonus}")

    def _open_match_for_betting(self):
        """Return (match_dict, error). Opens a scheduled match for the best queued pair if needed."""
        match = progression.latest_scheduled_match()
        if match:
            return match, None
        pair = arena_queue.peek_best_pair_ids()
        if not pair:
            return None, "No match is in the betting window right now - fighters need to !join first."
        fighter_ids = []
        for uid in pair:
            fighters = list_fighters(str(uid))
            if not fighters:
                return None, "Betting needs both queued fighters to have a persisted profile (ask them to create one first)."
            fighter_ids.append(max(fighters, key=lambda f: f["tier_rating"])["fighter_id"])
        match_id = progression.create_scheduled_match(fighter_ids[0], fighter_ids[1])
        return progression.get_match(match_id), None

    async def _place_bet(self, ctx: commands.Context):
        """!bet <a|b> <amount|all> — wager on the next/current scheduled match (Sprint 2)."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name
        tokens = ctx.message.text.split()
        if len(tokens) < 3:
            await ctx.reply("⚠️ Usage: !bet a|b <amount>  (or !bet all-in side: !bet a all)")
            return
        amount_token = tokens[-1].lower()
        side_text = " ".join(tokens[1:-1]).lower()

        if progression.get_balance(twitch_id) is None:
            await ctx.reply("⚠️ Type !register to establish a balance before wagering.")
            return

        match, error = self._open_match_for_betting()
        if error:
            await ctx.reply(f"⚠️ {error}")
            return

        # Resolve the side: a/b, 1/2, or the fighter's name.
        if side_text in ("a", "1"):
            fighter_id, odds = match["fighter_a_id"], match["odds_fighter_a"]
        elif side_text in ("b", "2"):
            fighter_id, odds = match["fighter_b_id"], match["odds_fighter_b"]
        else:
            fighter_id, odds = None, None
            for fid, fid_odds in ((match["fighter_a_id"], match["odds_fighter_a"]), (match["fighter_b_id"], match["odds_fighter_b"])):
                profile = get_fighter_profile(fid) if fid else None
                if profile and profile["fighter_name"].lower() == side_text:
                    fighter_id, odds = fid, fid_odds
                    break
            if fighter_id is None:
                await ctx.reply("⚠️ Pick a side: !bet a <amount> or !bet b <amount> (check the VS screen for who's who).")
                return

        if amount_token in ("all", "allin", "all-in"):
            amount = progression.get_balance(twitch_id)
        else:
            try:
                amount = int(amount_token.replace(",", ""))
            except ValueError:
                await ctx.reply("❌ Please enter a valid numerical amount (or 'all').")
                return

        try:
            wager = progression.place_wager(twitch_id, match["match_id"], fighter_id, amount)
        except ValueError as exc:
            await ctx.reply(f"❌ {exc}")
            return

        profile = get_fighter_profile(fighter_id)
        picked = profile["fighter_name"] if profile else fighter_id
        potential = int(amount * float(odds))
        await ctx.reply(
            f"🎲 @{username} bet {amount} points on {picked} at {float(odds):.2f}x odds "
            f"(potential payout {potential})! Balance: {progression.get_balance(twitch_id)}"
        )

    @commands.command(name='bet')
    async def bet_command(self, ctx: commands.Context):
        """Command: !bet <a|b> <amount> - Wager points on the upcoming match winner."""
        await self._place_bet(ctx)

    @commands.command(name='gamble')
    async def gamble_command(self, ctx: commands.Context):
        """Command: !gamble <a|b> <amount> - now the same as !bet (the old coin flip is retired)."""
        await self._place_bet(ctx)

    async def _chaos(self, ctx: commands.Context, action: str):
        """Queue a Chaos Director intervention for the next live frame (points economy)."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name
        tokens = ctx.message.text.split()
        cost, needs_side = CHAOS_ACTIONS[action]
        side = None
        if needs_side:
            if len(tokens) < 2:
                await ctx.reply(f"⚠️ Usage: !{action} a|b  (a = left fighter, b = right fighter)")
                return
            side = parse_side_arg(tokens[1])
            if side is None:
                await ctx.reply(f"⚠️ Usage: !{action} a|b  (a = left fighter, b = right fighter)")
                return
        if progression.get_balance(twitch_id) is None:
            await ctx.reply("⚠️ Type !register to establish a balance before spending points.")
            return
        try:
            intervention = CHAOS_DIRECTOR.queue_intervention(twitch_id, action, side)
        except ValueError as exc:
            await ctx.reply(f"❌ {exc}")
            return
        labels = CHAOS_DIRECTOR.labels
        if action == "laser":
            target = "both fighters"
        else:
            target = labels[side] or ("left fighter" if side == 0 else "right fighter")
        effect = {"heal": "heal", "zap": "zap", "laser": "laser sweep"}[action]
        await ctx.reply(
            f"🎲 @{username} triggered a {effect} on {target} for {intervention['cost']} points! "
            f"Balance: {progression.get_balance(twitch_id)}"
        )

    @commands.command(name='heal')
    async def heal_command(self, ctx: commands.Context):
        """Command: !heal <a|b> - 200 pts: heal that fighter for 25 HP (live fights only)."""
        await self._chaos(ctx, "heal")

    @commands.command(name='zap')
    async def zap_command(self, ctx: commands.Context):
        """Command: !zap <a|b> - 300 pts: lightning deals 15 damage to that fighter (live only)."""
        await self._chaos(ctx, "zap")

    @commands.command(name='laser')
    async def laser_command(self, ctx: commands.Context):
        """Command: !laser - 500 pts: stage laser sweep damages both fighters (live only)."""
        await self._chaos(ctx, "laser")

    @commands.command(name='bossstart')
    async def bossstart_command(self, ctx: commands.Context):
        """Command: !bossstart (mods) - Start a boss fight: your best fighter scaled up, or the house BOSS."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name
        if not can_manage_boss(ctx.chatter, self.bot.streamer_id):
            await ctx.reply("⚠️ Only the broadcaster/moderators can start a boss fight.")
            return
        if BOSS_MANAGER.runner is not None:
            await ctx.reply("⚠️ A boss fight is already running (or recapping) - !bossend to clear it.")
            return
        active = simulate_match.ACTIVE_RUNNER
        if active is None or active.state != simulate_match.MatchState.STANDBY:
            await ctx.reply("⚠️ Wait for the current match to finish before starting a boss fight.")
            return
        persisted = best_fighter_for_owner(twitch_id)
        if persisted is not None:
            bstats = boss_stats(persisted)
            brain = brain_for_profile(persisted)
        elif os.getenv("BOSS_MODEL_PATH"):
            bstats = boss_stats(baseline_stats("BOSS"))
            brain = brain_from_spec(f"ppo:{os.getenv('BOSS_MODEL_PATH')}")
        else:
            bstats = boss_stats(baseline_stats("BOSS"))
            brain = {"kind": "heuristic"}
        try:
            BOSS_MANAGER.start_fight(bstats, brain)
        except ValueError as exc:
            await ctx.reply(f"❌ {exc}")
            return
        print(f"BOSS FIGHT STARTED by {username}: {bstats['fighter_name']} HP {bstats['hp']}")
        await ctx.reply(f"👹 BOSS FIGHT! {bstats['fighter_name']} ({bstats['hp']} HP) enters the arena - type !bossjoin to enlist as a grunt!")

    @commands.command(name='bossjoin')
    async def bossjoin_command(self, ctx: commands.Context):
        """Command: !bossjoin - Enlist as a grunt in the running boss fight (max 6, one per chatter)."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name
        if progression.get_balance(twitch_id) is None:
            await ctx.reply("⚠️ Type !register first, then !bossjoin.")
            return
        if not BOSS_MANAGER.active:
            await ctx.reply("⚠️ No boss fight is running right now - a moderator can !bossstart one.")
            return
        stats = best_fighter_for_owner(twitch_id) or spawn_fighter_profile(twitch_id)
        if stats is None:
            await ctx.reply("⚠️ Couldn't build your grunt - type !register then try again.")
            return
        try:
            BOSS_MANAGER.request_grunt(twitch_id, stats, brain=brain_for_profile(stats), label=stats["fighter_name"])
        except ValueError as exc:
            await ctx.reply(f"❌ {exc}")
            return
        await ctx.reply(f"⚔️ @{username}'s grunt {stats['fighter_name']} drops into the boss fight! Take it down, chat!")

    @commands.command(name='bossend')
    async def bossend_command(self, ctx: commands.Context):
        """Command: !bossend (mods) - Stop the current boss fight."""
        if not can_manage_boss(ctx.chatter, self.bot.streamer_id):
            await ctx.reply("⚠️ Only the broadcaster/moderators can stop a boss fight.")
            return
        if BOSS_MANAGER.runner is None:
            await ctx.reply("⚠️ No boss fight is running.")
            return
        BOSS_MANAGER.stop()
        await ctx.reply("🛑 Boss fight stopped. Back to the queue!")

    @commands.command(name='spawn')
    async def spawn_command(self, ctx: commands.Context):
        """Command: !spawn - Show your queued fighter (best persisted profile, else an ephemeral preview)."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name

        persisted = best_fighter_for_owner(twitch_id)
        if persisted is not None:
            await ctx.reply(
                f"🤖 Fighter Ready: {persisted['fighter_name']} | {persisted['chassis_type']} | "
                f"HP: {persisted['hp']} ATK: {persisted['attack_power']} DEF: {persisted['defense']} | "
                f"ELO: {persisted['tier_rating']} | Brain: {persisted['brain']} - type !join to queue!"
            )
            print(f"ENGINE DISPATCH: {username} queued persisted fighter {persisted['fighter_name']} [{persisted['fighter_id']}]")
            return

        fighter_stats = spawn_fighter_profile(twitch_id)
        if not fighter_stats:
            await ctx.reply("⚠️ You don't have a profile yet! Type !register to join.")
            return
        await ctx.reply(
            f"🤖 Fighter Compiled (preview): {fighter_stats['fighter_name']} | "
            f"HP: {fighter_stats['hp']} | Style: {fighter_stats['color_palette']} - "
            f"type !create <name> to save a persistent fighter!"
        )

    @commands.command(name='create')
    async def create_command(self, ctx: commands.Context):
        """Command: !create <name> [STRIKER|JUGGERNAUT|SKIRMISHER] - persist a fighter profile."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name
        if progression.get_balance(twitch_id) is None:
            await ctx.reply("⚠️ Type !register first, then !create <name>.")
            return
        name, chassis = parse_create_args(ctx.message.text)
        if not name:
            await ctx.reply("⚠️ Usage: !create <name> [STRIKER|JUGGERNAUT|SKIRMISHER]")
            return
        try:
            from factory import create_fighter

            stats = create_fighter(twitch_id, name, chassis_type=chassis)
        except ValueError as exc:
            await ctx.reply(f"❌ {exc}")
            return
        await ctx.reply(
            f"✅ @{username} created {stats['fighter_name']} ({stats['chassis_type']})! "
            f"HP {stats['hp']} ATK {stats['attack_power']} DEF {stats['defense']} - type !join to queue!"
        )

    async def _my_fighters(self, ctx: commands.Context):
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name
        fighters = list_fighters(twitch_id)
        if not fighters:
            await ctx.reply(f"@{username} has no persisted fighters yet - type !create <name> to make one!")
            return
        lines = [f"{f['fighter_name']} ({f['chassis_type']}, ELO {f['tier_rating']}, W{f['total_wins']}/L{f['total_losses']}, {f['brain']})"
                 for f in fighters[:5]]
        extra = f" (+{len(fighters) - 5} more)" if len(fighters) > 5 else ""
        await ctx.reply(f"🤖 @{username}'s fighters: " + " | ".join(lines) + extra)

    @commands.command(name='myfighters')
    async def myfighters_command(self, ctx: commands.Context):
        """Command: !myfighters - List your persisted fighters."""
        await self._my_fighters(ctx)

    @commands.command(name='fighters')
    async def fighters_command(self, ctx: commands.Context):
        """Command: !fighters - Alias for !myfighters."""
        await self._my_fighters(ctx)

    @commands.command(name='stats')
    async def stats_command(self, ctx: commands.Context):
        """Command: !stats <fighter name|id> - Show a fighter's record and rating."""
        tokens = ctx.message.text.split()
        query = " ".join(tokens[1:])
        if not query:
            await ctx.reply("⚠️ Usage: !stats <fighter name>")
            return
        profile = find_fighter_by_name_or_id(query)
        if profile is None:
            await ctx.reply(f"⚠️ No fighter found matching '{query}'.")
            return
        stats = progression.fighter_stats(profile["fighter_id"])
        await ctx.reply(
            f"📊 {stats['fighter_name']} ({stats['chassis_type']}): ELO {stats['tier_rating']} | "
            f"W{stats['total_wins']}/L{stats['total_losses']} | Matches {stats['matches_played']} (drawn {stats['matches_drawn']}) | Brain: {stats['brain']}"
        )

    @commands.command(name='leaderboard')
    async def leaderboard_command(self, ctx: commands.Context):
        """Command: !leaderboard [n] - Top fighters by ELO (default 5, max 10)."""
        tokens = ctx.message.text.split()
        limit = 5
        if len(tokens) > 1:
            try:
                limit = max(1, min(10, int(tokens[1])))
            except ValueError:
                await ctx.reply("⚠️ Usage: !leaderboard [1-10]")
                return
        board = progression.leaderboard(limit)
        if not board:
            await ctx.reply("🏆 No fighters yet - be the first: !create <name> then !join!")
            return
        await ctx.reply("🏆 Leaderboard:\n" + format_leaderboard(board))

    @commands.command(name='join')
    async def join_command(self, ctx: commands.Context):
        """Command: !join - Enters the user into the live arena matchmaking queue."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name

        # First, ensure they are actually registered in the database system
        from database import get_db_connection
        conn = get_db_connection()
        user = conn.cursor().execute("SELECT 1 FROM users WHERE user_id = ?", (twitch_id,)).fetchone()
        conn.close()

        if not user:
            await ctx.reply("⚠️ You can't join the queue without a profile! Type !register first.")
            return

        # Attempt to add them to our centralized Queue Manager
        success, message = arena_queue.add_to_queue(twitch_id)
        
        if success:
            await ctx.reply(f"⚔️ @{username} entered the arena queue! {message}")
            print(f"QUEUE MUTATION: {username} ({twitch_id}) added. {arena_queue.get_status_string()}")
        else:
            await ctx.reply(f"⚠️ @{username}, {message}")

    @commands.command(name='leave')
    async def leave_command(self, ctx: commands.Context):
        """Command: !leave - Allows a player to manually step out of the queue."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name

        removed = arena_queue.remove_from_queue(twitch_id)
        if removed:
            await ctx.reply(f"🚪 @{username} stepped out of the matchmaking queue.")
            print(f"QUEUE MUTATION: {username} removed. {arena_queue.get_status_string()}")
        else:
            await ctx.reply(f"⚠️ @{username}, you aren't currently waiting in the queue.")

    @commands.command(name='mockpush')
    async def mockpush_command(self, ctx: commands.Context):
        """Command: !mockpush - Cheats a fake grunt user into the matchmaking queue for solo testing."""
        # Check if a fake profile exists, if not inject it
        from database import get_db_connection
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Ensure our dummy asset exists in the DB so factory doesn't crash
        cursor.execute("INSERT OR IGNORE INTO users (user_id, username, points_balance, is_premium) VALUES ('999999999', 'Dummy_Grunt', 500, 0)")
        conn.commit()
        conn.close()
        
        # Push them into the live queue memory
        success, message = arena_queue.add_to_queue("999999999")
        if success:
            await ctx.reply("🤖 [MOCK] Injected 'Dummy_Grunt' into the arena match queue line.")
            print(f"MOCK MUTATION: Dummy_Grunt added. {arena_queue.get_status_string()}")

if __name__ == "__main__":
    bot = MidnightBot()
    
    # SPIN UP PYGAME IN A BACKGROUND THREAD
    # This forces Pygame and TwitchIO to share the exact same memory space!
    pygame_thread = threading.Thread(target=run_production_arena_loop, daemon=True)
    pygame_thread.start()
    print("Pygame Engine Thread launched safely alongside TwitchIO Gateway.")
    
    # Run the bot normally
    bot.run()