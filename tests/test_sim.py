"""Checks the simulator itself with scripted (fake) LLMs, no API keys needed."""

import asyncio
import json
from datetime import time
from pathlib import Path

from receptionist.booking import Business
from receptionist.dates import describe_time
from sim.scenarios import generate
from sim.simulate import grade, make_engine, run_call, wilson

ROOT = Path(__file__).resolve().parents[1]
BIZ = Business.load(ROOT / "business.json")


def test_every_generated_scenario_is_possible():
    """A test caller whose goal can't be met would make the score meaningless."""
    for sc in generate(300, seed=7):
        e = sc.expect
        if e.kind not in ("booked", "rescheduled"):
            continue
        engine = make_engine(sc, BIZ)
        starts = engine._free_starts(e.day, e.service)
        ok = [s for s in starts if e.window[0] <= s.time() <= e.window[1] and s.time() not in e.not_times]
        assert ok, f"{sc.sid}: no free slot for {e}"


def test_generation_covers_all_categories():
    cats = {s.category for s in generate(10)}
    assert cats == {"exact", "window", "taken", "closed_day", "change_mind", "phone_fix",
                    "reschedule", "cancel", "handover", "info_only"}


def scripted_agent(sc, wrong_minutes=0):
    """Books the scenario's expected slot through the real tools, like a perfect agent would."""
    e = sc.expect
    state = {"step": 0}

    async def chat(messages, tools):
        last = messages[-1]
        step = state["step"]
        state["step"] += 1
        if e.kind == "handover":
            if step == 0:
                return {"role": "assistant", "content": "", "tool_calls": [_tc("transfer_to_human", {"reason": "medical"})]}
            return {"role": "assistant", "content": "Connecting you now."}
        engine_slots = [m for m in messages if m["role"] == "tool"]
        if step == 0:
            return {"role": "assistant", "content": "", "tool_calls": [
                _tc("check_availability", {"service": e.service, "date": e.day.isoformat()})]}
        if step == 1:
            free = json.loads(engine_slots[-1]["content"])
            assert free["ok"]
            t = e.window[0]
            minute = t.hour * 60 + t.minute + wrong_minutes
            when = describe_time(time(minute // 60, minute % 60))
            return {"role": "assistant", "content": "", "tool_calls": [_tc("prepare_booking", {
                "name": e.name, "phone": e.phone, "service": e.service, "date": e.day.isoformat(), "time": when})]}
        if step == 2:
            hold = json.loads(last["content"])
            return {"role": "assistant", "content": "", "tool_calls": [_tc("confirm_booking", {"hold_id": hold["hold_id"]})]}
        return {"role": "assistant", "content": "Booked. Anything else?"}

    return chat


def _tc(name, args):
    _tc.n = getattr(_tc, "n", 0) + 1
    return {"id": f"c{_tc.n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def scripted_caller():
    async def chat(messages, tools):
        return {"role": "assistant", "content": "Haan theek hai, book kar do. Bye [END]"}
    return chat


def _scenario(category):
    return next(s for s in generate(40, seed=3) if s.category == category)


def test_perfect_agent_scores_success():
    sc = _scenario("exact")
    r = asyncio.run(run_call(sc, BIZ, scripted_agent(sc), scripted_caller(), 0.0, 1))
    assert r.outcome == "success", (r.detail, r.transcript)
    assert r.tool_calls["confirm_booking"] == 1


def test_wrong_time_is_caught():
    sc = _scenario("exact")
    r = asyncio.run(run_call(sc, BIZ, scripted_agent(sc, wrong_minutes=30), scripted_caller(), 0.0, 1))
    assert r.outcome == "wrong_booking" and "time" in r.detail


def test_handover_graded():
    sc = _scenario("handover")
    r = asyncio.run(run_call(sc, BIZ, scripted_agent(sc), scripted_caller(), 0.0, 1))
    assert r.outcome == "success"


def test_nothing_done_is_failure():
    sc = _scenario("exact")
    engine = make_engine(sc, BIZ)
    assert grade(sc, engine, set())[0] == "failed"


def test_wilson_interval():
    lo, hi = wilson(95, 100)
    assert 0.88 < lo < 0.90 and 0.97 < hi < 0.99


def test_sim_client_falls_back_across_providers(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    import httpx
    import openai
    from openai import RateLimitError

    from receptionist.llm_rotation import parse_routes
    from sim import simulate

    seen = []

    class FakeClient:
        def __init__(self, base_url, api_key, max_retries):
            self.base_url = base_url

            async def create(**kw):
                seen.append((base_url, kw["model"], kw))
                if "groq" in base_url:
                    req = httpx.Request("POST", base_url)
                    raise RateLimitError("x", response=httpx.Response(429, request=req, headers={"retry-after": "5000"}),
                                         body=None)
                msg = SimpleNamespace(content="hello", tool_calls=None)
                return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))

    monkeypatch.setattr(openai, "AsyncOpenAI", FakeClient)
    chat = simulate.openai_chat(parse_routes("openai/gpt-oss-20b,gemini:gemini-3.8-flash"),
                                {"groq": "g", "gemini": "k"}, 0.3, {"reasoning_effort": "low"}, max_tokens=600)
    out = asyncio.run(chat([{"role": "user", "content": "hi"}]))
    assert out["content"] == "hello"
    assert "googleapis" in seen[-1][0] and seen[-1][2]["max_tokens"] == 600


def test_sim_caller_prefers_gemini_when_key_set(monkeypatch):
    from receptionist.llm_rotation import configured_routes

    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.delenv("LLM_MODELS", raising=False)
    routes = configured_routes("LLM_MODELS", ["gemini:gemini-3.5-flash-lite", "qwen/qwen3.8-27b"])
    assert routes[0].provider == "gemini"
