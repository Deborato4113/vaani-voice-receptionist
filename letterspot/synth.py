"""Make training clips with Sarvam's Indian voices saying each letter, in English, Hindi and
Bengali style ("R", "आर", "আর"), at a few speeds.

    python -m letterspot.synth --voices 12 --paces 0.9 1.15

Needs SARVAM_API_KEY in .env. Skips clips that already exist, so it can be stopped and rerun.
12 voices x 3 languages x 26 letters x 2 speeds = 1,872 short requests (a few characters each).
"""

from __future__ import annotations

import argparse
import base64
import io
import os
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
import soundfile as sf
from dotenv import load_dotenv

from letterspot.audio import SR, save, trim
from letterspot.labels import LETTERS, TTS_TEXT

ROOT = Path(__file__).resolve().parent / "data" / "tts"
URL = "https://api.sarvam.ai/text-to-speech"
VOICES = ["shubh", "aditya", "ritu", "priya", "neha", "rahul", "pooja", "rohan", "simran", "kavya", "amit",
          "dev", "ishita", "shreya", "ratan", "varun", "manan", "sumit", "roopa", "kabir", "aayan", "ashutosh",
          "advait", "anand", "tanya", "tarun", "sunny", "mani", "gokul", "vijay", "shruti", "suhani", "mohit",
          "kavitha", "rehan", "soham", "rupali"]


def one(client: httpx.Client, key: str, voice: str, lang: str, letter: str, pace: float, out: Path) -> str:
    if out.exists():
        return "skip"
    body = {"text": TTS_TEXT[lang][letter], "language_code": lang, "speaker": voice, "model": "bulbul:v3",
            "pace": pace, "speech_sample_rate": SR}
    for attempt in range(4):
        r = client.post(URL, json=body, headers={"api-subscription-key": key}, timeout=30)
        if r.status_code == 429:
            time.sleep(2 ** attempt)
            continue
        if r.status_code != 200:
            return f"error {r.status_code}: {r.text[:120]}"
        wav = base64.b64decode(r.json()["audios"][0])
        x, sr = sf.read(io.BytesIO(wav), dtype="float32", always_2d=True)
        x = x.mean(axis=1)
        if sr != SR:
            from scipy.signal import resample_poly
            g = np.gcd(sr, SR)
            x = resample_poly(x, SR // g, sr // g).astype("float32")
        save(out, trim(x))
        return "ok"
    return "rate-limited"


def main():
    load_dotenv(override=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--voices", type=int, default=12, help="how many of the 37 voices (picked at random, fixed seed)")
    ap.add_argument("--langs", nargs="+", default=["en-IN", "hi-IN", "bn-IN"])
    ap.add_argument("--paces", nargs="+", type=float, default=[0.9, 1.15])
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise SystemExit("Set SARVAM_API_KEY in .env first.")

    voices = random.Random(7).sample(VOICES, min(args.voices, len(VOICES)))
    jobs = [(v, lang, L, p, ROOT / f"{v}_{lang}" / L / f"pace{p}.wav")
            for v in voices for lang in args.langs for L in LETTERS for p in args.paces]
    print(f"{len(jobs)} clips, voices: {', '.join(voices)}")
    counts: dict[str, int] = {}
    with httpx.Client() as client, ThreadPoolExecutor(args.workers) as pool:
        for i, res in enumerate(pool.map(lambda j: one(client, key, *j), jobs), 1):
            kind = res.split(":")[0]
            counts[kind] = counts.get(kind, 0) + 1
            if res.startswith("error") and counts[kind] <= 3:
                print("  ", res)
            if i % 100 == 0 or i == len(jobs):
                print(f"  {i}/{len(jobs)}  {counts}", flush=True)
    if counts.get("error", 0) > len(jobs) // 2:
        print("Most requests failed: check the key, your Sarvam credits, or the message above.")


if __name__ == "__main__":
    main()
