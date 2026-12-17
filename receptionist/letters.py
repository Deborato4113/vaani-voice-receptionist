"""Spelled names, as speech-to-text writes them.

A caller spelling "C H A U D H U R Y" in an Indian-language call is often transcribed as the letter
*names* in that script ("सी एच ए यू", "সি এইচ এ ইউ") or as "C for Cat, H for Horse". The model then
has to guess. This turns those back into plain Latin letters before the model sees them.
"""

from __future__ import annotations

import re

LETTERS: dict[str, str] = {}


def _add(letter: str, *names: str) -> None:
    for n in names:
        LETTERS[n] = letter


# Devanagari
for _l, _n in {
    "A": ("ए",), "B": ("बी",), "C": ("सी",), "D": ("डी",), "E": ("ई",), "F": ("एफ",), "G": ("जी",),
    "H": ("एच",), "I": ("आई",), "J": ("जे",), "K": ("के",), "L": ("एल",), "M": ("एम",), "N": ("एन",),
    "O": ("ओ",), "P": ("पी",), "Q": ("क्यू", "क्यु"), "R": ("आर",), "S": ("एस",), "T": ("टी",),
    "U": ("यू",), "V": ("वी",), "W": ("डब्ल्यू", "डब्लू", "डबल्यू"), "X": ("एक्स",), "Y": ("वाई",),
    "Z": ("जेड", "ज़ेड", "ज़ी"),
}.items():
    _add(_l, *_n)
# Bengali
for _l, _n in {
    "A": ("এ",), "B": ("বি",), "C": ("সি",), "D": ("ডি",), "E": ("ই",), "F": ("এফ",), "G": ("জি",),
    "H": ("এইচ",), "I": ("আই",), "J": ("জে",), "K": ("কে",), "L": ("এল",), "M": ("এম",), "N": ("এন",),
    "O": ("ও",), "P": ("পি",), "Q": ("কিউ",), "R": ("আর",), "S": ("এস",), "T": ("টি",),
    "U": ("ইউ",), "V": ("ভি",), "W": ("ডাবলু", "ডাব্লিউ", "ডাবল্যু"), "X": ("এক্স",), "Y": ("ওয়াই",),
    "Z": ("জেড",),
}.items():
    _add(_l, *_n)

# One-vowel names that are also everyday words ("ए", "ई", "ओ", "ও", "এ", "ই"): not enough on their own.
WEAK = {"ए", "ई", "ओ", "এ", "ই", "ও"}

_PUNCT = ",.।|-"
_FOR_WORD = re.compile(r"\b([A-Za-z])\s+(?:for|as in|se)\s+[A-Za-z]+", re.I)


def _letter(token: str) -> str | None:
    t = token.strip(_PUNCT)
    if len(t) == 1 and t.isascii() and t.isalpha():
        return t.upper()
    return LETTERS.get(t)


def spell_out(text: str) -> str:
    """Rewrite runs of spoken letter names as Latin letters; leave everything else alone."""
    words = text.split()
    out: list[str] = []
    i = 0
    while i < len(words):
        j = i
        run: list[str] = []
        while j < len(words):
            letter = _letter(words[j])
            if letter is None:
                break
            run.append(letter)
            j += 1
        strong = [w for w in words[i:j] if w.strip(_PUNCT) not in WEAK]
        native = any(not w.strip(_PUNCT).isascii() for w in words[i:j])
        if native and (len(run) >= 3 or (len(run) == 2 and len(strong) == 2)):
            out.extend(run)
            i = j
        else:
            out.append(words[i])
            i += 1
    text = " ".join(out)
    if len(_FOR_WORD.findall(text)) >= 2:
        text = _FOR_WORD.sub(lambda m: m.group(1).upper(), text)
    return text
