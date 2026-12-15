"""Local fighter CLI (Sprint 1): create/list/show persisted fighters. No Twitch needed.

Examples (from repo root):
    python scripts/fighters.py create --owner alice --name Viper --chassis STRIKER --aggression 0.6 --evasion 0.2 --defense 0.2
    python scripts/fighters.py list
    python scripts/fighters.py show <fighter_id>
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import argparse

from factory import create_fighter, get_fighter_profile, list_fighters
from progression import fighter_stats, leaderboard


def _summary(stats):
    w = stats["style_weights"]
    return (
        f"{stats['fighter_name']} [{stats['fighter_id']}] owner={stats['owner_id']} "
        f"chassis={stats['chassis_type']} gem={stats['gem_motif']} "
        f"HP={stats['hp']} ATK={stats['attack_power']} DEF={stats['defense']} SPD={stats['speed']} "
        f"weights(agg={w['aggression']:.2f} eva={w['evasion']:.2f} def={w['defense']:.2f}) "
        f"brain={stats['brain']} model={stats['brain_model']} "
        f"W/L={stats['total_wins']}/{stats['total_losses']} ELO={stats['tier_rating']} status={stats['status']}"
    )


def main():
    parser = argparse.ArgumentParser(description="Manage persisted fighters locally.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser("create", help="Create a fighter profile")
    p_create.add_argument("--owner", required=True, help="Owner id (Twitch id or any local id)")
    p_create.add_argument("--name", required=True)
    p_create.add_argument("--chassis", default="STRIKER", help="STRIKER | JUGGERNAUT | SKIRMISHER")
    p_create.add_argument("--gem", default="NEBULA_QUARTZ")
    p_create.add_argument("--aggression", type=float, default=None)
    p_create.add_argument("--evasion", type=float, default=None)
    p_create.add_argument("--defense", type=float, default=None)
    p_create.add_argument("--brain", default="heuristic", choices=["heuristic", "ppo"])
    p_create.add_argument("--brain-model", default=None, help="PPO model path (for --brain ppo)")

    p_list = sub.add_parser("list", help="List fighters")
    p_list.add_argument("--owner", default=None)

    p_show = sub.add_parser("show", help="Show one fighter by id")
    p_show.add_argument("fighter_id")

    p_board = sub.add_parser("leaderboard", help="Top fighters by ELO")
    p_board.add_argument("--limit", type=int, default=5)

    p_stats = sub.add_parser("stats", help="Fighter profile + match-history aggregates")
    p_stats.add_argument("fighter_id")

    args = parser.parse_args()
    try:
        if args.command == "create":
            weights = {
                k: v for k, v in (
                    ("aggression", args.aggression),
                    ("evasion", args.evasion),
                    ("defense", args.defense),
                ) if v is not None
            } or None
            stats = create_fighter(
                args.owner, args.name, chassis_type=args.chassis, gem_motif=args.gem,
                weights=weights, brain=args.brain, brain_model=args.brain_model,
            )
            print("Created:")
            print(" ", _summary(stats))
        elif args.command == "list":
            fighters = list_fighters(args.owner)
            if not fighters:
                print("No fighters found. Create one with: python scripts/fighters.py create --owner <id> --name <name>")
            for stats in fighters:
                print(" ", _summary(stats))
        elif args.command == "show":
            stats = get_fighter_profile(args.fighter_id)
            if stats is None:
                print(f"Fighter not found: {args.fighter_id}")
                return 2
            print(" ", _summary(stats))
        elif args.command == "leaderboard":
            board = leaderboard(args.limit)
            if not board:
                print("No fighters yet. Create one with: python scripts/fighters.py create --owner <id> --name <name>")
            for rank, stats in enumerate(board, 1):
                print(f" {rank}. {_summary(stats)}")
        elif args.command == "stats":
            stats = fighter_stats(args.fighter_id)
            if stats is None:
                print(f"Fighter not found: {args.fighter_id}")
                return 2
            print(" ", _summary(stats))
            print(f"  Matches: played={stats['matches_played']} won={stats['matches_won']} drawn={stats['matches_drawn']}")
    except ValueError as exc:
        print(f"Error: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
