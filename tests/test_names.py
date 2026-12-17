"""Getting names spelled right: spelled letters, read-back spelling, returning callers."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from receptionist.booking import Business, BookingEngine
from receptionist.calendars import LocalCalendar
from receptionist.names import clean_name, same_sounding, spell_out

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 14, 11, 0, tzinfo=ZoneInfo("Asia/Kolkata"))


@pytest.mark.parametrize("said,expected", [
    ("Chaudhri, C H A U D H U R Y", "Chaudhury"),
    ("deborato C-H-A-U-D-H-U-R-Y", "Deborato Chaudhury"),
    ("Deborato Chaudhri D E B O R A T O C H A U D H U R Y", "Deborato Chaudhury"),
    ("Deborato Chaudhri, D E B O R A T O, C H A U D H U R Y", "Deborato Chaudhury"),
    ("D E B O R A T O, C H A U D H U R Y", "Deborato Chaudhury"),
    ("Deborato Chaudhri, spelled C H A U D H U R Y", "Deborato Chaudhury"),
    ("Chaudhury spelled see aitch a u d aitch u r y", "Chaudhury"),
    ("Anna, A double N A", "Anna"),
    ("D'Souza, D apostrophe S O U Z A", "D'Souza"),
    ("A K Sharma", "A. K. Sharma"),
    ("rahul sharma", "Rahul Sharma"),
    ("McDonald", "McDonald"),
    ("mera naam Ritika hai", "Ritika"),
])
def test_clean_name(said, expected):
    assert clean_name(said).name == expected


def test_same_sounding_and_spell_out():
    assert same_sounding("Deborato Chaudhri", "Deborato Chaudhury")
    assert same_sounding("Debarata Choudhury", "Deborato Chaudhury")
    assert not same_sounding("Rahul Sharma", "Rohan Sharma")
    assert spell_out("Deborato Chaudhury") == "D E B O R A T O, C H A U D H U R Y"


def engine(cal=None, mode="new"):
    return BookingEngine(Business.load(ROOT / "business.json"), cal or LocalCalendar(), now=lambda: NOW,
                         name_spelling=mode)


def test_new_name_is_spelled_in_read_back_and_saved_as_spelled():
    e = engine()
    p = e.prepare_booking("Deborato Chaudhri, C H A U D H U R Y", "9876543210", "cleaning", "kal", "5 pm")
    assert p["read_back"].startswith("Deborato Chaudhury, spelled D E B O R A T O, C H A U D H U R Y,")
    e.confirm_booking(p["hold_id"])
    assert e.cal.all()[0].name == "Deborato Chaudhury"


def test_returning_caller_keeps_confirmed_spelling_without_spelling_again():
    cal = LocalCalendar()
    first = engine(cal)
    first.confirm_booking(first.prepare_booking("Deborato Chaudhury", "9876543210", "cleaning", "kal", "5 pm")["hold_id"])
    e = engine(cal)
    assert e.known_name("98765 43210") == "Deborato Chaudhury"
    p = e.prepare_booking("Deborato Chaudhri", "9876543210", "consultation", "parso", "11 am")  # speech-to-text's guess
    assert "Chaudhury" in p["read_back"] and "spelled" not in p["read_back"] and "name_note" in p


def test_different_person_on_same_number_is_not_renamed():
    cal = LocalCalendar()
    first = engine(cal)
    first.confirm_booking(first.prepare_booking("Rahul Sharma", "9876543210", "cleaning", "kal", "5 pm")["hold_id"])
    p = engine(cal).prepare_booking("Anita Sharma", "9876543210", "consultation", "parso", "11 am")
    assert p["read_back"].startswith("Anita Sharma, spelled")


def test_spelling_modes():
    assert "spelled" in engine(mode="always").prepare_booking("Rahul", "9876543210", "cleaning", "kal", "5 pm")["read_back"]
    assert "spelled" not in engine(mode="off").prepare_booking("Rahul", "9876543210", "cleaning", "kal", "5 pm")["read_back"]


def test_spell_out_keeps_vowel_signs_with_their_letter():
    assert spell_out("দেবরাত") == "দে ব রা ত"
