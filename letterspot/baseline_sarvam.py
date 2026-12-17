"""The "before" number: how often Sarvam's speech-to-text gets a spoken letter right, on the
same test clips the model is graded on (clean, and through a simulated phone line).

    python -m letterspot.baseline_sarvam

Results are cached in out/baseline.json, so rerunning costs nothing.
"""

from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path

import httpx
import soundfile as sf
from dotenv import load_dotenv

from letterspot.audio import SR, load, phone_line
from letterspot.data import find_clips, split
from letterspot.labels import letter_from_transcript

OUT = Path(__file__).resolve().parent / "out"
URL = "https://api.sarvam.ai/speech-to-text"


def transcribe(client, key, x, model, lang) -> str:
    buf = io.BytesIO()
    sf.write(buf, x, SR, format="WAV", subtype="PCM_16")
    r = client.post(URL, headers={"api-subscription-key": key},
                    files={"file": ("clip.wav", buf.getvalue(), "audio/wav")},
                    data={"model": model, "language_code": lang}, timeout=60)
    r.raise_for_status()
    return r.json().get("transcript", "")


def main():
    load_dotenv(override=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--test-speakers", nargs="*", default=None)
    ap.add_argument("--data", default=None)
    ap.add_argument("--model", default="saaras:v3", help="the speech-to-text model Vaani uses")
    ap.add_argument("--lang", default="en-IN")
    args = ap.parse_args()
    key = os.environ.get("SARVAM_API_KEY") or exit("Set SARVAM_API_KEY in .env first.")

    _, _, test = split(find_clips(Path(args.data)) if args.data else find_clips(), args.test_speakers)
    if not test:
        raise SystemExit("No test clips: record some people with letterspot.record first.")
    OUT.mkdir(exist_ok=True)
    cache_path = OUT / "baseline.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    with httpx.Client() as client:
        for i, c in enumerate(test, 1):
            for cond in ("clean", "phone"):
                k = f"{cond}|{args.model}|{c.path.as_posix()}"
                if k in cache:
                    continue
                x = load(c.path)
                if cond == "phone":
                    x = phone_line(x)
                text = transcribe(client, key, x, args.model, args.lang)
                cache[k] = {"truth": c.letter, "transcript": text, "guess": letter_from_transcript(text)}
            if i % 20 == 0:
                cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
                print(f"  {i}/{len(test)}", flush=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
    for cond in ("clean", "phone"):
        rows = [v for k, v in cache.items() if k.startswith(f"{cond}|{args.model}|")]
        ok = sum(v["guess"] == v["truth"] for v in rows)
        print(f"Sarvam {args.model}, {cond}: {ok}/{len(rows)} = {ok / max(1, len(rows)):.1%}")
    wrong = [v for k, v in cache.items() if v["guess"] != v["truth"]][:12]
    for v in wrong:
        print(f"  said {v['truth']}, heard {v['transcript']!r}")


if __name__ == "__main__":
    main()
