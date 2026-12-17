"""Tool definitions shared by the live voice bot and the call simulator.

Both use exactly these schemas and this dispatcher, so the simulator measures
the same behaviour the caller gets.
"""

from __future__ import annotations

import inspect
import json
from typing import Any

from .booking import BookingEngine

TOOLS: list[dict[str, Any]] = [
    # Descriptions are kept short on purpose: they are sent with every LLM request,
    # and on Groq's free tier every token counts against the per-minute limit.
    {
        "name": "check_availability",
        "description": "Free times for a service on a day. Call before offering any time.",
        "properties": {
            "service": {"type": "string"},
            "date": {"type": "string", "description": "What the caller said for the day, in English or Roman letters, e.g. 'kal', 'parso', 'agle somvar', 'Tuesday', '15 December'. Never a date you worked out."},
            "time_preference": {"type": "string", "description": "Any time the caller mentioned, e.g. 'shaam 5 baje', 'morning'"},
        },
        "required": ["service", "date"],
    },
    {
        "name": "prepare_booking",
        "description": "Hold a slot. Returns read_back to say to the caller. Doesn't book yet.",
        "properties": {
            "name": {"type": "string", "description": "As the caller said it, plus any letters they spelled, e.g. 'Chaudhri, C H A U D H U R Y'"},
            "phone": {"type": "string", "description": "Exactly as the caller said it (digits or words)"},
            "service": {"type": "string"},
            "date": {"type": "string"},
            "time": {"type": "string", "description": "e.g. '4:30 PM'"},
            "replaces_booking_id": {"type": "string", "description": "Only when moving an existing appointment: its booking_id from find_booking. The old one is cancelled on confirm."},
        },
        "required": ["name", "phone", "service", "date", "time"],
    },
    {
        "name": "confirm_booking",
        "description": "Book it, only after the caller said yes to the read_back.",
        "properties": {"hold_id": {"type": "string"}},
        "required": ["hold_id"],
    },
    {
        "name": "find_booking",
        "description": "Caller's upcoming bookings by phone. Use first when they want to change or cancel.",
        "properties": {"phone": {"type": "string"}},
        "required": ["phone"],
    },
    {
        "name": "cancel_booking",
        "description": "Cancel a booking the caller confirmed.",
        "properties": {"booking_id": {"type": "string"}, "phone": {"type": "string"}},
        "required": ["booking_id", "phone"],
    },
    {
        "name": "business_info",
        "description": "Clinic facts: hours, prices, address, services, parking, payment, insurance.",
        "properties": {"topic": {"type": "string"}},
        "required": ["topic"],
    },
    {
        "name": "transfer_to_human",
        "description": "Hand to staff: medical questions, emergencies, complaints, asks for a person, or same step failed twice.",
        "properties": {"reason": {"type": "string"}},
        "required": ["reason"],
    },
]

TOOL_NAMES = [t["name"] for t in TOOLS]


def openai_tools() -> list[dict]:
    """OpenAI-style tool list (used by the simulator; Groq accepts the same format)."""
    return [
        {"type": "function", "function": {"name": t["name"], "description": t["description"],
                                          "parameters": {"type": "object", "properties": t["properties"],
                                                         "required": t["required"]}}}
        for t in TOOLS
    ]


def pipecat_tools():
    """Pipecat ToolsSchema built from the same definitions."""
    from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
    from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema

    return ToolsSchema(standard_tools=[
        FunctionSchema(name=t["name"], description=t["description"], properties=t["properties"], required=t["required"])
        for t in TOOLS
    ])


def call_tool(engine: BookingEngine, name: str, args: dict | str | None) -> dict:
    """Run a tool safely. Bad arguments come back as an error the LLM can fix."""
    if isinstance(args, str):
        try:
            args = json.loads(args or "{}")
        except json.JSONDecodeError:
            return {"ok": False, "error": "Arguments were not valid JSON."}
    args = args or {}
    if name not in TOOL_NAMES:
        return {"ok": False, "error": f"Unknown tool {name}."}
    fn = getattr(engine, name)
    accepted = set(inspect.signature(fn).parameters)
    clean = {k: (str(v) if v is not None else None) for k, v in args.items() if k in accepted}
    missing = [p for p, prm in inspect.signature(fn).parameters.items()
               if prm.default is inspect.Parameter.empty and p not in clean]
    if missing:
        return {"ok": False, "error": f"Missing: {', '.join(missing)}. Ask the caller."}
    try:
        return fn(**clean)
    except Exception as e:  # never crash the call because of one bad tool call
        engine.log.add("tool_error", tool=name, error=repr(e))
        return {"ok": False, "error": "Something went wrong. Apologise and offer to transfer to staff."}
