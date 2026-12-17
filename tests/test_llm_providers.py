"""Rotation across providers (Groq, then Gemini), tested with fake APIs (no network)."""

import asyncio

import httpx
from openai import BadRequestError, InternalServerError, RateLimitError

from pipecat.processors.aggregators.llm_context import LLMContext
from receptionist.llm_rotation import (
    DUMMY_SIGNATURE,
    Route,
    RotatingLLMService,
    adapt_params,
    configured_routes,
    parse_routes,
    retry_after_secs,
    with_signatures,
)

KEYS = {"groq": "g", "gemini": "k"}


def err(cls, status, msg="x", body=None, headers=None):
    req = httpx.Request("POST", "https://example.com/chat/completions")
    return cls(msg, response=httpx.Response(status, request=req, headers=headers or {}), body=body)


def ctx(messages=None):
    return LLMContext(messages=messages or [{"role": "user", "content": "hi"}])


def make(behaviour, models=("groq:m1", "gemini:gem"), keys=KEYS):
    """behaviour(route_key, params) -> raise or return. Records (provider, model) calls."""
    calls = []
    svc = RotatingLLMService(api_key="g", models=list(models), api_keys=keys,
                             settings=RotatingLLMService.Settings(system_instruction="test", max_completion_tokens=400,
                                                                  reasoning_effort="low"))
    for provider, client in svc._clients.items():
        async def create(_provider=provider, **params):
            calls.append((_provider, params["model"], params))
            return behaviour(f"{_provider}:{params['model']}", params)
        client.chat.completions.create = create
    return svc, calls


def test_parse_routes():
    assert parse_routes("openai/gpt-oss-120b, gemini:gemini-3.8-flash") == [
        Route("groq", "openai/gpt-oss-120b"), Route("gemini", "gemini-3.8-flash")]
    # Only known providers are prefixes; a colon inside a model id is kept.
    assert parse_routes(["openrouter:meta/llama:free", "weird:thing"]) == [
        Route("openrouter", "meta/llama:free"), Route("groq", "weird:thing")]


def test_gemini_routes_only_with_a_key():
    env = {"GROQ_API_KEY": "g", "LLM_MODELS": ""}
    assert all(r.provider == "groq" for r in configured_routes(env=env))
    env["GEMINI_API_KEY"] = "k"
    routes = configured_routes(env=env)
    assert routes[0] == Route("groq", "openai/gpt-oss-120b") and routes[-1].provider == "gemini"


def test_old_env_with_groq_only_list_still_gets_gemini():
    env = {"GROQ_API_KEY": "g", "GEMINI_API_KEY": "k",
           "LLM_MODELS": "openai/gpt-oss-120b,openai/gpt-oss-20b,qwen/qwen3.8-27b"}
    routes = configured_routes(env=env)
    assert [r.provider for r in routes] == ["groq"] * 3 + ["gemini"] * 2
    assert all(r.provider == "groq" for r in configured_routes(env=env | {"LLM_FALLBACK_MODELS": "none"}))
    # A fallback already listed in LLM_MODELS is not added twice.
    env["LLM_MODELS"] = "gemini:gemini-3.8-flash,openai/gpt-oss-20b"
    assert len(configured_routes(env=env)) == 3


def test_falls_back_to_gemini_when_groq_is_limited():
    def behaviour(key, params):
        if key.startswith("groq"):
            raise err(RateLimitError, 429, headers={"retry-after": "3000"})
        return "gemini-stream"

    svc, calls = make(behaviour)
    assert asyncio.run(svc.get_chat_completions(ctx())) == "gemini-stream"
    # Gemini got its own client and Gemini-style parameters.
    provider, model, params = calls[-1]
    assert (provider, model) == ("gemini", "gem")
    assert params["max_tokens"] == 400 and "max_completion_tokens" not in params
    assert params["reasoning_effort"] == "low"
    # Groq is skipped on the next request while it cools down.
    asyncio.run(svc.get_chat_completions(ctx()))
    assert [c[0] for c in calls] == ["groq", "gemini", "gemini"]


def test_server_error_switches_provider():
    def behaviour(key, params):
        if key.startswith("groq"):
            raise err(InternalServerError, 503)
        return "ok"

    svc, calls = make(behaviour)
    assert asyncio.run(svc.get_chat_completions(ctx())) == "ok"


def test_gemini_signature_error_is_fixed_by_signing_tool_calls():
    history = [
        {"role": "user", "content": "book me"},
        {"role": "assistant", "tool_calls": [{"id": "c1", "type": "function",
                                              "function": {"name": "check_availability", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "{}"},
    ]

    def behaviour(key, params):
        if key.startswith("groq"):
            raise err(RateLimitError, 429, headers={"retry-after": "3000"})
        tc = params["messages"][-2]["tool_calls"][0]
        if "extra_content" not in tc:
            raise err(BadRequestError, 400, "Function call is missing a thought_signature")
        assert tc["extra_content"]["google"]["thought_signature"] == DUMMY_SIGNATURE
        return "signed-ok"

    svc, calls = make(behaviour)
    assert asyncio.run(svc.get_chat_completions(ctx(history))) == "signed-ok"
    # The stored history itself is not changed.
    assert "extra_content" not in history[1]["tool_calls"][0]


def test_unexplained_bad_request_moves_on_instead_of_failing_the_call():
    def behaviour(key, params):
        if key.startswith("groq"):
            raise err(BadRequestError, 400, "context too long")
        return "ok"

    svc, _ = make(behaviour)
    assert asyncio.run(svc.get_chat_completions(ctx())) == "ok"


def test_adapt_params():
    p = adapt_params("gemini", {"model": "g", "max_completion_tokens": 300, "reasoning_effort": "none", "seed": 1})
    assert p == {"model": "g", "max_tokens": 300, "reasoning_effort": "low"}
    assert "reasoning_effort" not in adapt_params("groq", {"model": "llama-3.3-70b", "reasoning_effort": "low"})
    assert adapt_params("groq", {"model": "qwen/qwen3.8-27b", "reasoning_effort": "low"})["reasoning_effort"] == "low"


def test_with_signatures_leaves_other_messages_alone():
    msgs = [{"role": "user", "content": "x"},
            {"role": "assistant", "tool_calls": [{"id": "1", "extra_content": {"google": {"thought_signature": "real"}}}]}]
    out = with_signatures(msgs)
    assert out[0] is msgs[0] and out[1]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "real"


def test_gemini_retry_delay_and_daily_quota():
    body = [{"error": {"code": 429, "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "36s"}]}}]
    assert retry_after_secs(err(RateLimitError, 429, body=body)) == 36
    daily = [{"error": {"details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]},
                                    {"retryDelay": "20s"}]}}]
    assert retry_after_secs(err(RateLimitError, 429, body=daily)) >= 3600


class SlowStream:
    """A fake chat stream whose first chunk takes `delay` seconds."""

    def __init__(self, name, delay):
        self.name, self.delay, self.closed = name, delay, False

    async def _gen(self):
        await asyncio.sleep(self.delay)
        yield f"{self.name}-1"
        yield f"{self.name}-2"

    def __aiter__(self):
        return self._gen()

    async def close(self):
        self.closed = True


async def collect(stream):
    return [c async for c in stream]


def test_slow_model_is_skipped_when_another_is_free(monkeypatch):
    monkeypatch.setenv("LLM_START_TIMEOUT", "0.2")
    slow = SlowStream("groq", 5)

    def behaviour(key, params):
        return slow if key.startswith("groq") else SlowStream("gemini", 0)

    svc, _ = make(behaviour)

    async def run():
        return await collect(await svc.get_chat_completions(ctx()))

    assert asyncio.run(run()) == ["gemini-1", "gemini-2"]
    assert slow.closed and "groq:m1" in svc._cooldown


def test_last_free_model_gets_no_time_limit(monkeypatch):
    monkeypatch.setenv("LLM_START_TIMEOUT", "0.05")
    svc, _ = make(lambda key, params: SlowStream("only", 0.2), models=("groq:m1",))

    async def run():
        return await collect(await svc.get_chat_completions(ctx()))

    # Slower than the limit, but there is nothing else to try, so it waits.
    assert asyncio.run(run()) == ["only-1", "only-2"]
