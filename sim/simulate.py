"""Call simulator: an LLM plays the caller, your agent answers, the calendar is checked.

    python -m sim.simulate --n 60                       # 60 generated callers
    python -m sim.simulate --n 300 --concurrency 4      # bigger run (needs higher rate limits)
    python -m sim.simulate --n 40 --asr-noise 0.05      # simulate speech-recognition mistakes
    python -m sim.simulate --only phone_fix,taken       # some categories only

The agent uses the same prompt, tools and booking engine as the voice bot, so
this measures task completion. It does not measure audio problems like
turn-taking; use the voice bot's logs for those.

Models: the agent uses LLM_MODELS (Groq, then Gemini if GEMINI_API_KEY is set).
The simulated caller starts on Gemini so Groq's quota goes to the agent. Override with
AGENT_MODELS / CALLER_MODELS ("gemini:gemini-3.8-flash,openai/gpt-oss-20b"), or point a
side at any single OpenAI-compatible endpoint (e.g. a local Ollama):
    AGENT_BASE_URL / AGENT_API_KEY / AGENT_MODELS
    CALLER_BASE_URL / CALLER_API_KEY / CALLER_MODELS
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Callable

from dotenv import load_dotenv

from receptionist.booking import Business, BookingEngine
from receptionist.calendars import Booking, LocalCalendar, make_booking_id
from receptionist.prompt import build_system_prompt
from receptionist.tools import call_tool, openai_tools

from .scenarios import SIM_NOW, Scenario, generate

ROOT = Path(__file__).resolve().parents[1]
MAX_CALLER_TURNS = 18
MAX_TOOL_ROUNDS = 6
GREETING = "Namaste! Sunrise Dental Clinic, main Priya bol rahi hoon. Bataiye, kaise madad karun?"

# chat(messages, tools) -> assistant message dict (role, content, tool_calls)
ChatFn = Callable[[list[dict], list[dict] | None], Awaitable[dict]]


# ---------- LLM clients ----------

def openai_chat(routes, keys: dict[str, str], temperature: float, extra: dict | None = None,
                max_tokens: int | None = None, base_urls: dict[str, str] | None = None) -> ChatFn:
    """Chat client that, like the voice bot, moves to the next model or provider when one is limited."""
    from openai import (APIConnectionError, AsyncOpenAI, AuthenticationError, BadRequestError,
                        InternalServerError, NotFoundError, PermissionDeniedError, RateLimitError)

    from receptionist.llm_rotation import (PROVIDERS, adapt_params, is_bad_tool_call, is_signature_error,
                                           retry_after_secs, with_signatures)

    urls = {name: p.base_url for name, p in PROVIDERS.items()} | (base_urls or {})
    clients: dict[str, AsyncOpenAI] = {}
    cooldown: dict[str, float] = {}
    signed = {"on": False}

    def client(provider):
        if provider not in clients:
            clients[provider] = AsyncOpenAI(base_url=urls[provider], api_key=keys.get(provider) or "missing",
                                            max_retries=0)
        return clients[provider]

    def cool(route, secs):
        cooldown[route.key] = time.monotonic() + secs

    async def chat(messages, tools=None):
        bad: set[str] = set()
        for _ in range(40):
            now = time.monotonic()
            live = [r for r in routes if r.key not in bad]
            if not live:
                break
            free = [r for r in live if cooldown.get(r.key, 0) <= now]
            if not free:
                if all(cooldown[r.key] - now > DAILY_LIMIT_SECS for r in live):
                    soonest = min(cooldown[r.key] for r in live) - now
                    raise DailyLimitReached(f"every model is out of quota; the first frees up in {soonest / 60:.0f} min")
                await asyncio.sleep(max(0.1, min(cooldown[r.key] for r in live) - now + 0.1))
                continue
            route = free[0]
            kwargs = dict(model=route.model, messages=messages, temperature=temperature, **(extra or {}))
            if max_tokens:
                kwargs["max_tokens"] = max_tokens
            if tools:
                kwargs["tools"] = tools
            kwargs = adapt_params(route.provider, kwargs)
            if route.provider == "gemini" and signed["on"]:
                kwargs["messages"] = with_signatures(messages)
            try:
                r = await client(route.provider).chat.completions.create(**kwargs)
            except RateLimitError as e:
                wait = retry_after_secs(e)
                cool(route, wait)  # skip this model; others may still have quota
                if wait > DAILY_LIMIT_SECS:
                    print(f"  ({route} is out of quota for {wait / 60:.0f} min; using the other models)", flush=True)
                continue
            except BadRequestError as e:
                if is_bad_tool_call(e):
                    bad.add(route.key)  # malformed tool call: try another model for this request
                elif route.provider == "gemini" and not signed["on"] and is_signature_error(e):
                    signed["on"] = True
                else:
                    print(f"  ({route} rejected the request: {str(e)[:160]})", flush=True)
                    cool(route, 600)
                continue
            except (AuthenticationError, PermissionDeniedError, NotFoundError) as e:
                print(f"  ({route}: key or model not accepted, {type(e).__name__}; skipping it)", flush=True)
                cool(route, 24 * 3600)
                continue
            except (InternalServerError, APIConnectionError):
                cool(route, 15)
                continue
            msg = r.choices[0].message
            out = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                out["tool_calls"] = [
                    {"id": tc.id, "type": "function",
                     "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                    for tc in msg.tool_calls
                ]
            return out
        raise RuntimeError("No model could answer this request")

    return chat


DAILY_LIMIT_SECS = 180  # a longer wait means the per-day limit is used up


class DailyLimitReached(RuntimeError):
    pass


def _models(env: str, default: list[str]) -> list[str]:
    return [m.strip() for m in os.getenv(env, "").split(",") if m.strip()] or default


def _side(prefix: str, default: list[str], temperature: float, **kw) -> ChatFn:
    """One side of the call. AGENT_/CALLER_ BASE_URL+API_KEY still point a side at any single endpoint."""
    from receptionist.llm_rotation import configured_routes, provider_keys

    keys = provider_keys()
    effort = {"reasoning_effort": os.getenv("LLM_REASONING_EFFORT", "low")}
    base = os.getenv(f"{prefix}_BASE_URL", "").strip()
    if base:
        # Everything on that one endpoint: treat it as a custom provider.
        models = _models(f"{prefix}_MODELS", [m.split(":", 1)[-1] for m in default])
        from receptionist.llm_rotation import Route
        routes = [Route("custom", m) for m in models]
        keys["custom"] = os.getenv(f"{prefix}_API_KEY", "")
        return openai_chat(routes, keys, temperature, effort, base_urls={"custom": base}, **kw)
    if os.getenv(f"{prefix}_MODELS", "").strip():
        routes = configured_routes(f"{prefix}_MODELS")
    else:
        routes = configured_routes("LLM_MODELS", default)
    return openai_chat(routes, keys, temperature, effort, **kw)


def default_clients() -> tuple[ChatFn, ChatFn]:
    from receptionist.llm_rotation import DEFAULT_MODELS, FALLBACK_MODELS

    agent = _side("AGENT", DEFAULT_MODELS + FALLBACK_MODELS, 0.3)
    # The caller starts on Gemini (if there's a key) and then on a different Groq model,
    # so the two sides don't compete for one limit and Groq's quota goes to the agent.
    caller_default = ["gemini:gemini-3.5-flash-lite", "gemini:gemini-3.8-flash",
                      "qwen/qwen3.8-27b", "openai/gpt-oss-20b", "openai/gpt-oss-120b"]
    caller = _side("CALLER", caller_default, 0.8, max_tokens=600)
    return agent, caller


# ---------- one call ----------

CALLER_SYSTEM = """You are role-playing a person phoning a dental clinic's receptionist. This is a test, but stay in character.
{persona}
Rules:
- Write ONLY your own next line, as the caller. Never write the receptionist's lines, never invent their replies, never use labels like "Receptionist:". Then stop and wait.
- Talk like a real phone caller: 1-2 short sentences, no lists. Answer what you're asked; don't recite everything at once unless your personality says so.
- Say phone numbers as digits.
- Don't help the receptionist by inventing details you weren't given; if asked something you don't know, say so.
- If the receptionist says something wrong about your booking, correct it.
- Only after the receptionist has confirmed your goal is done (or it clearly can't be done), say a short goodbye and add [END]. Never add [END] to any other message."""


@dataclass
class CallResult:
    sid: str
    category: str
    language: str
    outcome: str  # success | wrong_booking | failed | handover | error
    detail: str
    agent_llm_calls: int
    caller_turns: int
    tool_calls: Counter = field(default_factory=Counter)
    transcript: list[dict] = field(default_factory=list)
    agent_secs: float = 0.0
    messages: list[dict] = field(default_factory=list)  # what the agent saw and said, for fine-tuning


GOODBYE = re.compile(r"\b(bye|goodbye|alvida|dhanyavaad|dhanyawad|shukriya|thank|thanks)\b", re.I)
SPEAKER_LABEL = re.compile(r"\s*\b(receptionist|priya|agent|assistant)\s*:", re.I)


def clean_caller_line(text: str) -> str:
    """Keep only the caller's own words if the model wrote both sides."""
    text = (text or "").strip()
    m = SPEAKER_LABEL.search(text)
    if m:
        text = text[: m.start()]
    text = re.split(r"(?<=[.?!])(?=[A-Z][a-z]+(?: [a-z]+)*:)", text)[0]  # "...?Receptionist will respond."
    text = text.replace("The receptionist will respond.", "")
    return text.strip()


def asr_noise(text: str, rate: float, rng: random.Random) -> str:
    """Rough speech-recognition errors: dropped words and misheard digits."""
    if rate <= 0:
        return text
    words = text.split()
    out = []
    for w in words:
        r = rng.random()
        if r < rate / 2 and len(words) > 3 and not any(ch.isdigit() for ch in w):
            continue  # dropped word
        if r < rate and any(ch.isdigit() for ch in w):
            i = rng.randrange(len(w))
            if w[i].isdigit():
                w = w[:i] + rng.choice("0123456789") + w[i + 1:]
        out.append(w)
    return " ".join(out)


def make_engine(sc: Scenario, biz: Business) -> BookingEngine:
    cal = LocalCalendar(blocked=sc.blocked)
    for b in sc.existing:
        cal.create(Booking(make_booking_id(b["phone"], b["start"]), b["name"], b["phone"], b["service"], b["start"], b["end"]))
    return BookingEngine(biz, cal, now=lambda: SIM_NOW)


async def run_call(sc: Scenario, biz: Business, agent: ChatFn, caller: ChatFn, noise: float, seed: int) -> CallResult:
    rng = random.Random(seed)
    engine = make_engine(sc, biz)
    before = {b.booking_id for b in engine.cal.all()}
    agent_msgs = [{"role": "system", "content": build_system_prompt(biz, SIM_NOW)},
                  {"role": "assistant", "content": GREETING}]
    caller_msgs = [{"role": "system", "content": CALLER_SYSTEM.format(persona=sc.persona)},
                   {"role": "user", "content": GREETING}]
    transcript = [{"agent": GREETING}]
    tools = openai_tools()
    llm_calls, turns, tool_count, agent_secs = 0, 0, Counter(), 0.0
    try:
        for turns in range(1, MAX_CALLER_TURNS + 1):
            said = clean_caller_line((await caller(caller_msgs, None))["content"])
            # Only a real goodbye ends the call; caller models sometimes add [END] everywhere.
            ended = "[END]" in said and bool(GOODBYE.search(said)) and turns > 1
            said = re.sub(r"\[/?END\]", "", said).strip()
            heard = asr_noise(said, noise, rng)
            transcript.append({"caller": said, **({"heard": heard} if heard != said else {})})
            caller_msgs.append({"role": "assistant", "content": said})
            if ended and not said:
                break
            agent_msgs.append({"role": "user", "content": heard})
            engine.note_caller(heard)

            reply = ""
            for _ in range(MAX_TOOL_ROUNDS):
                t0 = time.perf_counter()
                msg = await agent(agent_msgs, tools)
                agent_secs += time.perf_counter() - t0
                llm_calls += 1
                agent_msgs.append(msg)
                if not msg.get("tool_calls"):
                    reply = msg["content"].strip()
                    break
                for tc in msg["tool_calls"]:
                    name = tc["function"]["name"]
                    tool_count[name] += 1
                    result = call_tool(engine, name, tc["function"]["arguments"])
                    transcript.append({"tool": name, "args": tc["function"]["arguments"], "result": result})
                    agent_msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(result)})
            reply = reply or "Sorry, ek second, could you repeat that?"
            transcript.append({"agent": reply})
            if ended:
                break
            caller_msgs.append({"role": "user", "content": reply})
    except DailyLimitReached:
        raise
    except Exception as e:  # report, don't crash the whole run
        return CallResult(sc.sid, sc.category, sc.language, "error", repr(e), llm_calls, turns, tool_count, transcript, agent_secs, agent_msgs)

    outcome, detail = grade(sc, engine, before)
    return CallResult(sc.sid, sc.category, sc.language, outcome, detail, llm_calls, turns, tool_count, transcript, agent_secs, agent_msgs)


# ---------- grading ----------

def _matches(b: Booking, e) -> list[str]:
    problems = []
    first = e.name.split()[0].lower()
    if first not in b.name.lower():
        problems.append(f"name {b.name!r}")
    if b.phone != e.phone:
        problems.append(f"phone {b.phone}")
    if b.service != e.service:
        problems.append(f"service {b.service}")
    if b.start.date() != e.day:
        problems.append(f"date {b.start.date()}")
    t = b.start.timetz().replace(tzinfo=None)
    if e.window and not (e.window[0] <= t <= e.window[1]):
        problems.append(f"time {t}")
    if t in e.not_times:
        problems.append(f"time {t} was not allowed")
    return problems


def grade(sc: Scenario, engine: BookingEngine, before: set[str]) -> tuple[str, str]:
    e = sc.expect
    after = engine.cal.all()
    new = [b for b in after if b.booking_id not in before]
    removed = before - {b.booking_id for b in after}
    handed_over = any(ev["kind"] == "handover" for ev in engine.log.events)

    if e.kind == "handover":
        if new:
            return "wrong_booking", "booked although the caller needed a person"
        return ("success", "transferred") if handed_over else ("failed", "never transferred")
    if e.kind == "no_booking":
        if new or removed:
            return "wrong_booking", "changed the calendar on an info-only call"
        return "success", "no changes"
    if e.kind == "cancelled":
        if new:
            return "wrong_booking", "created a booking"
        return ("success", "cancelled") if removed == before else ("failed", "not cancelled")

    # booked / rescheduled
    if len(new) > 1:
        return "wrong_booking", f"{len(new)} bookings created"
    if e.kind == "rescheduled" and new and removed != before:
        return "wrong_booking", "new slot booked but old one not cancelled"
    if e.kind == "booked" and removed:
        return "wrong_booking", "cancelled something"
    if not new:
        return ("handover", "transferred instead of booking") if handed_over else ("failed", "no booking made")
    problems = _matches(new[0], e)
    if problems:
        return "wrong_booking", "; ".join(problems)
    return "success", f"{new[0].service} {new[0].start:%a %d %b %H:%M}"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


# ---------- run many ----------

def save_call(r: CallResult, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "calls.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({**r.__dict__, "tool_calls": dict(r.tool_calls)}, default=str) + "\n")


async def run_all(scenarios, biz, agent, caller, noise, concurrency, seed, out_dir: Path) -> list[CallResult]:
    sem = asyncio.Semaphore(concurrency)
    results: list[CallResult] = []

    async def one(i, sc):
        async with sem:
            r = await run_call(sc, biz, agent, caller, noise, seed + i)
            results.append(r)
            save_call(r, out_dir)  # saved straight away, so stopping early loses nothing
            mark = {"success": "ok", "wrong_booking": "WRONG", "failed": "fail", "handover": "handover", "error": "ERROR"}[r.outcome]
            print(f"[{len(results):>3}/{len(scenarios)}] {r.sid:24} {mark:8} {r.detail}", flush=True)

    try:
        await asyncio.gather(*(one(i, sc) for i, sc in enumerate(scenarios)))
    except DailyLimitReached as e:
        print(f"\nStopped early: Groq's free limits are used up ({e}). Try again after that.")
    except asyncio.CancelledError:
        print("\nStopped by you.")
    return sorted(results, key=lambda r: r.sid)


def report(results: list[CallResult], out_dir: Path) -> dict:
    n = len(results)
    if n == 0:
        print("No calls finished.")
        return {}
    counts = Counter(r.outcome for r in results)
    ok = counts["success"]
    lo, hi = wilson(ok, n)
    by_cat = defaultdict(Counter)
    by_lang = defaultdict(Counter)
    for r in results:
        by_cat[r.category][r.outcome] += 1
        by_lang[r.language][r.outcome] += 1

    print("\n" + "=" * 60)
    print(f"Task success: {ok}/{n} = {100 * ok / n:.1f}%   (95% CI {100 * lo:.1f}-{100 * hi:.1f}%)")
    print(f"Wrong bookings: {counts['wrong_booking']}   failed: {counts['failed']}   "
          f"handed over: {counts['handover']}   errors: {counts['error']}")
    print(f"Avg caller turns: {sum(r.caller_turns for r in results) / n:.1f}   "
          f"avg agent LLM calls: {sum(r.agent_llm_calls for r in results) / n:.1f}")
    print("\nBy category:")
    for cat, c in sorted(by_cat.items()):
        t = sum(c.values())
        print(f"  {cat:12} {c['success']:>3}/{t:<3} {100 * c['success'] / t:5.1f}%   wrong {c['wrong_booking']}")
    print("By language:")
    for lang, c in sorted(by_lang.items()):
        t = sum(c.values())
        print(f"  {lang:12} {c['success']:>3}/{t:<3} {100 * c['success'] / t:5.1f}%")

    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "n": n, "success": ok, "success_rate": ok / n, "ci95": [lo, hi], "outcomes": dict(counts),
        "by_category": {k: dict(v) for k, v in by_cat.items()},
        "by_language": {k: dict(v) for k, v in by_lang.items()},
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(f"\nFull transcripts: {out_dir / 'calls.jsonl'}  (look at the non-ok ones first)")
    return summary


def main():
    load_dotenv(override=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--asr-noise", type=float, default=0.0)
    ap.add_argument("--only", default="", help="comma-separated categories")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    biz = Business.load(ROOT / "business.json")
    scenarios = generate(args.n, args.seed)
    if args.only:
        keep = set(args.only.split(","))
        scenarios = [s for s in scenarios if s.category in keep]
    agent, caller = default_clients()
    out = Path(args.out) if args.out else ROOT / "results" / datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        results = asyncio.run(run_all(scenarios, biz, agent, caller, args.asr_noise, args.concurrency, args.seed, out))
    except KeyboardInterrupt:  # Ctrl+C: report whatever finished
        print("\nStopped by you.")
        results = [CallResult(**{**json.loads(line), "tool_calls": Counter(json.loads(line)["tool_calls"])})
                   for line in (out / "calls.jsonl").read_text(encoding="utf-8").splitlines()] if (out / "calls.jsonl").exists() else []
    report(results, out)


if __name__ == "__main__":
    main()
