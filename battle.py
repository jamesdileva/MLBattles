"""Headless battle CLI (Sprint 1 core loop): no Twitch, no window, no server.

Examples:
    python battle.py --p1 heuristic --p2 ppo:trained_models/syndicate_ppo_v1
    python battle.py --p1 fighter:<fighter_id> --p2 fighter:<fighter_id> --matches 10 --seed 0

Specs: heuristic | ppo:<model-path> | fighter:<fighter_id> (persisted profile;
its brain/model and style weights come from the profile).
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")  # EngineFighter creates surfaces; no window needed

import argparse
import collections

from factory import baseline_stats, get_fighter_profile
from match_runner import run_match
from progression import record_completed_match
from simulate_match import brain_for_profile, brain_from_spec


def resolve_spec(spec):
    """Return (stats, brain, label, fighter_id|None) for a battle spec string."""
    if spec.startswith("fighter:"):
        fighter_id = spec[len("fighter:"):]
        stats = get_fighter_profile(fighter_id)
        if stats is None:
            raise SystemExit(f"Fighter not found: {fighter_id} (see: python scripts/fighters.py list)")
        return stats, brain_for_profile(stats), stats["fighter_name"], fighter_id
    if spec.startswith("ppo:"):
        path = spec[len("ppo:"):]
        stats = baseline_stats(name=f"PPO:{os.path.basename(path)}")
        return stats, brain_from_spec(spec), stats["fighter_name"], None
    if spec.startswith("onnx:"):
        path = spec[len("onnx:"):]
        stats = baseline_stats(name=f"ONNX:{os.path.basename(path)}")
        return stats, brain_from_spec(spec), stats["fighter_name"], None
    if spec == "heuristic":
        stats = baseline_stats(name="Heuristic")
        return stats, {"kind": "heuristic"}, stats["fighter_name"], None
    raise SystemExit(f"Unknown battle spec {spec!r} (use heuristic | ppo:<path> | fighter:<id>)")


def main():
    parser = argparse.ArgumentParser(description="Run headless arena matches and report structured results.")
    parser.add_argument("--p1", default="heuristic")
    parser.add_argument("--p2", default="heuristic")
    parser.add_argument("--matches", type=int, default=1)
    parser.add_argument("--max-frames", type=int, default=2000, help="Frame limit per match; hitting it is a draw")
    parser.add_argument("--seed", type=int, default=None, help="Base seed (match i uses seed+i)")
    args = parser.parse_args()

    p1_stats, brain1, _label1, p1_id = resolve_spec(args.p1)
    p2_stats, brain2, _label2, p2_id = resolve_spec(args.p2)
    if brain2.get("kind") == "ppo":
        brain2 = {**brain2, "mirror": True}  # P2 model sees canonical P1 orientation

    # Per-label aggregate: wins / losses / draws / damage inflicted.
    table = collections.defaultdict(lambda: {"wins": 0, "losses": 0, "draws": 0, "damage": 0})

    for i in range(args.matches):
        seed = None if args.seed is None else args.seed + i
        result = run_match(p1_stats, p2_stats, brain1=brain1, brain2=brain2,
                           max_frames=args.max_frames, seed=seed)
        table[result.p1_label]["damage"] += result.damage_by_p1
        table[result.p2_label]["damage"] += result.damage_by_p2
        if result.winner_index == 0:
            table[result.p1_label]["wins"] += 1
            table[result.p2_label]["losses"] += 1
            outcome = f"WINNER {result.winner_label}"
        elif result.winner_index == 1:
            table[result.p2_label]["wins"] += 1
            table[result.p1_label]["losses"] += 1
            outcome = f"WINNER {result.winner_label}"
        else:
            table[result.p1_label]["draws"] += 1
            table[result.p2_label]["draws"] += 1
            outcome = "DRAW (timeout)" if result.timeout else "DRAW (double KO)"
        print(
            f"Match {i + 1}/{args.matches}: {outcome} | frames={result.frames} "
            f"({result.duration_s:.1f}s) | damage P1={result.damage_by_p1} P2={result.damage_by_p2} "
            f"| HP {result.p1_hp}/{result.p2_hp}"
        )

        # Persist match history + W/L + ELO for DB-backed fighters (Sprint 2).
        winner_id = p1_id if result.winner_index == 0 else p2_id if result.winner_index == 1 else None
        if p1_id or p2_id:
            record_completed_match(
                p1_id, p2_id, winner_id=winner_id,
                damage_a=result.damage_by_p1, damage_b=result.damage_by_p2, frames=result.frames,
            )

    print("\nResults:")
    for label, agg in sorted(table.items(), key=lambda kv: (-kv[1]["wins"], kv[0])):
        print(f"  {label:<32} W={agg['wins']} L={agg['losses']} D={agg['draws']} damage={agg['damage']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
