"""An LLM that stays fast on free tiers by rotating across models and providers.

Free limits apply per model (Groq: roughly 8K tokens a minute and a daily cap each).
A voice call can use more than that, and the normal behaviour is to wait 10-20
seconds and retry, which leaves the caller in silence.

This service takes a list of routes, "provider:model", tried in order:

    openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b,      (Groq, no prefix)
    gemini:gemini-3.5-flash-lite, gemini:gemini-3.8-flash          (used only if GEMINI_API_KEY is set)

When a route is rate-limited, overloaded or erroring it is put on a cooldown and the
same request goes straight to the next route, so the caller hears an answer within
about a second instead of waiting. When every Groq model is out of quota for the
day, the Gemini free tier carries the call.
"""

from __future__ import annotations

import asyncio
import copy
import os
import re
import time
from dataclasses import dataclass

from loguru import logger

from receptionist.history import tidy
from receptionist.languages import reply_note
from openai import (
    APIConnectionError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
)

from pipecat.services.groq.llm import GroqLLMService


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    key_env: str


PROVIDERS = {
    "groq": Provider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    # Free with a Google account (aistudio.google.com/apikey), no card needed.
    "gemini": Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY"),
    # Paid or credit-based; listed so they can be added to LLM_MODELS if you have a key.
    "cerebras": Provider("cerebras", "https://api.cerebras.ai/v1", "CEREBRAS_API_KEY"),
    "openrouter": Provider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
}

# Groq: bigger model first, it makes far fewer malformed tool calls and is still fast.
DEFAULT_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]
# Second provider, used when every Groq model is limited. Flash-Lite first: measured ~1.5 s to the
# first word on the free tier, against ~12 s for Flash (which always thinks for a while).
FALLBACK_MODELS = ["gemini:gemini-3.5-flash-lite", "gemini:gemini-3.8-flash"]

MAX_WAIT_SECS = 8.0       # if every route is limited, wait at most this long for the first to free up
SLOW_COOLDOWN = 300.0     # a model that didn't start answering in time is skipped for a while
OVERLOAD_COOLDOWN = 15.0  # 5xx or network trouble
BAD_REQUEST_COOLDOWN = 600.0  # an unexplained 400 will likely repeat; stop trying that route for a while
DEAD_KEY_COOLDOWN = 24 * 3600.0  # wrong key or unknown model

# Gemini 3 wants a "thought signature" on earlier tool calls. Calls made by another model
# (Groq) have none; this documented placeholder tells Gemini to skip the check.
DUMMY_SIGNATURE = "skip_thought_signature_validator"


@dataclass(frozen=True)
class Route:
    provider: str
    model: str

    @property
    def key(self) -> str:
        return f"{self.provider}:{self.model}"

    def __str__(self) -> str:
        return self.model if self.provider == "groq" else self.key


def parse_routes(spec: str | list[str]) -> list[Route]:
    """"gemini:gemini-3.8-flash" -> Route("gemini", ...). No known prefix means Groq.

    Only a known provider name counts as a prefix, so OpenRouter-style ids with a colon
    ("openrouter:meta-llama/llama-3.3-70b-instruct:free") still work.
    """
    items = spec.split(",") if isinstance(spec, str) else spec
    routes = []
    for item in items:
        item = item.strip()
        if not item:
            continue
        head, sep, rest = item.partition(":")
        if sep and head in PROVIDERS and rest:
            routes.append(Route(head, rest.strip()))
        else:
            routes.append(Route("groq", item))
    return routes


def provider_keys(env=None) -> dict[str, str]:
    env = os.environ if env is None else env
    return {name: (env.get(p.key_env) or "").strip() for name, p in PROVIDERS.items()}


def usable_routes(routes: list[Route], keys: dict[str, str]) -> list[Route]:
    """Drop routes whose provider has no key. Groq stays even without one, so the error is visible."""
    return [r for r in routes if r.provider == "groq" or keys.get(r.provider)]


def configured_routes(env_var: str = "LLM_MODELS", default: list[str] | None = None, env=None) -> list[Route]:
    """Main models (LLM_MODELS) followed by the fallback ones (LLM_FALLBACK_MODELS).

    The fallback list is added even when LLM_MODELS is set, so an older .env that lists
    only Groq models still gets Gemini once GEMINI_API_KEY is filled in.
    Set LLM_FALLBACK_MODELS=none to turn it off.
    """
    env = os.environ if env is None else env
    spec = (env.get(env_var) or "").strip()
    routes = parse_routes(spec) if spec else parse_routes(default or DEFAULT_MODELS)
    fallback = (env.get("LLM_FALLBACK_MODELS") or "").strip()
    if fallback.lower() != "none":
        routes += [r for r in parse_routes(fallback or FALLBACK_MODELS) if r not in routes]
    return usable_routes(routes, provider_keys(env))


def adapt_params(provider: str, params: dict) -> dict:
    """Small per-provider differences in the OpenAI-style request."""
    p = dict(params)
    model = str(p.get("model", ""))
    if provider == "gemini":
        # Gemini 3 can't switch thinking off; "low" is the fastest it allows.
        if p.get("reasoning_effort") not in ("low", "medium", "high"):
            p["reasoning_effort"] = "low"
        limit = p.pop("max_completion_tokens", None)
        if isinstance(limit, int) and not isinstance(p.get("max_tokens"), int):
            p["max_tokens"] = limit
        p.pop("seed", None)
        p.pop("service_tier", None)
    elif "gpt-oss" not in model and not (provider == "groq" and "qwen" in model):
        p.pop("reasoning_effort", None)  # other models reject the parameter
    return p


def has_tool_calls(messages) -> bool:
    return any(isinstance(m, dict) and m.get("tool_calls") for m in messages or [])


def with_signatures(messages: list) -> list:
    """Copy of messages where every earlier tool call carries a thought signature (for Gemini 3)."""
    out = []
    for m in messages:
        if isinstance(m, dict) and m.get("tool_calls"):
            m = copy.deepcopy(m)
            for tc in m["tool_calls"]:
                google = tc.setdefault("extra_content", {}).setdefault("google", {})
                google.setdefault("thought_signature", DUMMY_SIGNATURE)
        out.append(m)
    return out


def is_bad_tool_call(err: Exception) -> bool:
    """Groq rejects a reply whose tool call has a wrong name or missing fields; a retry usually fixes it."""
    text = str(err).lower()
    return isinstance(err, BadRequestError) and ("tool call validation" in text or "tool_use_failed" in text)


def is_signature_error(err: Exception) -> bool:
    text = str(err).lower() + str(getattr(err, "body", "")).lower()
    return isinstance(err, BadRequestError) and "signature" in text


def _duration(value: str) -> float:
    """"7", "7.66s", "1m2s" -> seconds (0 if unreadable)."""
    try:
        return float(value)
    except ValueError:
        total, num = 0.0, ""
        for ch in value:
            if ch.isdigit() or ch == ".":
                num += ch
            elif ch in "hms" and num:
                total += float(num) * {"h": 3600, "m": 60, "s": 1}[ch]
                num = ""
        return total


def retry_after_secs(err: RateLimitError, default: float = 20.0) -> float:
    """How long the provider asked us to wait."""
    headers = getattr(getattr(err, "response", None), "headers", None) or {}
    for key in ("retry-after", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        value = headers.get(key)
        if value and (secs := _duration(value)):
            return secs
    # Gemini puts it in the error body: "retryDelay": "36s", and names daily quotas "...PerDay...".
    text = f"{err} {getattr(err, 'body', '')}"
    wait = default
    if m := re.search(r"retryDelay\W+(\d+(?:\.\d+)?)s", text):
        wait = float(m.group(1))
    if re.search(r"per ?day", text, re.IGNORECASE):
        wait = max(wait, 3600.0)
    return wait


class _PrefetchedStream:
    """A chat stream whose first chunk was already read (to time it); yields it first, then the rest."""

    def __init__(self, stream, iterator, first):
        self._stream, self._iterator, self._first = stream, iterator, first

    async def _gen(self):
        yield self._first
        async for chunk in self._iterator:
            yield chunk

    def __aiter__(self):
        return self._gen()

    async def close(self):
        if hasattr(self._stream, "close"):
            await self._stream.close()


async def first_chunk_within(stream, timeout: float | None):
    """Wait for the stream's first chunk; raise TimeoutError if it takes longer than timeout."""
    if not hasattr(stream, "__aiter__"):
        return stream
    iterator = stream.__aiter__()
    try:
        first = await asyncio.wait_for(iterator.__anext__(), timeout)
    except StopAsyncIteration:
        return stream
    except BaseException:
        if hasattr(stream, "close"):
            try:
                await stream.close()
            except Exception:
                pass
        raise
    return _PrefetchedStream(stream, iterator, first)


class RotatingLLMService(GroqLLMService):
    def __init__(self, *, models: list[str] | list[Route] | None = None, api_keys: dict[str, str] | None = None,
                 clock=time.monotonic, sleep=asyncio.sleep, **kwargs):
        super().__init__(**kwargs)  # makes the Groq client (self._client)
        keys = dict(api_keys) if api_keys is not None else provider_keys()
        keys["groq"] = kwargs.get("api_key") or keys.get("groq", "")
        if models and isinstance(models[0], Route):
            routes = list(models)
        else:
            routes = parse_routes(models or DEFAULT_MODELS + FALLBACK_MODELS)
        self._routes = usable_routes(routes, keys)
        self._clients = {"groq": self._client}
        for name in {r.provider for r in self._routes} - {"groq"}:
            self._clients[name] = self.create_client(api_key=keys[name], base_url=PROVIDERS[name].base_url)
        self._cooldown: dict[str, float] = {}
        self.reply_language = ""  # set by the bot when the caller's language changes
        self.notes = None          # optional callable -> list of short system notes for this request
        self._clock = clock
        self._sleep = sleep
        self._route = self._routes[0]
        self._sign_tool_calls = False  # set once Gemini asks for thought signatures
        # If a model hasn't started answering after this long and another one is free, move on.
        self._start_timeout = float(os.getenv("LLM_START_TIMEOUT", "5"))
        self._settings.model = self._route.model

    @property
    def routes(self) -> list[Route]:
        return list(self._routes)

    def create_client(self, api_key=None, base_url=None, **kwargs):
        # No hidden retries inside the OpenAI client: a 429 should switch routes at once.
        return super().create_client(api_key=api_key, base_url=base_url, **kwargs).with_options(max_retries=0)

    def build_chat_completion_params(self, params_from_context) -> dict:
        params = adapt_params(self._route.provider, super().build_chat_completion_params(params_from_context))
        if "messages" in params:
            params["messages"] = tidy(params["messages"], int(os.getenv("LLM_HISTORY_MESSAGES", "30")))
            notes = [reply_note(self.reply_language), *(self.notes() if self.notes else [])]
            for note in filter(None, notes):
                params["messages"] = [*params["messages"], {"role": "system", "content": note}]
        if self._route.provider == "gemini" and self._sign_tool_calls and "messages" in params:
            params["messages"] = with_signatures(params["messages"])
        return params

    def _pick(self, skip: set[str]) -> tuple[Route | None, float]:
        """The first usable route, or the one that frees up soonest and how long to wait."""
        now = self._clock()
        candidates = [r for r in self._routes if r.key not in skip]
        if not candidates:
            return None, 0.0
        for r in candidates:
            if self._cooldown.get(r.key, 0) <= now:
                return r, 0.0
        r = min(candidates, key=lambda x: self._cooldown[x.key])
        return r, max(0.0, self._cooldown[r.key] - now)

    def _cool(self, route: Route, secs: float, why: str) -> None:
        self._cooldown[route.key] = self._clock() + secs
        logger.warning(f"{route} {why}; cooling down {secs:.0f}s and switching")

    async def get_chat_completions(self, context):
        last_error: Exception | None = None
        skip: set[str] = set()  # routes skipped for this request only
        for _ in range(2 * len(self._routes) + 2):
            route, wait = self._pick(skip)
            if route is None or wait > MAX_WAIT_SECS:
                break
            if wait:
                logger.warning(f"All models are rate-limited; waiting {wait:.1f}s for {route}")
                await self._sleep(wait)
            self._route = route
            self._client = self._clients[route.provider]
            self._settings.model = route.model
            # Only give up on a slow model if there's another one free to try.
            others_free = any(r.key not in skip and r != route and self._cooldown.get(r.key, 0) <= self._clock()
                              for r in self._routes)
            timeout = self._start_timeout if others_free and self._start_timeout > 0 else None
            try:
                stream = await asyncio.wait_for(super().get_chat_completions(context), timeout)
                return await first_chunk_within(stream, timeout)
            except TimeoutError as e:
                self._cool(route, SLOW_COOLDOWN, f"took over {timeout:.0f}s to start answering")
                last_error = e
            except RateLimitError as e:
                self._cool(route, retry_after_secs(e), "rate-limited")
                last_error = e
            except BadRequestError as e:
                last_error = e
                if is_bad_tool_call(e):
                    logger.warning(f"{route} sent a malformed tool call; retrying on another model")
                    skip.add(route.key)
                elif route.provider == "gemini" and not self._sign_tool_calls and is_signature_error(e):
                    logger.info("Gemini wants thought signatures on earlier tool calls; adding them")
                    self._sign_tool_calls = True  # same route again, now signed
                else:
                    self._cool(route, BAD_REQUEST_COOLDOWN, f"rejected the request ({str(e)[:160]})")
            except (AuthenticationError, PermissionDeniedError, NotFoundError) as e:
                self._cool(route, DEAD_KEY_COOLDOWN, f"key or model not accepted ({type(e).__name__})")
                last_error = e
            except (InternalServerError, APIConnectionError) as e:
                self._cool(route, OVERLOAD_COOLDOWN, f"is unavailable ({type(e).__name__})")
                last_error = e
        raise last_error or RuntimeError("No LLM model available")


# Old name, kept so existing imports keep working.
RotatingGroqLLMService = RotatingLLMService
