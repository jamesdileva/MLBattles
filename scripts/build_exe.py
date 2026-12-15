"""Build the all-in-one Windows app: dist-exe/MLBattles/MLBattles.exe (PyInstaller onedir).

The exe bundles Python + every dependency (torch/SB3/ONNX included), so end
users need no Python install at all: unpack the folder (or the zip this script
also produces), double-click MLBattles.exe, pick dashboard / arena demo / bot.

    python scripts/build_exe.py [--skip-zip]

First build takes several minutes (torch is big). Requires: pip install pyinstaller
"""

import argparse
import os
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def build(dist_dir, work_dir, make_zip=True):
    sep = os.pathsep  # ';' on Windows
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onedir", "--console",
        "--name", "MLBattles",
        "--distpath", str(dist_dir),
        "--workpath", str(work_dir),
        "--specpath", str(work_dir),
        "--add-data", f"{REPO / 'templates'}{sep}templates",
        "--add-data", f"{REPO / 'LICENSE'}{sep}.",
        "--collect-all", "pygame",
        "--collect-all", "gymnasium",
        "--collect-all", "onnxruntime",
        "--collect-all", "torch",
        "--collect-submodules", "twitchio",
        "--collect-submodules", "stable_baselines3",
        "--hidden-import", "train",
        "--hidden-import", "league",
        "--hidden-import", "uvicorn.logging",
        "--hidden-import", "uvicorn.protocols.http.h11_impl",
        "--hidden-import", "uvicorn.protocols.websockets.websockets_impl",
        "--hidden-import", "uvicorn.lifespan.on",
        str(REPO / "app_launcher.py"),
    ]
    print("Running PyInstaller:", " ".join(cmd[2:6]), "...")
    subprocess.run(cmd, cwd=REPO, check=True)

    exe = Path(dist_dir) / "MLBattles" / "MLBattles.exe"
    if not exe.exists():
        raise SystemExit(f"PyInstaller finished but {exe} is missing")
    total = sum(p.stat().st_size for p in exe.parent.rglob("*") if p.is_file())
    print(f"Built {exe} (app folder ~{total / 1e9:.2f} GB)")

    if make_zip:
        dist_out = REPO / "dist"
        dist_out.mkdir(parents=True, exist_ok=True)
        zip_path = dist_out / "MLBattles-win64-exe.zip"
        print(f"Zipping -> {zip_path} (this takes a few minutes)...")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(exe.parent.rglob("*")):
                if path.is_file():
                    zf.write(path, arcname=str(Path("MLBattles") / path.relative_to(exe.parent)))
        print(f"Built {zip_path} ({zip_path.stat().st_size / 1e9:.2f} GB)")
    return exe


def main():
    parser = argparse.ArgumentParser(description="Build the PyInstaller onedir app (dist-exe/MLBattles).")
    parser.add_argument("--dist-dir", default="dist-exe")
    parser.add_argument("--work-dir", default="build-exe")
    parser.add_argument("--skip-zip", action="store_true", help="Skip creating dist/MLBattles-win64-exe.zip")
    args = parser.parse_args()
    build(args.dist_dir, args.work_dir, make_zip=not args.skip_zip)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
