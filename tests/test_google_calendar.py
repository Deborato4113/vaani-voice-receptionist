"""GoogleCalendar against a fake Google API that, like the real one, remembers deleted event ids."""

import copy
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httplib2
import pytest
from googleapiclient.errors import HttpError

from receptionist.calendars import Booking, GoogleCalendar, SlotTakenError, make_booking_id

TZ = ZoneInfo("Asia/Kolkata")


def http_error(status):
    return HttpError(httplib2.Response({"status": status}), b"{}")


class Call:
    def __init__(self, fn):
        self.fn = fn

    def execute(self):
        return self.fn()


class FakeEvents:
    def __init__(self):
        self.store = {}  # id -> event; deleted ones stay with status "cancelled"

    def insert(self, calendarId, body):
        def run():
            if body["id"] in self.store:
                raise http_error(409)  # Google refuses even a deleted event's id
            self.store[body["id"]] = {**copy.deepcopy(body), "status": "confirmed"}
            return self.store[body["id"]]
        return Call(run)

    def get(self, calendarId, eventId):
        def run():
            if eventId not in self.store:
                raise http_error(404)
            return copy.deepcopy(self.store[eventId])
        return Call(run)

    def update(self, calendarId, eventId, body):
        def run():
            self.store[eventId] = copy.deepcopy(body)
            return self.store[eventId]
        return Call(run)

    def delete(self, calendarId, eventId):
        def run():
            ev = self.store.get(eventId)
            if not ev or ev["status"] == "cancelled":
                raise http_error(410)
            ev["status"] = "cancelled"
        return Call(run)

    def live(self):
        return [e for e in self.store.values() if e["status"] != "cancelled"]

    def list(self, calendarId, timeMin, timeMax=None, privateExtendedProperty=None, **kw):
        def run():
            lo = datetime.fromisoformat(timeMin)
            hi = datetime.fromisoformat(timeMax) if timeMax else None
            items = []
            for e in self.store.values():  # the real API also returns cancelled events here
                start = datetime.fromisoformat(e["start"]["dateTime"])
                if start < lo or (hi and start >= hi):
                    continue
                if privateExtendedProperty:
                    k, v = privateExtendedProperty.split("=", 1)
                    if e["extendedProperties"]["private"].get(k) != v:
                        continue
                items.append(copy.deepcopy(e))
            return {"items": items}
        return Call(run)


class FakeService:
    def __init__(self):
        self.ev = FakeEvents()

    def events(self):
        return self.ev

    def freebusy(self):
        ev = self.ev

        class FB:
            def query(self, body):
                def run():
                    lo, hi = datetime.fromisoformat(body["timeMin"]), datetime.fromisoformat(body["timeMax"])
                    busy = []
                    for e in ev.live():
                        s = datetime.fromisoformat(e["start"]["dateTime"])
                        t = datetime.fromisoformat(e["end"]["dateTime"])
                        if s < hi and t > lo:
                            busy.append({"start": s.isoformat(), "end": t.isoformat()})
                    return {"calendars": {body["items"][0]["id"]: {"busy": busy}}}
                return Call(run)
        return FB()


def make_cal():
    import threading

    cal = GoogleCalendar.__new__(GoogleCalendar)
    cal._svc, cal._cal, cal._tz, cal._lock = FakeService(), "clinic", "Asia/Kolkata", threading.Lock()
    return cal


def booking(phone="9876543210", hour=11):
    start = datetime(2027, 1, 18, hour, 0, tzinfo=TZ)
    return Booking(make_booking_id(phone, start), "Deborato Chaudhury", phone, "cleaning",
                   start, start + timedelta(minutes=45))


def test_create_get_find_delete():
    cal, b = make_cal(), booking()
    cal.create(b)
    assert cal.get(b.booking_id).name == "Deborato Chaudhury"
    assert [x.booking_id for x in cal.find_by_phone(b.phone, b.start - timedelta(days=1))] == [b.booking_id]
    assert cal.delete(b.booking_id)
    assert cal.get(b.booking_id) is None
    assert cal.find_by_phone(b.phone, b.start - timedelta(days=1)) == []


def test_rebooking_a_cancelled_slot_really_creates_it():
    """Same phone and time as a cancelled booking means the same id, which Google won't reuse."""
    cal, b = make_cal(), booking()
    cal.create(b)
    cal.delete(b.booking_id)
    cal.create(b)
    again = cal.get(b.booking_id)
    assert again is not None and again.service == "cleaning"
    assert len(cal.between(b.start - timedelta(hours=1), b.end + timedelta(hours=1))) == 1


def test_retried_create_returns_existing_booking():
    cal, b = make_cal(), booking()
    cal.create(b)
    # A retry that skips the first check (as if the first insert's reply was lost) hits 409.
    cal.get = lambda booking_id: None
    cal.busy = lambda start, end: []
    assert cal.create(b).booking_id == b.booking_id
    assert len(cal._svc.ev.live()) == 1


def test_taken_slot_is_refused():
    cal = make_cal()
    cal.create(booking("9876543210", 11))
    with pytest.raises(SlotTakenError):
        cal.create(booking("9123456780", 11))
