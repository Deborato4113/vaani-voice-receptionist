"""Words for days, months and hours written in Indian scripts, turned into the Roman words
the date and time reader already understands ("कल सुबह दस बजे" -> "kal subah das baje").

Speech-to-text writes each language in its own script, and a booking must not fail just
because the caller said "कल" instead of "kal".
"""

from __future__ import annotations

import re
import unicodedata

# whole word -> Roman word
WORDS: dict[str, str] = {}


def _add(roman: str, *native: str) -> None:
    for w in native:
        WORDS[w] = roman


# today / tomorrow / day after tomorrow
_add("aaj", "आज", "আজ", "આજે", "આજ", "ਅੱਜ", "ଆଜି", "இன்று", "ఈరోజు", "ಇಂದು", "ഇന്ന്")
_add("kal", "कल", "কাল", "આવતીકાલે", "કાલે", "કાલ", "ਕੱਲ੍ਹ", "ਕੱਲ", "କାଲି", "நாளை", "రేపు", "ನಾಳೆ", "നാളെ")
_add("parso", "परसों", "परसो", "পরশু", "પરમદિવસે", "પરમ", "ਪਰਸੋਂ", "நாளைமறுநாள்", "ఎల్లుండి", "ನಾಡಿದ್ದು", "മറ്റന്നാൾ")
_add("agle", "अगले", "अगला", "अगली", "পরের", "આગામી", "ਅਗਲੇ", "அடுத்த", "వచ్చే", "ಮುಂದಿನ", "അടുത്ത")

# weekdays
_add("somvar", "सोमवार", "সোমবার", "સોમવાર", "ਸੋਮਵਾਰ", "ସୋମବାର", "திங்கள்", "திங்கட்கிழமை", "సోమవారం", "ಸೋಮವಾರ", "തിങ്കൾ", "തിങ്കളാഴ്ച")
_add("mangalvar", "मंगलवार", "মঙ্গলবার", "મંગળવાર", "ਮੰਗਲਵਾਰ", "ମଙ୍ଗଳବାର", "செவ்வாய்", "செவ்வாய்க்கிழமை", "మంగళవారం", "ಮಂಗಳವಾರ", "ചൊവ്വ", "ചൊവ്വാഴ്ച")
_add("budhvar", "बुधवार", "বুধবার", "બુધવાર", "ਬੁੱਧਵਾਰ", "ବୁଧବାର", "புதன்", "புதன்கிழமை", "బుధవారం", "ಬುಧವಾರ", "ബുധൻ", "ബുധനാഴ്ച")
_add("guruvar", "गुरुवार", "बृहस्पतिवार", "वीरवार", "বৃহস্পতিবার", "ગુરુવાર", "ਵੀਰਵਾਰ", "ଗୁରୁବାର", "வியாழன்", "வியாழக்கிழமை", "గురువారం", "ಗುರುವಾರ", "വ്യാഴം", "വ്യാഴാഴ്ച")
_add("shukravar", "शुक्रवार", "শুক্রবার", "શુક્રવાર", "ਸ਼ੁੱਕਰਵਾਰ", "ଶୁକ୍ରବାର", "வெள்ளி", "வெள்ளிக்கிழமை", "శుక్రవారం", "ಶುಕ್ರವಾರ", "വെള്ളി", "വെള്ളിയാഴ്ച")
_add("shanivar", "शनिवार", "শনিবার", "શનિવાર", "ਸ਼ਨੀਵਾਰ", "ଶନିବାର", "சனி", "சனிக்கிழமை", "శనివారం", "ಶನಿವಾರ", "ശനി", "ശനിയാഴ്ച")
_add("ravivar", "रविवार", "इतवार", "রবিবার", "રવિવાર", "ਐਤਵਾਰ", "ରବିବାର", "ஞாயிறு", "ஞாயிற்றுக்கிழமை", "ఆదివారం", "ಭಾನುವಾರ", "ഞായർ", "ഞായറാഴ്ച")

# months (Hindi)
_add("january", "जनवरी")
_add("february", "फरवरी", "फ़रवरी")
_add("march", "मार्च")
_add("april", "अप्रैल")
_add("may", "मई")
_add("june", "जून")
_add("july", "जुलाई")
_add("august", "अगस्त")
_add("september", "सितंबर", "सितम्बर")
_add("october", "अक्टूबर")
_add("november", "नवंबर", "नवम्बर")
_add("december", "दिसंबर", "दिसम्बर")

# times of day and hours (Hindi)
_add("baje", "बजे", "बजकर")
_add("subah", "सुबह", "सवेरे", "সকাল", "સવારે", "ਸਵੇਰ", "காலை", "ఉదయం", "ಬೆಳಿಗ್ಗೆ", "രാവിലെ")
_add("shaam", "शाम", "বিকেল", "বিকাল", "সন্ধ্যা", "સાંજે", "ਸ਼ਾਮ", "மாலை", "సాయంత్రం", "ಸಂಜೆ", "വൈകുന്നേരം")
_add("dopahar", "दोपहर", "দুপুর", "બપોરે", "ਦੁਪਹਿਰ", "மதியம்", "మధ్యాహ్నం", "ಮಧ್ಯಾಹ್ನ", "ഉച്ച")
_add("raat", "रात", "রাত", "રાત્રે", "ਰਾਤ", "இரவு", "రాత్రి", "ರಾತ್ರಿ", "രാത്രി")
_add("saade", "साढ़े", "साढे")
_add("sava", "सवा")
_add("ek", "एक")
_add("do", "दो")
_add("teen", "तीन")
_add("char", "चार")
_add("paanch", "पांच", "पाँच")
_add("chhe", "छह", "छः", "छै")
_add("saat", "सात")
_add("aath", "आठ")
_add("nau", "नौ")
_add("das", "दस")
_add("gyarah", "ग्यारह")
_add("barah", "बारह")

_TOKEN = re.compile(r"[^\s,.!?;:।|()\[\]\"']+")
_SUFFIXES = ("को", "में", "से", "तक", "पर", "ने")  # postpositions glued to nothing, but kept as separate words


def _to_ascii_digits(text: str) -> str:
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in text)


def romanize(text: str) -> str:
    """Replace known native-script day/month/hour words and digits; everything else is left as it is."""
    text = _to_ascii_digits(text)

    def swap(m: re.Match) -> str:
        return WORDS.get(m.group(0), m.group(0))

    return _TOKEN.sub(swap, text)
