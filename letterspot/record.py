"""Record yourself (or a friend) saying letters, to train and to test on real voices.

    pip install sounddevice
    python -m letterspot.record --speaker akash --rounds 3

Shows a letter, you press Enter, say it once, and it saves the clip. 3 rounds = 78 clips, about
8 minutes. Say each letter the way you would on a phone call. Mix in "D for Dog" style
sometimes if you like: the model learns the letter part.
"""

from __future__ import annotations

import argparse
import random
import time
from pathlib import Path

import numpy as np

from letterspot.audio import SR, save, trim
from letterspot.labels import LETTERS

ROOT = Path(__file__).resolve().parent / "data" / "human"


def main():
    import sounddevice as sd

    ap = argparse.ArgumentParser()
    ap.add_argument("--speaker", required=True, help="a short name, e.g. akash; one folder per person")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--secs", type=float, default=1.6)
    args = ap.parse_args()

    order = [L for _ in range(args.rounds) for L in random.sample(LETTERS, len(LETTERS))]
    print(f"{len(order)} letters. Press Enter, then say the letter. Type r + Enter to redo the last one, q to stop.\n")
    last = None
    i = 0
    while i < len(order):
        L = order[i]
        cmd = input(f"[{i + 1}/{len(order)}]  Say:  {L}    (Enter) ").strip().lower()
        if cmd == "q":
            break
        if cmd == "r" and last:
            last.unlink(missing_ok=True)
            i -= 1
            print("  removed, say it again")
            continue
        audio = sd.rec(int(args.secs * SR), samplerate=SR, channels=1, dtype="float32")
        sd.wait()
        x = trim(audio[:, 0])
        if np.abs(x).max() < 0.01:
            print("  didn't hear anything, try again")
            continue
        last = ROOT / args.speaker / L / f"{int(time.time() * 1000)}.wav"
        save(last, x)
        i += 1
    print(f"\nSaved to {ROOT / args.speaker}")


if __name__ == "__main__":
    main()
