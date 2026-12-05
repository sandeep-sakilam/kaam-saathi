"""Multilingual text utilities: tokenising, code normalisation, script/language detection.

Technicians mix scripts and languages ("Line 3 pump E-42 de raha hai", "పంపు seal leak").
The tokenizer keeps Indic letters together with their vowel signs, and normalises
machine ids and error codes ("E-42", "e 42", "E42" -> "e42") so they match across sources.
"""

from __future__ import annotations

import re
import unicodedata

# Letters in Latin and the main Indic scripts (Devanagari .. Malayalam), with combining marks.
_WORD = re.compile("[0-9A-Za-z\\u00C0-\\u024F\\u0900-\\u0DFF\\u200c\\u200d]+")
# Codes such as E-42, AL-2045, SP-1001, P-301, E1: letters, optional separator, digits.
_CODE = re.compile(r"\b([A-Za-z]{1,3})[\s\-_]?(\d{1,4})\b")
# Devanagari / Telugu / Tamil digits to ASCII.
_DIGITS = str.maketrans(
    "०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯௦௧௨௩௪௫௬௭௮௯",
    "012345678901234567890123456789",
)

SCRIPT_RANGES: dict[str, tuple[int, int]] = {
    "hi": (0x0900, 0x097F),  # Devanagari (Hindi, Marathi)
    "bn": (0x0980, 0x09FF),
    "pa": (0x0A00, 0x0A7F),
    "gu": (0x0A80, 0x0AFF),
    "or": (0x0B00, 0x0B7F),
    "ta": (0x0B80, 0x0BFF),
    "te": (0x0C00, 0x0C7F),
    "kn": (0x0C80, 0x0CFF),
    "ml": (0x0D00, 0x0D7F),
}

# Frequent Roman-script function words that signal code-switched speech.
ROMAN_MARKERS: dict[str, frozenset[str]] = {
    "hi": frozenset(
        [
            "hai",
            "hain",
            "banao",
            "banado",
            "bana",
            "dikhao",
            "bulao",
            "lagao",
            "hatao",
            "rakho",
            "bhejo",
            "theek",
            "kijiye",
            "dijiye",
            "nahi",
            "nahin",
            "kya",
            "karo",
            "karna",
            "kar",
            "raha",
            "rahi",
            "de",
            "ho",
            "gaya",
            "gayi",
            "kaise",
            "kyun",
            "abhi",
            "bhai",
            "aur",
            "mein",
            "ka",
            "ki",
            "ke",
            "ko",
            "toh",
            "bhi",
            "dekho",
            "batao",
            "chahiye",
            "wala",
            "wali",
            "lagta",
            "haan",
        ]
    ),
    "te": frozenset(
        [
            "undi",
            "ledu",
            "cheyyandi",
            "cheyyali",
            "chesanu",
            "chudandi",
            "enti",
            "emi",
            "ela",
            "vasthe",
            "vachindi",
            "ayyindi",
            "kada",
            "anna",
            "garu",
            "inka",
            "ippudu",
            "tho",
            "lo",
            "ki",
            "nunchi",
            "raledu",
            "cheppu",
            "cheppandi",
            "kavali",
        ]
    ),
    "ta": frozenset(
        [
            "irukku",
            "illa",
            "pannunga",
            "panna",
            "enna",
            "eppadi",
            "vandhuchu",
            "aachu",
            "anna",
            "konjam",
            "romba",
            "sollunga",
            "paarunga",
            "paaru",
            "aagudhu",
            "irundhu",
            "thaan",
            "ku",
            "la",
            "ah",
            "poguthu",
            "varudhu",
            "varuthu",
            "iruku",
            "pochu",
            "aagala",
            "pannanum",
            "seiyunga",
            "illai",
        ]
    ),
}


ENGLISH_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "am",
        "do",
        "does",
        "did",
        "of",
        "to",
        "in",
        "on",
        "at",
        "by",
        "for",
        "from",
        "with",
        "and",
        "or",
        "but",
        "if",
        "then",
        "than",
        "so",
        "as",
        "it",
        "its",
        "this",
        "that",
        "these",
        "those",
        "there",
        "here",
        "what",
        "which",
        "who",
        "whom",
        "how",
        "why",
        "when",
        "where",
        "can",
        "could",
        "should",
        "would",
        "will",
        "shall",
        "may",
        "might",
        "must",
        "i",
        "me",
        "my",
        "we",
        "our",
        "you",
        "your",
        "he",
        "she",
        "they",
        "them",
        "their",
        "not",
        "no",
        "yes",
        "please",
        "tell",
        "about",
        "any",
        "some",
        "all",
        "also",
        "just",
        "very",
        "much",
        "more",
        "most",
        "into",
        "out",
        "up",
        "down",
        "over",
        "again",
        "only",
        "own",
        "same",
        "too",
    ]
)
STOPWORDS = (
    ENGLISH_STOPWORDS
    | frozenset().union(*ROMAN_MARKERS.values())
    | frozenset(
        [
            "है",
            "हैं",
            "का",
            "की",
            "के",
            "को",
            "में",
            "से",
            "और",
            "भी",
            "तो",
            "क्या",
            "नहीं",
            "हो",
            "रहा",
            "रही",
            "था",
            "कर",
        ]
    )
)


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(_DIGITS)
    return text.lower()


def normalise_code(code: str) -> str:
    """`E-42` -> `E-42`, `e42` -> `E-42`, `al 2045` -> `AL-2045` (canonical display form)."""
    m = _CODE.fullmatch(code.strip())
    if not m:
        return code.strip().upper()
    return f"{m.group(1).upper()}-{m.group(2)}"


def code_key(code: str) -> str:
    """Comparison key for codes and ids: letters+digits, lowercase, no separator."""
    return re.sub(r"[\s\-_]", "", normalise(code))


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens, with codes joined (`e-42` -> `e42`) and kept as one token."""
    text = normalise(text)
    tokens: list[str] = []
    for m in _CODE.finditer(text):
        tokens.append(m.group(1) + m.group(2))
    for w in _WORD.findall(text):
        w = w.strip("\u200c\u200d")
        if len(w) > 1 or w.isdigit():
            tokens.append(w)
    return tokens


def find_codes(text: str) -> list[str]:
    """Code-like tokens in canonical form, e.g. ['P-301', 'E-42']."""
    return [f"{a.upper()}-{b}" for a, b in _CODE.findall(text.translate(_DIGITS))]


def script_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        if ch.isascii():
            if ch.isalpha():
                counts["latin"] = counts.get("latin", 0) + 1
            continue
        for lang, (lo, hi) in SCRIPT_RANGES.items():
            if lo <= cp <= hi:
                counts[lang] = counts.get(lang, 0) + 1
                break
    return counts


def detect_language(text: str) -> str:
    """Best-effort language tag: `hi`, `te`, `ta`, ..., `en`, or code-switched `hi-en` etc.

    Native script wins; Roman-script text with enough marker words is tagged as
    code-switched (Hinglish `hi-en`, Tenglish `te-en`, Tanglish `ta-en`).
    """
    counts = script_counts(text)
    latin = counts.pop("latin", 0)
    if counts:
        lang, n = max(counts.items(), key=lambda kv: kv[1])
        return f"{lang}-en" if latin > n * 0.5 and latin >= 6 else lang
    words = re.findall(r"[a-z]+", text.lower())
    if not words:
        return "en"
    best, hits = "en", 0
    for lang, markers in ROMAN_MARKERS.items():
        h = sum(1 for w in words if w in markers)
        if h > hits:
            best, hits = lang, h
    if hits >= 2 or (hits == 1 and len(words) <= 6):
        return f"{best}-en"
    return "en"


LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "te": "Telugu",
    "ta": "Tamil",
    "kn": "Kannada",
    "ml": "Malayalam",
    "mr": "Marathi",
    "bn": "Bengali",
    "gu": "Gujarati",
    "pa": "Punjabi",
    "or": "Odia",
    "hi-en": "Hinglish",
    "te-en": "Tenglish",
    "ta-en": "Tanglish",
}


def language_name(tag: str) -> str:
    return LANGUAGE_NAMES.get(tag, tag)
