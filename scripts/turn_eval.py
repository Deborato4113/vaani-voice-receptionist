"""Measure the end-of-turn model on your own labelled clips.

Folder layout (16 kHz mono WAV, each clip ends where the caller paused):
    data/turns/complete/*.wav     caller had finished ("kal 5 baje book kar do")
    data/turns/incomplete/*.wav   caller was only pausing ("mujhe ... umm")

    python scripts/turn_eval.py                                   # bundled Smart Turn v3
    python scripts/turn_eval.py --model my-hinglish-turn.onnx     # your fine-tuned model
    python scripts/turn_eval.py --threshold 0.6                   # try another cut-off

Getting clips: set TURN_CLIP_LOG=1 in .env and talk to the bot; every turn
decision is saved in data/turn_clips/. Then sort them with
scripts/label_turns.py, which moves each clip into the right folder above.

What the numbers mean for the caller:
  false cut-off  = model said "finished" while they were pausing -> agent interrupts them
  missed end     = model said "still talking" when they were done -> agent waits up
                   to MAX_SILENCE_SECS before answering
"""

import argparse
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != 16000:
            raise ValueError(f"{path.name}: need 16 kHz mono 16-bit WAV")
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=ROOT / "data" / "turns")
    ap.add_argument("--model", default=None, help="ONNX model path (default: bundled Smart Turn v3)")
    ap.add_argument("--threshold", type=float, default=0.5)
    args = ap.parse_args()

    from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3

    model = LocalSmartTurnAnalyzerV3(smart_turn_model_path=args.model)
    model._log_data = False
    data = Path(args.data)
    rows = []
    for label in ("complete", "incomplete"):
        for f in sorted((data / label).glob("*.wav")):
            prob = model._predict_endpoint(load_wav(f))["probability"]
            rows.append((f.name, label == "complete", prob))
    if not rows:
        print(f"No clips found in {data}/complete or {data}/incomplete.")
        return

    th = args.threshold
    tp = sum(1 for _, y, p in rows if y and p > th)
    fn = sum(1 for _, y, p in rows if y and p <= th)
    fp = sum(1 for _, y, p in rows if not y and p > th)
    tn = sum(1 for _, y, p in rows if not y and p <= th)
    n_inc, n_com = fp + tn, tp + fn

    print(f"Clips: {len(rows)}  (complete {n_com}, incomplete {n_inc})   threshold {th}")
    print(f"Accuracy        {100 * (tp + tn) / len(rows):5.1f}%")
    if n_inc:
        print(f"False cut-offs  {100 * fp / n_inc:5.1f}%  of pauses  -> agent would interrupt")
        print("  (a plain 200 ms silence timer cuts off 100% of these pauses)")
    if n_com:
        print(f"Missed ends     {100 * fn / n_com:5.1f}%  of finished turns -> agent waits for the silence limit")

    print("\nThreshold sweep (pick the trade-off you prefer):")
    print("  thr   false cut-off   missed end")
    for t in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        fp_t = sum(1 for _, y, p in rows if not y and p > t)
        fn_t = sum(1 for _, y, p in rows if y and p <= t)
        print(f"  {t:.1f}   {100 * fp_t / max(n_inc, 1):10.1f}%   {100 * fn_t / max(n_com, 1):9.1f}%")

    wrong = [(n, y, p) for n, y, p in rows if (p > th) != y]
    if wrong:
        print("\nMistakes (listen to these):")
        for n, y, p in wrong[:20]:
            print(f"  {n:40} labelled {'complete' if y else 'incomplete':10} model p={p:.2f}")


if __name__ == "__main__":
    main()
