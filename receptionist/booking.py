"""The booking engine: every rule that decides whether a booking is valid.

The LLM only collects details and talks. This code checks opening hours,
past dates, slot length, clashes and phone numbers, and it creates the
booking. A booking needs two calls, prepare then confirm, so the agent has
to read the details back and get a "yes" before anything is written.
"""

from __future__ import annotations

import difflib
import itertools
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .calendars import Booking, Calendar, SlotTakenError, make_booking_id
from .dates import describe_date, describe_time, find_dates, resolve_date, resolve_time
from .languages import NAMES as LANGUAGE_NAMES
from .native_words import romanize

BN_DAYS = ["সোমবার", "মঙ্গলবার", "বুধবার", "বৃহস্পতিবার", "শুক্রবার", "শনিবার", "রবিবার"]
BN_MONTHS = ["জানুয়ারি", "ফেব্রুয়ারি", "মার্চ", "এপ্রিল", "মে", "জুন", "জুলাই", "আগস্ট",
             "সেপ্টেম্বর", "অক্টোবর", "নভেম্বর", "ডিসেম্বর"]
HI_DAYS = ["Somvaar", "Mangalvaar", "Budhvaar", "Guruvaar", "Shukravaar", "Shanivaar", "Ravivaar"]
from .names import (apply_spelling, clean_name, is_spelling, same_sounding, spell_out, spelled_letters,
                    tidy_name, trailing_label)

DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

DIGIT_WORDS = {
    "zero": "0", "oh": "0", "o": "0", "shunya": "0", "sunya": "0",
    "one": "1", "ek": "1", "two": "2", "do": "2", "three": "3", "teen": "3",
    "four": "4", "char": "4", "chaar": "4", "five": "5", "paanch": "5", "panch": "5",
    "six": "6", "chhe": "6", "che": "6", "seven": "7", "saat": "7",
    "eight": "8", "aath": "8", "nine": "9", "nau": "9",
}
REPEAT_WORDS = {"double": 2, "triple": 3}


def spoken_digits_to_numbers(text: str) -> str:
    """'nine eight double seven' -> '9877'. Only used on phone numbers, so 'do' and 'o' are safe here."""
    out, repeat = [], 1
    for word in re.split(r"[\s,.\-‑]+", text.lower()):
        if word in REPEAT_WORDS:
            repeat = REPEAT_WORDS[word]
            continue
        if word in DIGIT_WORDS:
            out.append(DIGIT_WORDS[word] * repeat)
        elif word.isdigit():
            out.append(word[0] * (repeat - 1) + word if repeat > 1 else word)
        else:
            out.append(word)
        repeat = 1
    return " ".join(out)
HOLD_MINUTES = 10


@dataclass
class Business:
    name: str
    agent_name: str
    timezone: str
    address: str
    slot_step_minutes: int
    max_days_ahead: int
    min_minutes_notice: int
    hours: dict[str, list[list[str]]]
    services: dict[str, dict]
    faq: dict[str, str]
    holidays: dict[str, str] = field(default_factory=dict)  # "2026-12-25": "Christmas"
    special_hours: dict[str, list[list[str]]] = field(default_factory=dict)  # "2026-12-31": [["10:00","13:00"]]

    @staticmethod
    def load(path: str | Path) -> "Business":
        return Business(**json.loads(Path(path).read_text()))

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def open_ranges(self, d: date) -> list[tuple[time, time]]:
        key = d.isoformat()
        if key in self.holidays:
            return []
        ranges = self.special_hours.get(key, self.hours.get(DAY_KEYS[d.weekday()], []))
        return [(time.fromisoformat(a), time.fromisoformat(b)) for a, b in ranges]

    def closed_reason(self, d: date) -> str:
        if d.isoformat() in self.holidays:
            return f"The clinic is closed that day ({self.holidays[d.isoformat()]})."
        return "The clinic is closed that day."

    def upcoming_closures(self, today: date, days: int = 30) -> list[str]:
        out = []
        for key, why in sorted(self.holidays.items()):
            d = date.fromisoformat(key)
            if 0 <= (d - today).days <= days:
                out.append(f"{describe_date(d)}: closed ({why})")
        for key, ranges in sorted(self.special_hours.items()):
            d = date.fromisoformat(key)
            if 0 <= (d - today).days <= days:
                text = ", ".join(f"{describe_time(time.fromisoformat(a))} to {describe_time(time.fromisoformat(b))}"
                                 for a, b in ranges) or "closed"
                out.append(f"{describe_date(d)}: {text}")
        return out

    def hours_summary(self) -> str:
        parts = []
        for key, label in zip(DAY_KEYS, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]):
            ranges = self.hours.get(key, [])
            text = ", ".join(
                f"{describe_time(time.fromisoformat(a))} to {describe_time(time.fromisoformat(b))}" for a, b in ranges
            )
            parts.append(f"{label}: {text or 'closed'}")
        return "; ".join(parts)


@dataclass
class Hold:
    hold_id: str
    booking: Booking
    created: datetime
    replaces: Booking | None = None  # the old appointment this one replaces (reschedule)


@dataclass
class EngineLog:
    """What happened in a call, for evaluation and debugging."""

    events: list[dict] = field(default_factory=list)

    def add(self, kind: str, **data) -> None:
        self.events.append({"kind": kind, **data})


class BookingEngine:
    def __init__(self, business: Business, calendar: Calendar, now: callable | None = None,
                 name_spelling: str = "new"):
        """name_spelling: when the read-back spells the name letter by letter.
        "new" (default): unless this phone number booked before under the same name, "always", or "off"."""
        self.biz = business
        self.cal = calendar
        self.name_spelling = name_spelling
        self._now = now or (lambda: datetime.now(business.tz))
        self._holds: dict[str, Hold] = {}
        self._hold_counter = itertools.count(1)
        self.log = EngineLog()
        self.caller_dates: set[date] = set()     # days the caller has mentioned in this call
        self.offered_dates: set[date] = set()    # days our tools suggested (e.g. next open day)
        self.booked_this_call: dict[str, str] = {}  # phone -> booking_id made during this call
        self.reply_language = ""                 # the caller's language, set by the bot
        self.spellings: list[str] = []           # words the caller spelled out, oldest first
        self._spell_buf: list[str] = []          # letters of the word being spelled right now
        self._spell_last = ""                    # a letter the last turn ended on ("D" ... "for Dog")
        self._spelling_unused = False            # spelled since the last prepare_booking
        self._pending_label = ""                 # "E for" ended the last turn; the word comes next
        self._digits = ""                        # phone digits said across turns ("97456" | "81239")
        self._digits_used = False                # already offered to prepare_booking

    def known_name(self, phone: str | None) -> str | None:
        """The name this number booked under most recently (last two years), if any."""
        ph = self.normalize_phone(phone)
        if not ph:
            return None
        try:
            past = self.cal.find_by_phone(ph, self.now() - timedelta(days=730))
        except Exception:  # a calendar hiccup must never break the call
            return None
        return past[-1].name if past else None

    def note_caller(self, text: str) -> None:
        """Feed every caller utterance in, so bookings can be checked against what they said."""
        self.caller_dates |= find_dates(text, self.now().date())
        self._note_digits(text)
        # Spelling often arrives in pieces ("D for" | "Dog" | "E for" | "এক"): collect it here, so the
        # name is built from what the caller actually spelled, not from the model's guess.
        ongoing = bool(self._spell_buf or self._pending_label)
        rest, pre = text, []
        if self._pending_label:  # this turn starts with the word for the last turn's "X for"
            m = re.match(r"\s*([A-Za-z]+)", text)
            if m:
                pre, rest = [m.group(1)[0].upper()], text[m.end():]
            else:  # the word came back in another script ("এক" for Egg): trust the letter itself
                parts = text.split(None, 1)
                pre, rest = [self._pending_label], (parts[1] if len(parts) > 1 else "")
            self._pending_label = ""
        letters, other = spelled_letters(rest, self._spell_last)
        pending = trailing_label(rest, ongoing=ongoing or is_spelling(letters, other))
        if pre or pending or is_spelling(letters, other, ongoing=ongoing):
            first = (rest.strip().split() or [""])[0].strip(".,").lower()
            if not pre and first in ("for", "as") and self._spell_last and self._spell_buf:
                self._spell_buf.pop()  # "D" ... "for Dog": the word decides the letter
            self._spell_buf += pre + letters
            self._pending_label = pending
            words = [w for w in rest.replace(".", " ").split() if w.isascii()]
            self._spell_last = letters[-1] if letters and words and len(words[-1]) == 1 else ""
        else:
            self.end_spelling()

    @property
    def spelling_now(self) -> bool:
        """The caller is in the middle of spelling something."""
        return bool(self._spell_buf or self._pending_label)

    def _note_digits(self, text: str) -> None:
        """Phone numbers often come in pieces with a pause ("97456" ... "81239"): join them here."""
        spoken = spoken_digits_to_numbers(romanize(text))
        digits = re.sub(r"\D", "", spoken)
        words = [w for w in spoken.split() if not any(c.isdigit() for c in w) and re.search(r"[^\W\d_]", w)]
        if len(digits) >= 2 and len(words) <= 4:  # "97456", "mera number 97456 hai"
            if len(self._digits) >= 10:
                self._digits = ""  # a new attempt
            self._digits += digits
            self._digits_used = False
        elif len(words) >= 3:
            self._digits = ""  # talking about something else

    def heard_phone(self) -> str | None:
        """A valid mobile number put together from what the caller said, if there is one."""
        d = self._digits
        if len(d) == 12 and d.startswith("91"):
            d = d[2:]
        elif len(d) == 11 and d.startswith("0"):
            d = d[1:]
        return d if len(d) == 10 and d[0] in "6789" else None

    def phone_note(self) -> str:
        """Tells the model the digits so far, so it asks only for the rest and never invents any."""
        if not self._digits or self._digits_used:
            return ""
        full = self.heard_phone()
        if full:
            return (f"The caller's mobile number, put together from what they said: {full}. "
                    "Use exactly this in prepare_booking. Never give an example number.")
        if len(self._digits) < 10:
            return (f"The caller has said {len(self._digits)} digits of their number so far ({self._digits}). "
                    "Ask only for the rest. Never give an example number.")
        return ("The digits the caller said don't make a 10-digit mobile number. Ask them to say the whole "
                "number again, slowly. Never give an example number.")

    def end_spelling(self) -> None:
        """A spelled word is finished (the caller said something else, paused, or the agent spoke)."""
        if self._pending_label:  # "... O for" and then silence: keep the O
            self._spell_buf.append(self._pending_label)
            self._pending_label = ""
        if len(self._spell_buf) >= 3:
            self.spellings.append("".join(self._spell_buf))
            self._spelling_unused = True
            self.log.add("spelled", letters="".join(self._spell_buf))
        self._spell_buf, self._spell_last = [], ""

    def spelling_note(self) -> str:
        """While the caller spells, the model is told the exact letters and what to do with them,
        so it never invents a spelling or repeats an old read-back."""
        letters = self._spell_buf if len(self._spell_buf) >= 3 else (
            list(self.spellings[-1]) if self._spelling_unused and self.spellings else [])
        if not letters:
            return ""
        return ("The caller has just spelled part of their name. Letters heard: " + " ".join(letters) + ". "
                "Never spell a name or list letters yourself, and never repeat an earlier read_back. "
                "Call prepare_booking again now with the same details (the system puts these letters "
                "into the name itself), then read the new read_back.")

    def _read_back(self, name: str, spelled: str, svc: str, start, ph: str) -> str:
        """The read-back in the caller's language, built here so the model has nothing to translate."""
        d, t, phone = start.date(), describe_time(start.time()), self.speak_phone(ph)
        lang = self.reply_language
        if lang == "bn":
            return (f"{name}{f', বানান {spelled}' if spelled else ''}, {svc}, {BN_DAYS[d.weekday()]}, "
                    f"{d.day} {BN_MONTHS[d.month - 1]}, {t}, ফোন নম্বর {phone}।")
        if lang == "hi":
            return (f"{name}{f', spelling {spelled}' if spelled else ''}, {svc}, {HI_DAYS[d.weekday()]}, "
                    f"{d.day} {d:%B}, {t}, phone number {phone}.")
        return (f"{name}{f', spelled {spelled}' if spelled else ''}, "
                f"{svc} on {d:%A}, {d.day} {d:%B} at {t}, phone {phone}")

    def _language_step(self) -> str:
        lang = self.reply_language
        if not lang or lang == "en":
            return ""
        if lang in ("bn", "hi"):
            return " It is already in the caller's language: say it word for word."
        if lang == "hi":
            return " Say it in Hindi (Roman letters): translate the words, keep the name, letters and numbers."
        name = LANGUAGE_NAMES.get(lang, lang)
        return f" Say it in {name}: translate the words, keep the name, letters and numbers as they are."

    # ---------- helpers ----------

    def now(self) -> datetime:
        return self._now().astimezone(self.biz.tz)

    def match_service(self, text: str | None) -> str | None:
        if not text:
            return None
        t = text.lower().strip()
        for name, info in self.biz.services.items():
            if t == name or t in [a.lower() for a in info.get("aliases", [])]:
                return name
        for name, info in self.biz.services.items():
            for word in [name, *info.get("aliases", [])]:
                if re.search(rf"\b{re.escape(word.lower())}\b", t):
                    return name
        choices = {w.lower(): n for n, i in self.biz.services.items() for w in [n, *i.get("aliases", [])]}
        close = difflib.get_close_matches(t, list(choices), n=1, cutoff=0.75)
        return choices[close[0]] if close else None

    @staticmethod
    def normalize_phone(text: str | None) -> str | None:
        if not text:
            return None
        digits = re.sub(r"\D", "", spoken_digits_to_numbers(text))
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        elif len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 10 and digits[0] in "6789":
            return digits
        return None

    @staticmethod
    def speak_phone(phone: str) -> str:
        return f"{' '.join(phone[:5])}, {' '.join(phone[5:])}"

    def _duration(self, service: str) -> timedelta:
        return timedelta(minutes=self.biz.services[service]["minutes"])

    def _resolve_day(self, date_text: str) -> tuple[date | None, str | None, str]:
        res = resolve_date(date_text, self.now().date())
        if not res.value:
            return None, res.note or f"Could not understand the date '{date_text}'. Ask which day they would like, in their own language.", ""
        d = res.value
        if d < self.now().date():
            return None, f"{describe_date(d)} is in the past. Ask for a future date.", ""
        if (d - self.now().date()).days > self.biz.max_days_ahead:
            return None, f"Bookings open only {self.biz.max_days_ahead} days ahead. Ask for an earlier date.", ""
        return d, None, res.note

    def _free_starts(self, d: date, service: str, ignore: Booking | None = None) -> list[datetime]:
        tz = self.biz.tz
        dur = self._duration(service)
        step = timedelta(minutes=self.biz.slot_step_minutes)
        earliest = self.now() + timedelta(minutes=self.biz.min_minutes_notice)
        ranges = self.biz.open_ranges(d)
        if not ranges:
            return []
        day_start = datetime.combine(d, time(0, 0), tz)
        busy = self.cal.busy(day_start, day_start + timedelta(days=1))
        busy += [(h.booking.start, h.booking.end) for h in self._live_holds()]
        if ignore:  # when rescheduling, the caller's own old slot counts as free
            busy = [(s, e) for s, e in busy if not (s == ignore.start and e == ignore.end)]
        out = []
        for a, b in ranges:
            s = datetime.combine(d, a, tz)
            close = datetime.combine(d, b, tz)
            while s + dur <= close:
                e = s + dur
                if s >= earliest and not any(bs < e and be > s for bs, be in busy):
                    out.append(s)
                s += step
        return out

    def _live_holds(self) -> list[Hold]:
        cutoff = self.now() - timedelta(minutes=HOLD_MINUTES)
        self._holds = {k: h for k, h in self._holds.items() if h.created > cutoff}
        return list(self._holds.values())

    @staticmethod
    def _spread(starts: list[datetime], n: int) -> list[datetime]:
        if len(starts) <= n:
            return starts
        idx = sorted({round(i * (len(starts) - 1) / (n - 1)) for i in range(n)})
        return [starts[i] for i in idx]

    def _next_open_days(self, d: date, service: str, count: int = 2) -> list[str]:
        out = []
        for i in range(1, self.biz.max_days_ahead + 1):
            nd = d + timedelta(days=i)
            if (nd - self.now().date()).days > self.biz.max_days_ahead:
                break
            if self._free_starts(nd, service):
                self.offered_dates.add(nd)
                out.append(describe_date(nd))
                if len(out) == count:
                    break
        return out

    # ---------- tools ----------

    def check_availability(self, service: str, date: str, time_preference: str | None = None) -> dict:
        svc = self.match_service(service)
        if not svc:
            return {"ok": False, "error": f"Unknown service '{service}'. Offered: {', '.join(self.biz.services)}."}
        d, err, note = self._resolve_day(date)
        if err:
            return {"ok": False, "error": err}
        result: dict = {"ok": True, "service": svc, "date": describe_date(d), "minutes": self.biz.services[svc]["minutes"]}
        if note:
            result["note"] = note
        if not self.biz.open_ranges(d):
            result.update(available=False, reason=self.biz.closed_reason(d),
                          next_open_days=self._next_open_days(d, svc))
            return result
        starts = self._free_starts(d, svc)
        if not starts:
            result.update(available=False, reason="No free slots that day.", next_open_days=self._next_open_days(d, svc))
            return result

        pref = resolve_time(time_preference)
        if pref.is_exact:
            in_hours = [t for t in pref.candidates if self._inside_hours(d, t, svc)]
            free = [t for t in in_hours if any(s.time() == t for s in starts)]
            if len(free) == 1:
                result.update(available=True, time=describe_time(free[0]))
                return result
            if len(free) > 1:
                result.update(available=True, ask_caller="Is that AM or PM?",
                              options=[describe_time(t) for t in free])
                return result
            target = (in_hours or pref.candidates)[0]
            target_dt = datetime.combine(d, target, self.biz.tz)
            # Two closest before and two closest after, so the caller gets real choices.
            before = [s for s in starts if s < target_dt][-2:]
            after = [s for s in starts if s > target_dt][:2]
            nearest = before + after
            result.update(
                available=False,
                reason="That time is outside opening hours." if not in_hours else "That time is taken.",
                nearest_free=[describe_time(s.time()) for s in sorted(nearest)],
            )
            return result
        if pref.window:
            a, b = pref.window
            starts_w = [s for s in starts if a <= s.time() < b]
            if not starts_w:
                result.update(available=False, reason="Nothing free in that part of the day.",
                              other_free=[describe_time(s.time()) for s in self._spread(starts, 4)])
                return result
            starts = starts_w
        result.update(available=True, free_times=[describe_time(s.time()) for s in self._spread(starts, 5)],
                      total_free_slots=len(starts))
        return result

    def _inside_hours(self, d: date, t: time, svc: str) -> bool:
        s = datetime.combine(d, t, self.biz.tz)
        e = s + self._duration(svc)
        return any(
            datetime.combine(d, a, self.biz.tz) <= s and e <= datetime.combine(d, b, self.biz.tz)
            for a, b in self.biz.open_ranges(d)
        )

    def prepare_booking(self, name: str, phone: str, service: str, date: str, time: str,
                        replaces_booking_id: str | None = None) -> dict:
        problems = []
        cleaned = clean_name(tidy_name(name))  # joins spelled letters: "Chaudhri, C H A U D H U R Y" -> "Chaudhury"
        name = cleaned.name
        self.end_spelling()
        spelled_by_caller = False
        for letters in self.spellings:  # what the caller spelled wins over the model's guess
            fixed = apply_spelling(name, letters)
            if fixed != name:
                name, spelled_by_caller = fixed, True
        if sum(ch.isalpha() for ch in name) < 2 or name.lower() in {"unknown", "caller", "customer", "na", "n/a"}:
            problems.append("Ask for the patient's name.")
        ph = self.normalize_phone(phone)
        heard = self.heard_phone()
        if heard and (not ph or not self._digits_used):
            ph = heard  # what the caller actually said beats the model's copy of it
        if heard:
            self._digits_used = True
        name_note = None
        verified = False  # spelling already confirmed on an earlier booking from this number
        known = self.known_name(ph) if ph and not problems else None
        if known and name.lower() == known.lower():
            name, verified = known, True
        elif known and same_sounding(name, known) and not cleaned.spelled and not spelled_by_caller:
            # Same name, different guess at the spelling: trust the one confirmed before.
            name, verified = known, True
            name_note = f"Spelling taken from this number's earlier booking ({known})."
        if not ph:
            problems.append("Phone number must be a 10-digit Indian mobile number. Ask the caller to repeat it.")
        svc = self.match_service(service)
        if not svc:
            problems.append(f"Unknown service '{service}'. Offered: {', '.join(self.biz.services)}.")
        d, err, _ = self._resolve_day(date)
        if err:
            problems.append(err)
        if d and self.caller_dates and d not in self.caller_dates | self.offered_dates:
            said = ", ".join(describe_date(x) for x in sorted(self.caller_dates))
            problems.append(f"{describe_date(d)} isn't a day the caller mentioned (they said: {said}). "
                            "Pass the caller's own words for the day, or ask them.")
        old = None
        if not replaces_booking_id and ph and ph in self.booked_this_call and self.cal.get(self.booked_this_call[ph]):
            replaces_booking_id = self.booked_this_call[ph]  # a second booking in one call is a correction
        if replaces_booking_id and ph:
            old = self.cal.get(replaces_booking_id)
            if not old or old.phone != ph:
                problems.append("replaces_booking_id doesn't match a booking for this phone. Use find_booking.")
        if problems:
            self.log.add("prepare_rejected", problems=problems)
            return {"ok": False, "problems": problems}

        # A new read-back for the same phone replaces the last one: that unconfirmed hold must not
        # block it (otherwise correcting the name makes the caller's own slot look taken).
        self._holds = {k: h for k, h in self._holds.items() if h.booking.phone != ph}

        pref = resolve_time(time)
        if not pref.is_exact:
            return {"ok": False, "problems": ["Need an exact time. Call check_availability and offer times."]}
        starts = {s.time(): s for s in self._free_starts(d, svc, ignore=old)}
        free = [t for t in pref.candidates if t in starts]
        if len(free) > 1:
            return {"ok": False, "problems": ["AM or PM is unclear. Ask the caller."],
                    "options": [describe_time(t) for t in free]}
        if not free:
            alt = self.check_availability(svc, d.isoformat(), time)
            self.log.add("prepare_rejected", problems=["slot not free"])
            return {"ok": False, "problems": ["That time is not free."],
                    "nearest_free": alt.get("nearest_free") or alt.get("free_times") or []}

        start = starts[free[0]]
        booking = Booking(make_booking_id(ph, start), name, ph, svc, start, start + self._duration(svc))
        hold_id = f"H{next(self._hold_counter)}"
        self._holds[hold_id] = Hold(hold_id, booking, self.now(), replaces=old)
        spell = self.name_spelling == "always" or (self.name_spelling == "new" and not verified)
        self._spelling_unused = False
        read_back = self._read_back(booking.name, spell_out(booking.name) if spell else "", svc, start, ph)
        self.log.add("prepared", hold_id=hold_id, booking=booking.to_json())
        return {"ok": True, "hold_id": hold_id, "read_back": read_back,
                **({"name_note": name_note} if name_note else {}),
                **({"replaces": f"{old.service} on {old.start:%A}, {old.start.day} {old.start:%B} at "
                                f"{describe_time(old.start.time())} (cancelled automatically on confirm)"} if old else {}),
                "next_step": "Read this back to the caller." + self._language_step()
                             + " Call confirm_booking only after they clearly say yes."}

    def confirm_booking(self, hold_id: str) -> dict:
        self._live_holds()
        hold = self._holds.pop(hold_id, None)
        if not hold:
            return {"ok": False, "error": "Hold not found or expired. Call prepare_booking again."}
        try:
            if hold.replaces:  # free the old slot first so a small shift on the same day can fit
                self.cal.delete(hold.replaces.booking_id)
            b = self.cal.create(hold.booking)
        except SlotTakenError:
            if hold.replaces:  # put the old appointment back; never leave the caller with nothing
                self.cal.create(hold.replaces)
            self.log.add("confirm_failed", hold_id=hold_id)
            return {"ok": False, "error": "Someone just took that slot. Offer other times."}
        self.log.add("booked", booking=b.to_json(), replaced=hold.replaces.booking_id if hold.replaces else None)
        self.booked_this_call[b.phone] = b.booking_id
        return {"ok": True, "booking_id": b.booking_id,
                **({"old_appointment": "cancelled"} if hold.replaces else {}),
                "summary": f"{b.service} on {describe_date(b.start.date())} at {describe_time(b.start.time())}"}

    def find_booking(self, phone: str) -> dict:
        ph = self.normalize_phone(phone)
        if not ph:
            return {"ok": False, "error": "Need the 10-digit mobile number used for the booking."}
        found = self.cal.find_by_phone(ph, self.now())
        for b in found:  # the caller is talking about these days, even if they didn't name them
            self.caller_dates.add(b.start.date())
        return {"ok": True, "next_step": "To move one: check_availability for the new day, then prepare_booking "
                "with replaces_booking_id. To cancel only: cancel_booking.", "bookings": [
            {"booking_id": b.booking_id, "name": b.name, "service": b.service,
             "when": f"{describe_date(b.start.date())} at {describe_time(b.start.time())}"} for b in found
        ]}

    def cancel_booking(self, booking_id: str, phone: str) -> dict:
        ph = self.normalize_phone(phone)
        b = self.cal.get(booking_id)
        if not b or b.phone != ph:
            return {"ok": False, "error": "No booking with that id for this phone number. Use find_booking first."}
        self.cal.delete(booking_id)
        self.log.add("cancelled", booking_id=booking_id)
        return {"ok": True, "cancelled": f"{b.service} on {describe_date(b.start.date())} at {describe_time(b.start.time())}"}

    def business_info(self, topic: str) -> dict:
        t = (topic or "").lower()
        if any(w in t for w in ("holiday", "chutti", "closed on", "band")):
            return {"upcoming_closures": self.biz.upcoming_closures(self.now().date()) or ["No holidays in the next month."]}
        if any(w in t for w in ("hour", "time", "open", "close", "timing", "kab")):
            closures = self.biz.upcoming_closures(self.now().date())
            return {"hours": self.biz.hours_summary(), **({"upcoming_closures": closures} if closures else {})}
        if any(w in t for w in ("price", "cost", "fee", "charge", "kitna", "rate")):
            return {"prices": {k: v["price"] for k, v in self.biz.services.items()}}
        if any(w in t for w in ("address", "where", "location", "kahan", "kaha")):
            return {"address": self.biz.address}
        if any(w in t for w in ("service", "treatment", "offer")):
            return {"services": {k: f"{v['minutes']} min, {v['price']}" for k, v in self.biz.services.items()}}
        for key, ans in self.biz.faq.items():
            if key in t:
                return {"answer": ans}
        return {"answer": None, "note": "Not in the clinic's information. Don't guess; offer to transfer to staff.",
                "known_topics": ["hours", "prices", "address", "services", *self.biz.faq]}

    def transfer_to_human(self, reason: str) -> dict:
        self.log.add("handover", reason=reason)
        return {"ok": True, "note": "Tell the caller you're connecting them to the front desk."}
