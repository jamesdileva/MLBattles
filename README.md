# MLBattles — ML Battle Arena (Midnight Syndicate)

**Create a fighter. Train its brain. Watch it fight other AI fighters.**

MLBattles is a machine-learning battle arena: you design an AI fighter
(name, chassis, fighting-style weights), train it with reinforcement
learning (PPO), then pit it against other fighters — heuristic bots or
trained models — in a 2D arena.

## Playable solo first, streamable second

The core game needs **no stream, no chat, no server**:

```
create fighter  ->  train (PPO)  ->  battle (local window or headless)  ->  results / ELO  ->  retrain with new style weights  ->  repeat
```

Streaming is an **optional social layer** on top of the same core, not the core itself:

- **Twitch chat commands** (`!register`, `!create <name> [chassis]`, `!myfighters`, `!stats <name>`,
  `!leaderboard`, `!spawn`, `!join`, `!leave`, `!balance`, `!bet a|b <amount>`) let viewers
  create fighters and enter the same queue a local player uses — each command is a thin
  wrapper over the core services, so closing the bot changes nothing about the game.
- **OBS** just captures the same Pygame window everyone else watches (window capture) — there is no
  separate "stream build".
- Chat wagering and donation webhooks sit on top of match results; they never own game logic.
  The donation webhook (`POST /api/v1/webhooks/donations`) requires the `x-webhook-secret`
  header when `DONATION_WEBHOOK_SECRET` is set in `.env`, and is idempotent per provider
  transaction id (`external_id`).

Design rule: *every feature must work headless / solo before it gets a chat command or a webpage.*
See [`docs/ROADMAP.md`](docs/ROADMAP.md) for the sprint plan and what to build next.

## Current state (prototype)

| Piece | Status |
|---|---|
| 2D fighter physics (move/jump/attack/block/air-dash, HP) | ✅ `fighter.py` (`EngineFighter`) |
| Heuristic opponent ("eyes": approach / strike / block / dash) | ✅ `fighter.py:get_heuristic_action` |
| Gymnasium env for RL (7 actions, 14-dim obs, reward shaping) | ✅ `arena_env.py` |
| PPO training | ⚠️ `train.py` still trains the *old* engine — see Roadmap Sprint 0 |
| Local arena loop (queue → match → KO → next match) | ✅ prototype in `simulate_match.py` (heuristic vs heuristic only) |
| SQLite users/points | ✅ `database.py` (users table only) |
| FastAPI register + donation webhook | ✅ `server.py` (prototype) |
| Twitch bot (twitchio v3) | ⚠️ prototype in `bot.py`; `!register` is a stub, `!gamble` is a coin flip |

## Run it (prototype, as-is today)

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

python simulate_match.py   # arena window; needs 2 fighters queued — easiest via the bot's !mockpush
python train.py            # trains PPO on the legacy env (Sprint 0 unifies this onto arena_env.py)
uvicorn server:app --reload  # optional API on localhost:8000 — Fighter Creator dashboard at http://localhost:8000/dashboard
```

Target layout after Sprint 0 (see Roadmap): a `src/mlbattles/` package with
`arena/` (fighter + gym env), `training/`, `services/` (db/factory/queue),
and `adapters/` (twitch bot, API server) — so the simulator can run with no
Twitch, no FastAPI, and no display at all.

## Docs

- [`docs/ROADMAP.md`](docs/ROADMAP.md) — sprint plan, current-state audit, definition of done
- [`docs/WORKLOG.md`](docs/WORKLOG.md) — per-sprint *why*/decisions (git log holds the *what*)
- [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) — unattended/dedicated-rig runbook (services, webhook tunnel, backups)
- [`docs/AUDIT.md`](docs/AUDIT.md) — post-Roadmap audit findings (prioritized; fixes land in polish)
- [`AGENTS.md`](AGENTS.md) — contributor/agent rules: sprint workflow, testing, commit/push process
- [`architecture.md`](architecture.md) — original blueprint (DB schema, API, training flow). Partially superseded by the roadmap where they conflict.

## ⚠️ Secrets

Twitch credentials must live in a local `.env` (copy `.env.example`), never in code.
Tokens that were previously committed to git must be treated as compromised and rotated.
