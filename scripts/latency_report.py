"""Summarise logs/latency.jsonl: response delay per turn and where it went.

    python scripts/latency_report.py                # all calls
    python scripts/latency_report.py --last 50      # last 50 turns
    python scripts/latency_report.py --before "2026-12-17 16:30"   # old numbers
    python scripts/latency_report.py --since  "2026-12-17 16:30"   # after a change

"Response delay" = caller's last word -> agent's first sound, including the
wait to decide the caller had finished.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def pct(values, p):
    if not values:
        return float("nan")
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=ROOT / "logs" / "latency.jsonl")
    ap.add_argument("--last", type=int, default=0)
    ap.add_argument("--target-ms", type=float, default=500)
    ap.add_argument("--since", default="", help='only turns after this time, e.g. "2026-12-17 16:30"')
    ap.add_argument("--before", default="", help="only turns before this time (to see the old numbers)")
    args = ap.parse_args()

    rows = [json.loads(line) for line in Path(args.file).read_text().splitlines() if line.strip()]
    rows = [r for r in rows if r.get("total_secs") is not None and r.get("measured_from") != "client_connected"]
    from datetime import datetime

    if args.since:
        rows = [r for r in rows if r.get("ts", 0) >= datetime.fromisoformat(args.since).timestamp()]
    if args.before:
        rows = [r for r in rows if r.get("ts", 0) < datetime.fromisoformat(args.before).timestamp()]
    if args.last:
        rows = rows[-args.last:]
    if not rows:
        print("No turns logged yet. Talk to the bot first.")
        return

    totals = [r["total_secs"] * 1000 for r in rows]
    stages = defaultdict(list)
    for r in rows:
        per_turn = defaultdict(float)
        for c in r.get("contributions") or []:
            per_turn[c.get("label", c.get("key", "?"))] += c["duration_secs"] * 1000
        for label, ms in per_turn.items():
            stages[label].append(ms)

    under = sum(t <= args.target_ms for t in totals)
    print(f"Turns: {len(totals)}   calls: {len({r.get('call_id') for r in rows})}")
    print(f"Response delay  p50 {pct(totals, 50):.0f} ms   p90 {pct(totals, 90):.0f} ms   "
          f"p95 {pct(totals, 95):.0f} ms   max {max(totals):.0f} ms")
    print(f"Under {args.target_ms:.0f} ms: {under}/{len(totals)} ({100 * under / len(totals):.0f}%)\n")
    print(f"{'stage':32} {'p50 ms':>8} {'p95 ms':>8}  turns")
    for label, vals in sorted(stages.items(), key=lambda kv: -pct(kv[1], 50)):
        print(f"{label[:32]:32} {pct(vals, 50):8.0f} {pct(vals, 95):8.0f}  {len(vals)}")


if __name__ == "__main__":
    main()
