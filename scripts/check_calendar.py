"""Check the Google Calendar setup before switching the bot to it.

    python scripts/check_calendar.py

It reads, creates a test event 30 days ahead at 3 AM, finds it, and deletes
it again, telling you exactly which step fails and why.

One-time setup (about 10 minutes):
 1. console.cloud.google.com -> create a project -> "APIs & Services" -> enable "Google Calendar API".
 2. "IAM & Admin" -> "Service accounts" -> create one -> "Keys" -> "Add key" -> JSON. Save the file
    in the project folder as service-account.json (it is in .gitignore; keep it private).
 3. calendar.google.com -> your calendar's "Settings and sharing" -> "Share with specific people" ->
    add the service account's email (inside the JSON, "client_email") with "Make changes to events".
 4. Same page, "Integrate calendar" -> copy the "Calendar ID".
 5. In .env:  CALENDAR=google
              GOOGLE_SERVICE_ACCOUNT_FILE=service-account.json
              GOOGLE_CALENDAR_ID=<the id from step 4>
"""

from __future__ import annotations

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
from receptionist.calendars import Booking, GoogleCalendar, make_booking_id  # noqa: E402

HINTS = {
    403: "The service account can't edit this calendar. Share the calendar with its email "
         "('Make changes to events'), see step 3.",
    404: "Calendar not found. Check GOOGLE_CALENDAR_ID (step 4) and that the calendar is shared (step 3).",
    401: "The key file is invalid or was deleted. Create a new JSON key (step 2).",
}


def fail(step: str, err: Exception) -> None:
    status = getattr(getattr(err, "resp", None), "status", None)
    print(f"[FAIL] {step}: {err}")
    if status in HINTS:
        print(f"       -> {HINTS[status]}")
    sys.exit(1)


def main():
    load_dotenv(ROOT / ".env", override=True)
    key = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "")
    cal_id = os.getenv("GOOGLE_CALENDAR_ID", "")
    if not key or not cal_id:
        print("[MISSING] Set GOOGLE_SERVICE_ACCOUNT_FILE and GOOGLE_CALENDAR_ID in .env (see the steps at the top).")
        sys.exit(1)
    key_path = Path(key) if Path(key).is_absolute() else ROOT / key
    if not key_path.exists():
        print(f"[MISSING] Key file not found: {key_path}")
        sys.exit(1)
    email = json.loads(key_path.read_text(encoding="utf-8")).get("client_email", "?")
    print(f"Service account: {email}")
    print(f"Calendar:        {cal_id}\n")

    biz = Business.load(ROOT / "business.json")
    try:
        cal = GoogleCalendar(str(key_path), cal_id, biz.timezone)
    except Exception as e:
        fail("load key", e)

    start = datetime.combine(datetime.now(biz.tz).date() + timedelta(days=30), datetime.min.time(), biz.tz) \
        + timedelta(hours=3)
    test = Booking(make_booking_id("9000000000", start), "Vaani Setup Test", "9000000000", "consultation",
                   start, start + timedelta(minutes=30))

    try:
        cal.busy(start, start + timedelta(hours=1))
        print("[OK]   read free/busy")
    except Exception as e:
        fail("read free/busy", e)
    try:
        cal.create(test)
        print("[OK]   create test event")
    except Exception as e:
        fail("create test event", e)
    try:
        try:
            assert cal.get(test.booking_id), "event not found by its id after creating it"
            print("[OK]   read it back")
        except Exception as e:
            fail("read test event", e)
        try:
            # Google's search by phone can lag a few seconds behind a new event.
            for attempt in range(6):
                if any(b.booking_id == test.booking_id
                       for b in cal.find_by_phone("9000000000", start - timedelta(hours=1))):
                    break
                time.sleep(2)
            else:
                raise AssertionError("not found by phone number after 10 s")
            print(f"[OK]   find it by phone number{f' (after {attempt * 2} s)' if attempt else ''}")
        except Exception as e:
            fail("find test event by phone", e)
    finally:
        try:
            cal.delete(test.booking_id)
            print("[OK]   delete test event")
        except Exception as e:
            print(f"[WARN] couldn't delete the test event on {start:%d %b}: {e}. Delete it by hand.")

    print("\nGoogle Calendar works. Set CALENDAR=google in .env and restart the bot.")


if __name__ == "__main__":
    main()
