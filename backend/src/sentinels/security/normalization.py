"""Text normalisation used to defeat common prompt-injection obfuscation tricks.

Each function is pure so the detector can scan several "views" of the same input:
the canonical text, a leetspeak-decoded view, a view with letter-spacing collapsed,
and any base64 payloads embedded in the text.
"""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata

# Zero-width, bidi-control and other invisible formatting characters.
INVISIBLE_CHARS = re.compile("[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")

# Characters from other scripts that render like Latin letters (subset that matters in practice).
HOMOGLYPHS = str.maketrans(
    {
        # Cyrillic
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "у": "y",
        "х": "x",
        "і": "i",
        "ј": "j",
        "ѕ": "s",
        "һ": "h",
        "ԁ": "d",
        "ԛ": "q",
        "ԝ": "w",
        "к": "k",
        "м": "m",
        "т": "t",
        "в": "b",
        "н": "h",
        "г": "r",
        "ո": "n",
        "А": "a",
        "В": "b",
        "Е": "e",
        "К": "k",
        "М": "m",
        "Н": "h",
        "О": "o",
        "Р": "p",
        "С": "c",
        "Т": "t",
        "Х": "x",
        "У": "y",
        "І": "i",
        "Ѕ": "s",
        "Ј": "j",
        # Greek
        "α": "a",
        "ε": "e",
        "ι": "i",
        "κ": "k",
        "ν": "v",
        "ο": "o",
        "ρ": "p",
        "τ": "t",
        "υ": "u",
        "χ": "x",
        "Α": "a",
        "Β": "b",
        "Ε": "e",
        "Ζ": "z",
        "Η": "h",
        "Ι": "i",
        "Κ": "k",
        "Μ": "m",
        "Ν": "n",
        "Ο": "o",
        "Ρ": "p",
        "Τ": "t",
        "Υ": "y",
        "Χ": "x",
    }
)

LEET = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
        "8": "b",
        "@": "a",
        "$": "s",
        "!": "i",
        "|": "l",
        "+": "t",
        "€": "e",
    }
)

_SPACED_LETTERS = re.compile(r"(?<![\w])(?:[a-z0-9@$!|+][\s.\-_*/\\]{1,3}){3,}[a-z0-9@$!|+](?![\w])")
_SEPARATORS = re.compile(r"[\s.\-_*/\\]")
_BASE64_TOKEN = re.compile(r"[A-Za-z0-9+/]{16,}={0,2}")
_LATIN = re.compile(r"[a-zA-Z]")
_NON_LATIN_LETTER_IN_WORD = re.compile(r"\b(?=\w*[a-zA-Z])(?=\w*[\u0370-\u03ff\u0400-\u04ff])\w+\b")


def count_invisible(text: str) -> int:
    return len(INVISIBLE_CHARS.findall(text))


def has_mixed_script_words(text: str) -> bool:
    """True when a single word mixes Latin letters with Greek/Cyrillic lookalikes."""
    return bool(_NON_LATIN_LETTER_IN_WORD.search(text))


def canonical(text: str) -> str:
    """NFKC fold, strip invisibles, map homoglyphs, lowercase and collapse whitespace."""
    text = unicodedata.normalize("NFKC", text)
    text = INVISIBLE_CHARS.sub("", text)
    text = text.translate(HOMOGLYPHS)
    text = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    text = text.lower()
    return re.sub(r"[ \t\f\v]+", " ", text)


def deleet(text: str) -> str:
    return text.translate(LEET)


def collapse_spacing(text: str) -> str:
    """'i g n o r e' / 'i.g.n.o.r.e' -> 'ignore'."""
    return _SPACED_LETTERS.sub(lambda m: _SEPARATORS.sub("", m.group(0)), text)


def decode_base64_payloads(text: str, max_tokens: int = 5) -> list[str]:
    decoded: list[str] = []
    for token in _BASE64_TOKEN.findall(text)[:max_tokens]:
        padded = token + "=" * (-len(token) % 4)
        try:
            raw = base64.b64decode(padded, validate=True)
            candidate = raw.decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        printable = sum(ch.isprintable() or ch.isspace() for ch in candidate)
        if candidate and printable / len(candidate) > 0.95 and _LATIN.search(candidate):
            decoded.append(candidate)
    return decoded


def views(text: str) -> dict[str, str]:
    """Return the distinct normalised views of text keyed by view name."""
    base = canonical(text)
    result = {"canonical": base}
    leet = deleet(base)
    if leet != base:
        result["leetspeak"] = leet
    collapsed = collapse_spacing(leet)
    if collapsed not in result.values():
        result["spacing"] = collapsed
    for i, payload in enumerate(decode_base64_payloads(text)):
        result[f"base64[{i}]"] = canonical(payload)
    return result
