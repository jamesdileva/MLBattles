from twitchio.ext import commands
from twitchio import eventsub  # <-- New required module for v3.x chat tracking
import sqlite3
import random
from factory import spawn_fighter_profile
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
from simulate_match import run_production_arena_loop # <-- Import your pygame function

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
        print("🔑 Tokens injected successfully into local memory.")

        # Register our chat command component cleanly
        await self.add_component(SyndicateCommands(self))
        print("🛠️ Syndicate chat commands registered cleanly via component mapping.")

        # Subscribe to the live EventSub chat stream
        chat_subscription = eventsub.ChatMessageSubscription(
            broadcaster_user_id=self.streamer_id, 
            user_id=self.bot_account_id
        )
        await self.subscribe_websocket(payload=chat_subscription)
        print(f"📡 WebSocket Subscription established for channel ID: {self.streamer_id}")

    async def event_ready(self):
        """Triggered once the bot securely logs into Twitch servers."""
        print("🤖 Syndicate Bot is active | Securely connected to Twitch Gateway!")

    async def event_message(self, payload: eventsub.ChatMessage):
        """Intercepts chat messages and processes potential commands."""
        if payload.chatter.id == self.bot_account_id:
            return
            
        print(f"💬 Chat Heard: {payload.chatter.name}: {payload.text}")
        
        ctx = self.get_context(payload)
        await self.invoke(ctx)


# ==========================================
# 2. THE CHAT COMMAND ARCHITECTURE
# ==========================================
class SyndicateCommands(commands.Component):
    def __init__(self, bot: MidnightBot) -> None:
        self.bot = bot

    @commands.command(name='register')
    async def register_command(self, ctx: commands.Context):
        """Command: !register - Create a profile (500 starting points). Idempotent."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (twitch_id, username))
            conn.commit()
            if cur.rowcount:
                await ctx.reply(f"✅ @{username} registered! You start with 500 points. Type !join to enter the queue.")
            else:
                await ctx.reply(f"👋 @{username}, you're already registered. Type !balance to check your points.")
        finally:
            conn.close()

    @commands.command(name='balance')
    async def balance_command(self, ctx: commands.Context):
        """Command: !balance - Check current points and status."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name

        conn = get_db_connection()
        cursor = conn.cursor()
        user = cursor.execute("SELECT points_balance, is_premium FROM users WHERE user_id = ?", (twitch_id,)).fetchone()
        conn.close()

        if not user:
            await ctx.reply("⚠️ You haven't initialized your profile yet! Type !register first.")
            return

        balance, is_premium = user
        status_tier = "💎 Premium VIP" if is_premium else "Member"
        await ctx.reply(f"📊 [{status_tier}] Current Balance: {balance} points.")

    @commands.command(name='gamble')
    async def gamble_command(self, ctx: commands.Context):
        """Command: !gamble <amount> - Risk points for a 2x payout."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name
        
        # Parse the bet amount from the message args
        try:
            # ctx.message.text splits into ['!gamble', '100']
            args = ctx.message.text.split()
            if len(args) < 2:
                await ctx.reply("⚠️ Usage: !gamble <amount> or !gamble all")
                return
                
            bet_str = args[1].lower()
        except Exception:
            await ctx.reply("⚠️ Usage: !gamble <amount>")
            return

        conn = get_db_connection()
        cursor = conn.cursor()
        user = cursor.execute("SELECT points_balance FROM users WHERE user_id = ?", (twitch_id,)).fetchone()

        if not user:
            await ctx.reply("⚠️ Type !register to establish a balance before wagering.")
            conn.close()
            return

        current_balance = user[0]

        # Handle 'all' keyword
        if bet_str == 'all':
            bet = current_balance
        else:
            try:
                bet = int(bet_str)
            except ValueError:
                await ctx.reply("❌ Please enter a valid numerical amount.")
                conn.close()
                return

        if bet <= 0:
            await ctx.reply("❌ Wager must be greater than 0.")
            conn.close()
            return

        if bet > current_balance:
            await ctx.reply(f"❌ Insufficient ledger funds. You only have {current_balance} points.")
            conn.close()
            return

        # Roll the dice (50/50)
        victory = random.choice([True, False])
        
        if victory:
            new_balance = current_balance + bet
            cursor.execute("UPDATE users SET points_balance = ? WHERE user_id = ?", (new_balance, twitch_id))
            await ctx.reply(f"📈 WIN! @{username} won {bet} points! New balance: {new_balance} points.")
        else:
            new_balance = current_balance - bet
            cursor.execute("UPDATE users SET points_balance = ? WHERE user_id = ?", (new_balance, twitch_id))
            await ctx.reply(f"📉 LOSS! @{username} lost {bet} points. New balance: {new_balance} points.")

        conn.commit()
        conn.close()

    @commands.command(name='spawn')
    async def spawn_command(self, ctx: commands.Context):
        """Command: !spawn - Checks database and generates the fighter configuration live."""
        twitch_id = str(ctx.chatter.id)
        username = ctx.chatter.name

        # Call our factory function to build the profile dictionary
        fighter_stats = spawn_fighter_profile(twitch_id)

        if not fighter_stats:
            await ctx.reply("⚠️ You don't have a profile yet! Type !register to join.")
            return

        # Announce the successful deployment to chat
        tier_marker = "🌟" if "VIP" in fighter_stats["fighter_name"] else "🤖"
        await ctx.reply(
            f"{tier_marker} Fighter Compiled: {fighter_stats['fighter_name']} | "
            f"HP: {fighter_stats['hp']} | Style: {fighter_stats['color_palette']}"
        )
        
        print(f"🚀 ENGINE DISPATCH: Loaded combat parameters for {username}: {fighter_stats}")
        # NOTE: This fighter_stats dictionary is exactly what we will hand off to Pygame!
    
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
            print(f"📥 QUEUE MUTATION: {username} ({twitch_id}) added. {arena_queue.get_status_string()}")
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
            print(f"📤 QUEUE MUTATION: {username} removed. {arena_queue.get_status_string()}")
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
            print(f"📥 MOCK MUTATION: Dummy_Grunt added. {arena_queue.get_status_string()}")

if __name__ == "__main__":
    bot = MidnightBot()
    
    # SPIN UP PYGAME IN A BACKGROUND THREAD
    # This forces Pygame and TwitchIO to share the exact same memory space!
    pygame_thread = threading.Thread(target=run_production_arena_loop, daemon=True)
    pygame_thread.start()
    print("🖥️ Pygame Engine Thread launched safely alongside TwitchIO Gateway.")
    
    # Run the bot normally
    bot.run()