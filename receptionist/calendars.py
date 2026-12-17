"""Where bookings are stored.

LocalCalendar keeps everything in memory, or in a JSON file. It is used by
tests and the call simulator, so every simulated call starts from a known state.
GoogleCalendar writes real events with a service account.

Both share one small interface, so the booking engine doesn't care which is used.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol


@dataclass
class Booking:
    booking_id: str
    name: str
    phone: str
    service: str
    start: datetime  # timezone-aware
    end: datetime

    def to_json(self) -> dict:
        d = asdict(self)
        d["start"] = self.start.isoformat()
        d["end"] = self.end.isoformat()
        return d

    @staticmethod
    def from_json(d: dict) -> "Booking":
        return Booking(
            booking_id=d["booking_id"], name=d["name"], phone=d["phone"], service=d["service"],
            start=datetime.fromisoformat(d["start"]), end=datetime.fromisoformat(d["end"]),
        )


def make_booking_id(phone: str, start: datetime) -> str:
    """Same caller + same start time always gives the same id, so a repeated
    tool call (for example after a network retry) can't create a duplicate.
    Lowercase hex is valid as a Google Calendar event id."""
    return hashlib.sha1(f"{phone}|{start.isoformat()}".encode()).hexdigest()[:20]


class Calendar(Protocol):
    def busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]: ...
    def create(self, booking: Booking) -> Booking: ...
    def get(self, booking_id: str) -> Booking | None: ...
    def delete(self, booking_id: str) -> bool: ...
    def find_by_phone(self, phone: str, after: datetime) -> list[Booking]: ...
    def between(self, start: datetime, end: datetime) -> list[Booking]: ...


class LocalCalendar:
    def __init__(self, path: str | Path | None = None, blocked: list[tuple[datetime, datetime]] | None = None):
        self._path = Path(path) if path else None
        self._lock = threading.Lock()
        self._bookings: dict[str, Booking] = {}
        self._blocked = list(blocked or [])  # e.g. doctor's lunch or an existing patient
        if self._path and self._path.exists():
            for item in json.loads(self._path.read_text(encoding="utf-8")):
                b = Booking.from_json(item)
                self._bookings[b.booking_id] = b

    def _save(self) -> None:
        if self._path:
            self._path.write_text(json.dumps([b.to_json() for b in self._bookings.values()], indent=2), encoding="utf-8")

    def busy(self, start, end):
        out = [(b.start, b.end) for b in self._bookings.values() if b.start < end and b.end > start]
        out += [(s, e) for s, e in self._blocked if s < end and e > start]
        return out

    def create(self, booking):
        with self._lock:
            existing = self._bookings.get(booking.booking_id)
            if existing:
                return existing
            for s, e in self.busy(booking.start, booking.end):
                raise SlotTakenError(f"overlaps {s.isoformat()}-{e.isoformat()}")
            self._bookings[booking.booking_id] = booking
            self._save()
            return booking

    def get(self, booking_id):
        return self._bookings.get(booking_id)

    def delete(self, booking_id):
        with self._lock:
            removed = self._bookings.pop(booking_id, None) is not None
            self._save()
            return removed

    def find_by_phone(self, phone, after):
        return sorted(
            (b for b in self._bookings.values() if b.phone == phone and b.end > after), key=lambda b: b.start
        )

    def between(self, start, end):
        return sorted((b for b in self._bookings.values() if start <= b.start < end), key=lambda b: b.start)

    def all(self) -> list[Booking]:
        return sorted(self._bookings.values(), key=lambda b: b.start)


class SlotTakenError(Exception):
    pass


class GoogleCalendar:
    """Google Calendar through a service account.

    Setup: create a service account in Google Cloud, enable the Calendar API,
    download its JSON key, and share your calendar with the service account's
    email ("Make changes to events"). Then set GOOGLE_SERVICE_ACCOUNT_FILE and
    GOOGLE_CALENDAR_ID.
    """

    def __init__(self, service_account_file: str, calendar_id: str, timezone: str):
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        creds = service_account.Credentials.from_service_account_file(
            service_account_file, scopes=["https://www.googleapis.com/auth/calendar"]
        )
        self._svc = build("calendar", "v3", credentials=creds, cache_discovery=False)
        self._cal = calendar_id
        self._tz = timezone
        self._lock = threading.Lock()

    def busy(self, start, end):
        body = {"timeMin": start.isoformat(), "timeMax": end.isoformat(), "items": [{"id": self._cal}]}
        res = self._svc.freebusy().query(body=body).execute()
        periods = res["calendars"][self._cal].get("busy", [])
        return [(_parse_g(p["start"]), _parse_g(p["end"])) for p in periods]

    def create(self, booking):
        from googleapiclient.errors import HttpError

        with self._lock:
            existing = self.get(booking.booking_id)
            if existing:
                return existing
            if self.busy(booking.start, booking.end):
                raise SlotTakenError("slot no longer free")
            event = {
                "id": booking.booking_id,
                "summary": f"{booking.service.title()} - {booking.name}",
                "description": f"Booked by voice receptionist.\nPhone: {booking.phone}",
                "start": {"dateTime": booking.start.isoformat(), "timeZone": self._tz},
                "end": {"dateTime": booking.end.isoformat(), "timeZone": self._tz},
                "extendedProperties": {
                    "private": {"phone": booking.phone, "service": booking.service, "name": booking.name}
                },
            }
            try:
                self._svc.events().insert(calendarId=self._cal, body=event).execute()
            except HttpError as e:
                if e.resp.status != 409:
                    raise
                # The id is taken. Either an earlier retry already created this booking, or
                # Google still remembers a deleted event with this id (same phone and time,
                # cancelled earlier). Google refuses to reuse it, so bring that event back.
                old = self._svc.events().get(calendarId=self._cal, eventId=booking.booking_id).execute()
                if old.get("status") != "cancelled":
                    return _event_to_booking(old)
                self._svc.events().update(calendarId=self._cal, eventId=booking.booking_id,
                                          body={**event, "status": "confirmed"}).execute()
            return booking

    def get(self, booking_id):
        from googleapiclient.errors import HttpError

        try:
            ev = self._svc.events().get(calendarId=self._cal, eventId=booking_id).execute()
        except HttpError as e:
            if e.resp.status in (404, 410):
                return None
            raise
        if ev.get("status") == "cancelled":
            return None
        return _event_to_booking(ev)

    def delete(self, booking_id):
        from googleapiclient.errors import HttpError

        try:
            self._svc.events().delete(calendarId=self._cal, eventId=booking_id).execute()
            return True
        except HttpError as e:
            if e.resp.status in (404, 410):
                return False
            raise

    def find_by_phone(self, phone, after):
        res = self._svc.events().list(
            calendarId=self._cal, timeMin=after.isoformat(), singleEvents=True, orderBy="startTime",
            privateExtendedProperty=f"phone={phone}",
        ).execute()
        return [_event_to_booking(ev) for ev in res.get("items", []) if ev.get("status") != "cancelled"]

    def between(self, start, end):
        res = self._svc.events().list(
            calendarId=self._cal, timeMin=start.isoformat(), timeMax=end.isoformat(), singleEvents=True,
            orderBy="startTime",
        ).execute()
        return [_event_to_booking(ev) for ev in res.get("items", [])
                if ev.get("status") != "cancelled" and ev.get("extendedProperties", {}).get("private", {}).get("phone")]


def _parse_g(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _event_to_booking(ev: dict) -> Booking:
    priv = ev.get("extendedProperties", {}).get("private", {})
    return Booking(
        booking_id=ev["id"], name=priv.get("name", ev.get("summary", "")), phone=priv.get("phone", ""),
        service=priv.get("service", ""), start=_parse_g(ev["start"]["dateTime"]), end=_parse_g(ev["end"]["dateTime"]),
    )
