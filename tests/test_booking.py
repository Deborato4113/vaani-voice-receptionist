from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from receptionist.booking import Business, BookingEngine
from receptionist.calendars import LocalCalendar
from receptionist.dates import resolve_date, resolve_time
from receptionist.tools import call_tool

ROOT = Path(__file__).resolve().parents[1]
TZ = ZoneInfo("Asia/Kolkata")
# Monday 14 December 2026, 11:00 AM
NOW = datetime(2026, 12, 14, 11, 0, tzinfo=TZ)
TODAY = NOW.date()


def engine(blocked=None):
    biz = Business.load(ROOT / "business.json")
    return BookingEngine(biz, LocalCalendar(blocked=blocked), now=lambda: NOW)


# ---------- dates ----------

@pytest.mark.parametrize("text,expected", [
    ("kal", date(2026, 12, 15)),
    ("tomorrow", date(2026, 12, 15)),
    ("parso", date(2026, 12, 16)),
    ("day after tomorrow", date(2026, 12, 16)),
    ("aaj", TODAY),
    ("friday", date(2026, 12, 18)),
    ("shukravar", date(2026, 12, 18)),
    ("monday", date(2026, 12, 21)),          # bare weekday on that weekday = next week
    ("next friday", date(2026, 12, 25)),     # Friday of next week
    ("agle somvar", date(2026, 12, 21)),
    ("20 december", date(2026, 12, 20)),
    ("december 20th", date(2026, 12, 20)),
    ("5 jan", date(2027, 1, 5)),
    ("18 tarikh", date(2026, 12, 18)),
    ("10th", date(2027, 1, 10)),             # day already passed this month
    ("2026-12-22", date(2026, 12, 22)),
    ("22/12", date(2026, 12, 22)),
    ("3 din baad", date(2026, 12, 17)),
    ("sometime", None),
])
def test_dates(text, expected):
    assert resolve_date(text, TODAY).value == expected


@pytest.mark.parametrize("text,expected", [
    ("4 pm", [time(16)]),
    ("shaam 5 baje", [time(17)]),
    ("subah 10 baje", [time(10)]),
    ("saade 4", [time(4, 30), time(16, 30)]),
    ("sava 11 am", [time(11, 15)]),
    ("paune 6 shaam", [time(17, 45)]),
    ("16:30", [time(16, 30)]),
    ("4:30 PM", [time(16, 30)]),
    ("half past 10", [time(10, 30), time(22, 30)]),
    ("char baje", [time(4), time(16)]),
    ("do baje", [time(2), time(14)]),
    ("noon", [time(12)]),
    ("at 7", [time(7), time(19)]),
])
def test_exact_times(text, expected):
    assert resolve_time(text).candidates == expected


def test_time_windows():
    assert resolve_time("morning").window[1] == time(12)
    assert resolve_time("shaam ko").window[0] == time(16)
    assert resolve_time("after 6").window[0] == time(18)
    assert resolve_time("5 baje ke baad").window[0] == time(17)
    assert not resolve_time("can you do it").is_exact


# ---------- availability ----------

def test_closed_sunday_suggests_next_days():
    r = engine().check_availability("checkup", "sunday")
    assert r["available"] is False and r["next_open_days"]


def test_exact_time_free_and_am_pm_resolved_by_hours():
    r = engine().check_availability("cleaning", "kal", "saade 4")  # 4:30 AM closed, 4:30 PM open
    assert r["available"] is True and r["time"] == "4:30 PM"


def test_outside_hours_offers_nearest():
    r = engine().check_availability("consultation", "kal", "3 pm")
    assert r["available"] is False and "outside" in r["reason"]
    assert r["nearest_free"] == ["12:45 PM", "1 PM", "4 PM", "4:15 PM"]


def test_tool_date_text_round_trips():
    # The agent may pass back the date string a tool gave it. It must not be re-read as "next Thursday".
    e = engine()
    r = e.check_availability("cleaning", "next thursday", "4 pm")
    assert r["date"] == "Thursday, 24 December 2026"
    p = e.prepare_booking("Rahul", "9876543210", "cleaning", r["date"], "4 PM")
    assert "24 December" in p["read_back"]


def test_slot_must_fit_duration():
    # Root canal is 90 min; morning block ends 13:30, so 12:30 can't start.
    r = engine().check_availability("rct", "kal", "12:30 pm")
    assert r["available"] is False


def test_past_and_too_far():
    e = engine()
    assert e.check_availability("cleaning", "2026-12-01")["ok"] is False
    assert e.check_availability("cleaning", "2027-03-01")["ok"] is False


def test_min_notice_today():
    r = engine().check_availability("consultation", "aaj", "11:15 am")
    assert r["available"] is False  # needs 30 min notice


def test_blocked_slot_not_offered():
    s = datetime(2026, 12, 15, 16, 0, tzinfo=TZ)
    r = engine(blocked=[(s, s + timedelta(hours=1))]).check_availability("consultation", "kal", "4 pm")
    assert r["available"] is False and r["reason"] == "That time is taken."
    assert not {"4 PM", "4:15 PM", "4:30 PM", "4:45 PM"} & set(r["nearest_free"])


# ---------- booking ----------

def test_two_step_booking_and_no_double_booking():
    e = engine()
    p = e.prepare_booking("rahul", "+91 98765 43210", "cleaning", "kal", "4:30 pm")
    assert p["ok"] and "98765" not in p["read_back"]  # digits are read one by one
    c = e.confirm_booking(p["hold_id"])
    assert c["ok"]
    assert len(e.cal.all()) == 1
    # Same slot for another caller must fail
    p2 = e.prepare_booking("anita", "9123456780", "consultation", "kal", "4:30 pm")
    assert p2["ok"] is False
    # Confirming twice can't book twice
    assert e.confirm_booking(p["hold_id"])["ok"] is False


def test_hold_blocks_slot_for_others():
    e = engine()
    p = e.prepare_booking("rahul", "9876543210", "consultation", "kal", "5 pm")
    assert p["ok"]
    assert e.prepare_booking("anita", "9123456780", "consultation", "kal", "5 pm")["ok"] is False


def test_bad_inputs_are_rejected():
    e = engine()
    r = e.prepare_booking("", "12345", "massage", "kal", "5 pm")
    assert r["ok"] is False and len(r["problems"]) == 3


def test_cancel_requires_matching_phone():
    e = engine()
    p = e.prepare_booking("rahul", "9876543210", "consultation", "kal", "5 pm")
    bid = e.confirm_booking(p["hold_id"])["booking_id"]
    assert e.cancel_booking(bid, "9123456780")["ok"] is False
    assert e.find_booking("9876543210")["bookings"][0]["booking_id"] == bid
    assert e.cancel_booking(bid, "9876543210")["ok"] is True
    assert e.cal.all() == []


def test_call_tool_handles_bad_arguments():
    e = engine()
    assert call_tool(e, "prepare_booking", {"name": "x"})["ok"] is False
    assert call_tool(e, "nope", {})["ok"] is False
    assert call_tool(e, "check_availability", '{"service": "cleaning", "date": "kal"}')["ok"] is True
    assert call_tool(e, "check_availability", "not json")["ok"] is False


def test_business_info():
    e = engine()
    assert "Sun: closed" in e.business_info("timings")["hours"]
    assert e.business_info("what does cleaning cost")["prices"]["cleaning"]
    assert e.business_info("do you do braces?")["answer"] is None


def test_spoken_phone_numbers():
    from receptionist.booking import BookingEngine as B
    assert B.normalize_phone("nine-two-zero-five-seven-nine-eight-six-eight-two") == "9205798682"
    assert B.normalize_phone("nau aath saat chhe paanch, char teen do ek shunya") == "9876543210"
    assert B.normalize_phone("nine eight double seven 6 5 4 3 2 1") == "9877654321"
    assert B.normalize_phone("+91 98765-43210") == "9876543210"
    assert B.normalize_phone("92005798682") is None  # 11 digits: ask again rather than guess


def test_reschedule_is_one_step_and_cancels_old():
    e = engine()
    old = e.confirm_booking(e.prepare_booking("Rahul", "9876543210", "consultation", "kal", "5 pm")["hold_id"])["booking_id"]
    # Move 15 minutes later on the same day: overlaps the old slot, must still work.
    p = e.prepare_booking("Rahul", "9876543210", "consultation", "kal", "5:15 pm", replaces_booking_id=old)
    assert p["ok"] and "cancelled automatically" in p["replaces"]
    c = e.confirm_booking(p["hold_id"])
    assert c["ok"] and c["old_appointment"] == "cancelled"
    assert [b.start.strftime("%H:%M") for b in e.cal.all()] == ["17:15"]


def test_reschedule_needs_matching_phone():
    e = engine()
    old = e.confirm_booking(e.prepare_booking("Rahul", "9876543210", "consultation", "kal", "5 pm")["hold_id"])["booking_id"]
    p = e.prepare_booking("Anita", "9123456780", "consultation", "parso", "5 pm", replaces_booking_id=old)
    assert p["ok"] is False


def test_find_dates_in_sentences():
    from receptionist.dates import find_dates
    assert find_dates("appointment day after tomorrow subah 11 baje", TODAY) == {date(2026, 12, 16)}
    assert find_dates("kal nahi, Thursday ko", TODAY) == {date(2026, 12, 15), date(2026, 12, 17)}
    assert find_dates("Mera number 9876543210 hai, 4:30 PM", TODAY) == set()


def test_booking_a_day_the_caller_never_said_is_refused():
    e = engine()
    e.note_caller("Parso 12 baje cleaning book karna hai")
    r = e.prepare_booking("Rahul", "9876543210", "cleaning", "Tuesday, 15 December", "12:45 pm")
    assert r["ok"] is False and "isn't a day the caller mentioned" in r["problems"][0]
    assert e.prepare_booking("Rahul", "9876543210", "cleaning", "parso", "12:45 pm")["ok"]


def test_day_suggested_by_tool_is_allowed():
    e = engine()
    e.note_caller("Sunday ko filling chahiye")
    e.check_availability("filling", "sunday")  # closed -> suggests next open days
    assert e.prepare_booking("Vikram", "9579754323", "filling", "Monday, 21 December", "6 pm")["ok"]


def test_second_booking_in_same_call_replaces_first():
    e = engine()
    e.confirm_booking(e.prepare_booking("Rahul", "9876543210", "cleaning", "kal", "4 pm")["hold_id"])
    p = e.prepare_booking("Rahul", "9876543210", "cleaning", "kal", "5 pm")
    assert "replaces" in p
    e.confirm_booking(p["hold_id"])
    assert [b.start.strftime("%H:%M") for b in e.cal.all()] == ["17:00"]


def test_holiday_is_closed_with_reason():
    r = engine().check_availability("cleaning", "25 december")
    assert r["available"] is False and "Christmas" in r["reason"] and r["next_open_days"]
    assert engine().prepare_booking("Rahul", "9876543210", "cleaning", "25 december", "11 am")["ok"] is False


def test_special_hours_half_day():
    e = engine()
    assert e.check_availability("consultation", "31 december", "12 pm")["available"] is True
    assert e.check_availability("consultation", "31 december", "5 pm")["available"] is False


def test_business_info_lists_holidays():
    info = engine().business_info("are you closed on any holiday?")
    assert any("Christmas" in x for x in info["upcoming_closures"])


def test_phone_said_in_two_parts_is_joined():
    """17 Dec: "97456" then "81239" was treated as two wrong numbers."""
    e = engine()
    e.note_caller("kal")
    e.note_caller("97456")
    assert "5 digits" in e.phone_note() and "Never give an example" in e.phone_note()
    e.note_caller("81239")
    assert e.heard_phone() == "9745681239" and "9745681239" in e.phone_note()
    r = e.prepare_booking("Sam Gupta", "97456", "consultation", "kal", "5 pm")  # model passes half
    assert r["ok"] and "9 7 4 5 6, 8 1 2 3 9" in r["read_back"]
    assert e.phone_note() == ""


def test_phone_pieces_in_words_and_hindi():
    e = engine()
    for t in ["nine seven four five six", "मेरा नंबर ८१२३९ है"]:
        e.note_caller(t)
    assert e.heard_phone() == "9745681239"


def test_phone_digits_reset_by_other_talk_and_new_attempt():
    e = engine()
    e.note_caller("1 2 3 4 9 7 1 2 4 5")           # not a mobile number
    assert e.heard_phone() is None and "don't make" in e.phone_note()
    e.note_caller("9745681239")                    # a fresh, valid attempt
    assert e.heard_phone() == "9745681239"
    e.note_caller("97456")
    e.note_caller("I would like to come in the morning")
    assert e.phone_note() == ""
