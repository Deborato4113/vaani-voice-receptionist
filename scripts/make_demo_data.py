"""Fill a separate folder with a realistic day of sample calls and bookings, for screenshots
and demos of the dashboard. Your real logs are not touched.

    python scripts/make_demo_data.py              # writes demo/
    cd dashboard
    $env:VAANI_DIR="..\\demo"; npm run dev        # PowerShell  (bash: VAANI_DIR=../demo npm run dev)
"""

from __future__ import annotations

import json
import random
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from receptionist.calendars import Booking, make_booking_id  # noqa: E402

TZ = ZoneInfo("Asia/Kolkata")
MINUTES = {"consultation": 30, "cleaning": 45, "filling": 60, "root canal": 90, "extraction": 45}


def clock(d: datetime) -> str:
    """'4:30 PM', without a leading zero (the usual strftime way doesn't work on Windows)."""
    return f"{d.hour % 12 or 12}:{d:%M %p}"


def at(day: datetime, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def booking(name, phone, service, start) -> Booking:
    return Booking(make_booking_id(phone, start), name, phone, service, start,
                   start + timedelta(minutes=MINUTES[service]))


def tool_call(i, name, args):
    return {"role": "assistant", "content": "",
            "tool_calls": [{"id": f"call_{i}", "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)}}]}


def tool_result(i, result):
    return {"role": "tool", "tool_call_id": f"call_{i}", "content": json.dumps(result)}


def say(role, text):
    return {"role": role, "content": text}


def booking_call(b: Booking, opening: str, pick: str, extra: list | None = None) -> tuple[list, list]:
    day = f"{b.start:%A} {b.start.day} {b.start:%B}"
    t = f"{clock(b.start)}"
    spelled = " ".join(b.name.split()[-1].upper())
    msgs = [
        say("assistant", "Namaste, Sunrise Dental Clinic, this is Priya. How can I help you?"),
        say("user", opening),
        tool_call(1, "check_availability", {"service": b.service, "date": f"{b.start:%Y-%m-%d}"}),
        tool_result(1, {"date": day, "free": [t, "12:15 PM", "4:30 PM"]}),
        say("assistant", f"On {day} I have {t}, 12:15 PM or 4:30 PM. Which suits you?"),
        say("user", pick),
        say("assistant", "Sure. May I have your full name and phone number?"),
        say("user", f"{b.name}, {b.name.split()[-1]} spelled {spelled}. Number is {b.phone[:5]} {b.phone[5:]}."),
        tool_call(2, "prepare_booking", {"name": f"{b.name} ({spelled})", "phone": b.phone, "service": b.service,
                                         "date": f"{b.start:%Y-%m-%d}", "time": f"{b.start:%H:%M}"}),
        tool_result(2, {"hold_id": "h1", "read_back": f"{b.service} on {day} at {t} for {b.name}"}),
        say("assistant", f"Let me confirm: a {b.service} on {day} at {t}, for {b.name}, "
                         f"phone {b.phone[:5]} {b.phone[5:]}. Shall I book it?"),
        say("user", "Yes please."),
        tool_call(3, "confirm_booking", {"hold_id": "h1"}),
        tool_result(3, {"booked": True, "booking_id": b.booking_id}),
        say("assistant", "Done, you're booked. You'll get a confirmation message shortly. Anything else?"),
        say("user", "No, that's all. Thank you."),
        say("assistant", "Thank you for calling Sunrise Dental. Take care!"),
    ] + (extra or [])
    events = [{"kind": "prepared", "hold_id": "h1", "booking": b.to_json()},
              {"kind": "booked", "booking": b.to_json(), "replaced": None}]
    return msgs, events


def main() -> None:
    random.seed(7)
    out = ROOT / "demo"
    if out.exists():
        shutil.rmtree(out)
    (out / "logs" / "calls").mkdir(parents=True)
    shutil.copy(ROOT / "business.json", out / "business.json")

    now = datetime.now(TZ)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if today.weekday() == 6:  # Sunday: the clinic is closed, show Monday instead
        today += timedelta(days=1)

    people = [
        ("Deborato Chaudhury", "9871234560", "cleaning", "10:00"),
        ("Ananya Mishra", "9437012345", "consultation", "10:45"),
        ("Rakesh Sahu", "9861122334", "filling", "11:30"),
        ("Sneha Patnaik", "7008123456", "root canal", "16:00"),
        ("Imran Khan", "9938456712", "extraction", "18:30"),
        ("Pooja Das", "8018234567", "consultation", "19:15"),
    ]
    todays = [booking(n, p, s, at(today, t)) for n, p, s, t in people]
    later = [
        booking("Subhashree Behera", "9090123456", "cleaning", at(today + timedelta(days=1), "10:30")),
        booking("Arjun Mohanty", "9777012345", "consultation", at(today + timedelta(days=1), "17:00")),
        booking("Lipsa Nayak", "9124567890", "filling", at(today + timedelta(days=2), "11:00")),
        booking("Kunal Agarwal", "9853001122", "root canal", at(today + timedelta(days=3), "16:30")),
        booking("Meera Iyer", "9348765432", "cleaning", at(today + timedelta(days=5), "12:00")),
    ]
    (out / "logs" / "bookings.json").write_text(json.dumps([b.to_json() for b in todays + later], indent=2))

    # Calls over the last day, newest last. Times are spread over the previous evening and night.
    stamps = [now - timedelta(hours=h, minutes=random.randint(0, 50)) for h in (20, 18, 15, 13, 9, 6, 3, 1)]
    calls = []
    calls.append(booking_call(todays[0], "Hi, I'd like to get my teeth cleaned.", "10 AM works."))
    calls.append(booking_call(later[0], "Kal subah cleaning ka appointment mil sakta hai?", "10:30 theek hai."))
    calls.append(booking_call(todays[3], "I need a root canal, the doctor told me last week.", "4 PM please."))

    moved_from = booking("Rakesh Sahu", "9861122334", "filling", at(today + timedelta(days=1), "12:00"))
    msgs, events = booking_call(todays[2], "I want to move my filling appointment to tomorrow... sorry, to today.",
                                "11:30 is fine.")
    msgs.insert(2, tool_call(0, "find_booking", {"phone": "9861122334"}))
    msgs.insert(3, tool_result(0, {"bookings": [moved_from.to_json()]}))
    events[-1]["replaced"] = moved_from.booking_id
    calls.append((msgs, events))

    cancelled = booking("Rohit Jena", "9439988776", "consultation", at(today + timedelta(days=2), "17:30"))
    calls.append(([
        say("assistant", "Namaste, Sunrise Dental Clinic, this is Priya. How can I help you?"),
        say("user", "Mera Wednesday ka appointment cancel karna hai."),
        tool_call(1, "find_booking", {"phone": "9439988776"}),
        tool_result(1, {"bookings": [cancelled.to_json()]}),
        say("assistant", f"I see a consultation on {cancelled.start:%A} at 5:30 PM for Rohit Jena. Shall I cancel it?"),
        say("user", "Haan, cancel kar do."),
        tool_call(2, "cancel_booking", {"booking_id": cancelled.booking_id}),
        tool_result(2, {"cancelled": True}),
        say("assistant", "It's cancelled. Would you like to pick another day?"),
        say("user", "Nahi, baad mein call karunga. Thank you."),
    ], [{"kind": "cancelled", "booking_id": cancelled.booking_id}]))

    calls.append(([
        say("assistant", "Namaste, Sunrise Dental Clinic, this is Priya. How can I help you?"),
        say("user", "Do you take cashless insurance? And is there parking?"),
        tool_call(1, "business_info", {"topic": "insurance"}),
        tool_result(1, {"insurance": "Itemised bills for claims, no cashless.", "parking": "Free basement parking."}),
        say("assistant", "We give itemised bills you can claim with your insurer, but we don't do cashless. "
                         "And yes, there's free parking in the basement."),
        say("user", "Okay, thanks."),
    ], []))

    calls.append(([
        say("assistant", "Namaste, Sunrise Dental Clinic, this is Priya. How can I help you?"),
        say("user", "My bill from last visit seems wrong, I was charged twice. I want to talk to someone."),
        say("assistant", "I'm sorry about that. Billing questions are best handled by our staff. "
                         "Let me connect you to a person."),
        tool_call(1, "transfer_to_human", {"reason": "billing dispute, charged twice"}),
        tool_result(1, {"transferring": True}),
    ], [{"kind": "handover", "reason": "billing dispute, charged twice"}]))

    calls.append(([
        say("assistant", "Namaste, Sunrise Dental Clinic, this is Priya. How can I help you?"),
        say("user", "Hello? Is the doctor available on Sunday?"),
        say("assistant", "We're closed on Sundays. We're open Monday to Saturday from 10 AM. "
                         "Would you like me to book a time?"),
        say("user", "I'll think about it and call back."),
    ], []))

    for stamp, (msgs, events) in zip(stamps, calls):
        cid = f"{stamp:%Y%m%d-%H%M%S}-{random.randrange(16**6):06x}"
        (out / "logs" / "calls" / f"{cid}.json").write_text(json.dumps({"messages": msgs, "events": events}, indent=2))

    with (out / "logs" / "latency.jsonl").open("w") as f:
        for _ in range(160):
            total = round(random.lognormvariate(0.05, 0.35), 3)
            f.write(json.dumps({"total_secs": total}) + "\n")

    with (out / "logs" / "messages.log").open("w") as f:
        for stamp, b in zip(stamps, [todays[0], later[0], todays[3], todays[2]]):
            f.write(json.dumps({"ts": (stamp + timedelta(minutes=3)).isoformat(timespec="seconds"),
                                "channel": "console", "to": b.phone, "ok": True,
                                "text": f"Sunrise Dental: your {b.service} is booked for "
                                        f"{b.start:%a %d %b} at {clock(b.start)}. Reply or call to change."}) + "\n")

    print(f"Demo data written to {out}")


if __name__ == "__main__":
    main()
