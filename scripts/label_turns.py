"""Label recorded turn clips by ear: did the caller finish, or were they only pausing?

    python scripts/label_turns.py

1. Talk to the bot with TURN_CLIP_LOG=1 in .env. Clips collect in data/turn_clips/.
   Speak naturally, and on purpose pause mid-sentence sometimes ("kal... umm... shaam ko"),
   so there are plenty of "still talking" examples.
2. Run this. Each clip plays, then press:
       c  complete     - they had finished speaking
       i  incomplete   - they were pausing and had more to say
       r  replay       s  skip (bad or empty clip)
       u  undo last    q  quit (progress is kept)
   Labelled clips move to data/turns/complete/ or data/turns/incomplete/,
   which is what scripts/turn_eval.py and scripts/train_turn_model.py read.

It also tells you how often the current model agreed with you, which is your
"before" number.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIPS = ROOT / "data" / "turn_clips"
TURNS = ROOT / "data" / "turns"
NAME = re.compile(r"_(complete|incomplete)_p([0-9.]+)\.wav$")


def play(path: Path) -> None:
    try:
        if sys.platform == "win32":
            import winsound

            winsound.PlaySound(str(path), winsound.SND_FILENAME)
        elif sys.platform == "darwin":
            subprocess.run(["afplay", str(path)], check=False)
        else:
            subprocess.run(["aplay", "-q", str(path)], check=False)
    except Exception as e:
        print(f"   (couldn't play audio: {e}; open {path} yourself)")


def key() -> str:
    try:
        import msvcrt  # Windows: single key press, no Enter

        return msvcrt.getwch().lower()
    except ImportError:
        return (input().strip()[:1] or " ").lower()


def seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def agreement() -> tuple[int, int]:
    agree = total = 0
    for label in ("complete", "incomplete"):
        for f in (TURNS / label).glob("*.wav"):
            m = NAME.search(f.name)
            if m:
                total += 1
                agree += m.group(1) == label
    return agree, total


def main():
    for d in ("complete", "incomplete", "skipped"):
        (TURNS / d).mkdir(parents=True, exist_ok=True)
    todo = sorted(CLIPS.glob("*.wav")) if CLIPS.exists() else []
    if not todo:
        print(f"No clips in {CLIPS}. Set TURN_CLIP_LOG=1 in .env, talk to the bot, then run this again.")
        return
    print(f"{len(todo)} clips to label. Keys: c complete, i incomplete, r replay, s skip, u undo, q quit\n")

    history: list[tuple[Path, Path]] = []
    i = 0
    while i < len(todo):
        clip = todo[i]
        m = NAME.search(clip.name)
        guess = f"model said {m.group(1)} ({float(m.group(2)):.0%} sure it was complete)" if m else ""
        print(f"[{i + 1}/{len(todo)}] {clip.name}  {seconds(clip):.1f}s  {guess}")
        play(clip)
        while True:
            print("   c / i / r / s / u / q: ", end="", flush=True)
            k = key()
            print(k)
            if k == "r":
                play(clip)
                continue
            if k == "q":
                i = len(todo)
                break
            if k == "u":
                if history:
                    src, dst = history.pop()
                    shutil.move(str(dst), str(src))
                    i -= 1
                    print(f"   undone: {src.name}")
                break
            target = {"c": "complete", "i": "incomplete", "s": "skipped"}.get(k)
            if target:
                dst = TURNS / target / clip.name
                shutil.move(str(clip), str(dst))
                history.append((clip, dst))
                i += 1
                break
            print("   press c, i, r, s, u or q")

    counts = {d: len(list((TURNS / d).glob("*.wav"))) for d in ("complete", "incomplete")}
    agree, total = agreement()
    print(f"\nLabelled so far: {counts['complete']} complete, {counts['incomplete']} incomplete.")
    if total:
        print(f"The current model agreed with you on {agree}/{total} clips ({agree / total:.0%}).")
    if min(counts.values()) < 100:
        print("Aim for at least 150 of each before training.")


if __name__ == "__main__":
    main()
