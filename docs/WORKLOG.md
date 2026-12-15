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
