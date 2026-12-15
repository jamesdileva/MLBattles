"""Export a trained PPO model to ONNX for fast CPU inference.

Examples (from repo root):
    python scripts/export_onnx.py trained_models/syndicate_ppo_v1
    python scripts/export_onnx.py --fighter <fighter_id>          # uses the profile's brain_model
    python scripts/export_onnx.py trained_models/league/gen2 --out trained_models/gen2.onnx

Then battle with it:  python battle.py --p1 onnx:trained_models/gen2.onnx --p2 heuristic
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import argparse

from onnx_policy import export_onnx


def main():
    parser = argparse.ArgumentParser(description="Export an SB3 PPO model to ONNX.")
    parser.add_argument("model", nargs="?", help="PPO model path (with or without .zip)")
    parser.add_argument("--fighter", default=None, help="Persisted fighter id; exports its brain_model")
    parser.add_argument("--out", default=None, help="Output .onnx path (default: <model>.onnx)")
    args = parser.parse_args()

    model_path = args.model
    if args.fighter:
        from factory import get_fighter_profile

        profile = get_fighter_profile(args.fighter)
        if profile is None:
            print(f"Fighter not found: {args.fighter}")
            return 2
        model_path = profile.get("brain_model")
        if not model_path:
            print(f"Fighter {args.fighter} has no trained brain_model yet - train it first.")
            return 2
    if not model_path:
        parser.error("give a model path or --fighter <id>")

    out = args.out or (model_path.removesuffix(".zip") + ".onnx")
    model_dir = os.path.dirname(out)
    if model_dir:
        os.makedirs(model_dir, exist_ok=True)
    export_onnx(model_path, out)
    print(f"Exported {model_path} -> {out}")
    print(f"Battle with it: python battle.py --p1 onnx:{out} --p2 heuristic")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
