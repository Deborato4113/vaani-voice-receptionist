"""Check that the API keys in .env work.  Run:  python scripts/check_keys.py"""

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=True)

CHECKS = [
    ("Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1/models", lambda k: {"Authorization": f"Bearer {k}"}),
    ("Deepgram", "DEEPGRAM_API_KEY", "https://api.deepgram.com/v1/projects", lambda k: {"Authorization": f"Token {k}"}),
    ("ElevenLabs", "ELEVENLABS_API_KEY", "https://api.elevenlabs.io/v1/models", lambda k: {"xi-api-key": k}),
]

all_ok = True
for name, env, url, headers in CHECKS:
    key = os.getenv(env, "").strip()
    if not key:
        print(f"[MISSING] {name}: {env} is empty in .env")
        all_ok = False
        continue
    req = urllib.request.Request(url, headers={**headers(key), "User-Agent": "vaani-key-check"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            json.loads(r.read() or b"{}")
            print(f"[OK]      {name}")
    except urllib.error.HTTPError as e:
        all_ok = False
        hint = "key is wrong or was deleted" if e.code == 401 else "key lacks a permission" if e.code == 403 else ""
        print(f"[FAIL]    {name}: HTTP {e.code} {hint}")
    except Exception as e:
        all_ok = False
        print(f"[FAIL]    {name}: {e}")



def post_json(url, key, payload):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "vaani-key-check"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def first_word_ms(base, key, model) -> tuple[float, float]:
    """Stream a short reply the way the bot does; return (ms to first word, ms to finish)."""
    import time

    payload = {"model": model, "stream": True, "reasoning_effort": "low", "max_tokens": 120, "messages": [
        {"role": "system", "content": "You are a clinic receptionist on a phone call. One short sentence."},
        {"role": "user", "content": "Hi, can I book a cleaning for tomorrow evening?"}]}
    req = urllib.request.Request(base + "chat/completions", data=json.dumps(payload).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                          "User-Agent": "vaani-key-check"})
    t0 = time.monotonic()
    first = None
    with urllib.request.urlopen(req, timeout=60) as r:
        for raw in r:
            line = raw.decode(errors="replace").strip()
            if not line.startswith("data:") or line.endswith("[DONE]"):
                continue
            try:
                delta = json.loads(line[5:])["choices"][0].get("delta", {})
            except (ValueError, KeyError, IndexError):
                continue
            if first is None and (delta.get("content") or "").strip():
                first = time.monotonic()
    end = time.monotonic()
    return ((first or end) - t0) * 1000, (end - t0) * 1000


def time_gemini(base, key, models) -> None:
    """Time each Gemini model twice (the first call can be a slow cold start)."""
    results = {}
    for model in models:
        times = []
        for _ in range(2):
            try:
                times.append(first_word_ms(base, key, model))
            except urllib.error.HTTPError as e:
                print(f"          {model}: HTTP {e.code} ({'rate-limited, try later' if e.code == 429 else 'error'})")
                break
            except Exception as e:
                print(f"          {model}: {e}")
                break
        if times:
            best = min(t[0] for t in times)
            results[model] = best
            print(f"          {model}: first word in " + ", ".join(f"{a:.0f} ms" for a, _ in times))
    if results:
        order = sorted(results, key=results.get)
        if results[order[0]] > 5000:
            print("          Gemini is slow right now: fine as a backup for the simulator, too slow for live calls.")
            print("          Live calls will skip it unless every Groq model is out (LLM_START_TIMEOUT=5).")
        if order != [m for m in models if m in results]:
            print("          Fastest first is better. In .env set: LLM_FALLBACK_MODELS=" +
                  ",".join(f"gemini:{m}" for m in order))


def check_gemini() -> bool:
    """Optional second provider. Checks the key, the model names, and a call with a Groq-made tool call in it."""
    import sys
    import time

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from receptionist.llm_rotation import DUMMY_SIGNATURE, PROVIDERS, configured_routes

    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        print("[--]      Gemini (optional backup when Groq runs out): GEMINI_API_KEY not set")
        return True
    base = PROVIDERS["gemini"].base_url
    models = [r.model for r in configured_routes() if r.provider == "gemini"]
    try:
        req = urllib.request.Request(base + "models", headers={"Authorization": f"Bearer {key}", "User-Agent": "vaani"})
        with urllib.request.urlopen(req, timeout=15) as r:
            available = {m["id"].removeprefix("models/") for m in json.loads(r.read()).get("data", [])}
    except urllib.error.HTTPError as e:
        print(f"[FAIL]    Gemini: HTTP {e.code} {'key is wrong' if e.code in (400, 401, 403) else ''}")
        return False
    except Exception as e:
        print(f"[FAIL]    Gemini: {e}")
        return False
    missing = [m for m in models if available and m not in available]
    if missing:
        flash = sorted(m for m in available if "flash" in m and "tts" not in m and "image" not in m)
        print(f"[FAIL]    Gemini: unknown model(s) {', '.join(missing)}. Available Flash models: {', '.join(flash)}")
        print("          Put working ones in .env, e.g. LLM_FALLBACK_MODELS=gemini:<model>,gemini:<model>")
        return False

    # A short conversation that already contains a tool call from another model, as after a Groq -> Gemini switch.
    tool = {"type": "function", "function": {"name": "business_info", "description": "Clinic info",
                                             "parameters": {"type": "object", "properties": {}}}}
    messages = [
        {"role": "system", "content": "You are a clinic receptionist. Answer in one short sentence."},
        {"role": "user", "content": "When are you open on Saturday?"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call_1", "type": "function", "function": {"name": "business_info", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "call_1", "content": json.dumps({"saturday": "10:00-14:00"})},
    ]
    payload = {"model": models[0], "messages": messages, "tools": [tool], "reasoning_effort": "low", "max_tokens": 200}
    signed = False
    for attempt in range(2):
        try:
            t0 = time.monotonic()
            reply = post_json(base + "chat/completions", key, payload)
            ms = (time.monotonic() - t0) * 1000
            text = (reply["choices"][0]["message"].get("content") or "").strip()
            note = " (needs signed tool calls; the bot adds them automatically)" if signed else ""
            print(f"[OK]      Gemini: {models[0]} answered a tool-call follow-up in {ms:.0f} ms{note}: {text[:60]!r}")
            time_gemini(base, key, models)
            return True
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")
            if e.code == 400 and "signature" in body.lower() and attempt == 0:
                for tc in messages[2]["tool_calls"]:
                    tc["extra_content"] = {"google": {"thought_signature": DUMMY_SIGNATURE}}
                signed = True
                continue
            if e.code == 429:
                print("[OK?]     Gemini: key works but is rate-limited right now (free tier); try again in a minute")
                return True
            print(f"[FAIL]    Gemini: HTTP {e.code}: {body[:300]}")
            return False
        except Exception as e:
            print(f"[FAIL]    Gemini: {e}")
            return False
    return False


all_ok = check_gemini() and all_ok
print("\nAll keys work. Run: python bot.py" if all_ok else "\nFix the failed keys above, then run this again.")
