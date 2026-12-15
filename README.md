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

## Current state

All Roadmap sprints (0–6) are implemented; `docs/AUDIT.md` tracks the polish backlog.

| Piece | Status |
|---|---|
| 2D fighter physics (move/jump/attack/block/air-dash, HP) | ✅ `fighter.py` (`EngineFighter`) |
| Heuristic brain (style-weighted approach/strike/block/dash) | ✅ `fighter.py:get_heuristic_action` |
| Gymnasium env + style-weighted rewards (7 actions, 14-dim obs) | ✅ `arena_env.py` |
| PPO training (plain, per-fighter, self-play league) | ✅ `train.py --fighter <id>`, `league.py` |
| Match runner (BETTING→LIVE→KO→RESULT, callbacks, crash recovery) | ✅ `match_runner.py` |
| Live arena window (HUD, hit effects, boss mode, chaos) | ✅ `simulate_match.py`, `boss.py`, `chaos_director.py` |
| Persistence (fighters/matches/wagers/ledger, ELO, daily grant) | ✅ `database.py`, `factory.py`, `progression.py` |
| Headless battle CLI + league evaluator | ✅ `battle.py` (`heuristic\|ppo:\|onnx:\|fighter:`) |
| ONNX export/runtime | ✅ `onnx_policy.py`, `scripts/export_onnx.py` |
| FastAPI + Fighter Creator dashboard | ✅ `server.py`, `templates/dashboard.html` (`/dashboard`) |
| Twitch bot (chat commands, bets, chaos, boss) | ✅ `bot.py` — optional adapter; the game runs without it |

## Run it (Windows / PowerShell)

```powershell
python -m venv venv
venv\Scripts\Activate.ps1          # or call .\venv\Scripts\python.exe directly
pip install -r requirements.txt

python simulate_match.py --demo --speedup 4        # attract mode, no chat needed
python simulate_match.py --p1 ppo:trained_models/syndicate_ppo_v1 --p2 heuristic

python scripts/fighters.py create --owner alice --name Viper --chassis STRIKER
python train.py --fighter <fighter_id> --timesteps 20000   # trains by profile weights, saves model back
python battle.py --p1 fighter:<id> --p2 fighter:<id> --matches 10 --seed 0   # headless results table

uvicorn server:app --reload        # API + dashboard at http://localhost:8000/dashboard
python scripts/build_package.py    # Windows unpack zip -> dist/MLBattles-win64.zip (see docs/PACKAGING.md)
python bot.py                      # optional: Twitch chat + arena (needs .env, see below)
python -m pytest tests/ -q         # headless test suite (dummy SDL, no display needed)
```

Layout notes: modules are flat at the repo root by design (the `src/mlbattles/`
package migration in `docs/ROADMAP.md` §3 is incremental/future). The simulator
core (`fighter`/`arena_env`/`match_runner`/`progression`) runs with no Twitch,
no FastAPI, and no display (headless/dummy SDL).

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
