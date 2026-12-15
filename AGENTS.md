# AGENTS.md — how to work in this repo

Instructions for any AI agent (and humans acting as one) contributing to MLBattles.
Read `README.md` (what/why) and `docs/ROADMAP.md` (sprints) before writing code.

## What this project is

**MLBattles (Midnight Syndicate) is an ML battle arena that is streamable.
Streaming is optional and enhances it — it is not the core.**

Core loop, single-player, no Twitch/server/display needed:
`create fighter → train (PPO) → battle (window or headless) → results/ELO → adjust style weights → retrain`

Twitch chat (`bot.py`), the FastAPI server (`server.py`), OBS, and donation
webhooks are **adapters / enhancers** over the same core services. They must
never contain game rules, and removing them must never break the core.

## Golden rules (non-negotiable)

1. **Solo/headless first.** Every feature must work via CLI or a headless test
   before it gets a chat command or HTTP endpoint.
2. **One canonical engine.** `fighter.py` (`EngineFighter`) + `arena_env.py`
   (`SyndicateArenaEnv`, 7 actions, 14-dim obs) are canonical.
   `engine.py` / `gym_env.py` / `test_sprint1.py` are legacy (Sprint 0 retires
   them) — do not build on them, do not train on them.
3. **No secrets in code or git.** Credentials come from `.env` / environment
   variables only (see `.env.example`). Never commit `.env`, `.tio.tokens.json`,
   tokens, or client secrets. If you find one committed: stop, tell the user to
   rotate/revoke it, and move it to env — do not just delete the line.
4. **No artifacts in git.** Never commit `venv/`, `*.db`, `trained_models/*.zip`,
   `__pycache__/`, `*.pyc`, logs, or checkpoints. `.gitignore` enforces this;
   if something is already tracked, `git rm --cached` it.
5. **No big-bang rewrites.** Move/refactor one module per commit, keep imports
   working (`python -m py_compile <touched files>` green), follow the
   incremental layout in `docs/ROADMAP.md` §3.
6. **ASCII-safe logging on hot paths.** Emoji `print()`s crash headless runs on
   Windows cp1252 consoles (`fighter.py` hit/block/dash prints) and spam training
   logs. Prefer `logging` without emoji in library code; UI/chat text may use
   emoji. (Sprint 0 stripped emoji from `print()` paths in canonical modules;
   keep new log/print lines ASCII.)

## Code map (current, flat prototype → target package)

| File | Role | Sprint target |
|---|---|---|
| `fighter.py` | `EngineFighter`: physics, combat, heuristic brain — **canonical** | `arena/fighter.py` (+ extract heuristic) |
| `arena_env.py` | `SyndicateArenaEnv` Gymnasium env — **canonical** | `arena/arena_env.py` |
| `archive/legacy-engine/` (`engine.py`, `gym_env.py`, `test_sprint1.py`) | Legacy Sprint-1 engine (12-dim obs, no HP) — retired, unmaintained | stays archived |
| `train.py`, `enjoy.py` | PPO train/eval on `arena_env` (`--timesteps/--out`, `--headless`) | `training/` (Sprint 1+) |
| `database.py` | SQLite connection + `users`/`fighters`/`matches`/`wagers`/`ledger_transactions` tables | `services/database.py` |
| `factory.py` | Persisted profiles (`create_fighter`/`get_fighter_profile`/`list_fighters`) + points/premium modifiers; ephemeral `spawn_fighter_profile` for the Twitch queue | `services/factory.py` |
| `progression.py` | **Single writer** for points/ELO/W-L: ledger credits, match lifecycle, wager escrow/payout/refund, daily grant, leaderboard/stats | `services/progression.py` |
| `chaos_director.py` | Mid-match interventions (`!heal`/`!zap`/`!laser`): ledger-charged queue applied by the runner per LIVE frame, refunds on match end | `services/chaos_director.py` |
| `boss.py` | Boss Fight mode: stat scaling, multi-fighter `BossFightRunner` (boss vs ≤6 drop-in grunts), shared `BOSS_MANAGER` for chat thread + live loop | `services/boss.py` |
| `match_runner.py` | `MatchRunner` state machine (STANDBY→BETTING→LIVE→KO→RESULT, callbacks, crash recovery) + `run_match()` → `MatchResult`; also owns brain helpers (`brain_from_spec`/`choose_action`, P2 mirroring) | `services/match_runner.py` |
| `battle.py` | Headless battle CLI (`heuristic\|ppo:<path>\|onnx:<path>\|fighter:<id>`, aggregate table) | `scripts/` or training tooling |
| `league.py` | Self-play league training: generational frozen-snapshot opponents + per-gen evaluation | `training/` |
| `onnx_policy.py` + `scripts/export_onnx.py` | ONNX export (SB3 policy → argmax+probs) and onnxruntime brain (`predict` interface) | `training/` / scripts |
| `scripts/fighters.py` | Local fighter CLI: create/list/show | stays in `scripts/` |
| `queue_manager.py` | Lobby `arena_queue` (closest-ELO pairing, FIFO tiebreak; persisted fighter if owned) | `services/queue_manager.py` |
| `simulate_match.py` | Live window loop on `MatchRunner`: queue pull, betting window, settlement callback, `--speedup`/`--demo`/`--debug-hitboxes`; HUD/effects/backdrop renderer (Sprint 4); boss-mode precedence + renderer (Sprint 6.2); must run off the asyncio thread | `adapters/` renderer |
| `bot.py` | Twitch adapter (twitchio v3), launches arena on a thread; thin command wrappers over factory/progression/queue | `adapters/twitch_bot.py` |
| `server.py` | FastAPI: register + fighter create/list/detail/weights + leaderboard + training jobs + hardened donation webhook (secret header + idempotency); serves `templates/dashboard.html` (Fighter Creator UI) | `adapters/api_server.py` |
| `templates/dashboard.html` | Single-file Fighter Creator dashboard (create/weights/train UI, no external assets) | `adapters/` web assets |
| `scripts/simulate_donation.py` | Manual webhook tester | stays in `scripts/` |
| `scripts/build_package.py` + `START_WINDOWS.bat` | Windows unpack-and-run zip builder + double-click bootstrap (venv/deps/.env/menu) | packaging (see `docs/PACKAGING.md`) |
| `app_launcher.py` + `scripts/build_exe.py` | All-in-one PyInstaller app (`MLBattles.exe` menu: dashboard/demo/bot) + onedir builder/zip | packaging (see `docs/PACKAGING.md`) |
| `scripts/get_twitch_token.py` | Local OAuth helper: auth-code flow → fresh token pair in `.env` | stays in `scripts/` |
| `archive/bootlegpokemon/` | Unrelated finished mini-game + its save — **do not touch** | stays archived |

## Sprint workflow (every sprint, no exceptions)

`git log` records **what** changed. `docs/WORKLOG.md` records **why**.
Both are required; neither substitutes for the other.

1. **Plan** — Pick the sprint from `docs/ROADMAP.md`. State its goal and exit
   criteria (from the roadmap) in one line to the user before coding.
2. **Scope** — List the exact tasks in/out of scope. Out-of-scope items become
   roadmap backlog, not drive-by edits. If scope grows, stop and re-plan.
3. **Branch** — default: `git checkout -b sprint-N-<slug>` from up-to-date `main`;
   one sprint = one branch = one eventual merge/push. (Owner may direct small
   solo sprints straight onto `main` instead — Sprint 0 was done this way —
   in which case keep each commit independently compiling/green.)
4. **Implement** — Small commits per task (see commit rules below). Keep
   `python -m py_compile` green at every commit. Update `docs/ROADMAP.md`
   checklists in the same commit series.
5. **Test** — Before committing:
   - `python -m py_compile` on all touched files.
   - Headless smoke (no display): `$env:SDL_VIDEODRIVER="dummy"; $env:PYTHONIOENCODING="utf-8"` then run the arena env / CLI for at least one terminated episode.
   - New behaviour gets a test in `tests/` (pytest) — Sprint 0 bootstraps
     `tests/`; manual Pygame clicking does not count as a test.
   - Record the exact commands + outcomes in the worklog entry.
6. **Worklog** — Add ONE entry to `docs/WORKLOG.md` (template below) in the
   sprint's final commit. Decisions and rejected alternatives belong here,
   not in commit messages or code comments.
7. **Commit** — Stage only intended files (`git status` + `git diff` first).
   Never commit secrets/artifacts (Golden rule 3–4). Message style below.
8. **Push** — Push the sprint branch, open/merge per repo convention, keep
   `main` green. Do not force-push or amend pushed commits. If a hook rejects
   a commit, fix and make a new commit — never amend the failed one.

### Commit message style

```
Sprint N: <imperative summary of what>

- bullet: what changed (file-level, terse)
- bullet: any behaviour change a reader must know
```

Examples from history: `Sprint 1 complete, custom python environment...` —
keep the `Sprint N:` prefix, drop the essay.

### WORKLOG entry template

```markdown
## YYYY-MM-DD — Sprint N: <title> (<branch>, commits <short-shas>)
- **Goal:** one line (link roadmap exit criteria)
- **Why / decisions:** the reasoning, trade-offs, alternatives rejected
- **Verification:** exact commands run + result
- **Follow-ups / risks:** deferred items, known bugs found
```

Keep entries factual and short. If a decision is later reversed, add a new
entry — never rewrite history in the worklog.

## Environment & commands (Windows / PowerShell)

```powershell
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt        # direct deps only, UTF-8

# Headless smoke (no window, UTF-8 logs — see Golden rule 6)
$env:SDL_VIDEODRIVER="dummy"; $env:PYTHONIOENCODING="utf-8"
.\venv\Scripts\python.exe -c "from arena_env import SyndicateArenaEnv; e=SyndicateArenaEnv(render_mode='headless'); e.reset(seed=0); print(e.action_space, e.observation_space)"

python simulate_match.py               # arena window (prototype, heuristic brains)
python simulate_match.py --p1 ppo:trained_models/syndicate_ppo_v1 --p2 heuristic
python simulate_match.py --demo --speedup 4   # attract mode + fast-forward
python battle.py --p1 fighter:<id> --p2 fighter:<id> --matches 10 --seed 0   # headless, structured results
python scripts/fighters.py create --owner alice --name Viper --chassis STRIKER  # local persisted fighter
python scripts/fighters.py leaderboard --limit 5                              # ELO board (Sprint 2 services)
python train.py                        # PPO on arena_env (50k steps default, ~1 min)
python train.py --fighter <id> --timesteps 20000 --out trained_models/x        # train a persisted profile (weights matter)
python league.py --init-model trained_models/syndicate_ppo_v1 --generations 2 # self-play league
python scripts/export_onnx.py trained_models/league/gen2                       # ONNX export for fast inference
python enjoy.py --headless --episodes 1
python -m pytest tests/ -q             # headless smoke tests
uvicorn server:app --reload            # optional API, localhost:8000
```

Config: copy `.env.example` → `.env` and fill `TWITCH_*` values locally.
`.env` is gitignored; `.env.example` (placeholders only) is committed.

## Definition of done (per task and per sprint)

- [ ] Works headless/solo, then adapter (chat/API) second
- [ ] Compiles; headless smoke/test passes and is recorded in WORKLOG
- [ ] No secrets or artifacts added to git
- [ ] `docs/ROADMAP.md` checklist updated; WORKLOG entry written (sprint end)
- [ ] Committed on the sprint branch with `Sprint N:` message; pushed

## Not yet in place (do not assume — Sprint 0/1 will add)

- `pyproject.toml` / packaged `src/mlbattles/` layout (flat files until then)
- CI (GitHub Actions) — add once desired (headless `pytest` + compile smoke are CI-ready: dummy SDL, no display/network/secrets needed)
- `LICENSE` — decide before any public release/open-source push
