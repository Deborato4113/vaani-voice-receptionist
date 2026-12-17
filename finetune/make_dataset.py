"""Build the fine-tuning files from simulator runs.

    python -m sim.simulate --n 200 --seed 1 --asr-noise 0.03     # teacher calls (Groq/Gemini); repeat on later days
    python -m finetune.make_dataset results/                      # -> finetune/data/train.jsonl, val.jsonl

Use a different --seed for the final test (python -m finetune.eval_model --seed 999), so the
model is never graded on conversations it trained on.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from finetune.data import build

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="*", default=[str(ROOT / "results")], help="folders (or calls.jsonl files) from sim.simulate")
    ap.add_argument("--out", default=str(ROOT / "finetune" / "data"))
    ap.add_argument("--val-frac", type=float, default=0.1)
    args = ap.parse_args()

    train, val, stats = build([Path(p) for p in args.runs], args.val_frac)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in (("train.jsonl", train), ("val.jsonl", val)):
        with (out / name).open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"Calls read: {stats['calls_read']}, successful calls used: {stats['calls_used']}")
    print(f"Examples: {stats['train']} train, {stats['val']} validation -> {out}")
    if stats["train"] < 500:
        print("That is on the small side. Aim for 1,000+ examples (roughly 150+ successful calls): run the simulator on a few days.")


if __name__ == "__main__":
    main()
