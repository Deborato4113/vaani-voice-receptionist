"""The 26 letters, how each is written for text-to-speech in three languages, and how
speech-to-text tends to write a spoken letter (used to score Sarvam as the baseline)."""

from __future__ import annotations

import re
import string

LETTERS = list(string.ascii_uppercase)

# Text that makes a TTS voice say the letter's name, in each language's own style.
TTS_TEXT = {
    "en-IN": {L: f"{L}." for L in LETTERS},
    "hi-IN": dict(zip(LETTERS, "ए बी सी डी ई एफ जी एच आई जे के एल एम एन ओ पी क्यू आर एस टी यू वी डब्ल्यू एक्स वाई ज़ेड".split())),
    "bn-IN": dict(zip(LETTERS, "এ বি সি ডি ই এফ জি এইচ আই জে কে এল এম এন ও পি কিউ আর এস টি ইউ ভি ডাব্লিউ এক্স ওয়াই জেড".split())),
}

# How speech-to-text writes a lone spoken letter, when it doesn't just write the letter.
SOUNDS_LIKE = {
    "ay": "A", "eh": "A", "hey": "A", "bee": "B", "be": "B", "see": "C", "sea": "C", "si": "C",
    "dee": "D", "di": "D", "ee": "E", "e": "E", "ef": "F", "eff": "F", "if": "F", "gee": "G", "ji": "G", "jee": "G",
    "aitch": "H", "edge": "H", "etch": "H", "each": "H", "eye": "I", "ai": "I", "jay": "J", "je": "J",
    "kay": "K", "ok": "K", "okay": "K", "ke": "K", "el": "L", "ell": "L", "al": "L", "em": "M", "am": "M",
    "en": "N", "an": "N", "and": "N", "oh": "O", "owe": "O", "pee": "P", "pea": "P", "pi": "P",
    "cue": "Q", "queue": "Q", "kyu": "Q", "q": "Q", "are": "R", "ar": "R", "our": "R", "art": "R", "aar": "R",
    "es": "S", "ess": "S", "yes": "S", "tea": "T", "tee": "T", "ti": "T", "you": "U", "yu": "U", "u": "U",
    "vee": "V", "we": "V", "wee": "V", "double": "W", "doubleyou": "W", "ex": "X", "eggs": "X", "ax": "X",
    "why": "Y", "wai": "Y", "way": "Y", "zed": "Z", "zee": "Z", "jed": "Z", "zet": "Z",
}
for _lang in ("hi-IN", "bn-IN"):
    for _L, _w in TTS_TEXT[_lang].items():
        SOUNDS_LIKE.setdefault(_w, _L)


def letter_from_transcript(text: str) -> str | None:
    """Best guess at which letter a short transcript is, or None if it doesn't read as one."""
    t = text.strip().lower()
    t = re.sub(r"[।.,!?'\"]", " ", t).strip()
    if not t:
        return None
    if re.fullmatch(r"[a-z]", t):
        return t.upper()
    joined = t.replace(" ", "")
    if joined in SOUNDS_LIKE:
        return SOUNDS_LIKE[joined]
    for w in t.split():
        if re.fullmatch(r"[a-z]", w):
            return w.upper()
        if w in SOUNDS_LIKE:
            return SOUNDS_LIKE[w]
    return None
