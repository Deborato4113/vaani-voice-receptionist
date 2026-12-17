"""Messages and reminders, with fake senders (no network)."""

from datetime import datetime, timedelta
from pathlib import Path

import httpx

import scripts.send_reminders as rem
from receptionist.booking import Business
from receptionist.calendars import Booking, LocalCalendar, make_booking_id
from receptionist.notify import TwilioNotifier, confirmation_text, reminder_text
from sim.scenarios import TZ

ROOT = Path(__file__).resolve().parents[1]
BIZ = Business.load(ROOT / "business.json")
NOW = datetime(2026, 12, 14, 18, 30, tzinfo=TZ)


def booking(day_offset=1, hour=17, phone="9876543210"):
    start = datetime(2026, 12, 14, hour, tzinfo=TZ) + timedelta(days=day_offset)
    return Booking(make_booking_id(phone, start), "Rahul", phone, "cleaning", start, start + timedelta(minutes=45))


class FakeNotifier:
    def __init__(self):
        self.sent = []

    def send(self, phone, text):
        self.sent.append((phone, text))
        return True


def test_message_texts():
    b = booking()
    assert "Tue 15 Dec at 5 PM" in confirmation_text(b, BIZ) and BIZ.address in confirmation_text(b, BIZ)
    assert "tomorrow" in reminder_text(b, BIZ)


def test_reminders_only_tomorrow_and_never_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(rem, "SENT_FILE", tmp_path / "sent.json")
    cal = LocalCalendar()
    cal.create(booking(1, 17, "9876543210"))   # tomorrow -> remind
    cal.create(booking(2, 11, "9123456780"))   # day after -> not yet
    n = FakeNotifier()
    assert len(rem.send_for_tomorrow(BIZ, cal, n, NOW)) == 1
    assert rem.send_for_tomorrow(BIZ, cal, n, NOW) == []  # second run sends nothing
    assert [p for p, _ in n.sent] == ["9876543210"]


def test_twilio_request_and_failure_handling(tmp_path, monkeypatch):
    import receptionist.notify as notify
    monkeypatch.setattr(notify, "LOG_DIR", tmp_path)
    seen = []

    def handler(request: httpx.Request):
        seen.append(request)
        return httpx.Response(201, json={"sid": "SM123"})

    t = TwilioNotifier(whatsapp=True, account_sid="AC1", auth_token="tok", from_number="+14155238886",
                       http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert t.send("9876543210", "hello")
    body = seen[0].content.decode()
    assert "To=whatsapp%3A%2B919876543210" in body and "From=whatsapp%3A%2B14155238886" in body

    bad = TwilioNotifier(account_sid="AC1", auth_token="tok", from_number="+1555",
                         http=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(400, text="unverified"))))
    assert bad.send("9876543210", "hello") is False  # logged, not raised
    assert "unverified" in (tmp_path / "messages.log").read_text()
