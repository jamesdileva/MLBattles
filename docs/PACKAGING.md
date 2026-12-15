# Packaging — Windows unpack-and-run

## Build

```powershell
python scripts/build_package.py
# -> dist/MLBattles-win64.zip (+ .sha256)
```

The builder stages only `git ls-files` output (plus `LICENSE`,
`START_WINDOWS.bat`, and starter models when present), so `venv/`, `.env`,
`project_data.db`, and stray artifacts can never leak into the zip.
`archive/` (legacy engine, unrelated mini-game) and `.github/` are excluded.
`START_WINDOWS.bat` is CRLF-normalized in the package (cmd.exe label safety).

## Contents

- All tracked source/docs + `LICENSE` (MIT)
- `START_WINDOWS.bat` — double-click bootstrap: finds Python 3.11+,
  creates `venv\`, installs `requirements.txt`, seeds `.env` from
  `.env.example`, then a menu: [1] dashboard (+ opens browser),
  [2] arena demo, [3] Twitch bot, [4] exit
- `PACKAGE_README.txt` — end-user instructions (extract, Python install,
  first-run download expectations, `.env` only needed for the bot)
- Starter models when present locally: `trained_models/syndicate_ppo_v1.zip`,
  `trained_models/league_test/gen2.onnx` (gitignored in the repo; included
  in the package only, via `--skip-model` to omit)

## Verified (clean-unpack proof, 2026-12-15)

Built, listed contents (no venv/.env/db/secrets), unpacked to a temp dir,
created a **fresh venv** from the system Python, installed
`requirements.txt`, then from the unpacked copy: full `pytest` suite,
`battle.py` with the included starter model, fighter CLI create/list on a
virgin DB, and `START_WINDOWS.bat` menu exit — all green. (Re-run this proof
whenever the package builder or `START_WINDOWS.bat` changes; the fresh
install downloads PyTorch-sized wheels on a cold pip cache.)

## Not (yet) a PyInstaller exe

An `.exe` bundle of torch+pygame+twitchio would be multiple GB and fragile
(native DLLs, model paths); the zip + venv bootstrap is smaller, auditable,
and matches the local-first design. Revisit only if end-user Python
installation proves to be a real barrier.
