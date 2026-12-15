# MLBattles — Sprint Roadmap

_Last reviewed against the code: 2026-12-15. Supersedes the sprint numbering in `architecture.md` §5 where they conflict._

## 0. What this project is (reframed)

**MLBattles is an ML battle arena that is streamable — streaming is optional and enhances it.**

| Layer | Role | Required? |
|---|---|---|
| Core arena: fighter physics + heuristic/PPO brains + Gymnasium env | The actual game. Runs in a window or fully headless. | ✅ Always |
| Training: PPO vs heuristic/self-play, style weights (aggression/evasion/defense) shape rewards | How a fighter gets *its* personality/skill | ✅ Always |
| Persistence: fighters, matches, W/L, ELO, points ledger | Progression across sessions | ✅ Core (local SQLite) |
| Twitch chat adapter (`!join`, `!spawn`, …) + OBS capture of the same window | Social/spectator layer for streamed play | ❌ Optional enhancer |
| FastAPI dashboard + donation webhooks (Ko-fi/Streamlabs) | Monetization / web creator tools | ❌ Last |

Core loop (no stream): **create fighter → train → battle → result/ELO → adjust weights → retrain.**

Architectural rule following from this: a feature is *done* when it works via the
local CLI/headless simulator. Chat commands and web endpoints are thin adapters
over the same services (`factory`, `queue_manager`, `database`); they never contain
game rules. Today `bot.py` roughly does this — keep it that way.

## 1. Audit: architecture.md vs. reality

### What exists and works (prototype-quality)

- `fighter.py` — `EngineFighter`: HP/attack/defense/speed from factory stats, gravity/friction,
  move/jump/attack/block/air-dash, two-phase combat (`apply_movement_and_defense` → `resolve_combat`), heuristic brain.
- `arena_env.py` — `SyndicateArenaEnv`: Gymnasium wrapper, 7 actions, 14-dim obs, damage-based reward shaping, KO/timeout termination. **This is the canonical env.**
- `simulate_match.py` — production loop skeleton: standby screen → pull 2 from queue → fight → KO → repeat. Heuristic vs heuristic.
- `queue_manager.py` — thread-friendly FIFO lobby, `!join`/`!leave` backing store.
- `factory.py` — derives fighter stats from user points (sqrt attack / log defense scaling) + premium palette.
- `database.py` + `server.py` — SQLite `users` table; `POST /api/v1/users/register`, `POST /api/v1/webhooks/donations` (premium + 5000 pts).
- `bot.py` — twitchio v3 bot: `!balance`, `!gamble` (coin flip), `!spawn`, `!join`, `!leave`, `!mockpush`; launches the arena loop on a daemon thread.

### Gaps & conflicts (why Sprint 0 comes first)

1. **Two engines, two observation spaces.** `engine.py` (`MidnightEngine`, 1280×720, 12-dim obs,
   hit = console print, no HP) is used by `gym_env.py`/`train.py`/`enjoy.py`/`test_sprint1.py`,
   while `fighter.py` (800×400, 14-dim obs via `arena_env.py`) is used by the live arena.
   The committed `trained_models/syndicate_agent_v1.zip` was trained on the *old* 5-action/12-obs
   env and **cannot be loaded into the current arena**. `train.py`/`enjoy.py` must be repointed at `arena_env.py` or retired.
2. **Production arena never loads a trained model.** `simulate_match.py` is heuristic-vs-heuristic only.
   There is no policy loader / brain-selection (heuristic | PPO path) anywhere in the live path.
3. **DB is 1 of 5 planned tables.** `database.py:init_db` creates only `users` (and without `created_at`).
   No `fighters` (chassis/gem/weights/model path/ELO), `matches`, `wagers`, or `ledger_transactions`.
   Fighter "style weights" from the blueprint were never implemented — stats come only from points/premium in `factory.py`.
4. **`!register` in the bot is a stub** (`bot.py`: body is `pass`), yet `!balance`/`!spawn`/`!join` all require
   registration. Registration currently only works via the FastAPI endpoint — the chat-first flow is broken.
5. **`!gamble` is a 50/50 coin flip** unrelated to any match (`bot.py`). Match wagering (blueprint Sprint 5.2) not built.
6. **No match results are recorded or returned.** `simulate_match.py` prints the winner and discards everything
   (no duration/damage log, no W/L, no payout hook). This blocks ELO, leaderboards, and wagering.
7. **No match timeout in the live loop** (the Gym env truncates at 2000 frames; the arena loop does not) — a stalled pair can block the queue forever.
8. **Secrets committed to git.** Twitch OAuth/refresh tokens and client secret are hardcoded in `bot.py`
   and `.tio.tokens.json` is tracked. **Rotate them; treat as compromised.** (Moved to env vars in Sprint 0.)
9. **Repo hygiene:** unrelated `bootlegpokemon.py` + `save.json` in root; `requirements.txt` is UTF-16
   (PowerShell `>` redirect) with 42 pinned transitive deps; `__pycache__/*.pyc` tracked; `venv/` present in tree;
   no `tests/`, no `.env.example`, no real automated tests (`test_sprint1.py` is a manual Pygame demo).

## 2. Sprint plan

Order is dependency-driven: unify → solo core loop → persistence → runner → visuals → stream adapter → chaos/automation.

### Sprint 0 — Cleanup & unify the engine ✅ START HERE (~2–4 days, solo)

Goal: *one engine, one trained model, runnable without Twitch, no secrets in git.*
This is plumbing, not features — do not add gameplay in this sprint.

- [x] Rotate/revoke the Twitch tokens committed in `bot.py`/`.tio.tokens.json`; read all credentials from `.env` (`.env.example` committed, `.env` gitignored). Untrack `.tio.tokens.json`, `save.json`, `*.pyc`, `trained_models/*.zip` as appropriate. *(Done in the pre-Sprint-0 cleanup batch; owner reset the secret and minted a fresh pair via `scripts/get_twitch_token.py`.)*
- [x] Declare `fighter.py` + `arena_env.py` canonical. Retire `engine.py`/`gym_env.py`/`test_sprint1.py` to `archive/legacy-engine/`.
- [x] Repoint `train.py`/`enjoy.py` at `SyndicateArenaEnv`; train a fresh PPO model (`trained_models/syndicate_ppo_v1.zip`, gitignored); verified it loads and acts in the arena (7 actions / 14 obs). At 50k steps it still loses to the heuristic gatekeeper — strength is Sprint 1 work.
- [x] Add brain selection to the arena loop: `brain_for_profile()` / `--p1|--p2 heuristic|ppo:<path>` in `simulate_match.py`, profile fields `brain`/`brain_model` in `factory.py`; missing/unloadable models fall back to heuristic. No more heuristic-vs-heuristic-only production path.
- [x] Fix `!register` in `bot.py` (insert user row; idempotent like the API endpoint).
- [x] Move `bootlegpokemon.py` → `archive/bootlegpokemon/`, one-off scripts (`simulate_donation.py`) → `scripts/`.
- [x] `requirements.txt` → UTF-8, direct deps only (`pygame-ce`, `stable-baselines3`, `gymnasium`, `numpy`, `fastapi`, `uvicorn`, `twitchio`, `requests`, plus `pytest`); expanded `.gitignore` (`venv/`, `.env`, `*.db`, models, caches).
- [x] ASCII-safe print paths: emoji stripped from `print()`/`set_caption` lines in canonical modules (chat/UI emoji in `ctx.reply` text retained). Headless runs no longer need the UTF-8 workaround for those paths.
- [x] Bootstrap `tests/` (`test_arena_smoke.py`): terminated headless episode, heuristic/PPO brain actions, fallback behaviour, factory brain defaults.

**Exit criteria:** `python scripts/...` (or package CLI) runs a headless PPO-vs-heuristic match to KO with no Twitch, no server, no display; `git log -p | grep oauth` shows nothing new; `grep -r "oauth:" --include="*.py" .` is empty.

### Sprint 1 — Core loop, solo (the game itself) — next

Goal: *a complete create→train→battle loop that a single player can run locally, end to end.*

- [x] `fighters` table (per blueprint: name, chassis, style weights aggression/evasion/defense, model path, W/L, ELO, status) + `factory.create_fighter()` / `get_fighter_profile(id)` replacing points-derived-only stats (points become a *modifier*, not the identity). Chassis presets: STRIKER/JUGGERNAUT/SKIRMISHER.
- [x] Style weights actually affect training *and* heuristic behaviour: `arena_env` accepts a fighter config (`p1_config=` / reset `options=`) and shapes rewards from its weights (aggression ↑ damage-dealt & closing-distance pay; evasion ↑ damage-taken cost & crowding penalty; defense refunds blocked hits). Balanced weights reproduce the original coefficients. Verified live: opposite-weight fighters trained 50k steps each produced different fighting styles/damage (see WORKLOG).
- [x] Battle entrypoint independent of Twitch/queue: `battle.py --p1|--p2 heuristic|ppo:<path>|fighter:<id> --matches N --seed S`, headless via `match_runner.run_match()` returning a structured `MatchResult` (winner, frames, duration, damage by side, timeout, final HP) with an aggregate results table. P2 PPO brains get mirrored observations (canonical P1 orientation + left/right action swap) and sampled (stochastic) actions — greedy argmax deadlocks PPO-vs-PPO, see WORKLOG.
- [x] Match timeout + draw handling in the live loop (2000-frame limit mirroring the Gym env, in both `match_runner` and `simulate_match.py`).
- [x] Local CLI players: `scripts/fighters.py create/list/show` from the terminal without any DB user/Twitch ID (local owner ids are fine; missing owner rows are auto-created). `train.py --fighter <id>` trains with the profile's chassis/weights and writes the model back to the profile.

**Exit criteria:** from a clean checkout, create 2 fighters with opposite weight profiles, train each briefly, run 10 headless matches, and show a results table with different outcomes. No Twitch/server/display required.

### Sprint 2 — Persistence, progression & match wagering (services first)

Goal: *results stick, rankings mean something, points are auditable — then chat can expose it.*

- [x] Tables: `matches`, `wagers`, `ledger_transactions` (+ indexes/FKs per blueprint schema, trimmed to what's used). All point mutations go through `progression.py` (the single writer; each balance delta writes a ledger row in the same transaction) — `bot.py`/`server.py` no longer UPDATE balances directly.
- [x] On match end: write match row, update fighters W/L + ELO (one `BEGIN IMMEDIATE` transaction in `progression.resolve_scheduled_match`/`record_completed_match`), return a settlement summary to the caller.
- [x] Replace coin-flip `!gamble` with wager-on-match: `!bet a|b <amount>` (alias `!gamble`) escrows points on the scheduled/next queued match at ELO-derived decimal odds, pays `floor(amount × odds)` at KO via the ledger, refunds in full on draw/timeout. Live loop opens a ~2.5s betting window (VS phase) before closing bets.
- [x] Service-level `leaderboard()` / `fighter_stats()` functions; exposed via `scripts/fighters.py leaderboard|stats` first (chat versions in Sprint 5).
- [x] Daily points grant (`DAILY_GRANT_AMOUNT = 500`, once per UTC day, ledgered, tested with injected dates); claimed automatically on `!balance`.

**Exit criteria:** simulate 20 matches headless with bets placed; balances reconcile against the ledger; ELO moves and new fighters start at 1000 and don't get stomped by veterans in queue pairing (pair by closest ELO within the lobby, fallback FIFO).

### Sprint 3 — Match runner productization

Goal: *the arena loop is a reliable service any adapter can drive: CLI, bot, or tests.*

- [x] Extract loop from `simulate_match.py` into a `MatchRunner` (`match_runner.py`) with explicit states `STANDBY → BETTING (VS splash) → LIVE → KO → RESULT`, emitting events/callbacks (`on_event`, `on_betting_close`, `on_match_end(result, match_id)`, `on_error`) instead of printing. `run_match()` is now a thin headless driver over the same runner.
- [x] Queue integration: the live loop pulls the next pair from `ArenaQueueManager` into the runner; <2 players → standby, or demo filler matches (`--demo`, config-flagged, aborted the moment a real pair queues). Pygame stays off the asyncio loop on its daemon thread (documented on `run_production_arena_loop`).
- [x] Speed controls: `--speedup N` / `runner.tick(N)` (N sim frames per rendered frame) for fast-forward testing/training demos; headless batch evaluation uses the same runner without rendering.
- [x] Crash-safety: any exception during a step is caught by the runner → warning logged, match dropped to STANDBY, scheduled DB match cancelled via `progression.cancel_match`, queue continues (tested with an exploding brain stub).

**Exit criteria:** kill/restart the runner mid-match; queue recovers and next match starts without manual intervention. Match-end callback writes the Sprint 2 records in a test without any UI.

### Sprint 4 — Watchability (visuals & HUD)

Goal: *a solo player (or an OBS capture) can follow a fight without reading logs.*
Note: this sprint serves solo play first; streaming benefits for free.

- [x] Real HUD: mirrored health bars with recent-damage "ghost" segments (green→yellow→red), countdown timer (BETTING during the window), fighter names + chassis/style chips (`STRIKER A70 E15 D15`), big "K.O.!"/"DRAW!" banner with damage/frames recap, crowd strip along the top.
- [x] Hit feedback: runner emits per-hit events (attacker/damage/blocked) → particle bursts, decaying screen shake, defender flash, and a blue block-shield outline; attack hitboxes drawn only with `--debug-hitboxes`.
- [x] Arena dressing: pre-rendered backdrop (vertical gradient, wall panels, center emblem, gridded floor) + dynamic bobbing crowd silhouettes; static art is rendered once, per-frame work stays trivial (60 FPS on modest hardware — backdrop/crowd are a handful of draw calls).
- [x] Sprite swap path: palette from factory drives fighter tint per chassis/gold premium (`STANDARD_NEON`/`CRIMSON`/`VIOLET`/`GOLDEN_CYBER`); colour-rects remain the rendering (no sprite assets yet — swap point is `EngineFighter.image` construction).

**Exit criteria:** record a 30s clip; a viewer with zero context can tell who's winning and when the KO happened.

### Sprint 5 — Stream adapter (optional enhancer)

Goal: *Twitch chat drives the Sprint 1–3 services; removing Twitch removes nothing else.*

- [x] `bot.py` cleanup: credentials from env (Sprint 0), commands are thin wrappers over Sprint 1–2 services: `!register` (via `progression.register_user`), `!create <name> [chassis]` + `!myfighters`/`!fighters`, `!spawn` shows the best persisted fighter (ephemeral preview only if none), `!join`/`!leave`, `!balance` (+daily), `!stats <name|id>`, `!leaderboard [n]`, `!bet`/`!gamble` on the next match. Pure parse/format helpers (`parse_create_args`, `find_fighter_by_name_or_id`, `format_leaderboard`) are unit-tested without Twitch.
- [x] OBS guidance: the Pygame window *is* the source (window capture — documented in README); no browser overlay built (only if window capture proves insufficient).
- [x] Mock/offline mode: `!mockpush` stays for solo testing; bot is fully optional — arena + CLI run identically with `bot.py` closed (verified by headless live-loop smoke with no bot process).
- [x] Donation webhook hardened (still prototype-grade, before real money): optional shared-secret header (`DONATION_WEBHOOK_SECRET`, constant-time compared, 401 on mismatch), idempotency on provider `external_id` (duplicate deliveries credit nothing), amount only validated `>0` (bonus is a fixed pool reward — never parsed from chat text), identity from the explicit `twitch_id` field. Also added `POST /api/v1/fighters/create` + `GET /api/v1/leaderboard` over the same services.

**Exit criteria:** stream a full session (register → spawn → join → bet → fight → payout → leaderboard) with chat only; then repeat the identical session with the bot closed using the CLI. Both work.

### Sprint 6 — Chaos, social & automation (backlog, pick by demand)

- [x] Mid-match chat interventions — **Chaos Director** (`chaos_director.py`): `!heal a|b` (200 pts, +25 HP), `!zap a|b` (300 pts, 15 dmg, blocked→quarter), `!laser` (500 pts, 12 dmg to both). Charged at queue time via the ledger (`CHAOS_SPEND`; atomic `progression.spend_points`), applied by `MatchRunner` at the start of the next LIVE frame (lethal chaos ends the match), refunded if still queued at match end/error/abort (`CHAOS_REFUND`). Renderer reacts via `chaos` events (heal sparkles, zap burst, laser beam). Bits/donation-paid chaos remains future work.
- [x] Boss mode (**Sprint 6 item 2, done**): `!bossstart` (mods — caller's best persisted fighter scaled ×3 HP / ×1.5 ATK / +5 DEF, or the house BOSS from `BOSS_MODEL_PATH`/heuristic), `!bossjoin` drop-in grunts (max 6 alive, one per chatter, persisted or ephemeral stats), `!bossend`. `BossFightRunner` targets nearest grunt / gangs the boss; timeout (*boss survives*) counts as a boss win. No wagers/ELO on boss fights (1v1 progression schema) — spectacle layer on the same physics/brains.
- [x] Fighter creator web UI on FastAPI (**Sprint 6 item 3, done**): `/dashboard` single-file page (no CDN/assets) — Owner ID remembered in localStorage, chassis/gem pickers, live-normalized style-weight sliders (create + edit), fighter cards from `GET /api/v1/fighters`, detail panel with record/ELO, background PPO training jobs (`POST /fighters/{id}/train` subprocess + polling), leaderboard panel. Same services as CLI/chat throughout.
- [x] Self-play league training + ONNX export (**Sprint 6 item 4, done**): `arena_env` frozen-policy opponent (`opponent_mode="policy"`, mirrored canonical obs) + `league.py` generational loop (freeze snapshot → continue training vs it → checkpoint + evaluate vs previous gen & heuristic). ONNX export/runtime (`onnx_policy.py`, `scripts/export_onnx.py`, `onnx:` battle brains) with deterministic parity vs SB3 verified. Dedicated/cloud rig: runbook only (`docs/DEPLOYMENT.md` — systemd/Task Scheduler, webhook tunnel hardening, backups) — no hosted deployment; go 24/7 only after a local stability track record.

## 3. Target repo layout (after Sprint 0/1 migration, incremental — no big-bang rewrite)

```
mlbattles/
  README.md                  # what it is, solo-first, how to run
  architecture.md            # original blueprint (historical)
  docs/ROADMAP.md            # this file
  requirements.txt           # UTF-8, direct deps only
  .env.example               # TWITCH_* placeholders (never real values)
  src/mlbattles/
    arena/    fighter.py  arena_env.py  heuristic.py (extracted from fighter)
    training/ train.py  evaluate.py
    services/ database.py  factory.py  queue_manager.py  match_runner.py  wagering.py
    adapters/ twitch_bot.py  api_server.py
  scripts/    battle.py  train.py  simulate_donation.py  (thin CLIs over src/)
  tests/      test_foundation.py  test_match_runner.py  test_wagering.py
  trained_models/            # gitignored *.zip (local artifacts)
  archive/    legacy-engine/  bootlegpokemon/
```

Migration rule: move one module at a time, fix its imports the same commit, keep `python -m compileall` green. Flat prototype files stay runnable until their replacement exists.

## 4. Definition of done (every sprint)

Full process (branch → implement → test → commit → push → worklog) lives in `AGENTS.md`; `docs/WORKLOG.md` records the *why* per sprint.

1. Works headless/solo first (CLI or test), then adapter (chat/API) second.
2. Automated check: at least one `pytest` test or headless smoke command per new service behaviour (replacing manual Pygame demos).
3. No new secrets, no new tracked artifacts (DB/models/pyc) in git.
4. `docs/ROADMAP.md` checklist updated in the same change; WORKLOG entry added at sprint end.
