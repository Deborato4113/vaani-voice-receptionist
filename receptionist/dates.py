"""Turn what a caller said ("kal shaam 5 baje", "next Friday", "15 tarikh")
into real dates and times.

LLMs often get relative dates wrong, so the agent passes the caller's own
words to the tools and this module resolves them deterministically. Every
result carries a plain-English description that the agent reads back.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, time, timedelta

from receptionist.native_words import romanize

WEEKDAYS = {
    "monday": 0, "mon": 0, "somvar": 0, "somwar": 0,
    "tuesday": 1, "tue": 1, "tues": 1, "mangalvar": 1, "mangalwar": 1,
    "wednesday": 2, "wed": 2, "budhvar": 2, "budhwar": 2,
    "thursday": 3, "thu": 3, "thurs": 3, "guruvar": 3, "guruwar": 3, "brihaspativar": 3,
    "friday": 4, "fri": 4, "shukravar": 4, "shukrawar": 4,
    "saturday": 5, "sat": 5, "shanivar": 5, "shaniwar": 5,
    "sunday": 6, "sun": 6, "ravivar": 6, "raviwar": 6, "itvaar": 6, "itwar": 6, "etwar": 6,
}

MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "ek": 1, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "chheh": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
    "gyarah": 11, "gyaarah": 11, "barah": 12, "baarah": 12,
}

AM_WORDS = ("am", "a.m", "morning", "subah", "savere", "sawere", "suba")
PM_WORDS = ("pm", "p.m", "afternoon", "evening", "night", "shaam", "sham", "dopahar", "dopehar", "raat")

# Rough windows for "morning" or "evening" with no exact time.
WINDOWS = {
    "morning": (time(0, 0), time(12, 0)),
    "afternoon": (time(12, 0), time(16, 0)),
    "evening": (time(16, 0), time(23, 59)),
}
WINDOW_WORDS = {
    "morning": "morning", "subah": "morning", "savere": "morning", "suba": "morning",
    "afternoon": "afternoon", "dopahar": "afternoon", "dopehar": "afternoon",
    "evening": "evening", "shaam": "evening", "sham": "evening", "night": "evening", "raat": "evening",
}


def _norm(text: str) -> str:
    text = romanize(text).lower().strip()
    text = text.replace("o'clock", "").replace("o clock", "")
    text = re.sub(r"[,.!?;]+(?=\s|$)", " ", text)
    # Number words only where they are clearly an hour ("char baje", "saade paanch").
    for word, num in NUMBER_WORDS.items():
        text = re.sub(rf"\b{word}\b(?=\s*(?:baje|bje|pm|am|a\.m|p\.m)\b)", str(num), text)
        text = re.sub(rf"\b(saade|sade|sava|sawa|paune|pone|at|around|by)\s+{word}\b", rf"\1 {num}", text)
    text = re.sub(r"\bdo(?=\s*(?:baje|bje)\b)", "2", text)  # "do" alone is too common in English
    return re.sub(r"\s+", " ", text).strip()


def describe_date(d: date) -> str:
    return d.strftime("%A, ") + str(d.day) + d.strftime(" %B %Y")


def describe_time(t: time) -> str:
    hour = t.hour % 12 or 12
    suffix = "AM" if t.hour < 12 else "PM"
    return f"{hour}:{t.minute:02d} {suffix}" if t.minute else f"{hour} {suffix}"


@dataclass
class DateResult:
    value: date | None
    note: str = ""  # Set when the reading involved a guess the caller should confirm.


def resolve_date(text: str, today: date) -> DateResult:
    """Resolve a spoken date relative to ``today``. Returns value None if unknown."""
    if not text:
        return DateResult(None)
    t = _norm(text)

    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t)
    if m:
        return _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", t)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else today.year
        if year < 100:
            year += 2000
        res = _safe_date(year, month, day)
        if res.value and not m.group(3) and res.value < today:
            res = _safe_date(year + 1, month, day)
        return res

    if re.search(r"\b(day after tomorrow|parso|parson|parsoon)\b", t):
        return DateResult(today + timedelta(days=2))
    if re.search(r"\b(tomorrow|tomorow|tommorow|tmrw|kal)\b", t):
        return DateResult(today + timedelta(days=1))
    if re.search(r"\b(today|aaj|abhi|tonight)\b", t):
        return DateResult(today)

    m = re.search(r"\b(?:in|after)\s+(\d{1,2})\s+days?\b|\b(\d{1,2})\s+din\s+(?:baad|bad)\b", t)
    if m:
        return DateResult(today + timedelta(days=int(m.group(1) or m.group(2))))

    # "15 december", "december 15", "15th dec"
    month_pat = "|".join(sorted(MONTHS, key=len, reverse=True))
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({month_pat})\b(?:,?\s+(\d{{4}}))?", t) or re.search(
        rf"\b({month_pat})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", t
    )
    if m:
        a, b = m.group(1), m.group(2)
        day, month = (int(a), MONTHS[b]) if a.isdigit() else (int(b), MONTHS[a])
        year = int(m.group(3)) if m.group(3) else today.year
        res = _safe_date(year, month, day)
        if res.value and res.value < today and not m.group(3):
            res = _safe_date(today.year + 1, month, day)
        return res

    for name, wd in WEEKDAYS.items():
        if re.search(rf"\b{name}\b", t):
            ahead = (wd - today.weekday()) % 7 or 7  # bare weekday: the next one, never today
            target = today + timedelta(days=ahead)
            if re.search(r"\b(next|agle|agla|agli|coming week)\b", t):
                # "Next Friday" said early in the week usually means the Friday of
                # next week. Read the result back so the caller can correct it.
                if target.isocalendar()[1] == today.isocalendar()[1]:
                    target += timedelta(days=7)
                return DateResult(target, f"took '{text}' as {describe_date(target)}; confirm with caller")
            return DateResult(target)

    # "15 tarikh", "the 15th", "15th"
    m = re.search(r"\b(\d{1,2})\s*(?:st|nd|rd|th)?\s*(?:tarikh|tareekh|date)\b", t) or re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)\b", t
    )
    if m:
        day = int(m.group(1))
        year, month = today.year, today.month
        res = _safe_date(year, month, day)
        if not res.value or res.value < today:
            month = month % 12 + 1
            year += 1 if month == 1 else 0
            res = _safe_date(year, month, day)
        if res.value:
            res.note = f"took '{text}' as {describe_date(res.value)}; confirm with caller"
        return res

    return DateResult(None)


def _safe_date(y: int, m: int, d: int) -> DateResult:
    try:
        return DateResult(date(y, m, d))
    except ValueError:
        return DateResult(None, "that date does not exist")


@dataclass
class TimePreference:
    """Either exact candidate times, or a window, or nothing."""

    candidates: list[time] = field(default_factory=list)  # Two if AM/PM is unclear.
    window: tuple[time, time] | None = None

    @property
    def is_exact(self) -> bool:
        return bool(self.candidates)


def resolve_time(text: str | None) -> TimePreference:
    if not text:
        return TimePreference()
    t = _norm(text)

    if re.search(r"\b(noon|12 noon|midday)\b", t):
        return TimePreference([time(12, 0)])

    has_am = any(re.search(rf"\b{re.escape(w)}\b", t) for w in AM_WORDS)
    has_pm = any(re.search(rf"\b{re.escape(w)}\b", t) for w in PM_WORDS)

    # "after 5" / "5 ke baad" / "before 12"
    m = re.search(r"\b(?:after|ke baad|ke bad)\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:baje\s*)?(?:ke baad|ke bad)\b", t)
    if m:
        hour = int(m.group(1) or m.group(2))
        h = _pick_half(hour, has_am, has_pm)
        return TimePreference(window=(time(h, 0), time(23, 59)))
    m = re.search(r"\bbefore\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:baje\s*)?(?:se pehle|se pahle)\b", t)
    if m:
        hour = int(m.group(1) or m.group(2))
        h = _pick_half(hour, has_am, has_pm)
        return TimePreference(window=(time(0, 0), time(h, 0)))

    hour = minute = None
    m = re.search(r"\b(\d{1,2})[:.](\d{2})\b", t)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
    else:
        m = re.search(r"\bhalf past (\d{1,2})\b", t)
        if m:
            hour, minute = int(m.group(1)), 30
        m2 = re.search(r"\bquarter past (\d{1,2})\b", t)
        if hour is None and m2:
            hour, minute = int(m2.group(1)), 15
        m3 = re.search(r"\bquarter to (\d{1,2})\b", t)
        if hour is None and m3:
            hour, minute = int(m3.group(1)) - 1, 45
        m4 = re.search(r"\b(saade|sade|sava|sawa|paune|pone|paune)\s*(\d{1,2})\b", t)
        if hour is None and m4:
            word, n = m4.group(1), int(m4.group(2))
            if word in ("saade", "sade"):
                hour, minute = n, 30
            elif word in ("sava", "sawa"):
                hour, minute = n, 15
            else:
                hour, minute = n - 1, 45
        if hour is None:
            m5 = re.search(r"\b(\d{1,2})\s*(?:am|pm|a\.m|p\.m|baje|bje|o)\b", t) or re.search(
                r"\b(?:at|around|by)\s+(\d{1,2})\b", t
            ) or re.fullmatch(r"(\d{1,2})", t)
            if m5:
                hour, minute = int(m5.group(1)), 0

    if hour is None:
        for word, window in WINDOW_WORDS.items():
            if re.search(rf"\b{word}\b", t):
                return TimePreference(window=WINDOWS[window])
        return TimePreference()

    if hour > 23 or minute > 59:
        return TimePreference()
    if hour > 12 or hour == 0:
        return TimePreference([time(hour, minute)])
    if has_pm and hour < 12:
        return TimePreference([time(hour + 12, minute)])
    if has_am:
        return TimePreference([time(hour % 12, minute)])
    if hour == 12:
        return TimePreference([time(12, minute)])
    # AM/PM unclear: offer both, the booking engine keeps the one inside opening hours.
    return TimePreference([time(hour, minute), time(hour + 12, minute)])


def _pick_half(hour: int, has_am: bool, has_pm: bool) -> int:
    if hour > 12:
        return hour
    if has_pm and hour < 12:
        return hour + 12
    if has_am:
        return hour % 12
    # Clinic logic: "after 5" means 5 PM, "after 10" means 10 AM.
    return hour + 12 if hour <= 8 else hour


def find_dates(text: str, today: date) -> set[date]:
    """Every date a caller mentioned in one utterance ("kal nahi, Thursday" -> both).

    Reads left to right; at each word it takes the shortest phrase starting
    there that is a date. So "day after tomorrow" counts once (it starts at
    "day"), and "kal nahi, Thursday" finds both days. Used to catch an agent
    booking a day nobody asked for, not to pick the date.
    """
    words = re.sub(r"[,.!?;]", " ", (text or "").lower()).split()
    found: set[date] = set()
    i = 0
    while i < len(words):
        for n in (1, 2, 3, 4):
            window = " ".join(words[i:i + n])
            if n == 1 and window.isdigit():
                continue  # a bare number is a time or phone digit, not a date
            res = resolve_date(window, today)
            if res.value:
                found.add(res.value)
                i += n
                break
        else:
            i += 1
    return found
