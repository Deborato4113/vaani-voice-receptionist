"""Getting people's names spelled right.

Speech can't tell "Chaudhri" from "Chaudhury": they sound the same, so no
speech-to-text model can know which one the caller means. Only spelling can.
This module turns what the caller said, including any letters they spelled
out, into a correctly spelled name, and compares names by sound so a returning
caller's known spelling can be reused.

    clean_name("Chaudhri, C H A U D H U R Y")      -> "Chaudhury"
    clean_name("deborato C-H-A-U-D-H-U-R-Y")       -> "Deborato Chaudhury"
    clean_name("A K Sharma")                        -> "A. K. Sharma"
    same_sounding("Deborato Chaudhri", "Deborato Chaudhury") -> True
"""

from __future__ import annotations

import unicodedata

import difflib
import re
from dataclasses import dataclass, field

# Words people (or speech-to-text) use for letters.
LETTER_WORDS = {
    "aitch": "h", "haitch": "h", "ech": "h", "bee": "b", "cee": "c", "see": "c", "dee": "d", "ee": "e",
    "eff": "f", "gee": "g", "jay": "j", "kay": "k", "el": "l", "ell": "l", "em": "m", "en": "n",
    "pee": "p", "cue": "q", "queue": "q", "ar": "r", "are": "r", "ess": "s", "tee": "t", "you": "u",
    "vee": "v", "ex": "x", "why": "y", "zed": "z", "zee": "z",
}
FILLER = {"spelled", "spelt", "spelling", "spell", "it's", "its", "is", "as", "that's", "thats", "hai",
          "matlab", "means", "like", "the", "name", "my", "naam", "mera", "letters", "letter"}


@dataclass
class CleanName:
    name: str
    spelled: list[str] = field(default_factory=list)  # words the caller spelled out


def _skeleton(word: str) -> str:
    """Consonant outline, so spellings of the same sound match: Chaudhri/Chaudhury -> cdr."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return ""
    first, rest = w[0], re.sub(r"[aeiouyhw]", "", w[1:])
    out = first if first not in "aeiouyhw" else ""
    for ch in rest:
        if not out or out[-1] != ch:
            out += ch
    return out or first


def same_sounding(a: str, b: str) -> bool:
    """True if two names are the same words spelled differently (Chaudhri / Chaudhury)."""
    wa, wb = a.split(), b.split()
    return len(wa) == len(wb) and all(_skeleton(x) == _skeleton(y) for x, y in zip(wa, wb))


BREAK = ("|", False)  # a comma or pause between spelled words


def _tokens(text: str) -> list[tuple[str, bool]]:
    """(token, is_letter). Expands C-H-A-U and C.H.A.U, and 'double D'. Commas become BREAK."""
    raw = [t for t in re.split(r"[\s;/]+|(,)", text.strip()) if t]
    out: list[tuple[str, bool]] = []
    repeat = 1
    spelling = False  # just heard "spelled ..." so letter names like "see" count as letters
    for t in raw:
        low = t.lower().strip(".")
        if t == ",":
            out.append(BREAK)
            continue
        if low.startswith("spel"):
            spelling = True
            continue
        if low in ("apostrophe", "hyphen", "dash") and out and out[-1][1]:
            out.append(("'" if low == "apostrophe" else "-", True))
            continue
        if low in ("double", "triple"):
            repeat = 2 if low == "double" else 3
            continue
        if re.fullmatch(r"([A-Za-z][-.])+[A-Za-z]\.?", t):  # C-H-A-U or C.H.A.U
            letters = re.findall(r"[A-Za-z]", t)
            out += [(letters[0], True)] * (repeat - 1) + [(ch, True) for ch in letters]
        elif re.fullmatch(r"[A-Za-z]\.?", t):
            out += [(t[0], True)] * repeat
        elif low in LETTER_WORDS and (spelling or (out and out[-1][1])):  # "see aitch" inside a spelling
            out += [(LETTER_WORDS[low], True)] * repeat
        elif low in FILLER:
            pass
        else:
            out.append((t.strip(".-'\""), False))
            spelling = False
        repeat = 1
    return out


def _cap(word: str) -> str:
    if word.islower() or word.isupper():  # d'souza -> D'Souza, ram-kumar -> Ram-Kumar
        return re.sub(r"(^|['-])([a-z])", lambda m: m.group(1) + m.group(2).upper(), word.lower())
    return word  # mixed case as given, e.g. McDonald


def _splits(run: str, targets: list[str]) -> list[list[str]]:
    """Every way to cut a run of letters into len(targets) words that sound like the targets."""
    if len(targets) == 1:
        return [[run]] if _skeleton(run) == _skeleton(targets[0]) else []
    out = []
    for cut in range(1, len(run)):
        head = run[:cut]
        if _skeleton(head) == _skeleton(targets[0]):
            out += [[head] + rest for rest in _splits(run[cut:], targets[1:])]
    return out


def _split_run(run: str, targets: list[str]) -> list[str] | None:
    """The cut whose words look most like what was said ("Deborato" not "Deborat" + "o...")."""
    options = _splits(run, targets)
    if not options:
        return None
    return max(options, key=lambda parts: sum(difflib.SequenceMatcher(None, p, t.lower()).ratio()
                                               for p, t in zip(parts, targets)))


def clean_name(text: str | None) -> CleanName:
    tokens = _tokens(text or "")
    words: list[str] = []
    spelled: list[str] = []
    since_spelled: list[int] = []  # indexes of spoken words after the last spelled run
    i = 0
    while i < len(tokens):
        tok, is_letter = tokens[i]
        if (tok, is_letter) == BREAK:
            i += 1
            continue
        if not is_letter:
            words.append(tok)
            since_spelled.append(len(words) - 1)
            i += 1
            continue
        # Letters up to the next spoken word; commas inside split it into several spelled words.
        j = i
        while j < len(tokens) and (tokens[j][1] or tokens[j] == BREAK):
            j += 1
        groups = "".join(t if (t, f) != BREAK else " " for t, f in tokens[i:j]).split()
        i = j
        if len(groups) > 1 and not since_spelled:  # "D E B O R A T O, C H A U D H U R Y" on its own
            for g in groups:
                words.append(g.lower() if len(g) > 2 else " ".join(f"{c.upper()}." for c in g))
                if len(g) > 2:
                    spelled.append(g.lower())
            continue
        run = "".join(groups).lower()
        if len(run) <= 2 and not since_spelled:  # initials at the start: "A K Sharma"
            words += [f"{ch.upper()}." for ch in run]
            continue
        # Spelled after spoken words: replace the spoken words it spells.
        placed = False
        for k in range(len(since_spelled), 0, -1):
            idx = since_spelled[-k:]
            parts = _split_run(run, [words[x] for x in idx])
            if parts:
                for x, p in zip(idx, parts):
                    words[x] = p
                spelled += parts
                since_spelled = since_spelled[:-k]
                placed = True
                break
        if not placed:
            if len(run) <= 2:
                words += [f"{ch.upper()}." for ch in run]
            else:
                words.append(run)
                spelled.append(run)
        since_spelled = []
    name = " ".join(_cap(w) if not w.endswith(".") else w for w in words if w)
    return CleanName(name=name, spelled=[_cap(s) for s in spelled])


def _clusters(word: str) -> list[str]:
    """Letters of a word; vowel signs and other marks stay with the letter before them (দে, রা)."""
    out: list[str] = []
    for ch in word:
        if unicodedata.category(ch).startswith("M") and out:
            out[-1] += ch
        elif ch.isalpha():
            out.append(ch.upper() if ch.isascii() else ch)
    return out


def spell_out(name: str) -> str:
    """"Deborato Chaudhury" -> "D E B O R A T O, C H A U D H U R Y"; other scripts spell by syllable letters."""
    return ", ".join(" ".join(_clusters(w)) for w in name.split() if _clusters(w))

# ---------- spelling heard across several caller turns ----------

def spelled_letters(text: str, last_single: str = "") -> tuple[list[str], int]:
    """Letters a caller spelled in one turn, and how many other English words there were.

    In "R for Red" the example word is what counts: speech-to-text hears words far better than
    bare letter names ("R" often comes out as "Art", "are", "our"), so the label before "for" is
    ignored and the first letter of the word after it is used. Bare letters ("D E B") count too.
    Words in other scripts are ignored: they are usually the name said normally.
    """
    tokens = re.findall(r"[A-Za-z]+", text)
    if trailing_label(text, ongoing=True):  # "... E for": the word comes in the next turn
        tokens = tokens[:-2]
    letters: list[str] = []
    other = 0
    prev_single = last_single
    pairs = sum(1 for k, t in enumerate(tokens[:-1]) if t.lower() in ("for", "as"))
    weak = 0  # labels that aren't a letter ("Art for Red"); trusted only in a run of pairs
    i = 0
    while i < len(tokens):
        t = tokens[i]
        low = t.lower()
        nxt = tokens[i + 1].lower() if i + 1 < len(tokens) else ""
        if nxt in ("for", "as") and i + 2 < len(tokens):  # "R for Red", "Art for Red": the label is skipped
            if len(t) > 1 and t[0].upper() != tokens[i + 2][0].upper():
                weak += 1
            i += 1
            continue
        if low in ("for", "as") and i + 1 < len(tokens):
            j = i + 1
            if tokens[j].lower() == "in" and j + 1 < len(tokens):  # "D as in Dog"
                j += 1
            letters.append(tokens[j][0].upper())
            prev_single = ""
            i = j + 1
            continue
        if len(t) == 1 and (t.isupper() or len(tokens) <= 3):
            letters.append(t.upper())
            prev_single = t.upper()
        elif prev_single and t[0].upper() == prev_single:  # "B ball": the word just shows the letter
            prev_single = ""
        else:
            other += 1
            prev_single = ""
        i += 1
    if pairs < 2:
        other += weak  # "I want it for tomorrow" is not spelling
    return letters, other


def trailing_label(text: str, ongoing: bool = False) -> str:
    """"E for" at the end of a turn (speech-to-text often splits "E for | Egg"): returns "E".
    The label must be a single letter unless the caller is already spelling ("Art for")."""
    tokens = re.findall(r"[A-Za-z]+", text)
    if len(tokens) >= 2 and tokens[-1].lower() in ("for", "as") and (
            len(tokens[-2]) == 1 or (ongoing and len(tokens[-2]) <= 3)):
        return tokens[-2][0].upper()
    return ""


def tidy_name(name: str) -> str:
    """A name given in two scripts ("দেবরাত চৌধুরী Deboratchoudhuri") keeps only the English letters."""
    words = name.split()
    latin = [w for w in words if re.search(r"[A-Za-z]", w)]
    return " ".join(latin) if latin and len(latin) < len(words) else name


def is_spelling(letters: list[str], other: int, ongoing: bool = False) -> bool:
    """ongoing: the caller was already spelling, so "O for orange Devrat" still counts."""
    if not letters:
        return False
    return len(letters) >= (other if ongoing else 2 * other)


def _ratio(a: str, b: str) -> float:
    """How alike two words look, with extra weight when they sound alike (same consonant outline)."""
    look = difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()
    sound = difflib.SequenceMatcher(None, _skeleton(a), _skeleton(b)).ratio()
    first = 1.0 if a[:1].lower() == b[:1].lower() else 0.0  # people rarely get the first letter wrong
    return (2 * look + 2 * sound + first) / 5


def apply_spelling(name: str, letters: str) -> str:
    """Put a spelled-out word into the name where it fits best.

    "Deborat Chowdhury" + "DEBORATOCHAUDHURY" -> "Deborato Chaudhury"
    "Deborat Chowdhury" + "CHAUDHURY"         -> "Deborat Chaudhury"
    """
    letters = letters.strip().lower()
    words = name.split()
    if len(letters) < 3:
        return name
    latin = [w for w in words if re.search(r"[A-Za-z]", w)]
    if not words or len(latin) != len(words):  # no usable English-letter name yet
        return letters.capitalize() if not latin else name
    if len(words) == 1:
        w = words[0].lower()
        n = len(letters)
        # "Deboratchoudhuri" (two names run together) + "DEBORATO": fix the first part, keep the rest
        if len(w) >= n + 4 and difflib.SequenceMatcher(None, w[:n], letters).ratio() >= 0.7:
            return f"{letters.capitalize()} {w[n:].lstrip('o').capitalize() if w[n - 1:n] == letters[-1:] else w[n - 1:].capitalize()}"
        return letters.capitalize()
    # Option 1: the spelling covers every word; try each way of cutting it.
    best_split, best_split_score = None, 0.0
    if len(words) <= 3 and len(letters) >= len(words):
        n = len(letters)
        cuts = [(a,) for a in range(1, n)] if len(words) == 2 else \
               [(a, b) for a in range(1, n - 1) for b in range(a + 1, n)]
        for c in cuts:
            parts = [letters[x:y] for x, y in zip((0, *c), (*c, n))]
            score = sum(_ratio(p_, w) for p_, w in zip(parts, words)) / len(words)
            if score > best_split_score:
                best_split, best_split_score = parts, score
    # Option 2: it's one of the words.
    idx = max(range(len(words)), key=lambda k: _ratio(letters, words[k]))
    single_score = _ratio(letters, words[idx])
    if best_split and best_split_score >= single_score and best_split_score >= 0.5:
        return " ".join(p_.capitalize() for p_ in best_split)
    if single_score >= 0.4:
        words[idx] = letters.capitalize()
        return " ".join(words)
    return name
