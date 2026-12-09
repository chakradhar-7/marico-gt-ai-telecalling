"""Script-based language detection for choosing speech locales.

The agent is instructed to write each Indic language in its native script and
English in Latin script, so the language of a reply can be read off its
script deterministically and without an extra model round trip. Scripts
shared by several languages (Devanagari: Hindi/Marathi; Bengali-Assamese
script) are disambiguated with the retailer's preferred language.
"""
from __future__ import annotations

SCRIPT_RANGES = {
    "Devanagari": (0x0900, 0x097F),
    "Bengali": (0x0980, 0x09FF),
    "Gurmukhi": (0x0A00, 0x0A7F),
    "Gujarati": (0x0A80, 0x0AFF),
    "Oriya": (0x0B00, 0x0B7F),
    "Tamil": (0x0B80, 0x0BFF),
    "Telugu": (0x0C00, 0x0C7F),
    "Kannada": (0x0C80, 0x0CFF),
    "Malayalam": (0x0D00, 0x0D7F),
}

SCRIPT_LANGUAGES = {
    "Devanagari": ("Hindi", "Marathi"),
    "Bengali": ("Bengali", "Assamese"),
    "Gurmukhi": ("Punjabi",),
    "Gujarati": ("Gujarati",),
    "Oriya": ("Odia",),
    "Tamil": ("Tamil",),
    "Telugu": ("Telugu",),
    "Kannada": ("Kannada",),
    "Malayalam": ("Malayalam",),
}

LOCALES = {
    "Hindi": "hi-IN", "Marathi": "mr-IN", "Gujarati": "gu-IN", "Tamil": "ta-IN", "Telugu": "te-IN",
    "Kannada": "kn-IN", "Malayalam": "ml-IN", "Bengali": "bn-IN", "Assamese": "as-IN", "Odia": "or-IN",
    "Punjabi": "pa-IN", "English": "en-IN",
}


def locale_for(language: str) -> str:
    return LOCALES.get(language, "en-IN")


def detect_language(text: str, preferred: str) -> str | None:
    """Return the language a piece of text is written in, or None if unclear."""
    counts = {name: 0 for name in SCRIPT_RANGES}
    latin = 0
    for ch in text:
        cp = ord(ch)
        if ("a" <= ch <= "z") or ("A" <= ch <= "Z"):
            latin += 1
            continue
        for name, (lo, hi) in SCRIPT_RANGES.items():
            if lo <= cp <= hi:
                counts[name] += 1
                break
    indic_script, indic = max(counts.items(), key=lambda kv: kv[1])
    total = indic + latin
    if total < 3:
        return None
    # Brand names and pack sizes stay in Latin inside Indic sentences, so an
    # Indic script only needs a modest share of letters to win.
    if indic >= 0.25 * total:
        options = SCRIPT_LANGUAGES[indic_script]
        return preferred if preferred in options else options[0]
    return "English"
