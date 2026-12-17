"""Turn simulator calls into fine-tuning examples.

One example per assistant turn: the prompt is everything the model saw up to that point (exactly
what the live bot would send, including the trimming in receptionist.history), the completion is
what the model should say or the tool it should call. Only calls that the simulator graded as a
success are used, and replies that break the voice rules are dropped, so the model learns from
good behaviour only.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from receptionist.history import tidy
from receptionist.tools import openai_tools

HISTORY_MESSAGES = 30
MAX_REPLY_CHARS = 300
BAD_REPLY = re.compile(r"\.{2,}|…|\(|\)|\[|\]|\*|^\s*(priya|agent|receptionist)\s*:", re.I)


def with_dict_arguments(messages: list[dict]) -> list[dict]:
    """Chat templates want tool-call arguments as a dict; the API sends them as a JSON string."""
    out = []
    for m in messages:
        m = dict(m)
        if m.get("tool_calls"):
            calls = []
            for tc in m["tool_calls"]:
                fn = dict(tc["function"])
                if isinstance(fn.get("arguments"), str):
                    try:
                        fn["arguments"] = json.loads(fn["arguments"] or "{}")
                    except ValueError:
                        fn["arguments"] = {}
                calls.append({"type": "function", "function": fn})
            m["tool_calls"] = calls
            m["content"] = m.get("content") or ""
        m.pop("tool_call_id", None)
        out.append(m)
    return out


def good_reply(msg: dict) -> bool:
    """Spoken replies must be short, plain and ask at most one question."""
    if msg.get("tool_calls"):
        return all(tc["function"].get("name") for tc in msg["tool_calls"])
    text = (msg.get("content") or "").strip()
    if not text or len(text) > MAX_REPLY_CHARS or BAD_REPLY.search(text):
        return False
    return text.count("?") <= 1 and (text.count("?") == 0 or text.rstrip().endswith("?") or text.rstrip()[-2:] in ("?\"", "?'"))


def examples_from_call(call: dict) -> list[dict]:
    """Training examples from one saved simulator call; empty if the call wasn't a clean success."""
    if call.get("outcome") != "success":
        return []
    messages = call.get("messages") or []
    if len(messages) < 4:
        return []
    tools = openai_tools()
    out = []
    for i, msg in enumerate(messages):
        if i < 2 or msg.get("role") != "assistant":  # 0 = system prompt, 1 = the fixed greeting
            continue
        if not good_reply(msg):
            continue
        prompt = tidy(messages[:i], HISTORY_MESSAGES)
        out.append({
            "sid": call.get("sid", ""),
            "prompt": with_dict_arguments(prompt),
            "completion": with_dict_arguments([msg])[0],
            "tools": tools,
        })
    return out


def load_calls(paths: list[Path]) -> list[dict]:
    calls = []
    for p in paths:
        p = Path(p)
        files = [p] if p.is_file() else sorted(p.rglob("calls.jsonl"))
        for f in files:
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    calls.append({**json.loads(line), "_file": str(f)})
    return calls


def in_validation(sid: str, file: str, frac: float) -> bool:
    """A stable split by call, so the same call never lands in both files."""
    h = int(hashlib.sha1(f"{file}:{sid}".encode()).hexdigest(), 16) % 1000
    return h < frac * 1000


def build(paths: list[Path], val_frac: float = 0.1) -> tuple[list[dict], list[dict], dict]:
    calls = load_calls(paths)
    train, val, seen = [], [], set()
    used = 0
    for c in calls:
        exs = examples_from_call(c)
        if not exs:
            continue
        used += 1
        target = val if in_validation(c.get("sid", ""), c["_file"], val_frac) else train
        for ex in exs:
            key = json.dumps([ex["prompt"][-1], ex["completion"]], sort_keys=True, ensure_ascii=False)
            if key in seen:
                continue
            seen.add(key)
            target.append(ex)
    stats = {"calls_read": len(calls), "calls_used": used, "train": len(train), "val": len(val)}
    return train, val, stats
