# Worklog — why & decisions

`git log` records **what** changed. This file records **why**: goals, decisions,
trade-offs, and rejected alternatives. One entry per sprint, written in the
sprint's final commit (see `AGENTS.md` → Sprint workflow). Never rewrite old
entries; if a decision is reversed, add a new entry.

Entry template:

```markdown
## YYYY-MM-DD — Sprint N: <title> (<branch>, commits <short-shas>)
- **Goal:** ...
- **Why / decisions:** ...
- **Verification:** exact commands + result
- **Follow-ups / risks:** ...
```

---

## 2026-12-15 — Pre-Sprint 0: audit, reframe & repo hygiene (branch `sprint-0-cleanup`, merged to `main`)

- **Goal:** Review `architecture.md` against the actual code, reframe the project, and produce a sprint roadmap + agent workflow before more features are built.
- **Why / decisions:**
  - **Reframed identity:** "ML battle arena that is streamable" (streaming optional/enhancing), not "Twitch game." Consequence: every sprint is solo/headless-first; `bot.py`/`server.py` are adapters again. Rejected: keeping the stream-first framing of `architecture.md`, which made Twitch a load-bearing dependency for testing.
  - **Canonical engine declared:** `fighter.py` + `arena_env.py` (7 actions, 14-dim obs, HP/block/dash). `engine.py`/`gym_env.py` (12-dim, print-only hits) are legacy; the committed PPO model was trained on the legacy env and is likely incompatible with the live arena. Rejected: merging the two engines (duplicate physics/combat, high risk, no benefit).
  - **Secrets:** Twitch credentials were hard-coded in `bot.py` and `.tio.tokens.json` was tracked in git. Moved to `.env`/environment (`bot.py` now fails fast with instructions; `.env.example` added) and untracked `.tio.tokens.json`/the stray `.pyc`/the model zip. **Rotation/revocation by the account owner is still required** — untracking does not un-commit history. Rejected: `python-dotenv` dependency for loading `.env` (tiny built-in loader instead; revisit if config grows).
  - **Bug fix (drive-by, flagged):** implemented the `!register` stub in `bot.py` (was `pass`, which broke `!balance`/`!spawn`/`!join` for chat users) and made the bot call `init_db()` on startup like `server.py` does.
  - **Repo hygiene, low-risk only:** archived unrelated `bootlegpokemon.py` + save to `archive/bootlegpokemon/`; moved `simulate_donation.py` → `scripts/`; rewrote `requirements.txt` (was UTF-16 with 42 pinned transitive deps from a PowerShell redirect) as UTF-8 direct-deps only; expanded `.gitignore`. Deliberately did **not** do the package restructure or retire the legacy engine yet — that is Sprint 0 work, one module per commit.
  - **Workflow adopted:** sprint branch → implement → test → commit (`Sprint N:` prefix) → push → this worklog entry. `AGENTS.md` codifies it; `docs/ROADMAP.md` holds the plan (Sprints 0–6, renumbered from `architecture.md` §5 where they conflicted).
- **Verification:**
  - `python -m py_compile bot.py database.py factory.py queue_manager.py arena_env.py fighter.py simulate_match.py server.py` → OK.
  - `grep "oauth:[A-Za-z0-9]"` over repo → only the `.env.example` placeholder remains.
  - Headless smoke **without** `PYTHONIOENCODING=utf-8` crashed: `UnicodeEncodeError` on the emoji dash print in `fighter.py` (Windows cp1252 console). With `$env:PYTHONIOENCODING="utf-8"; $env:SDL_VIDEODRIVER="dummy"` and `venv\Scripts\python.exe`, a random-action episode terminated correctly (`obs (14,)`, ended at 1160 steps, P1 HP 0 / P2 HP 52). → Follow-up: replace emoji `print()`s on hot paths with ASCII logging (Sprint 0).
- **Follow-ups / risks:**
  - ✅ **Token rotation completed (2026-12-15):** owner reset the client secret in the Dev Console, restored the app's own client ID in `.env` (a generator-issued pair under the shared `gp762…` client was detected and discarded — wrong client/scopes for twitchio v3), and minted a fresh pair via the new local helper `scripts/get_twitch_token.py --manual` (authorization-code flow, `http://localhost:3000`, manual code paste — chosen over twitchtokengenerator.com so the new secret never leaves this machine). Validated: `login=westwavegem`, scopes `channel:bot, user:bot, user:read:chat, user:write:chat`, and `MidnightBot.add_token()` via `bot.py`'s env config returns the correct `user_id`. Note the manual run was needed after a state-mismatch abort from a stray callback request; the helper's server mode now ignores non-code requests. Bot still needs a live `python bot.py` chat test (with `$env:PYTHONIOENCODING="utf-8"` — emoji prints crash cp1252 consoles, see Golden Rule 6) and the staged deletion of the old `.tio.tokens.json` rides along with the first commit of this batch.
  - Sprint 0 remains: retire legacy engine, repoint `train.py`/`enjoy.py` at `arena_env.py`, retrain + add brain (heuristic/PPO) selection to the arena loop, bootstrap `tests/`.
  - Bot live-tested by owner 2026-12-15: `python bot.py` connects ("Syndicate Bot is active"), tokens/secrets no longer in new code. Batch committed on `sprint-0-cleanup` and merged to `main` per `AGENTS.md` workflow.

## 2026-12-15 — Sprint 0: unify engine, brains, ASCII logging, tests (main, commits 87c9bd7 + this commit)
- **Goal:** Roadmap Sprint 0 exit criteria — one canonical engine, a fresh PPO model that loads in the live arena, brain selection, headless-testable.
- **Why / decisions:**
  - Owner directed direct-to-`main` commits for this sprint (no sprint branch); `AGENTS.md` step 3 now records branch-by-default with owner-directed main commits allowed if each commit stays green.
  - Legacy Sprint-1 engine archived to `archive/legacy-engine/` rather than deleted (zero migration value, but preserved history; its scripts remain runnable from that folder). `fighter.py`+`arena_env.py` are the only engine now, so the stale 12-dim/5-action model can never be loaded by accident.
  - Brain selection as small dicts (`{"kind": "heuristic"}` / `{"kind": "ppo", "model": …}`) resolved in `simulate_match.py` via `brain_for_profile()` (profile `brain`/`brain_model`, CLI `--p1/--p2` override). Unloadable/missing models fall back to heuristic with a warning — a bad path must never crash a live match. Rejected: a Brain class hierarchy (overkill for two policy types at this stage).
  - ASCII logging: stripped non-ASCII from `print()`/`set_caption` lines in canonical modules only (scripted, then whitespace-tidied); emoji in Twitch chat replies retained (unicode-safe there). This removes the cp1252 `UnicodeEncodeError` class of crashes from fighter/database/bot prints.
  - `pytest` added as a direct dev dependency (9.2.0); tests are headless (dummy SDL) and model-free (stub policy), so CI needs no display/network/secrets.
- **Verification:**
  - `python -m py_compile` on all canonical modules → OK.
  - `python -m pytest tests/ -q` → 5 passed (terminated episode + 14-dim obs, heuristic/PPO brain actions, fallbacks, factory brain defaults).
  - `python train.py` (50k steps on `arena_env`, ~66s, 766 fps, `ep_rew_mean≈6.06` vs ≈−93 for a random-action sample episode) → `trained_models/syndicate_ppo_v1.zip` saved (gitignored).
  - `brain_from_spec("ppo:trained_models/syndicate_ppo_v1")` loads; `choose_action` returns in-range action; `python enjoy.py --headless --episodes 1` completes an episode (PPO loses to the gatekeeper at 50k steps — expected this early).
  - `python bot.py` live-tested by owner in the previous batch (chat connected) — unchanged behaviour, prints now ASCII.
- **Follow-ups / risks:**
  - Sprint 1: persisted fighter profiles + style weights actually shaping rewards (today's factory stats still derive from points/premium; `brain` defaults heuristic).
  - Model strength: 50k-step PPO still loses to the heuristic gatekeeper; needs longer training, reward tuning, and/or self-play (Sprint 1+).
  - Arena loop still has no result persistence/timeout (Sprint 1/3), and `simulate_match.py` remains a prototype loop, not a `MatchRunner` service.

## 2026-12-15 — Sprint 1: solo core loop (main, commits ab4817b, b6330c1 + this commit)
- **Goal:** Roadmap Sprint 1 — persisted fighters, weights-shaped training, headless structured battles, local CLI play; exit = 2 opposite fighters trained briefly, 10 headless matches, results table.
- **Why / decisions:**
  - Fighter identity moved to a `fighters` DB row (chassis/weights/brain/record); points/premium remain stat *modifiers* in `factory._build_stats`. Chassis presets STRIKER/JUGGERNAUT/SKIRMISHER. Local owners need no Twitch registration (missing user row auto-created at 500 pts).
  - Reward shaping coefficients chosen so balanced thirds reproduce the Sprint 0 1.0×/0.8× dealt/taken rates; aggression also pays for closing distance, evasion penalizes crowding, defense refunds blocked damage. Heuristic brains tilt by the same weights (block/retreat/jump odds), so untrained profiles already behave differently.
  - **Experiment-driven fixes (live deadlock found):** first PPO-vs-PPO battles were 10/10 zero-damage timeouts. Trace showed deterministic policies collapsing to constant actions at spawn (`attack`/`block` forever; earlier `dash` forever): the always-approaching gatekeeper had taught camping, and greedy argmax removes the exploration that produced movement in training. Fixes, in order: (1) randomized seeded spawns + mixed training opponents (60% heuristic / 25% passive / 15% runner) so damage reward requires approach; (2) P2 observations mirrored into canonical P1 orientation with left/right actions swapped back (models only ever train as P1); (3) arena/battle PPO brains *sample* from the trained policy (the distribution training optimized) while `enjoy.py` evaluation stays deterministic. Rejected: relative-observation redesign for now (bigger break; revisit in Sprint 2/3 if strength stalls).
  - `match_runner.run_match()` is the reusable headless core (structured `MatchResult`); the streamed loop in `simulate_match.py` only gained the same 2000-frame timeout/draw — folding it onto the runner is Sprint 3.
- **Verification:**
  - `python -m pytest tests/ -q` → 12 passed (profile CRUD/validation, reward-shaping ordering + defense bonus, env config weights, passive opponent + seeded spawns, mirror obs/actions, structured result + timeout).
  - Live experiment on the real local DB: created `Sprint1Aggro` (STRIKER, agg .70) and `Sprint1Evasive` (SKIRMISHER, eva .70) via `scripts/fighters.py`; trained each 50k steps with `train.py --fighter` (aggro tail `ep_rew_mean≈83.9`, evasive ≈−136 — evasive's taken-damage coefficient makes its reward scale non-comparable); models saved back to profiles (`brain=ppo`, `status=IDLE`).
  - `python battle.py --p1 fighter:<aggro> --p2 fighter:<evasive> --matches 10 --seed 0` → real fights: **Aggro W1 D9, damage 520 vs Evasive D9 L1, damage 345** (most matches timeouts with clear HP/damage separation; sampled-action trace shows Aggro mostly attacking, Evasive blocking/jumping/dashing).
  - `python bot.py` path unchanged (ephemeral `spawn_fighter_profile` still works; new profile fields default heuristic/balanced).
- **Follow-ups / risks:**
  - Sprint 2: `matches`/`wagers`/`ledger` tables, ELO + W/L write-through on match end (battle CLI already records W/L), wager-on-match replacing coin-flip `!gamble`.
  - Model strength still low (timeout-heavy, evasive profile underperforms); longer training, self-play, and possibly relative observations are the levers — track in Sprint 2/3.
  - `simulate_match.py` live loop duplicates `run_match` step logic (prototype); Sprint 3 replaces it with the runner.

## 2026-12-15 — Sprint 2: persistence, progression & match wagering (main, commits 96fad5f, 48d4074 + this commit)
- **Goal:** Roadmap Sprint 2 — results stick, rankings move, points auditable, match wagering replaces the coin flip; services first, chat second.
- **Why / decisions:**
  - New `progression.py` is the single writer: every balance delta goes through `_credit()` inside one `BEGIN IMMEDIATE` transaction that also writes the ledger row; match settlement (payouts/refunds + W/L + ELO) is one transaction and idempotent once COMPLETED. `factory.record_match_result` deleted to enforce this; `bot.py` gamble and `server.py` donation paths now call the service instead of raw UPDATEs.
  - Odds: ELO-expected-score → decimal odds `(1-p)`-style with 5% margin clamped [1.05, 10], frozen on the match row at schedule time. Winning payout `floor(amount × odds)` credits stake+profit (stake was escrowed at bet time). Draws/double-KOs refund in full. Rejected parimutuel pools (needs liquidity/contention handling; fixed ELO odds are deterministic and testable — revisit if the economy needs it).
  - Betting UX in the live loop: when a persisted pair launches, a SCHEDULED match opens a ~2.5s VS/betting window (fighters idle, "BETTING OPEN" HUD), then `start_match` closes it. `!bet`/`!gamble` create-or-reuse the scheduled match for the queue's best pair, so bets placed just before launch attach to the fight. Ephemeral (non-persisted) fighters simply have no betting/ELO — queue pairing resolves a queued owner's highest-rated persisted fighter when they own one.
  - Queue pairing: closest-ELO pair in the lobby wins, FIFO order breaks ties (so all-new lobbies behave exactly as before).
  - Daily grant: 500 pts once per UTC day, detected from the ledger (no new user column), claimed on `!balance`; timestamp injection in the service keeps it testable.
- **Verification:**
  - `python -m pytest tests/ -q` → 17 passed (escrow/payout/ELO movement, ledger reconciliation `balance == 500 + Σledger`, idempotent resolve, draw refunds + betting-close, daily grant across injected days, leaderboard/stats, queue closest-ELO pairing).
  - Live 20-match simulation on the real DB (temp script, not committed): two heuristic fighters, both bettors backing opposite sides for 10 pts/match → 20 matches completed (incl. one double-KO draw with full refunds), payouts drifted 13–27 as ELO odds moved, final **Alpha ELO 1077 W/L 13/6, Beta ELO 923 W/L 6/13** (sum conserved at 2000), both balances reconciled exactly (`531 = 500+31`, `436 = 500−64`), leaderboard ordered correctly.
  - `battle.py fighter:<id>` now writes match history + ELO (verified by the stats assertions above; CLI path exercised in Sprint 1 experiment style).
- **Follow-ups / risks:**
  - Sprint 3: fold `simulate_match.py` onto `match_runner` with explicit states (the betting window is currently hand-rolled frames in the loop); crash-safety around settlement.
  - Chat `!leaderboard`/`!stats` and fighter creation stay Sprint 5 (CLI-first per roadmap); `!bet` name/odds display uses fighter names from profiles.
  - Donation webhook still trusts the payload (no provider signature check) — harden in Sprint 5 before real money.

## 2026-12-15 — Sprint 3: MatchRunner productization (main, commits 951e00d, 1b96a87 + this commit)
- **Goal:** Roadmap Sprint 3 — one state-machine runner behind both headless battles and the live window, with callbacks, speedup, and crash recovery.
- **Why / decisions:**
  - `MatchRunner` owns simulation only (fighters/brains/frames/result); adapters own queue supply, rendering, and settlement. Settlement stays in the live-loop adapter via `on_match_end(result, match_id)` (runner reports a winner *index*; the adapter maps it to a fighter id and calls `resolve_scheduled_match`). This keeps the runner testable with zero DB/window and lets `run_match()` become a thin driver instead of a second hand-copied loop — the Sprint 1 duplication between `simulate_match` and `run_match` step logic is gone (brain helpers moved into `match_runner`, re-exported from `simulate_match` for compatibility).
  - Crash safety is inside `step()`: any exception logs a WARNING, drops the match to STANDBY, emits an error event, and the live adapter cancels the orphaned scheduled DB match (`progression.cancel_match`). Observer callbacks (`on_event`) are themselves guarded — a faulty listener can't kill the sim.
  - Demo mode (`--demo`, off by default): heuristic filler matches while the queue is empty, aborted instantly when a real pair queues (`peek_best_pair_ids`), so it can never delay or consume real players.
  - `tick(n)`/`--speedup` advances N sim frames per render; the same runner without rendering is the headless batch path.
- **Verification:**
  - `python -m pytest tests/ -q` → 20 passed, incl. new: full BETTING→LIVE→KO→RESULT walk with betting-close + match-end settlement callback writing real Sprint 2 records (no UI), exploding-brain crash recovery back to a working LIVE match, and queue `peek_next_match` non-consumption.
  - Headless live-loop smoke (dummy SDL, temp script): `run_production_arena_loop(demo_mode=True, speedup=4)` launched demo matches, fought at 4×, relaunched after KO, and exited cleanly on an injected QUIT event.
  - Existing Sprint 1/2 behaviours unchanged (17 prior tests still green; `run_match` signature/results preserved).
- **Follow-ups / risks:**
  - Sprint 4: visuals/HUD on top of runner states (KO/RESULT banners already render-ready via `runner.result`).
  - The live loop still polls the queue every frame and settlement runs on the pygame thread; acceptable at current scale (DB txns are short), revisit if chat volume grows.
  - `bot.py` still launches the loop with defaults (no demo/speedup flags) — fine for streaming; CLI flags are for local/promoter use.

## 2026-12-15 — Sprint 4: watchability — HUD and hit feedback (main, commits 58bf052, 833700a + this commit)
- **Goal:** Roadmap Sprint 4 — a zero-context viewer can tell who's winning and when the KO lands, solo or on stream (OBS captures the same window).
- **Why / decisions:**
  - Feedback is event-driven, not renderer-guessed: `MatchRunner` emits a `hit` RunnerEvent (attacker, damage, blocked) the frame damage lands, and the renderer's `HitEffects` turns it into particles/shake/flash. Renderer stays a pure observer (also reused by any future web overlay).
  - HUD grammar mirrors fighting-game conventions: bars drain toward center from the outer edges, pale "ghost" segments lag behind real HP so damage reads at a glance, colour shifts green→yellow→red. Timer counts down the runner's frame budget; style chips (`STRIKER A70 E15 D15`) make profiles legible on stream.
  - Backdrop is pre-rendered once (gradient/panels/emblem/grid); only the crowd strip (two bobbing rows, ~66 shapes) is dynamic — per-frame cost stays negligible at 60 FPS. Fighters are still palette-tinted rects (no sprite assets yet); the swap point is `EngineFighter.image` if/when sprites land.
  - Hitboxes are debug-only (`--debug-hitboxes`, drawn on the strike frame via the same geometry `trigger_attack` uses) — default stream picture stays clean.
- **Verification:**
  - `python -m pytest tests/ -q` → 23 passed (new: runner emits hit events with attacker/damage/blocked; HitEffects spawn/decay/shake/flash lifecycle; backdrop/health-bar/hitbox helper rendering on dummy surfaces).
  - Headless live-loop smoke (dummy SDL): demo mode at 4× speedup with `--debug-hitboxes` — matches launch, trade hits, relaunch after KO, clean QUIT exit.
  - Human check still recommended: run `python simulate_match.py --demo` (or the bot) and eyeball a 30s stretch — automated tests can't judge readability.
- **Follow-ups / risks:**
  - Sprite assets / animation frames are the next visual lever (Sprint 5 polish or backlog); current rects + particles carry the readability goal.
  - `enjoy.py` (arena_env human renderer) still uses plain labels — dev tool, not the stream window; unify only if it becomes a viewing path.
  - Screen shake uses `random` offsets per rendered frame; at high `--speedup` several hits can land per frame (particles capped at 300, shake clamped) — verified no errors in smoke.

## 2026-12-15 — Sprint 5: stream adapter hardening (main, commits d7d9ec5, aab6153 + this commit)
- **Goal:** Roadmap Sprint 5 exit — a full chat-only session works, and the identical session works with the bot closed.
- **Why / decisions:**
  - Chat stays a pure adapter: every new command (`!create`, `!myfighters`, `!stats`, `!leaderboard`, persisted-aware `!spawn`) delegates to `factory`/`progression`; parsing/formatting helpers are module-level pure functions so they are testable without Twitch. `!register` now goes through `progression.register_user` (no raw INSERT in the bot).
  - Donation webhook hardening, proportionate to a local prototype: shared-secret header verified constant-time *when configured* (`DONATION_WEBHOOK_SECRET`), idempotency keyed on the provider `external_id` in the ledger (duplicate deliveries credit nothing — checked inside the same transaction as the credit), bonus is a fixed pool amount so the payload `amount` is only validated `>0` and never converted from chat text. Real provider signature schemes (Ko-fi/Streamlabs) still need their specific verification before real money flows — flagged, not faked.
  - OBS needs no code: window capture of the same Pygame window (documented in README). No browser overlay built — window capture has proven sufficient; revisit only on evidence.
- **Verification:**
  - `python -m pytest tests/ -q` → 26 passed (new: bot parse/lookup/format helpers on a temp DB; API fighter-create 200/422 + leaderboard endpoint; webhook wrong-secret 401 with balance untouched, correct-secret credit, duplicate-delivery no-op with exactly one ledger row).
  - Bot-closed path: headless live-loop smoke (demo, 4×) runs and quits cleanly with no bot/Twitch process — same core loop as the streamed path.
  - Owner live check still recommended for the chat commands themselves (`!create` → `!join` → `!bet` → `!leaderboard` in a real stream) — unit tests cover the service logic behind them, not Twitch's transport.
- **Follow-ups / risks:**
  - Sprint 6 backlog: mid-match interventions, boss mode, web fighter-creator dashboard, self-play league training.
  - Webhook: add actual Ko-fi/Streamlabs signature verification when a real payment path is chosen; consider rate limiting if the tunnel is ever public.
  - `!create` only supports name+chassis from chat (weights via CLI/dashboard) — deliberate, keeps chat UX one-liners.

## 2026-12-15 — Sprint 6.1: Chaos Director mid-match interventions (main, commits f9c3b02, 145be5f, a1b6d7b + this commit)
- **Goal:** Roadmap Sprint 6 backlog item 1 — viewers spend points to affect a live fight (`!heal`/`!zap`/`!laser`), via `MatchRunner` events/hooks, ledgered.
- **Why / decisions:**
  - Charge-at-queue (escrow, like bets): `queue_intervention` debits via atomic `progression.spend_points` (`CHAOS_SPEND`) before enqueueing, so an applied intervention is always paid for; anything still pending at match end/error/demo-abort is refunded (`CHAOS_REFUND`). One intervention applies per LIVE frame (prevents same-frame burst stacking); a lethal zap/laser ends the match before brains act that frame.
  - Effects are pure fighter mutations in `chaos_director.apply_chaos_to_fighters` (heal caps at max HP; zap/laser damage quarters vs blocking, mirrors combat) — service, runner hook, and renderer are independently testable. Points only for now; bits/donation-paid chaos waits on the Sprint 5 webhook hardening path.
  - The director is a module-level singleton shared between the bot (chat) thread and the pygame/runner thread, guarded by a lock; acceptance follows runner state (LIVE only), bound per match with side labels for chat replies.
- **Verification:**
  - `python -m pytest tests/ -q` → 31 passed (effects incl. heal cap/blocked zap/laser-both, queue escrow + insufficient-funds + refund ledgering, lethal zap through the runner with chaos event, renderer `on_chaos`).
  - Cross-thread live smoke (temp script): demo loop at 4×, `queue_intervention("zap")` from the main thread while accepting → pending 1 → applied (pending 0), balance 500→200, clean quit. Live owner chat test (`!heal a` etc. during a streamed fight) still recommended.
- **Follow-ups / risks:**
  - Items 2–4 next, one at a time per owner direction: Boss Fight mode, web fighter-creator dashboard, self-play league training + ONNX/cloud.
  - Chaos damage counts toward match damage stats (audience-inflicted) — acceptable for streaks/recap, revisit if stat purity matters.
  - No rate limiting per user (a wealthy chatter can chain zaps frame-by-frame at 300 pts each); tune costs/cooldowns from live play.

## 2026-12-15 — Sprint 6.2: Boss Fight mode (main, commits 679204a, 3a28905 + this commit)
- **Goal:** Roadmap Sprint 6 backlog item 2 — chat teams up against one overpowered boss.
- **Why / decisions:**
  - Separate multi-fighter `BossFightRunner` rather than generalizing the 1v1 `MatchRunner`: boss targeting (nearest grunt), gang-up grunt targeting, drop-in spawns, and team-win conditions don't map cleanly onto p1/p2, and the 1v1 path (betting/ELO/chaos) is heavily tested. Boss fights deliberately carry no wagers/ELO (progression schema is 1v1) — spectacle layer on the same physics/brains.
  - Boss stats are multiplicative scaling of a real profile (`boss_stats`: ×3 HP, ×1.5 ATK, +5 DEF, ×1.4 scale) so a trained champion profile makes a credible boss; `!bossstart` falls back to a house BOSS (PPO via `BOSS_MODEL_PATH` env, else heuristic). Timeout counts as a boss win (survived the timer = challenge failed).
  - Live loop gives an active boss fight stage precedence over the queue (1v1 runner pauses untouched — `!bossstart` is gated to STANDBY so no match is interrupted), with a ~2s result recap before the queue resumes. Chaos interventions stay 1v1-only (director binds to MatchRunner matches).
- **Verification:**
  - `python -m pytest tests/ -q` → 36 passed (scaling math, full-fight outcome/damage integrity, grunt cap + one-per-user, lethal-grunt ending, boss permission helper).
  - Headless sanity: 3 heuristic grunts kill the ×3-HP boss in 1510 frames (boss HP 300, grunt damage sums exactly to boss_damage_taken).
  - Cross-thread live smoke (temp script): started a boss fight into the running loop from the main thread, queued a grunt (`pending -> spawned`, 373 frames at 4×), clean quit.
  - Balance is a first guess (3 grunts ≈ boss-kill in ~25s vs heuristic boss); tune multipliers from live play.
- **Follow-ups / risks:**
  - Items 3–4 next: web fighter-creator dashboard, self-play league training + ONNX/cloud.
  - Boss PPO brains spawn center-arena (outside training spawn ranges) — works via mirrored/nearest targeting in practice, but a boss-specific training distribution is a future lever.
  - No per-grunt rewards yet (grunts are free to join); could pay damage-dealt points in a later economy pass.

## 2026-12-15 — Sprint 6.3: web Fighter Creator dashboard (main, commits f6547cc + this commit)
- **Goal:** Roadmap Sprint 6 backlog item 3 — browser creator UI over the proven CLI services (sliders, chassis/gem pickers).
- **Why / decisions:**
  - API-first again: list/detail/weights endpoints are thin wrappers over `factory`/`progression` (same services as CLI/chat), so the dashboard adds no new game rules. Training runs as a background subprocess (`train.py --fighter`) with an in-memory job registry + polling — the server process never blocks on PPO, and the CLI remains the canonical training path (the job is just a launcher).
  - Single-file HTML/CSS/JS in `templates/dashboard.html`, no CDN/framework: the dashboard must work offline on localhost like everything else, and one file is trivial to serve as `FileResponse`. Owner ID persists in localStorage; sliders show live-normalized percentages (factory re-validates/normalizes server-side regardless).
  - `httpx` added as a direct (test) dependency for FastAPI TestClient smoke coverage.
- **Verification:**
  - `python -m pytest tests/ -q` → 38 passed (new: list/detail/weights endpoints incl. 404/422 paths, training-job registration with a fake runner + polling endpoint, dashboard route serving the page).
  - Full HTTP smoke via TestClient (temp script): `GET /dashboard` 200 with title/slider present, `POST /api/v1/fighters/create` 200, list + leaderboard reads back the created fighter.
  - Real training through the dashboard button is the same subprocess as `train.py --fighter` (proven in Sprint 1); a browser click-through by the owner is the remaining manual check.
- **Follow-ups / risks:**
  - Item 4 next: self-play league training + ONNX export / dedicated-rig notes.
  - Jobs registry is in-memory (lost on server restart) — fine for a local dashboard; a DB-backed queue would be the cloud-rig design.
  - No auth on the API (localhost tool by design); do not expose `server.py` beyond localhost without adding auth first.

## 2026-12-15 — Sprint 6.4: self-play league training + ONNX export (main, commits ca08fcb, 838a59d + this commit)
- **Goal:** Roadmap Sprint 6 backlog item 4 (last item) — generational self-play training, ONNX inference path, dedicated-rig runbook.
- **Why / decisions:**
  - Self-play via frozen snapshots in the existing env (`opponent_mode="policy"`): each generation loads the previous checkpoint as a separate frozen opponent and *continues* training the current model against it (true iterative self-play), with per-generation evaluation vs the previous snapshot and vs heuristic so regression is visible, not assumed.
  - The frozen opponent sees mirrored canonical observations (same trick as P2 brains in battle) with left/right actions swapped back — snapshot policies only ever trained as P1. `mirror_state` moved to `fighter.py` as the single shared helper.
  - ONNX export wraps the policy distribution once (`argmax` action + `probs` outputs); runtime `predict` mirrors the SB3 interface (deterministic argmax or sampled from probs), so `onnx:` brains drop into battle/simulate unchanged. Models are ~24 KB — CPU inference, no GPU needed anywhere in this project to date.
  - Dedicated/cloud rig delivered as a runbook (`docs/DEPLOYMENT.md`), not infra code: no hosted deployment exists, and 24/7 operation is explicitly gated on a local stability track record (Sprint 3 crash recovery is the per-match layer; host supervision is systemd/Task Scheduler + restart-on-failure).
- **Verification:**
  - `python -m pytest tests/ -q` → 41 passed (new: shared mirror helper, policy-opponent mirrored obs + action swap through a stub, ONNX export→runtime deterministic parity with SB3 on the Sprint 0 artifact — skipped cleanly when no artifact is present).
  - Live league run (`--init-model syndicate_ppo_v1 --generations 2 --timesteps-per-gen 20000 --eval-matches 5`): init 4W/1L vs heuristic → gen1 beats init 3–2 and heuristic 5–0 → gen2 beats gen1 4–1 and heuristic 5–0. Checkpoints in `trained_models/league_test/` (gitignored).
  - ONNX: `gen2` exported and battled via `battle.py --p1 onnx:...gen2.onnx` → 3–0 vs heuristic (300 damage inflicted), deterministic action parity with SB3 verified in tests.
- **Follow-ups / risks:**
  - Roadmap backlog is now exhausted; next phase per owner direction: audit/polish, then a Windows unpack-and-run package.
  - League eval uses `baseline_stats` heuristic (not the stronger gatekeeper config) — relative comparisons still valid, absolute numbers flatter the models.
  - Legacy TorchScript ONNX exporter emits deprecation warnings on current torch; revisit if a future torch removes it (the wrapper is export-API-thin).

## 2026-12-15 — Polish round (audit F1–F11 follow-ups) (main, commits 90b74fc, 1db3832, 4f8bea1 + this commit)
- **Goal:** Work the `docs/AUDIT.md` prioritized backlog top-down before packaging security/performance fixes into the Windows package.
- **Why / decisions:**
  - API hardening is opt-in (`API_TOKEN` unset = previous localhost behaviour) so existing local workflows/tests don't break; the dashboard grew a token field to match. Training `out` is constrained to `trained_models/` and concurrent jobs capped at 2 (429) — the endpoint is a local-dev convenience, not a job scheduler.
  - Dependency upgrades were done in-venv (aiohttp/urllib3/certifi/multidict/anyio/torch/filelock) rather than by pinning transitives in requirements.txt; a generated lockfile belongs to the clean-venv packaging proof, where the full closure gets frozen once.
  - Ruff adoption is deliberately narrow (E4/E7/E9/F/I): BLE blind-except guards in the runner are intentional architecture (crash recovery), and fighter.py's one-line dispatch style is excepted rather than churned. `_log_hit` gate keeps live-arena colour by default while letting training/eval run quiet.
  - Deferred: F8 shared combat-step extraction (stable + tested in both places; only worth it alongside a combat change), F1 owner-side revoke/scanning toggles, F9 license/packaging metadata.
- **Verification:**
  - `python -m ruff check .` → all checks passed (pyproject config).
  - `python -m pip check` clean; `pip-audit` runtime vulnerabilities 82 → 13 rows (pip/setuptools only).
  - `python -m pytest tests/ -q` → 43 passed (new: API-token guard, train out-path + job-cap 429, quiet-hit gate); 2k-step `train.py` smoke green on torch 2.15.
  - CI workflow added mirroring the local gates (first GitHub run happens on push).
- **Follow-ups / risks:**
  - Next phase: Windows unpack package (build script + bootstrap + clean-unpack proof), including the LICENSE/pyproject decisions (F9).

## 2026-12-15 — Windows unpack package (main, commits e18e8f6 + this commit)
- **Goal:** Owner-directed final phase — `MLBattles-win64.zip` an end user unpacks on Windows and runs via double-click; MIT license.
- **Why / decisions:**
  - Zip-of-source + `START_WINDOWS.bat` bootstrap over a PyInstaller exe: torch/pygame/twitchio bundling would be multi-GB and fragile around native DLLs and model paths; the bootstrap (find Python ≥3.11 → venv → pip install → seed `.env` → menu) is auditable, small (0.3 MB), and matches the local-first design. The batch file is CRLF-normalized by the builder (cmd.exe label safety).
  - Builder stages `git ls-files` output only (plus LICENSE/START/starter models), so venv/.env/DB can never leak into the zip; `archive/` and `.github/` excluded. Starter models included deliberately (Sprint 0 PPO zip + league gen2 ONNX) so the unpacked copy can battle immediately.
  - LICENSE: MIT (owner choice), `2026 MLBattles contributors`. `pyproject.toml` remains tool-config only (ruff) — flat layout retained; packaging metadata can arrive with a future `src/` migration.
- **Verification:**
  - `python scripts/build_package.py` → `dist/MLBattles-win64.zip` (0.3 MB, 41 entries, sha256 recorded in `dist/`); contents asserted free of venv/.env/DB/__pycache__/archive, starter models + CRLF bat present.
  - Clean-unpack proof (temp dir, removed after): fresh venv from system Python 3.14 → `pip install -r requirements.txt` → **43 passed** (ONNX test now active via included starter model) → starter PPO wins its battle vs heuristic → fighter CLI create/list on a virgin DB → `START_WINDOWS.bat` seeds `.env`, resolves deps, menu choice 4 exits 0.
- **Follow-ups / risks:**
  - First-run installs still need internet + a few GB-free disk for torch wheels; cold-cache timing is machine/network dependent (proof here benefited from the local pip cache, though resolution/install itself was exercised end-to-end).
  - Re-run `docs/PACKAGING.md`'s proof checklist whenever the builder or bootstrap changes.
  - Roadmap + audit + polish + packaging are now all complete; next direction is owner's (new features, public release prep, or live-stream operation).

## 2026-12-15 — All-in-one exe (PyInstaller onedir) (main, commits 6e66099, 21d94cf + this commit)
- **Goal:** Owner request — double-clickable all-in-one app (dashboard/demo/bot, bot optional) with no Python install for end users.
- **Why / decisions:**
  - Form factor chosen with the owner: full **onedir** bundle (exe + `_internal/`) over onefile — onefile would extract multi-GB to temp per launch and torch frequently breaks in that mode; onedir zips to ~0.24 GB. Full dependency set included (torch/SB3/onnxruntime) so dashboard training works frozen via the launcher's hidden `train.py` worker mode.
  - `app_launcher.py` is the PyInstaller entry: same menu as `START_WINDOWS.bat`, modes import normally in-process, dispatch failures (e.g. bot without `.env`) print an error and return to the menu instead of exiting.
  - Frozen data paths: launcher chdirs to the exe folder (DB/.env/models live there, manageable), and the training subprocess cwd is frozen-aware.
- **Verification:**
  - `python scripts/build_exe.py` → `dist-exe/MLBattles/MLBattles.exe` (app folder ~0.69 GB) + `dist/MLBattles-win64-exe.zip` (0.24 GB).
  - Frozen smokes: menu exit rc0; dashboard HTTP 200 from a foreign cwd with DB created next to the exe (not cwd); arena demo opens its window and fights (real display — dummy-SDL hangs inside the frozen bundle, test-only artifact); bot choice without `.env` → friendly `ERROR … returning to menu`, then clean exit.
  - Source tree unaffected: pytest/ruff remain green on the launcher/builder code.
- **Follow-ups / risks:**
  - The exe artifacts are local/dist-folder only (gitignored, multi-hundred-MB) — publish via a GitHub Release asset rather than git.
  - Rebuild after any dependency or entry-point change (`scripts/build_exe.py`, several minutes).
  - Code signing / SmartScreen warnings for an unsigned exe are expected on a foreign Windows machine; document "More info → Run anyway" if distributing beyond the owner.
  - Owner: optionally revoke the pre-rotation access token and enable GitHub secret scanning (F1) — repo settings, not code.
