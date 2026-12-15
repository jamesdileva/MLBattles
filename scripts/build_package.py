"""Build the Windows unpack-and-run package: dist/MLBattles-win64.zip

Stages the tracked repo files (via `git ls-files`, so venv/.env/DB/models can
never leak in), plus START_WINDOWS.bat (CRLF-normalized), LICENSE, a generated
PACKAGE_README, and starter trained models when present. Writes the zip and a
.sha256 checksum next to it.

    python scripts/build_package.py [--out-dir dist] [--skip-model]
"""

import argparse
import hashlib
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
STARTER_MODELS = [
    ("trained_models/syndicate_ppo_v1.zip", "trained_models/syndicate_ppo_v1.zip"),
    ("trained_models/league_test/gen2.onnx", "trained_models/league_test/gen2.onnx"),
]
EXCLUDE_PREFIXES = ("archive/", ".github/")
PACKAGE_README = """\
MLBattles - Windows unpack-and-run package
==========================================

1. Extract this zip anywhere (e.g. Desktop). You get one folder: MLBattles
2. Make sure Python 3.11+ is installed (https://www.python.org/downloads/,
   tick "Add python.exe to PATH" during setup).
3. Double-click START_WINDOWS.bat inside the MLBattles folder.
   First run creates a venv and downloads dependencies (PyTorch is big -
   a few minutes on a normal connection). Later runs are fast.
4. Pick from the menu:
   [1] Fighter Creator dashboard - opens your browser at localhost:8000
   [2] Arena demo - watch AI fighters battle, no Twitch needed
   [3] Twitch bot - edit .env first (see below), then chat commands work

Configuration (.env): created automatically from .env.example on first run.
You only need it for the Twitch bot (and donation webhooks): fill in
TWITCH_* values from https://dev.twitch.tv/console. The dashboard and demo
work without it. Never share or commit your .env.

Your fighters, points and match history live in project_data.db in this
folder (created on first run). Delete the whole folder to uninstall.

Included starter model: trained_models/syndicate_ppo_v1.zip (train your own
with: venv\\Scripts\\python.exe train.py --fighter <id>)

License: MIT - see LICENSE. Docs: README.md, docs/DEPLOYMENT.md.
"""


def _tracked_files():
    out = subprocess.run(
        ["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def build(out_dir, include_model=True):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix="mlbattles_pkg_"))
    try:
        root = staging / "MLBattles"
        root.mkdir(parents=True)

        files = _tracked_files()
        for extra in ("LICENSE", "START_WINDOWS.bat", "scripts/build_package.py"):
            if extra not in files and (REPO / extra).exists():
                files.append(extra)

        for rel in files:
            if rel.startswith(EXCLUDE_PREFIXES):
                continue
            src = REPO / rel
            if not src.is_file():
                continue
            dst = root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if rel == "START_WINDOWS.bat":
                # cmd.exe is happiest with CRLF batch files.
                dst.write_bytes(src.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            else:
                shutil.copy2(src, dst)

        if include_model:
            for src_rel, dst_rel in STARTER_MODELS:
                src = REPO / src_rel
                if src.exists():
                    dst = root / dst_rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
                    print(f"included starter model: {src_rel}")

        (root / "PACKAGE_README.txt").write_text(PACKAGE_README, encoding="utf-8")

        zip_path = out_dir / "MLBattles-win64.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    zf.write(path, arcname=str(Path("MLBattles") / path.relative_to(root)))

        digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        (out_dir / "MLBattles-win64.zip.sha256").write_text(f"{digest}  MLBattles-win64.zip\n", encoding="utf-8")
        print(f"Built {zip_path} ({zip_path.stat().st_size / 1e6:.1f} MB)")
        print(f"sha256: {digest}")
        return zip_path
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description="Build dist/MLBattles-win64.zip (Windows unpack-and-run package).")
    parser.add_argument("--out-dir", default="dist")
    parser.add_argument("--skip-model", action="store_true", help="Omit starter trained models")
    args = parser.parse_args()
    build(args.out_dir, include_model=not args.skip_model)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
