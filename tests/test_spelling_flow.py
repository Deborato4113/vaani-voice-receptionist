"""The exact call that went wrong: name corrected by spelling, then re-prepared."""

from receptionist.names import apply_spelling, spelled_letters
from tests.test_booking import engine


def test_correcting_the_name_keeps_the_callers_own_slot():
    e = engine()
    first = e.prepare_booking("Deborat Chowdhury", "9735895530", "consultation", "kal", "5 pm")
    assert first["ok"]
    again = e.prepare_booking("Deborat Chowdhury", "9735895530", "consultation", "kal", "5 pm")
    assert again["ok"], again  # used to say "That time is not free" because of its own hold


def test_spelling_in_pieces_fixes_the_name():
    e = engine()
    e.note_caller("kal 5 baje")
    for turn in ["D", "For dog. E for egg", "B. ball for Orange", "R for red A for Apple", "T for Tiger", "O for orange"]:
        e.note_caller(turn)
    r = e.prepare_booking("Deborat Chowdhury", "9735895530", "consultation", "kal", "5 pm")
    assert r["ok"] and r["read_back"].startswith("Deborato Chowdhury, spelled D E B O R A T O,")


def test_spelling_both_words_in_letters():
    e = engine()
    e.note_caller("kal")
    for turn in ["D E", "B O", "R A", "T O", "C H A U", "D H U R Y চৌধুরী।"]:
        e.note_caller(turn)
    r = e.prepare_booking("Deborat Chowdhury", "9735895530", "consultation", "kal", "5 pm")
    assert r["read_back"].startswith("Deborato Chaudhury,")


def test_agent_speaking_ends_a_spelled_word():
    e = engine()
    e.note_caller("C H A U D H U R Y")
    e.end_spelling()
    e.note_caller("D E B O R A T O")
    assert e.prepare_booking("Deborat Chowdhury", "9735895530", "consultation", "kal", "5 pm")["read_back"].startswith(
        "Deborato Chaudhury,")


def test_other_phones_hold_still_blocks():
    e = engine()
    assert e.prepare_booking("Rahul", "9876543210", "consultation", "kal", "5 pm")["ok"]
    assert e.prepare_booking("Anita", "9123456780", "consultation", "kal", "5 pm")["ok"] is False


def test_read_back_is_built_in_bengali_and_hindi():
    e = engine()
    e.reply_language = "bn"
    r = e.prepare_booking("Rahul", "9876543210", "consultation", "kal", "5 pm")
    assert "বানান R A H U L" in r["read_back"] and "ফোন নম্বর" in r["read_back"] and "word for word" in r["next_step"]
    e.reply_language = "hi"
    r = e.prepare_booking("Rahul", "9876543210", "consultation", "kal", "5 pm")
    assert "spelling R A H U L" in r["read_back"] and "phone number" in r["read_back"]
    e.reply_language = "ta"
    r = e.prepare_booking("Rahul", "9876543210", "consultation", "kal", "5 pm")
    assert "Tamil" in r["next_step"]


def test_call_from_15_december():
    """Real turns from the log: R heard as "Art", the name said after the last letter."""
    e = engine()
    e.reply_language = "bn"
    e.note_caller("kal")
    first = e.prepare_booking("Debara Chowdhury", "9735895530", "extraction", "kal", "10 am")
    assert first["ok"]
    e.note_caller("না আমার নামের স্পেলিংটা ভুল আছে")
    e.end_spelling()  # Priya asked them to spell
    for turn in ["D for dog", "E for egg B for ball O for Orange Art for Red A for Apple T for Tiger", "O for orange Devrat"]:
        e.note_caller(turn)
    note = e.spelling_note()
    assert "D E B O R A T O" in note and "Never spell" in note
    r = e.prepare_booking("Debara Chowdhury", "9735895530", "extraction", "kal", "10 am")
    assert r["ok"] and r["read_back"].startswith("Deborato Chowdhury, বানান D E B O R A T O,"), r
    assert e.spelling_note() == ""  # used up


def test_letter_then_word_in_the_next_turn_gives_one_letter():
    e = engine()
    e.note_caller("kal")
    for turn in ["D", "for Dog", "E for Egg", "B for Ball"]:
        e.note_caller(turn)
    assert "D E B" in e.spelling_note() and "D D" not in e.spelling_note()


def test_ordinary_sentences_are_not_spelling():
    for t in ["I want it for tomorrow", "Nine Seven", "Haan sahi hai", "আমি একটি বুকিং করতে চাই।"]:
        letters, other = spelled_letters(t)
        assert not (letters and len(letters) >= 2 * other), t


def test_apply_spelling():
    assert apply_spelling("Deborat Chowdhury", "DEBORATOCHAUDHURY") == "Deborato Chaudhury"
    assert apply_spelling("Deborat Chowdhury", "CHAUDHURY") == "Deborat Chaudhury"
    assert apply_spelling("Deborat Chowdhury", "XYZQ") == "Deborat Chowdhury"


def test_guard_spots_the_model_spelling_a_name_itself():
    from receptionist.speech_guard import SPELLED_PAIRS

    assert len(SPELLED_PAIRS.findall("D for Dog E for Egg B for Boy A for Apple")) >= 3
    assert len(SPELLED_PAIRS.findall('বলুন, যেমন "D for Dog, E for Egg"')) < 3  # asking with an example is fine
    assert not SPELLED_PAIRS.findall("Deborato Chowdhury, বানান D E B O R A T O")


def test_call_with_pairs_split_across_turns():
    """15 Dec, 01:50: every "X for" and its word arrived as separate turns, Egg came back as "এক"."""
    e = engine()
    e.reply_language = "bn"
    e.note_caller("kal")
    turns = ["D for", "Dog", "E for", "এক।", "B for ball", "O for", "Orange", "R for", "Red",
             "A for", "Apple", "T for", "Tigers", "O for", "Oval"]
    for t in turns:
        e.note_caller(t)
        assert e.spelling_now, t  # Priya stays quiet through all of it
    e.end_spelling()  # the pause
    assert e.spellings[-1] == "DEBORATO"
    r = e.prepare_booking("দেবরাত চৌধুরী Deboratchoudhuri", "9735895530", "extraction", "kal", "4 pm")
    assert r["ok"] and r["read_back"].startswith("Deborato Choudhuri, বানান D E B O R A T O,"), r


def test_trailing_for_then_silence_keeps_the_letter():
    e = engine()
    for t in ["D for Dog", "E for Egg", "B for"]:
        e.note_caller(t)
    e.end_spelling()
    assert e.spellings[-1] == "DEB"


def test_ordinary_turns_are_not_held():
    e = engine()
    for t in ["kal subah 10 baje", "আমি সকাল ১০টায় আসতে চাই।", "I want it for", "Deborat Chowdhury"]:
        e.note_caller(t)
        assert not e.spelling_now, t


def test_bengali_never_drifts_to_hindi_on_a_word_or_two():
    from receptionist.languages import detect

    assert detect("আণি", "bn") == "bn"
    assert detect("आणि निवडा", "bn") == "bn"          # stray Devanagari from speech-to-text
    assert detect("ki kal haan", "bn") == "bn"         # Bengali in Roman letters
    assert detect("D for", "bn") == "bn"
    assert detect("मुझे कल सुबह का समय चाहिए", "bn") == "hi"  # a real Hindi sentence still switches
    assert detect("Can you please speak in English now", "bn") == "en"
