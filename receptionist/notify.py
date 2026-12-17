"""Text messages to patients: booking confirmations, cancellations and reminders.

    NOTIFY=console          (default) messages are written to logs/messages.log only
    NOTIFY=twilio_sms       real SMS through Twilio
    NOTIFY=twilio_whatsapp  WhatsApp through Twilio (the free sandbox works for testing)

Twilio needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM (your Twilio
number, or the sandbox number "+14155238886" for WhatsApp). On a trial account
Twilio only delivers to numbers you have verified in its console.

Sending never raises: a failed message is logged and the call carries on.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Protocol

from loguru import logger

from .booking import Business
from .calendars import Booking
from .dates import describe_time

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "logs"


class Notifier(Protocol):
    def send(self, phone: str, text: str) -> bool: ...


def _log(channel: str, phone: str, text: str, ok: bool, detail: str = "") -> None:
    LOG_DIR.mkdir(exist_ok=True)
    with (LOG_DIR / "messages.log").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "channel": channel,
                            "to": phone, "ok": ok, "text": text, **({"detail": detail} if detail else {})},
                           ensure_ascii=False) + "\n")


class ConsoleNotifier:
    """Free and offline: records the message so you can see exactly what would be sent."""

    def send(self, phone: str, text: str) -> bool:
        logger.info(f"[message to {phone}] {text}")
        _log("console", phone, text, True)
        return True


class TwilioNotifier:
    def __init__(self, whatsapp: bool = False, account_sid: str | None = None, auth_token: str | None = None,
                 from_number: str | None = None, http=None):
        import httpx

        self.sid = account_sid or os.environ["TWILIO_ACCOUNT_SID"]
        self.token = auth_token or os.environ["TWILIO_AUTH_TOKEN"]
        self.from_number = from_number or os.environ["TWILIO_FROM"]
        self.whatsapp = whatsapp
        self.http = http or httpx.Client(timeout=10)

    def _addr(self, number: str) -> str:
        number = number if number.startswith("+") else f"+91{number}"
        return f"whatsapp:{number}" if self.whatsapp else number

    def send(self, phone: str, text: str) -> bool:
        channel = "whatsapp" if self.whatsapp else "sms"
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.sid}/Messages.json"
        data = {"From": self._addr(self.from_number), "To": self._addr(phone), "Body": text}
        for attempt in range(2):
            try:
                r = self.http.post(url, data=data, auth=(self.sid, self.token))
                if r.status_code < 300:
                    _log(channel, phone, text, True, r.json().get("sid", ""))
                    return True
                detail = f"HTTP {r.status_code}: {r.text[:200]}"
                if r.status_code < 500:  # a 4xx won't fix itself on retry
                    break
            except Exception as e:  # network trouble
                detail = repr(e)
            time.sleep(1 + attempt)
        logger.warning(f"Message to {phone} failed: {detail}")
        _log(channel, phone, text, False, detail)
        return False


def make_notifier() -> Notifier:
    mode = os.getenv("NOTIFY", "console").lower()
    if mode == "twilio_sms":
        return TwilioNotifier(whatsapp=False)
    if mode == "twilio_whatsapp":
        return TwilioNotifier(whatsapp=True)
    return ConsoleNotifier()


# ---------- message text ----------

def _when(b: Booking) -> str:
    return f"{b.start:%a} {b.start.day} {b.start:%b} at {describe_time(b.start.timetz().replace(tzinfo=None))}"


def confirmation_text(b: Booking, biz: Business) -> str:
    return (f"Hi {b.name}, your {b.service} at {biz.name} is booked for {_when(b)}. "
            f"Address: {biz.address}. To change it, just call us. Ref {b.booking_id[:6].upper()}")


def cancellation_text(b: Booking, biz: Business) -> str:
    return f"Hi {b.name}, your {b.service} at {biz.name} on {_when(b)} has been cancelled. Call us to book again."


def reminder_text(b: Booking, biz: Business) -> str:
    return (f"Reminder: {b.name}, your {b.service} at {biz.name} is tomorrow, {_when(b)}. "
            f"Address: {biz.address}. Call us if you can't make it.")
