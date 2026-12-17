"""Follow the caller's language.

The speech-to-text hands us text; the script it is written in tells us the language
(Devanagari is Hindi, Tamil script is Tamil, and so on). Roman script is English unless it
carries Hindi words ("kal", "chahiye"), which makes it Hinglish. Very short Roman replies
("yes", "ok", "10 baje" is Hindi, but "okay") keep whatever language the call was already in,
so one word never flips the voice.
"""

from __future__ import annotations

import re

# (first code point, last code point, language code)
SCRIPTS = [
    (0x0900, 0x097F, "hi"),   # Devanagari (Hindi; Marathi is spoken the same way here)
    (0x0600, 0x06FF, "hi"),   # Arabic script: speech-to-text writes Hindi/Urdu this way
    (0x0980, 0x09FF, "bn"),
    (0x0A00, 0x0A7F, "pa"),
    (0x0A80, 0x0AFF, "gu"),
    (0x0B00, 0x0B7F, "or"),
    (0x0B80, 0x0BFF, "ta"),
    (0x0C00, 0x0C7F, "te"),
    (0x0C80, 0x0CFF, "kn"),
    (0x0D00, 0x0D7F, "ml"),
]

NAMES = {
    "en": "English", "hi": "Hindi", "bn": "Bengali", "pa": "Punjabi", "gu": "Gujarati", "or": "Odia",
    "ta": "Tamil", "te": "Telugu", "kn": "Kannada", "ml": "Malayalam",
}

HINDI_HINTS = re.compile(
    r"\b(hai|haan|han|nahi|nahin|mujhe|mujhko|chahiye|karna|karni|karwana|kal|parso|aaj|ka|ki|ko|kya|baje|ji|"
    r"theek|thik|accha|acha|bataiye|dikhana|dikhani|abhi|subah|shaam|dopahar|raat)\b",
    re.I,
)

# One short line, in the caller's own language, played while a booking step runs.
FILLERS = {
    "en": ["One sec.", "Just a moment.", "Let me check."],
    "hi": ["Ek second.", "Ek minute, dekh leti hoon.", "Haan, check karti hoon."],
    "bn": ["এক মিনিট।", "একটু অপেক্ষা করুন।"],
    "pa": ["ਇੱਕ ਮਿੰਟ।", "ਥੋੜ੍ਹਾ ਰੁਕੋ।"],
    "gu": ["એક મિનિટ.", "જરા રાહ જુઓ."],
    "or": ["ଟିକେ ଅପେକ୍ଷା କରନ୍ତୁ।"],
    "ta": ["ஒரு நிமிடம்.", "சற்று காத்திருங்கள்."],
    "te": ["ఒక్క నిమిషం.", "కొంచెం ఆగండి."],
    "kn": ["ಒಂದು ನಿಮಿಷ.", "ಸ್ವಲ್ಪ ಕಾಯಿರಿ."],
    "ml": ["ഒരു നിമിഷം.", "അൽപം കാത്തിരിക്കൂ."],
}


def script_language(text: str) -> str | None:
    """The language of the script most of the letters are written in, or None for Roman/no letters."""
    counts: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        for lo, hi, code in SCRIPTS:
            if lo <= cp <= hi:
                counts[code] = counts.get(code, 0) + 1
                break
    return max(counts, key=counts.get) if counts else None


SPELLING_WORDS = {"for", "as", "in", "like", "double", "triple", "capital", "small", "and", "then", "spelled", "spelling",
                  "zero", "oh", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"}


def detect(text: str, previous: str = "en") -> str:
    """Language of one caller turn. `previous` is kept when the turn is too short to tell."""
    found = script_language(text)
    if found:
        # Speech-to-text sometimes writes a Bengali speaker's word in Devanagari: one or two words
        # in another Indian script are not a change of language.
        if previous not in ("en", found) and len(text.split()) < 3:
            return previous
        return found
    words = re.findall(r"[A-Za-z']+", text)
    if not words:
        return previous
    if previous not in ("en", "hi"):
        # Bengali, Tamil, ... callers' words in Roman letters often look Hindi ("ki", "kal", "haan"):
        # only clear English moves them off their language.
        from receptionist.names import is_spelling, spelled_letters

        real = [w for w in words if len(w) > 1 and w.lower() not in SPELLING_WORDS]
        if is_spelling(*spelled_letters(text)) or HINDI_HINTS.search(text) or len(real) < 4:
            return previous
        return "en"
    if HINDI_HINTS.search(text):
        return "hi"
    from receptionist.names import is_spelling, spelled_letters

    if is_spelling(*spelled_letters(text)):
        return previous
    # Spelling ("D E B", "R for red"), names and numbers are said in English letters by everyone,
    # so they never count as switching to English.
    real = [w for w in words if len(w) > 1 and w.lower() not in SPELLING_WORDS]
    if len(real) <= 2 or (previous not in ("en", "hi") and len(real) < 4):
        return previous
    return "en"


def filler_for(code: str) -> list[str]:
    return FILLERS.get(code, FILLERS["en"])


def reply_note(code: str) -> str:
    """One system line saying which language to answer in; empty for English or when unknown.
    Sent at the end of every request, because over a long call (and after English tool results)
    models drift back to Hindi or English even when the prompt says to follow the caller."""
    if not code:
        return ""
    if code == "en":
        return ("The caller is speaking English. Reply only in English, not Hindi or Hinglish, "
                "including when you read back results from a tool.")
    if code == "hi":
        return ("The caller is speaking Hindi. Reply in Hindi written in Roman letters (Hinglish), "
                "including when you read back results from a tool: translate them, keep names and numbers.")
    name = NAMES.get(code, code)
    return (f"The caller is speaking {name}. Reply only in {name}, in {name} script, not Hindi or English, "
            f"including when you read back results from a tool: translate them, keep names and numbers.")


# ---------- choosing a language at the start of the call ----------

SPOKEN_NAME = {"en": "English", "hi": "Hindi", "bn": "Bangla", "ta": "Tamil", "te": "Telugu", "kn": "Kannada",
               "ml": "Malayalam", "gu": "Gujarati", "pa": "Punjabi", "or": "Odia"}

# How callers name a language, in Roman letters and in its own (or a neighbouring) script.
LANGUAGE_WORDS = {
    "en": ["english", "angrezi", "angreji", "inglish", "अंग्रेज़ी", "अंग्रेजी", "इंग्लिश", "ইংরেজি", "ইংলিশ"],
    "hi": ["hindi", "हिंदी", "हिन्दी", "হিন্দি", "ہندی"],
    "bn": ["bangla", "bengali", "bangali", "bengoli", "বাংলা", "বাঙালি", "বাঙ্গালি", "बंगाली", "बांग्ला"],
    "ta": ["tamil", "தமிழ்"], "te": ["telugu", "తెలుగు"], "kn": ["kannada", "ಕನ್ನಡ"],
    "ml": ["malayalam", "മലയാളം"], "gu": ["gujarati", "ગુજરાતી"], "pa": ["punjabi", "ਪੰਜਾਬੀ"],
    "or": ["odia", "oriya", "ଓଡ଼ିଆ"],
}


def named_language(text: str) -> str | None:
    """The language a caller names ("Bangla", "हिंदी में", "English please"), or None."""
    low = text.lower()
    found = []
    for code, words in LANGUAGE_WORDS.items():
        for w in words:
            hit = re.search(rf"\b{w}", low) if w.isascii() else (w in text)
            if hit:
                found.append((hit.start() if hit is not True and w.isascii() else text.find(w), code))
                break
    return min(found)[1] if found else None


def asks_to_switch(text: str) -> str | None:
    """Mid-call: "can we talk in Bengali", "Hindi mein bolo". Only short turns, so a sentence that
    merely mentions a language ("my mother only speaks Hindi at home, and...") doesn't switch."""
    code = named_language(text)
    return code if code and len(text.split()) <= 8 else None


def choice_greeting(options: list[str]) -> str:
    names = [SPOKEN_NAME.get(c, c) for c in options]
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + ", ya " + names[-1]
    return f"Aap kis bhasha mein baat karna chahenge? {listed}?"
