"""Keep the chat history sent to the LLM small and well-formed.

Two things go wrong on long calls:
  - A model sometimes emits a tool call with no name or id. Once it is in the history, strict
    providers (Groq's gpt-oss models) reject every later request with a 400, so the call falls
    back to the weakest model. Those entries are removed here.
  - Free tiers allow only a few thousand tokens a minute, and Indian scripts cost several tokens
    per word, so a long history means long waits. Only the recent part is sent.
"""

from __future__ import annotations

import json


def _name(tc: dict) -> str:
    return ((tc.get("function") or {}).get("name") or "").strip()


def drop_broken_tool_calls(messages: list) -> list:
    """Remove tool calls with no name or id, and tool replies that have no matching call."""
    first_pass = []
    for m in messages:
        if isinstance(m, dict) and m.get("role") == "assistant" and m.get("tool_calls"):
            good = [tc for tc in m["tool_calls"] if tc.get("id") and _name(tc)]
            if not good:
                if (m.get("content") or "").strip():
                    first_pass.append({k: v for k, v in m.items() if k != "tool_calls"})
                continue
            if len(good) != len(m["tool_calls"]):
                m = {**m, "tool_calls": good}
        first_pass.append(m)

    known = {tc["id"] for m in first_pass if isinstance(m, dict) and m.get("role") == "assistant"
             for tc in (m.get("tool_calls") or [])}
    return [m for m in first_pass
            if not (isinstance(m, dict) and m.get("role") == "tool" and m.get("tool_call_id") not in known)]


def drop_failed_lookups(messages: list, keep_last: int = 6) -> list:
    """Older tool calls that failed to parse a date add tokens and teach the model to repeat itself."""
    cutoff = max(0, len(messages) - keep_last)
    failed_ids = set()
    for m in messages[:cutoff]:
        if isinstance(m, dict) and m.get("role") == "tool":
            try:
                body = json.loads(m.get("content") or "")
            except (TypeError, ValueError):
                continue
            if isinstance(body, dict) and body.get("ok") is False and "Could not understand" in str(body.get("error", "")):
                failed_ids.add(m.get("tool_call_id"))
    if not failed_ids:
        return messages
    out = []
    for i, m in enumerate(messages):
        if i < cutoff and isinstance(m, dict):
            if m.get("role") == "tool" and m.get("tool_call_id") in failed_ids:
                continue
            if m.get("role") == "assistant" and m.get("tool_calls"):
                calls = [tc for tc in m["tool_calls"] if tc.get("id") not in failed_ids]
                if not calls:
                    continue
                if len(calls) != len(m["tool_calls"]):
                    m = {**m, "tool_calls": calls}
        out.append(m)
    return out


def last_part(messages: list, max_messages: int) -> list:
    """The system message plus the newest `max_messages`, starting at a user turn so no tool reply is orphaned."""
    if max_messages <= 0 or len(messages) <= max_messages:
        return messages
    head = [messages[0]] if messages and isinstance(messages[0], dict) and messages[0].get("role") in ("system", "developer") else []
    body = messages[len(head):]
    tail = body[-max_messages:]
    for i, m in enumerate(tail):
        if isinstance(m, dict) and m.get("role") == "user":
            tail = tail[i:]
            break
    else:
        tail = body[-max_messages:]
    return head + tail


def tidy(messages: list, max_messages: int = 30) -> list:
    return last_part(drop_failed_lookups(drop_broken_tool_calls(messages)), max_messages)
