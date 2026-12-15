# Deployment runbook — unattended / dedicated rig

MLBattles is local-first: everything below runs the *same* processes on a
dedicated machine when you want 24/7 operation. Go unattended only after you
have run the stack locally for a while (chat commands, a few streams) — the
runner's crash recovery handles per-match failures, not host failures.

## Processes

| Process | Command | Notes |
|---|---|---|
| Stream bot + arena | `python bot.py` | Twitch chat + Pygame window (the OBS source) on its thread. The only required process for streaming. |
| API + dashboard | `uvicorn server:app --host 127.0.0.1 --port 8000` | Optional. Dashboard at `/dashboard`, donation webhook, fighter API. Bind localhost only. |
| Training | `python train.py` / `python league.py` | Batch jobs, CPU-only. Don't run heavy training on the same small host while live. |

Config lives in `.env` (copy `.env.example`): `TWITCH_*` credentials and the
optional `DONATION_WEBHOOK_SECRET`. `.env` is gitignored — never commit it,
never copy it into a public artifact.

## Windows (local dedicated/streaming PC)

```powershell
$env:PYTHONIOENCODING = "utf-8"
.\venv\Scripts\python.exe bot.py
```

For auto-start at logon, create a Task Scheduler task ("At logon"):
program `C:\path\to\MLBattles\venv\Scripts\python.exe`, arguments `bot.py`,
start-in directory = repo root. Restart-on-failure/existing-instance settings
are in the task's Settings tab. (Tools like NSSM can run it as a true service
instead; not required.)

## Linux (VPS / dedicated box)

```bash
python3 -m venv venv && venv/bin/pip install -r requirements.txt
cp .env.example .env   # fill in; chmod 600 .env
```

`mlbattles-bot.service`:

```ini
[Unit]
Description=MLBattles Twitch bot + arena
After=network-online.target

[Service]
WorkingDirectory=/opt/MLBattles
EnvironmentFile=/opt/MLBattles/.env
ExecStart=/opt/MLBattles/venv/bin/python bot.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

`mlbattles-api.service`: same, with
`ExecStart=/opt/MLBattles/venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8000`.

Logs: `journalctl -u mlbattles-bot -f`.

## Exposing the donation webhook (and nothing else)

The API has no auth. Keep it bound to localhost and expose **only**
`POST /api/v1/webhooks/donations` through your tunnel (Cloudflare Tunnel /
ngrok) when donations go live, with `DONATION_WEBHOOK_SECRET` set so requests
must carry the `x-webhook-secret` header. Duplicate deliveries are safe
(idempotency on the provider `external_id`). Never tunnel the dashboard/API
writes publicly without adding auth first.

## Data, backups, updates

- State: `project_data.db` (SQLite) + `trained_models/*.zip|*.onnx` + `.env`.
  None are in git. Back up the DB with `sqlite3 project_data.db ".backup backup.db"`
  (safe while running) and copy `trained_models/` + `.env` separately/offsite.
- Updates: `git pull`, `venv/bin/pip install -r requirements.txt`,
  `python -m pytest tests/ -q`, restart the service. Schema changes are
  additive (`CREATE TABLE/INDEX IF NOT EXISTS` in `init_db`), but back up
  before pulling anyway; rollback = checkout the previous commit + restart.
- Health checks: bot log shows `Syndicate Bot is active`; API `GET /` returns
  `{"status": "ONLINE"}`; `pytest` green before every restart.

## Sizing (measured locally)

- Live arena: trivial CPU (60 FPS 2D), fine on 1–2 vCPU.
- Training: SB3 PPO on CPU, ~750 environment fps here — 50k steps ≈ 1 min,
  a 3-generation league ≈ minutes. Give a training host 4+ cores or train
  offline and deploy the `.zip`/`.onnx`.
- ONNX inference models are tiny (gen2 export ≈ 24 KB) and CPU-only — handy
  for fast evaluation batches (`battle.py --p1 onnx:...`).
