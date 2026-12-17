"""Days, hours and spelled letters written in Indian scripts."""

from datetime import date, datetime

from receptionist.dates import resolve_date, resolve_time
from receptionist.history import tidy
from receptionist.letters import spell_out
from receptionist.native_words import romanize

TODAY = date(2026, 12, 14)  # a Monday


def day(text):
    return resolve_date(text, TODAY).value


def test_hindi_days_in_devanagari():
    assert day("कल") == date(2026, 12, 15)
    assert day("आज") == TODAY
    assert day("परसों") == date(2026, 12, 16)
    assert day("मंगलवार") == date(2026, 12, 15)
    assert day("15 दिसंबर") == date(2026, 12, 15)
    assert day("कल सुबह दस बजे") == date(2026, 12, 15)


def test_other_languages_tomorrow_and_weekdays():
    for word in ("কাল", "நாளை", "రేపు", "ನಾಳೆ", "നാളെ", "કાલે", "ਕੱਲ੍ਹ", "କାଲି"):
        assert day(word) == date(2026, 12, 15), word
    assert day("শুক্রবার") == date(2026, 12, 18)
    assert day("வெள்ளிக்கிழமை") == date(2026, 12, 18)


def test_indian_digits():
    assert romanize("१५ दिसंबर") == "15 december"
    assert day("১৫ december") == date(2026, 12, 15)


def test_times_in_devanagari():
    assert resolve_time("सुबह दस बजे").candidates[0].hour == 10
    assert resolve_time("शाम 5 बजे").candidates[0].hour == 17
    assert resolve_time("दोपहर २ बजे").candidates[0].hour == 14


def test_roman_input_unchanged():
    assert day("kal") == date(2026, 12, 15) and day("next Friday") == resolve_date("next Friday", TODAY).value


def test_spelled_letters_in_hindi_and_bengali():
    assert spell_out("हां सी एच ए यू") == "हां C H A U"
    assert spell_out("হ্যাঁ শুধু আমার স্পেলিংটা হবে সি এইচ এ ইউ").endswith("C H A U")
    assert spell_out("আর ওয়াই") == "R Y"
    assert spell_out("C for Cat H for Horse A for Apple") == "C H A"


def test_normal_sentences_not_touched_by_spelling():
    for s in ("मैं कल आऊंगा", "ए बी", "I will come on Tuesday", "আমি দশটার সময় আসতে চাই।"):
        assert spell_out(s) == s


def call(i, name, args="{}"):
    return {"role": "assistant", "tool_calls": [{"id": i, "type": "function", "function": {"name": name, "arguments": args}}]}


def test_history_drops_empty_tool_calls_and_their_replies():
    msgs = [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "hi"},
        call("a1", "check_availability"),
        {"role": "tool", "tool_call_id": "a1", "content": '{"ok": true}'},
        call("", ""),
        {"role": "tool", "tool_call_id": "", "content": "IN_PROGRESS"},
        {"role": "assistant", "content": "ok"},
    ]
    out = tidy(msgs)
    assert [m["role"] for m in out] == ["system", "user", "assistant", "tool", "assistant"]
    assert all(m.get("tool_call_id") != "" for m in out)


def test_history_keeps_only_recent_messages_starting_at_a_user_turn():
    msgs = [{"role": "system", "content": "s"}]
    for i in range(20):
        msgs += [{"role": "user", "content": f"u{i}"}, call(f"c{i}", "t"), {"role": "tool", "tool_call_id": f"c{i}", "content": "{}"}]
    out = tidy(msgs, 10)
    assert out[0]["role"] == "system" and out[1]["role"] == "user" and len(out) <= 11
    ids = {tc["id"] for m in out if m.get("tool_calls") for tc in m["tool_calls"]}
    assert all(m["tool_call_id"] in ids for m in out if m["role"] == "tool")


def test_history_drops_old_failed_date_lookups():
    bad = '{"ok": false, "error": "Could not understand the date x. Ask which day."}'
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "kal"}, call("b1", "check_availability"),
            {"role": "tool", "tool_call_id": "b1", "content": bad}] + [{"role": "user", "content": f"m{i}"} for i in range(8)]
    out = tidy(msgs)
    assert not any(m.get("tool_calls") or m["role"] == "tool" for m in out)
