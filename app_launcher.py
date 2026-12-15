"""MLBattles all-in-one app launcher (PyInstaller entry point).

Double-clicking MLBattles.exe shows the same menu as START_WINDOWS.bat:
  [1] Fighter Creator dashboard   [2] Arena demo   [3] Twitch bot + arena   [4] Exit

Modes import the normal modules in-process, so the exe behaves exactly like
running server.py / simulate_match.py / bot.py from the unpack package.
A hidden first argument of "train.py" is the dashboard's background-training
worker protocol (server.py spawns `sys.executable train.py ...`): when frozen,
sys.executable is this exe, so it routes to train.main() instead of the menu.
"""

import os
import sys
import threading
import webbrowser
from pathlib import Path


def _frozen_root():
    if getattr(sys, "frozen", False):
        root = Path(sys.executable).resolve().parent
        os.chdir(root)  # DB/.env/models live next to the exe, not in _internal
        return root
    return Path(__file__).resolve().parent


def _train_worker(argv):
    import train

    sys.argv = ["train.py", *argv]
    train.main()
    return 0


def _dashboard():
    import uvicorn

    import server

    url = "http://localhost:8000/dashboard"
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"Dashboard: {url}  (Ctrl+C to return to menu)")
    try:
        uvicorn.run(server.app, host="127.0.0.1", port=8000)
    except KeyboardInterrupt:
        pass


def _demo():
    print("Arena demo starting (close the window to return to the menu)...", flush=True)
    from simulate_match import run_production_arena_loop
    try:
        run_production_arena_loop(demo_mode=True)
    except SystemExit:
        pass  # emulate the window loop's sys.exit() on QUIT


def _bot():
    # Fail fast with a friendly message before importing the bot stack.
    env_path = Path.cwd() / ".env"
    if env_path.exists() and "REPLACE_ME" in env_path.read_text(encoding="utf-8", errors="ignore"):
        print(".env still has REPLACE_ME placeholders - fill in your TWITCH_* values first.")
        return
    from bot import MidnightBot
    from simulate_match import run_production_arena_loop

    bot = MidnightBot()
    arena_thread = threading.Thread(target=run_production_arena_loop, daemon=True)
    arena_thread.start()
    print("Arena window launched; connecting bot to Twitch (Ctrl+C to return to menu)...")
    try:
        bot.run()
    except KeyboardInterrupt:
        pass


def main():
    _frozen_root()
    if len(sys.argv) > 1 and sys.argv[1] == "train.py":
        return _train_worker(sys.argv[2:])

    while True:
        print("\n=== MLBattles ===")
        print("[1] Fighter Creator dashboard (browser)")
        print("[2] Arena demo (no Twitch needed)")
        print("[3] Twitch bot + arena (needs .env filled in)")
        print("[4] Exit")
        try:
            choice = input("Choose [1-4]: ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        try:
            if choice == "1":
                _dashboard()
            elif choice == "2":
                _demo()
            elif choice == "3":
                _bot()
            elif choice == "4":
                return 0
            else:
                print("Please choose 1-4.")
        except KeyboardInterrupt:
            print("\nInterrupted - returning to menu.")
        except Exception as exc:  # a failed mode must not kill the app
            print(f"ERROR: {exc!r} - returning to menu.")


if __name__ == "__main__":
    raise SystemExit(main())
