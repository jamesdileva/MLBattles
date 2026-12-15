# Audit — 2026-12-15 (post-Roadmap, pre-polish/package)

Scope: secrets & git history, dependencies, static lint, security surfaces,
docs drift, fresh-clone reproducibility. No code was changed in the audit;
findings feed the polish round. Evidence commands are listed per section.

## Verdict

The shipped system is coherent and reproducible: fresh clone passes
40 tests (+1 skip for the gitignored ONNX artifact), current tree has zero
hardcoded credentials, SQL is parameterized throughout, and every Roadmap
sprint (0–6.4) is implemented. Findings below are mostly hardening/polish,
not correctness blockers. One conditional-high (API exposure) and one
residual-medium (secrets in pre-rotation history) deserve attention first.

| # | Finding | Severity |
|---|---|---|
| F1 | Leaked credentials remain in git history (pre-Sprint-0 commits) | Medium (residual; was Critical) |
| F2 | API writes + training subprocess are unauthenticated; webhook secret optional | Medium (High if exposed beyond localhost) |
| F3 | 82 known-vulnerable transitive dependency instances (pip-audit) | Medium |
| F4 | Training-job `out` path is caller-controlled (path traversal, local-only impact) | Low–Medium |
| F5 | Hit-by-hit `print()` spam in training/eval paths; several blind `except: pass` guards | Low |
| F6 | Lint backlog: 60 ruff findings (24 auto-fixable), no CI gate | Low |
| F7 | README "current state" section is stale (pre-Sprint-1 snapshot) | Low |
| F8 | Combat step logic duplicated (Gym env vs MatchRunner) — sync risk | Low |
| F9 | No LICENSE / pyproject / lockfile; transitive deps float on fresh installs | Low |
| F10 | SB3 `.zip` model loading is pickle-based (trusted-local-artifacts only) | Info |
| F11 | `arena_env` human-mode QUIT handling quits pygame then keeps drawing | Info |

## Findings

### F1 — Secrets in git history (residual Medium)
- Evidence: `git log --all -S oauth: -- bot.py` → introduced in `214d7e8`;
  3 credential-looking added lines (access token, refresh token, client
  secret) across `bot.py`/`.tio.tokens.json` history. Current tree scan:
  **0 hits**; `.env` untracked + ignored; `.env.example` placeholders only.
- Mitigation already done (Sprint 0): owner reset the client secret in the
  Twitch Dev Console and minted a fresh pair locally; old pair cannot be
  refreshed without the (dead) old secret. Residual risk = any other copies
  made while unrotated (clones, forks, caches) + the theoretical
  access-token-until-expiry window (long passed).
- Polish: owner optionally revokes the old access token via
  `POST id.twitch.tv/oauth2/revoke` for completeness; enable GitHub
  push-protection/secret scanning on the repo. **Do not rewrite public
  history** (breaks clones; credentials are already dead).

### F2 — Unauthenticated API surface (Medium, conditional High)
- `POST /fighters/create`, `PUT …/weights`, and especially
  `POST /fighters/{id}/train` (spawns a training subprocess, up to 500k
  steps, unlimited concurrency) have no auth. Default `uvicorn` binds
  127.0.0.1 and `docs/DEPLOYMENT.md` says localhost-only, which is the
  intended posture for this local tool.
- `DONATION_WEBHOOK_SECRET` is optional: unset = webhook accepts anyone who
  can reach it (bonus is fixed, so impact is free premium/points, not
  arbitrary amounts).
- Polish: optional `API_TOKEN` env guarding non-webhook write endpoints
  (constant-time header check, mirroring the webhook pattern); warn on
  startup when the secret is unset; cap concurrent training jobs (1–2).

### F3 — Dependency vulnerabilities (Medium)
- `pip check`: clean. `pip-audit`: **82 rows / 9 packages** —
  `aiohttp` ×23 (twitchio's HTTP/WS stack, network-facing to Twitch),
  `filelock` ×36 (torch-adjacent, local file locking), `urllib3` ×3,
  `certifi` ×2, `anyio` ×3, `multidict` ×1, `torch` ×1, plus `pip`/
  `setuptools` (build-time only, not shipped runtime).
- All are transitive floating versions (requirements.txt pins direct deps
  only). Polish: upgrade the runtime-relevant ones in-venv
  (`aiohttp`, `urllib3`, `certifi`, `multidict`, `anyio`, `torch`),
  re-run tests, and consider a constraints/lock attempt at package time.
- Caveat: the fresh-clone run reused this venv — a truly clean
  `pip install -r requirements.txt` (torch-sized download) was not timed;
  the Windows package phase should prove it once.

### F4 — Training `out` path traversal (Low–Medium, local-only)
- `POST /fighters/{id}/train` accepts a caller-supplied `out` path passed to
  `train.py … --out <path>`, which writes/overwrites a model zip anywhere
  the server process can write. Same trust boundary as F2.
- Polish: constrain `out` under `trained_models/` (ignore/reject `..` and
  absolute paths outside it).

### F5 — Logging volume & silent guards (Low)
- `EngineFighter` prints on every hit/block/dash: training/eval stdout
  floods (we redirect to files in experiments; naive runs spam the console
  and slow the sim loop). Ruff flags 13× BLE001 + 6× S110 blind-except/pass,
  mostly deliberate guards (`_emit` observers, seed fallbacks, Sprint 3
  crash recovery) — but a settlement-observer bug could pass silently.
- Polish: env-gated hit logs (default quiet in train/league/eval contexts),
  keep guards but log at debug level via `logging` in runner paths.

### F6 — Lint backlog, no CI (Low)
- `ruff check` (defaults, archive/venv excluded): **60 findings** —
  12 import-sort (I001), 4 unused imports (F401: e.g. `server.py`'s
  `get_db_connection`, `match_runner`'s `field`), 13 blind-except (BLE001),
  6 try-except-pass (S110), style/simplication rest. 24 auto-fixable.
- No GitHub Actions yet; the suite is CI-ready (dummy SDL, no
  display/network/secrets). Polish: safe `--fix` pass + a small
  `pyproject.toml` ruff config, then a CI workflow (compile + pytest).

### F7 — Docs drift (Low)
- `README.md` "Current state" table + run section still describe the
  pre-Sprint-1 world: "train.py still trains the old engine" (line 41),
  "heuristic vs heuristic only" (42), "users table only" (43),
  "`!register` is a stub, `!gamble` is a coin flip" (45), legacy-env train
  comment (55), and the Sprint-0-target-layout paragraph (59) reads as
  future work. All other docs (ROADMAP/AGENTS/WORKLOG/DEPLOYMENT) are
  current; AGENTS code-map paths verified present; every CLI `--help`
  matches its documented flags.
- Polish: rewrite the README status/run sections to post-Sprint-6 reality.

### F8 — Duplicated combat stepping (Low)
- Two-phase combat (apply movement → physics → resolve) is implemented in
  both `arena_env.step` and `MatchRunner._step` (plus `boss.py`'s variant).
  Behaviour is currently consistent and test-covered, but a future combat
  change must land in 2–3 places. Polish option: extract a shared
  `step_fighters(p1, p2, a1, a2, sprites)` helper in `fighter.py`.

### F9 — Packaging metadata gaps (Low)
- No `LICENSE` (decide before any public release), no `pyproject.toml`
  (flat-module layout by design until now), no lockfile (see F3).
  The Windows unpack package (next phase) is the natural place to decide
  `pyproject`/license — it does not block local use.

### F10 — Model loading trust boundary (Info)
- SB3 `PPO.load` unpickles `.zip` artifacts. Only ever load models you
  trained/exported yourself (all current paths are operator-supplied —
  chat cannot specify model paths; API train writes under
  `trained_models/` by default subject to F4). ONNX brains avoid pickle
  entirely and are the safer sharing format.

### F11 — arena_env human-render QUIT bug (Info)
- `_render_frame` calls `pygame.quit()` on QUIT then keeps drawing for that
  frame. Dev-only renderer (`enjoy.py`); live window uses `simulate_match`.

## Verified clean / positive

- Current tree: 0 hardcoded credential patterns; `.env` untracked+ignored;
  artifacts (`*.db`, models, `*.pyc`, `venv/`) untracked; `git status` clean.
- SQL: every `execute()` parameterized (grep: no f-string/format SQL).
- No `shell=True`, no `eval`/dynamic exec, no `verify=False`, no wildcard
  CORS. Only subprocess is the training job (argv list, no shell).
- Dashboard JS: user-controlled strings go through `textContent`
  (innerHTML only for static templates).
- Fresh clone → `pytest` **40 passed, 1 skipped** (ONNX artifact absent by
  design) and `scripts/fighters.py` create/list works on a virgin DB.
- `pip check`: no broken requirements. All CLI `--help` outputs match docs.

## Prioritized polish backlog (for the polish round)

1. F2/F4: optional `API_TOKEN` guard for write+train endpoints; constrain
   training `out` under `trained_models/`; cap concurrent jobs; startup
   warning when webhook secret unset.
2. F3: upgrade vulnerable transitives in-venv; re-run full tests; record
   new pins/constraints decision.
3. F7: README status/run refresh (10 minutes, high confusion value).
4. F6: safe ruff fixes + minimal `pyproject.toml` (ruff config) + CI
   workflow (compile + pytest).
5. F5: quiet-hit logging gate for train/eval paths.
6. F8 (optional): shared `step_fighters` extraction if touching combat anyway.
7. F1: owner revokes old access token for completeness; enable GitHub
   secret scanning. F9/F10/F11: package-phase decisions.

## Polish resolution (2026-12-15, commits 90b74fc, 1db3832, 4f8bea1 + docs)

- **F1 (residual, owner action):** credentials already rotated (Sprint 0);
  optional owner revoke of the old access token + GitHub secret-scanning
  settings remain manual repo-owner steps. No history rewrite.
- **F2/F4 (done):** optional `API_TOKEN` (`x-api-token`, constant-time)
  guards fighter create/weights/train endpoints (unset = localhost dev
  mode, backward compatible); startup warning when
  `DONATION_WEBHOOK_SECRET` is unset; training `out` constrained under
  `trained_models/` (422 otherwise); max 2 concurrent training jobs (429);
  dashboard gained an API-token field.
- **F3 (done, runtime):** upgraded aiohttp 3.14.5, urllib3 2.8.1,
  certifi 2026.11.20, multidict 7.2.1, anyio 4.16.0, torch 2.15.0,
  filelock 4.6.1 in the venv. `pip-audit` after: 82 → 13 rows, remaining
  are pip/setuptools (build tooling, not app runtime). `pip check` clean;
  full tests + a 2k-step training smoke green on the new stack.
  Transitive versions still float at install time (requirements.txt pins
  direct deps only) — a lockfile is a package-phase decision (F9).
- **F5 (done):** `MLBATTLES_QUIET_HITS=1` silences hit/block/dash prints
  (training/eval); live arena keeps them by default. Blind-except guards
  intentionally retained (runner crash recovery), now documented in
  `pyproject.toml` rule selection.
- **F6 (done):** `pyproject.toml` ruff config (E4/E7/E9/F/I; legacy E701
  one-liners in `fighter.py` excepted), safe fixes applied,
  `ruff check .` → clean. CI workflow added (Python 3.12: ruff + compile
  smoke + headless pytest).
- **F7 (done):** README current-state/run sections rewritten to
  post-Roadmap reality.
- **F8 (deferred):** shared `step_fighters` extraction not done — combat
  logic is stable and test-covered in both places; revisit only when
  touching combat rules.
- **F9/F10/F11 (package phase):** LICENSE + packaging metadata decided
  during the Windows package build; model-loading trust boundary and the
  `arena_env` human-render QUIT quirk accepted as documented.
