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

## All-in-one exe (PyInstaller onedir)

```powershell
python scripts/build_exe.py
# -> dist-exe/MLBattles/MLBattles.exe  (app folder ~0.69 GB)
# -> dist/MLBattles-win64-exe.zip      (~0.24 GB, for distribution)
```

No Python install needed on the end user's machine: the onedir bundle
contains the interpreter and every dependency (torch/SB3/ONNX included).
Unpack, double-click `MLBattles.exe`, and the same menu as
`START_WINDOWS.bat` appears (dashboard / arena demo / bot / exit).
Data (`.env`, `project_data.db`, `trained_models/`) lives **next to the exe**
— keep the folder somewhere writable (Desktop/Documents, not Program Files).
Dashboard background training works frozen too: the launcher routes the
training subprocess (`sys.executable train.py …`) to `train.main()`.

Verified on the built exe: menu exit; dashboard served over HTTP with the DB
created next to the exe (not the launch cwd); arena demo window opens and
fights (real display — the dummy-SDL driver hangs inside the frozen bundle,
a test-environment artifact only); bot choice without `.env` prints a
friendly error and returns to the menu instead of crashing.

A single-file (onefile) exe was rejected: multi-GB temp extraction on every
launch and torch gets fragile in that mode. Onedir + zip is the reliable
"all-in-one app" shape; if end-user Python installation ever proves to be
the barrier, this is the artifact to ship instead of the source zip.
