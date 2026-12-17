"""Send a reminder the day before each appointment.

    python scripts/send_reminders.py            # send tomorrow's reminders now (once)
    python scripts/send_reminders.py --loop     # keep running; sends each evening at REMINDER_HOUR
    python scripts/send_reminders.py --dry-run  # show who would get a message

Every reminder is recorded in logs/reminders_sent.json, so running it twice
never texts anyone twice. Uses the same calendar (local or Google) and the
same NOTIFY setting as the bot.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from receptionist.booking import Business  # noqa: E402
from receptionist.calendars import GoogleCalendar, LocalCalendar  # noqa: E402
from receptionist.notify import make_notifier, reminder_text  # noqa: E402

SENT_FILE = ROOT / "logs" / "reminders_sent.json"


def load_sent() -> dict:
    if SENT_FILE.exists():
        return json.loads(SENT_FILE.read_text(encoding="utf-8"))
    return {}


def save_sent(sent: dict) -> None:
    SENT_FILE.parent.mkdir(exist_ok=True)
    SENT_FILE.write_text(json.dumps(sent, indent=2), encoding="utf-8")


def make_calendar(biz: Business):
    if os.getenv("CALENDAR", "local") == "google":
        return GoogleCalendar(os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"], os.environ["GOOGLE_CALENDAR_ID"], biz.timezone)
    return LocalCalendar(ROOT / "logs" / "bookings.json")


def send_for_tomorrow(biz: Business, calendar, notifier, now: datetime, dry_run: bool = False) -> list[str]:
    """Remind everyone booked for tomorrow who hasn't been reminded yet. Returns booking ids sent."""
    start = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), biz.tz)
    sent = load_sent()
    done = []
    for b in calendar.between(start, start + timedelta(days=1)):
        if b.booking_id in sent:
            continue
        text = reminder_text(b, biz)
        if dry_run:
            print(f"would send to {b.phone}: {text}")
            continue
        if notifier.send(b.phone, text):
            sent[b.booking_id] = now.isoformat(timespec="seconds")
            save_sent(sent)  # after every message, so a crash never causes a repeat
            done.append(b.booking_id)
    return done


def main():
    load_dotenv(ROOT / ".env", override=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    biz = Business.load(os.getenv("BUSINESS_FILE", ROOT / "business.json"))
    notifier = make_notifier()
    hour = int(os.getenv("REMINDER_HOUR", "18"))

    if not args.loop:
        done = send_for_tomorrow(biz, make_calendar(biz), notifier, datetime.now(biz.tz), args.dry_run)
        print(f"Sent {len(done)} reminder(s).")
        return

    print(f"Sending reminders every day from {hour}:00 ({biz.timezone}). Ctrl+C to stop.")
    while True:
        now = datetime.now(biz.tz)
        if now.hour >= hour:
            done = send_for_tomorrow(biz, make_calendar(biz), notifier, now)
            if done:
                print(f"{now:%d %b %H:%M}: sent {len(done)} reminder(s).")
        time.sleep(15 * 60)


if __name__ == "__main__":
    main()
