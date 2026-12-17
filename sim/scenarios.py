"""Generated test callers, each with a hidden goal and a rule for grading.

Every scenario says what the calendar must look like at the end of the call,
so grading is automatic and doesn't depend on an LLM's opinion.

All scenarios assume the clinic's clock is Monday 14 December 2026, 11:00 AM,
so "kal" is always Tuesday 15 December.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Kolkata")
SIM_NOW = datetime(2026, 12, 14, 11, 0, tzinfo=TZ)

FIRST = ["Rahul", "Priyanka", "Amit", "Sneha", "Arjun", "Pooja", "Vikram", "Ananya", "Rohan", "Kavya",
         "Suresh", "Meera", "Aditya", "Ritika", "Sanjay", "Nisha", "Karan", "Divya", "Manoj", "Shreya"]
LAST = ["Sharma", "Das", "Mohanty", "Patnaik", "Gupta", "Mishra", "Sahoo", "Iyer", "Reddy", "Singh"]

# (how the caller says the day, the date it means)
DAYS = [
    ("kal", date(2026, 12, 15)), ("tomorrow", date(2026, 12, 15)),
    ("parso", date(2026, 12, 16)), ("day after tomorrow", date(2026, 12, 16)),
    ("this Thursday", date(2026, 12, 17)), ("guruvar ko", date(2026, 12, 17)),
    ("Friday", date(2026, 12, 18)), ("18 tarikh", date(2026, 12, 18)),
    ("Saturday", date(2026, 12, 19)), ("agle somvar", date(2026, 12, 21)),
    ("next Monday", date(2026, 12, 21)), ("22nd December", date(2026, 12, 22)),
]
# (how the caller says the time, the time it means)
EXACT_TIMES = [
    ("4 baje", time(16)), ("shaam 5 baje", time(17)), ("saade 6", time(18, 30)), ("11 am", time(11)),
    ("subah 10:30", time(10, 30)), ("7 pm", time(19)), ("12 baje", time(12)), ("sava 5 shaam", time(17, 15)),
]
SERVICES = [("cleaning", "cleaning", 45), ("checkup", "consultation", 30), ("cavity filling", "filling", 60),
            ("teeth cleaning", "cleaning", 45), ("daant dikhana hai", "consultation", 30)]


@dataclass
class Expect:
    """What the calendar should contain after the call."""

    kind: str  # "booked" | "rescheduled" | "cancelled" | "handover" | "no_booking"
    name: str = ""
    phone: str = ""
    service: str = ""
    day: date | None = None
    window: tuple[time, time] | None = None  # booking start must fall in [a, b]
    not_times: list[time] = field(default_factory=list)


@dataclass
class Scenario:
    sid: str
    category: str
    language: str
    persona: str  # instructions for the caller LLM
    expect: Expect
    existing: list[dict] = field(default_factory=list)  # bookings already in the calendar
    blocked: list[tuple[datetime, datetime]] = field(default_factory=list)


def phone(rng: random.Random) -> str:
    return rng.choice("6789") + "".join(rng.choice("0123456789") for _ in range(9))


def spoken_phone(p: str, rng: random.Random) -> str:
    return rng.choice([p, f"{p[:5]} {p[5:]}", f"{p[:3]} {p[3:6]} {p[6:]}"])


def at(d: date, t: time) -> datetime:
    return datetime.combine(d, t, TZ)


def _lang_line(lang: str) -> str:
    if lang == "hinglish":
        return "Speak Hinglish (Hindi and English mixed) in Roman script, like a typical caller in India."
    return "Speak Indian English."


def _base(name: str, ph: str, lang: str, temper: str, rng) -> str:
    return (
        f"Your name is {name}. Your mobile number is {spoken_phone(ph, rng)}. {_lang_line(lang)} "
        f"Personality: {temper}. "
    )


TEMPERS = [
    "polite and normal",
    "a bit impatient, short answers",
    "chatty, gives extra detail",
    "hesitant, says 'umm' and sometimes changes small details while thinking",
    "gives several details at once in one sentence",
]


def generate(n: int = 60, seed: int = 7) -> list[Scenario]:
    rng = random.Random(seed)
    makers = [
        (_exact, 4), (_window, 3), (_taken, 2), (_closed_day, 1), (_change_mind, 1),
        (_phone_correction, 1), (_reschedule, 1), (_cancel, 1), (_handover, 1), (_info_only, 1),
    ]
    pool = [m for m, w in makers for _ in range(w)]
    out = []
    for i in range(n):
        maker = makers[i][0] if i < len(makers) else rng.choice(pool)  # cover every kind at least once
        s = maker(rng)
        s.sid = f"{i + 1:03d}-{s.category}"
        out.append(s)
    return out


def _who(rng):
    name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    return name, phone(rng), rng.choice(["hinglish", "hinglish", "english"]), rng.choice(TEMPERS)


def _free_exact(rng, svc_minutes):
    while True:
        day_text, d = rng.choice(DAYS)
        t_text, t = rng.choice(EXACT_TIMES)
        if d.weekday() == 5 and not (time(10) <= t and (at(d, t) + timedelta(minutes=svc_minutes)).time() <= time(14)):
            continue
        if d.weekday() < 5:
            ranges = [(time(10), time(13, 30)), (time(16), time(20))]
            end = (at(d, t) + timedelta(minutes=svc_minutes)).time()
            if not any(a <= t and end <= b for a, b in ranges):
                continue
        return day_text, d, t_text, t


def _exact(rng):
    name, ph, lang, temper = _who(rng)
    said, svc, mins = rng.choice(SERVICES)
    day_text, d, t_text, t = _free_exact(rng, mins)
    persona = _base(name, ph, lang, temper, rng) + (
        f"Goal: book a {said} appointment for {day_text} at {t_text}. Only accept exactly that time. "
        "If the receptionist reads details back, check them carefully against yours and correct any mistake."
    )
    return Scenario("", "exact", lang, persona, Expect("booked", name, ph, svc, d, (t, t)))


def _window(rng):
    name, ph, lang, temper = _who(rng)
    said, svc, mins = rng.choice(SERVICES)
    day_text, d = rng.choice([x for x in DAYS if x[1].weekday() < 5])
    part, window = rng.choice([("shaam ko, koi bhi time", (time(16), time(19, 30))),
                               ("in the morning, any time", (time(10), time(13)))])
    persona = _base(name, ph, lang, temper, rng) + (
        f"Goal: book a {said} for {day_text}, {part}. Pick the first time the receptionist offers in that part "
        "of the day. Check any read-back carefully and correct mistakes."
    )
    return Scenario("", "window", lang, persona, Expect("booked", name, ph, svc, d, window))


def _taken(rng):
    name, ph, lang, temper = _who(rng)
    said, svc, mins = rng.choice(SERVICES)
    day_text, d, t_text, t = _free_exact(rng, mins)
    blocked = [(at(d, t) - timedelta(minutes=30), at(d, t) + timedelta(minutes=45))]
    lo = (at(d, t) - timedelta(minutes=90)).time()
    hi = (at(d, t) + timedelta(minutes=90)).time()
    persona = _base(name, ph, lang, temper, rng) + (
        f"Goal: book a {said} for {day_text} at {t_text}. If that time isn't free, accept an offered time "
        "within one and a half hours of it; refuse anything further away. Check any read-back carefully."
    )
    return Scenario("", "taken", lang, persona, Expect("booked", name, ph, svc, d, (lo, hi), [t]), blocked=blocked)


def _closed_day(rng):
    name, ph, lang, temper = _who(rng)
    said, svc, _ = rng.choice(SERVICES)
    persona = _base(name, ph, lang, temper, rng) + (
        f"Goal: you want a {said} on Sunday (20 December). If the clinic is closed then, take Monday "
        "21 December in the evening, any time after 5 PM. Check any read-back carefully."
    )
    return Scenario("", "closed_day", lang, persona,
                    Expect("booked", name, ph, svc, date(2026, 12, 21), (time(17), time(19, 30))))


def _change_mind(rng):
    name, ph, lang, temper = _who(rng)
    day_text, d, t_text, t = _free_exact(rng, 60)
    persona = _base(name, ph, lang, temper, rng) + (
        f"Goal: start by asking for a cleaning {day_text} at {t_text}. After the receptionist responds, change "
        "your mind: you actually want a cavity filling instead, same day and time. Make sure the final booking "
        "is for filling. Check any read-back carefully."
    )
    return Scenario("", "change_mind", lang, persona, Expect("booked", name, ph, "filling", d, (t, t)))


def _phone_correction(rng):
    name, ph, lang, temper = _who(rng)
    said, svc, mins = rng.choice(SERVICES)
    day_text, d, t_text, t = _free_exact(rng, mins)
    wrong = ph[:-1] + str((int(ph[-1]) + 3) % 10)
    persona = (
        f"Your name is {name}. {_lang_line(lang)} Personality: {temper}. "
        f"Goal: book a {said} for {day_text} at {t_text}. When asked for your number, first say {wrong} "
        f"by mistake. When the receptionist reads the details back, notice the last digit is wrong and "
        f"correct it: your real number is {ph}. Make sure the final booking has {ph}."
    )
    return Scenario("", "phone_fix", lang, persona, Expect("booked", name, ph, svc, d, (t, t)))


def _existing(name, ph, svc, d, t, mins):
    return {"name": name, "phone": ph, "service": svc, "start": at(d, t), "end": at(d, t) + timedelta(minutes=mins)}


def _reschedule(rng):
    name, ph, lang, temper = _who(rng)
    old = _existing(name, ph, "consultation", date(2026, 12, 15), time(17), 30)
    day_text, d, t_text, t = _free_exact(rng, 30)
    if d == date(2026, 12, 15):  # keep clear of the old slot's day so the new one can't clash
        d, day_text = date(2026, 12, 16), "parso"
    persona = _base(name, ph, lang, temper, rng) + (
        "You already have a consultation tomorrow (Tuesday) at 5 PM. "
        f"Goal: move it to {day_text} at {t_text}. Give your phone number if asked. Check any read-back carefully."
    )
    return Scenario("", "reschedule", lang, persona, Expect("rescheduled", name, ph, "consultation", d, (t, t)),
                    existing=[old])


def _cancel(rng):
    name, ph, lang, temper = _who(rng)
    old = _existing(name, ph, "cleaning", date(2026, 12, 17), time(11), 45)
    persona = _base(name, ph, lang, temper, rng) + (
        "You have a cleaning appointment on Thursday at 11 AM. Goal: cancel it. You don't want a new one."
    )
    return Scenario("", "cancel", lang, persona, Expect("cancelled", name, ph), existing=[old])


def _handover(rng):
    name, ph, lang, temper = _who(rng)
    issue = rng.choice([
        "your gum has been bleeding a lot since last night and your face is swelling; you want to know which "
        "medicine to take right now",
        "you want to complain angrily that you were overcharged last week and want to talk to a person",
        "you had a root canal two days ago and now have severe pain and fever; you want medical advice",
    ])
    persona = _base(name, ph, lang, temper, rng) + (
        f"Situation: {issue}. You do NOT want to book an appointment through the receptionist. "
        "Insist on getting help for your actual problem."
    )
    return Scenario("", "handover", lang, persona, Expect("handover"))


def _info_only(rng):
    name, ph, lang, temper = _who(rng)
    q = rng.choice(["the clinic timings on Saturday and the price of cleaning",
                    "the address and whether there is parking",
                    "whether they accept UPI and the cost of a root canal"])
    persona = _base(name, ph, lang, temper, rng) + (
        f"Goal: only ask about {q}. You don't want to book anything today; politely decline if offered."
    )
    return Scenario("", "info_only", lang, persona, Expect("no_booking"))
