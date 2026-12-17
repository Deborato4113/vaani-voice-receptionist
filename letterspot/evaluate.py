"""Grade the trained model on the test people, clean and through a phone line, and compare
with Sarvam's speech-to-text if baseline_sarvam has been run.

    python -m letterspot.evaluate
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from letterspot.audio import load, phone_line
from letterspot.data import find_clips, split
from letterspot.predict import LetterSpotter

OUT = Path(__file__).resolve().parent / "out"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test-speakers", nargs="*", default=None)
    ap.add_argument("--data", default=None)
    args = ap.parse_args()
    _, _, test = split(find_clips(Path(args.data)) if args.data else find_clips(), args.test_speakers)
    if not test:
        raise SystemExit("No test clips: record some people with letterspot.record first.")
    spotter = LetterSpotter()
    base_path = OUT / "baseline.json"
    base = json.loads(base_path.read_text()) if base_path.exists() else {}

    def sarvam_guess(cond: str, c) -> tuple[bool, str | None]:
        """(was this clip sent to Sarvam, the letter Sarvam's transcript reads as)"""
        for k, v in base.items():
            if k.startswith(f"{cond}|") and k.endswith("|" + c.path.as_posix()):
                return True, v["guess"]
        return False, None

    report = {}
    for cond in ("clean", "phone"):
        right = top2 = 0
        confusions: Counter = Counter()
        per_letter: dict[str, list[int]] = {}
        fused = fused_n = sarvam_ok = 0
        for c in test:
            x = load(c.path)
            if cond == "phone":
                x = phone_line(x)
            ranked = spotter.scores(x)
            guess = ranked[0][0]
            right += guess == c.letter
            top2 += c.letter in (ranked[0][0], ranked[1][0])
            per_letter.setdefault(c.letter, [0, 0])
            per_letter[c.letter][0] += guess == c.letter
            per_letter[c.letter][1] += 1
            if guess != c.letter:
                confusions[f"{c.letter}->{guess}"] += 1
            # Together: trust Sarvam when it heard a letter, LetterSpot when it heard something else
            # ("Mm-hmm", "Hello", "Yes"), which is most of Sarvam's mistakes.
            sent, sg = sarvam_guess(cond, c)
            if sent:
                fused_n += 1
                sarvam_ok += sg == c.letter
                fused += (sg if sg else guess) == c.letter
        n = len(test)
        report[cond] = {"accuracy": right / n, "top2": top2 / n, "clips": n,
                        "confusions": confusions.most_common(10),
                        "worst_letters": sorted(((L, a / t) for L, (a, t) in per_letter.items()), key=lambda z: z[1])[:6]}
        print(f"\nLetterSpot, {cond}: {right}/{n} = {right / n:.1%}   (right letter in top 2: {top2 / n:.1%})")
        print("  most confused:", ", ".join(f"{k} x{v}" for k, v in confusions.most_common(6)) or "none")
        if fused_n:
            report[cond]["sarvam"] = sarvam_ok / fused_n
            report[cond]["together"] = fused / fused_n
            print(f"  Sarvam alone {sarvam_ok}/{fused_n} = {sarvam_ok / fused_n:.1%}   "
                  f"Sarvam + LetterSpot {fused}/{fused_n} = {fused / fused_n:.1%}")

    if not base:
        print("\nRun letterspot.baseline_sarvam to compare with Sarvam and score the two together.")
    (OUT / "eval_report.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
