"""The rate-limit switch, tested with a fake Groq API (no network)."""

import asyncio

import httpx
from openai import BadRequestError, RateLimitError

from pipecat.processors.aggregators.llm_context import LLMContext
from receptionist.groq_rotation import RotatingGroqLLMService, retry_after_secs

MODELS = ["m1", "m2", "m3"]


def rate_limit(retry_after="20"):
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(429, request=req, headers={"retry-after": retry_after})
    return RateLimitError("rate limited", response=resp, body=None)


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(limited: set[str], calls: list[str], clock=None, slept=None):
    async def fake_sleep(s):
        slept.append(s)
        clock.t += s

    svc = RotatingGroqLLMService(
        api_key="x", models=MODELS, clock=clock or FakeClock(), sleep=fake_sleep if slept is not None else asyncio.sleep,
        settings=RotatingGroqLLMService.Settings(system_instruction="test"),
    )

    async def create(**params):
        calls.append(params["model"])
        if params["model"] in limited:
            raise rate_limit()
        return f"stream-from-{params['model']}"

    svc._client.chat.completions.create = create
    return svc


def ctx():
    return LLMContext(messages=[{"role": "user", "content": "hi"}])


def test_uses_first_model_when_free():
    calls = []
    svc = make(set(), calls)
    assert asyncio.run(svc.get_chat_completions(ctx())) == "stream-from-m1"
    assert calls == ["m1"]


def test_switches_immediately_on_rate_limit_and_remembers():
    calls = []
    svc = make({"m1"}, calls)
    assert asyncio.run(svc.get_chat_completions(ctx())) == "stream-from-m2"
    # Next request skips m1 without trying it while it cools down.
    assert asyncio.run(svc.get_chat_completions(ctx())) == "stream-from-m2"
    assert calls == ["m1", "m2", "m2"]


def test_all_limited_waits_briefly_for_soonest():
    calls, slept, clock = [], [], FakeClock()
    svc = make({"m1", "m2", "m3"}, calls, clock, slept)
    svc._cooldown = {"groq:m1": clock.t + 30, "groq:m2": clock.t + 5, "groq:m3": clock.t + 40}
    # m2 frees after 5 s; make it succeed then.
    async def create(**params):
        calls.append(params["model"])
        return f"stream-from-{params['model']}"
    svc._client.chat.completions.create = create
    assert asyncio.run(svc.get_chat_completions(ctx())) == "stream-from-m2"
    assert slept == [5.0]


def test_client_has_no_hidden_retries():
    svc = make(set(), [])
    assert svc._client.max_retries == 0


def test_retry_after_formats():
    assert retry_after_secs(rate_limit("7")) == 7
    req = httpx.Request("POST", "https://x")
    e = RateLimitError("x", response=httpx.Response(429, request=req, headers={"x-ratelimit-reset-tokens": "1m2.5s"}), body=None)
    assert retry_after_secs(e) == 62.5


def bad_tool_call():
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    resp = httpx.Response(400, request=req)
    return BadRequestError("Error code: 400 - tool call validation failed: attempted to call tool 'checkAvailability'",
                           response=resp, body=None)


def test_malformed_tool_call_retries_on_next_model_only_for_that_request():
    calls = []
    svc = make(set(), calls)
    state = {"first": True}

    async def create(**params):
        calls.append(params["model"])
        if state["first"]:
            state["first"] = False
            raise bad_tool_call()
        return f"stream-from-{params['model']}"

    svc._client.chat.completions.create = create
    assert asyncio.run(svc.get_chat_completions(ctx())) == "stream-from-m2"
    # The next request goes back to the preferred model.
    assert asyncio.run(svc.get_chat_completions(ctx())) == "stream-from-m1"
    assert calls == ["m1", "m2", "m1"]
