"""The filter between the LLM and the voice."""

from receptionist.speech_guard import SpeechCleaner


def spoken(chunks):
    c = SpeechCleaner()
    return "".join(c.feed(x) for x in chunks), c.cut


def test_normal_reply_unchanged():
    text, cut = spoken(["Your ", "cleaning is booked for ", "Monday, 14 December at 10:30 AM. ", "Anything else?"])
    assert text == "Your cleaning is booked for Monday, 14 December at 10:30 AM. Anything else?" and not cut


def test_numbers_and_spelling_kept():
    text, _ = spoken(["Phone 98765 43210. ", "Spelled D E B O R A T O."])
    assert text == "Phone 98765 43210. Spelled D E B O R A T O."


def test_stage_directions_removed_even_across_chunks():
    text, _ = spoken(["Which time works. ", "(Waiting for ", "the caller's response.)", " May I have your name?"])
    assert "Waiting" not in text and text.split() == ["Which", "time", "works.", "May", "I", "have", "your", "name?"]


def test_dot_runs_and_odd_spaces_removed():
    text, cut = spoken(["We have 10:30 AM and", "  ...", "  … ", "\n\nWhich time suits you?"])
    assert "." not in text.replace("Which time suits you?", "") and "Which time suits you?" in text and not cut


def test_degenerate_reply_is_cut_off():
    junk = ["Deb", "………… ", "\n\n...... …... \n\n"] + ["\n\n... \n\n…\n\nWe... \n\nOkay\n\n..."] * 30
    text, cut = spoken(junk)
    assert cut and len(text) < 20


def test_reply_stops_after_its_first_question():
    text, cut = spoken(["Which time works for you? ", "Great. ", "May I have your name? ", "And your number?"])
    assert text == "Which time works for you?" and not cut


def test_statement_before_the_question_is_kept():
    text, _ = spoken(["We have slots at 10 AM and 4 PM. Which", " time works for you", "? Great."])
    assert text == "We have slots at 10 AM and 4 PM. Which time works for you?"
