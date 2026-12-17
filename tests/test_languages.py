"""Following the caller's language."""

from receptionist.languages import detect, filler_for, script_language
from receptionist.prompt import LANGUAGE_RULES, build_system_prompt


def test_scripts_map_to_languages():
    assert detect("मुझे कल doctor को दिखाना है") == "hi"
    assert detect("আমি কাল ডাক্তার দেখাতে চাই") == "bn"
    assert detect("நான் நாளை மருத்துவரைப் பார்க்க வேண்டும்") == "ta"
    assert detect("నేను రేపు డాక్టర్‌ని చూడాలి") == "te"
    assert detect("ನನಗೆ ನಾಳೆ ವೈದ್ಯರನ್ನು ನೋಡಬೇಕು") == "kn"
    assert detect("എനിക്ക് നാളെ ഡോക്ടറെ കാണണം") == "ml"
    assert detect("મારે કાલે ડૉક્ટરને મળવું છે") == "gu"
    assert detect("ਮੈਨੂੰ ਕੱਲ੍ਹ ਡਾਕਟਰ ਕੋਲ ਜਾਣਾ ਹੈ") == "pa"
    assert detect("ମୋତେ କାଲି ଡାକ୍ତର ଦେଖିବାକୁ ହେବ") == "or"


def test_roman_hindi_and_english():
    assert detect("kal subah cleaning karwani hai") == "hi"
    assert detect("I would like a cleaning next Monday evening") == "en"


def test_short_replies_keep_the_current_language():
    assert detect("yes", "ta") == "ta"
    assert detect("okay thanks", "hi") == "hi"
    assert detect("", "bn") == "bn"
    assert detect("10:30", "te") == "te"


def test_a_real_english_sentence_switches_back():
    assert detect("Actually, can we talk in English please", "hi") == "en"


def test_mixed_script_uses_the_script():
    assert script_language("Actually मुझे कल doctor को दिखाना है") == "hi"
    assert script_language("hello there") is None


def test_every_language_has_fillers():
    for code in ("en", "hi", "bn", "pa", "gu", "or", "ta", "te", "kn", "ml"):
        assert filler_for(code)
    assert filler_for("xx") == filler_for("en")


def test_multi_prompt_and_toothache_rule():
    from datetime import datetime
    from receptionist import Business

    biz = Business.load("business.json")
    text = build_system_prompt(biz, datetime(2026, 12, 14, 12, 0), "multi")
    assert LANGUAGE_RULES["multi"] in text and "Tamil" in text and "Odia" in text
    assert "Tooth pain" in text and "real emergency" in text


def test_reply_note_names_the_language():
    from receptionist.languages import reply_note

    assert reply_note("") == "" and "English" in reply_note("en")
    assert "Bengali" in reply_note("bn") and "translate" in reply_note("bn")
    assert "Roman letters" in reply_note("hi")
    assert "Tamil" in reply_note("ta")


def test_spelling_and_short_english_keep_the_callers_language():
    assert detect("O for orange", "bn") == "bn"
    assert detect("R for red A for Apple", "bn") == "bn"
    assert detect("D E B O R A", "ta") == "ta"
    assert detect("Deborat Chowdhury", "bn") == "bn"
    assert detect("Nine Seven three five", "bn") == "bn"
    assert detect("Sorry can you please speak in English", "bn") == "en"


def test_english_caller_gets_an_english_reminder():
    from receptionist.languages import reply_note

    note = reply_note("en")
    assert "English" in note and "not Hindi" in note
    assert reply_note("") == ""


def test_language_named_by_the_caller():
    from receptionist.languages import asks_to_switch, choice_greeting, named_language

    for text, code in [("English", "en"), ("English please", "en"), ("Hindi mein", "hi"), ("हिंदी", "hi"),
                       ("Bangla", "bn"), ("বাংলায় কথা বলব", "bn"), ("Can we talk in Bengali?", "bn"), ("Tamil", "ta")]:
        assert named_language(text) == code, text
    assert named_language("I want to book an appointment") is None
    assert asks_to_switch("Hindi mein bolo") == "hi"
    assert asks_to_switch("My mother only speaks Hindi at home and she will come for a cleaning") is None
    assert choice_greeting(["en", "hi", "bn"]).endswith("English, Hindi, ya Bangla?")
