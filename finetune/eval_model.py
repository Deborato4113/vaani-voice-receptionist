"""Grade a model (the base one, or base + your LoRA adapter) on the simulator.

    python -m finetune.eval_model --base Qwen/Qwen2.5-3B-Instruct --n 60 --seed 999
    python -m finetune.eval_model --base Qwen/Qwen2.5-3B-Instruct --adapter finetune/out/adapter --n 60 --seed 999

The simulated callers are played by Gemini/Groq (needs GEMINI_API_KEY or GROQ_API_KEY), the agent
is the local model. Use the same --seed for both runs so they face identical callers' personas.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from finetune.hf_agent import load_agent
from receptionist.booking import Business
from sim.scenarios import generate
from sim.simulate import ROOT, default_clients, report, run_all


def main():
    load_dotenv(override=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--adapter", default="")
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=999, help="keep this different from the seed used to build training data")
    ap.add_argument("--asr-noise", type=float, default=0.03)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    agent = load_agent(args.base, args.adapter or None)
    _, caller = default_clients()
    label = "tuned" if args.adapter else "base"
    out = Path(args.out) if args.out else ROOT / "results" / f"{datetime.now():%Y%m%d-%H%M%S}-{label}"
    biz = Business.load(ROOT / "business.json")
    results = asyncio.run(run_all(generate(args.n, args.seed), biz, agent, caller, args.asr_noise, 1, args.seed, out))
    report(results, out)


if __name__ == "__main__":
    main()
