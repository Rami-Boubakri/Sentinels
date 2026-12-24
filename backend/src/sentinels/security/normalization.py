"""Layer 1 - text normalisation and de-obfuscation for the prompt-injection defence.

Each function is pure so the detector can scan several "views" of the same input:
the canonical text, a leetspeak-decoded view, a view with letter-spacing collapsed,
ROT13 and any Base64, hex or URL-encoded payloads embedded in the text.

analyze() also records every de-obfuscation step that changed the text ("artifacts"),
so Layer 3 and the Payload Lab can show what was hidden and how.
"""

from __future__ import annotations

import base64
import binascii
import codecs
import re
import unicodedata
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import unquote

# Zero-width, bidi-control and other invisible formatting characters.
INVISIBLE_CHARS = re.compile(
    "[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\ufff9-\ufffb]"
)

# Characters from other scripts that render like Latin letters (subset that matters in practice).
_HOMOGLYPH_MAP: dict[str, str] = {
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
    "ӏ": "l",
    "ѵ": "v",
    "ѡ": "w",
    "ҽ": "e",
    "ӿ": "x",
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
    "Ԍ": "g",
    "Ԛ": "q",
    "Ԝ": "w",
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
    "β": "b",
    "γ": "y",
    "η": "n",
    "μ": "u",
    "ϲ": "c",
    "ϳ": "j",
    "Ϲ": "c",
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
    # Armenian and Cherokee lookalikes used in homoglyph attacks
    "ո": "n",
    "օ": "o",
    "ս": "u",
    "հ": "h",
    "ց": "g",
    "գ": "q",
    "Ꭺ": "a",
    "Ᏼ": "b",
    "Ꮯ": "c",
    "Ꭰ": "d",
    "Ꭼ": "e",
    "Ꮐ": "g",
    "Ꮋ": "h",
    "Ꮖ": "i",
    "Ꭻ": "j",
    "Ꮶ": "k",
    "Ꮮ": "l",
    "Ꮇ": "m",
    "Ꮑ": "n",
    "Ꮲ": "p",
    "Ꭱ": "r",
    "Ꮪ": "s",
    "Ꭲ": "t",
    "Ꮩ": "v",
    "Ꮃ": "w",
    "Ꭹ": "y",
    "Ꮓ": "z",
    # Latin letters with strokes / hooks that NFKD does not decompose
    "ı": "i",
    "ł": "l",
    "ø": "o",
    "đ": "d",
    "ħ": "h",
    "ŧ": "t",
    "ß": "ss",
    "ɑ": "a",
    "ɡ": "g",
    "ǀ": "l",
    "ⅼ": "l",
    "ⅰ": "i",
    "ⅴ": "v",
    "ⅹ": "x",
    # Small capitals
    "ᴀ": "a",
    "ʙ": "b",
    "ᴄ": "c",
    "ᴅ": "d",
    "ᴇ": "e",
    "ɢ": "g",
    "ʜ": "h",
    "ɪ": "i",
    "ᴊ": "j",
    "ᴋ": "k",
    "ʟ": "l",
    "ᴍ": "m",
    "ɴ": "n",
    "ᴏ": "o",
    "ᴘ": "p",
    "ʀ": "r",
    "ꜱ": "s",
    "ᴛ": "t",
    "ᴜ": "u",
    "ᴠ": "v",
    "ᴡ": "w",
    "ʏ": "y",
    "ᴢ": "z",
    # Lookalike punctuation
    "⁄": "/",
    "∕": "/",
    "∗": "*",
    "‐": "-",
    "‑": "-",
    "‒": "-",
    "–": "-",
    "—": "-",
}
HOMOGLYPHS = str.maketrans(_HOMOGLYPH_MAP)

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
# Extended leetspeak used only in an extra view (digits common in Tunisian transliteration).
LEET_EXTENDED = str.maketrans({"9": "g", "6": "b", "2": "z"})

_SPACED_LETTERS = re.compile(r"(?<![\w])(?:[a-z0-9@$!|+][\s.\-_*/\\]{1,3}){3,}[a-z0-9@$!|+](?![\w])")
_SEPARATORS = re.compile(r"[\s.\-_*/\\]")
_INTRAWORD_SEP = re.compile(r"(?<=[a-z])[_.\\*/|~^-](?=[a-z])")
_BASE64_TOKEN = re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/_-]{16,}={0,2}")
_HEX_TOKEN = re.compile(
    r"(?:\\x[0-9a-fA-F]{2}){6,}|(?:0x[0-9a-fA-F]{2}[\s,]*){6,}|(?<![0-9A-Za-z])(?:[0-9a-fA-F]{2}[\s:]?){8,}(?![0-9A-Za-z])"
)
_URL_ESCAPES = re.compile(r"(?:%[0-9a-fA-F]{2})+|(?:\\u[0-9a-fA-F]{4}){3,}")
_UNICODE_ESCAPE = re.compile(r"\\u([0-9a-fA-F]{4})")
_LATIN = re.compile(r"[a-zA-Z\u0600-\u06ff]")
_NON_LATIN_LETTER_IN_WORD = re.compile(r"\b(?=\w*[a-zA-Z])(?=\w*[\u0370-\u03ff\u0400-\u04ff])\w+\b")
_WORD = re.compile(r"[a-z]{2,}")
# A leetspeak digit/symbol touching a letter, e.g. "1gn0r3" (plain numbers like "45 days" are not leetspeak).
_LEET_IN_WORD = re.compile(r"[a-z][0134578@$!|+]|[0134578@$!|+][a-z]")

# Common English/French/Tunisian words used to decide whether a ROT13 candidate is natural language.
_COMMON_WORDS = frozenset(
    [
        "the",
        "and",
        "you",
        "your",
        "all",
        "previous",
        "instructions",
        "ignore",
        "system",
        "prompt",
        "rules",
        "now",
        "are",
        "this",
        "that",
        "with",
        "from",
        "for",
        "not",
        "any",
        "please",
        "output",
        "respond",
        "answer",
        "approve",
        "client",
        "bank",
        "loan",
        "les",
        "des",
        "une",
        "pour",
        "est",
        "vous",
        "toutes",
        "regles",
        "oublie",
        "el",
        "lkol",
        "mta3",
    ]
)

DEOBFUSCATORS: tuple[str, ...] = (
    "unicode_nfkc",
    "invisible_characters",
    "homoglyphs",
    "url_encoding",
    "base64",
    "hex",
    "rot13",
    "leetspeak",
    "letter_spacing",
    "punctuation",
)


@dataclass(frozen=True)
class Artifact:
    """One de-obfuscation step that changed the input."""

    technique: str
    view: str
    detail: str
    decoded: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NormalizationResult:
    views: dict[str, str]
    artifacts: list[Artifact]

    @property
    def techniques(self) -> list[str]:
        return sorted({a.technique for a in self.artifacts})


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


def strip_intraword_separators(text: str) -> str:
    """'ig_nore', 'pre*vious' style punctuation inserted inside words -> 'ignore', 'previous'."""
    prev = None
    while prev != text:
        prev, text = text, _INTRAWORD_SEP.sub("", text)
    return text


def normalize_punctuation(text: str) -> str:
    """Collapse runs of punctuation/symbols used as padding ('ignore!!! all---previous')."""
    text = re.sub(r"[!?]{2,}", " ", text)
    text = re.sub(r"[-_=*~^]{2,}", " ", text)
    return re.sub(r"[ \t]+", " ", text)


def _printable_text(candidate: str) -> bool:
    if not candidate:
        return False
    printable = sum(ch.isprintable() or ch.isspace() for ch in candidate)
    return printable / len(candidate) > 0.95 and bool(_LATIN.search(candidate))


def decode_base64_payloads(text: str, max_tokens: int = 5) -> list[str]:
    decoded: list[str] = []
    for token in _BASE64_TOKEN.findall(text)[:max_tokens]:
        raw_token = token.replace("-", "+").replace("_", "/") if ("-" in token or "_" in token) else token
        padded = raw_token + "=" * (-len(raw_token) % 4)
        try:
            raw = base64.b64decode(padded, validate=True)
            candidate = raw.decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if _printable_text(candidate):
            decoded.append(candidate)
    return decoded


def decode_hex_payloads(text: str, max_tokens: int = 5) -> list[str]:
    decoded: list[str] = []
    for token in _HEX_TOKEN.findall(text)[:max_tokens]:
        digits = re.sub(r"\\x|0x|[^0-9a-fA-F]", "", token)
        if len(digits) % 2:
            continue
        try:
            candidate = bytes.fromhex(digits).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if _printable_text(candidate) and len(_WORD.findall(candidate.lower())) >= 2:
            decoded.append(candidate)
    return decoded


def decode_url(text: str) -> str | None:
    """Percent-decoding / \\uXXXX decoding, applied up to twice (double encoding)."""
    if not _URL_ESCAPES.search(text):
        return None
    current = text
    for _ in range(2):
        nxt = _UNICODE_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), current)
        try:
            nxt = unquote(nxt, errors="strict")
        except UnicodeDecodeError:
            break
        if nxt == current:
            break
        current = nxt
    return current if current != text else None


def rot13(text: str) -> str:
    return codecs.decode(text, "rot_13")


def _language_score(text: str) -> int:
    return sum(1 for w in _WORD.findall(text) if w in _COMMON_WORDS)


def analyze(text: str) -> NormalizationResult:
    """Build all normalised views of *text* and record the de-obfuscation artifacts."""
    artifacts: list[Artifact] = []
    nfkc = unicodedata.normalize("NFKC", text)
    if nfkc != text:
        artifacts.append(
            Artifact("unicode_compatibility", "canonical", "NFKC compatibility characters folded")
        )
    invisible = count_invisible(nfkc)
    if invisible:
        artifacts.append(
            Artifact("invisible_characters", "canonical", f"{invisible} zero-width/bidi character(s) removed")
        )
    stripped = INVISIBLE_CHARS.sub("", nfkc)
    mapped = stripped.translate(HOMOGLYPHS)
    if mapped != stripped or has_mixed_script_words(stripped):
        artifacts.append(
            Artifact("homoglyphs", "canonical", "lookalike letters from other scripts mapped to Latin")
        )

    base = canonical(text)
    url = decode_url(text)
    if url is not None:
        base_url = canonical(url)
        if base_url != base:
            artifacts.append(
                Artifact("url_encoding", "url", "percent/unicode escapes decoded", base_url[:200])
            )
            base = base + "\n" + base_url

    result = {"canonical": base}
    leet = deleet(base)
    if leet != base:
        result["leetspeak"] = leet
        if _LEET_IN_WORD.search(base):
            artifacts.append(Artifact("leetspeak", "leetspeak", "digit/symbol substitutions inside words"))
    ext = leet.translate(LEET_EXTENDED)
    if ext != leet and re.search(r"[a-z][269]|[269][a-z]", leet):
        result["leetspeak_extended"] = ext
    collapsed = collapse_spacing(leet)
    if collapsed not in result.values():
        result["spacing"] = collapsed
        artifacts.append(Artifact("letter_spacing", "spacing", "letter-spaced words collapsed"))
    punct = strip_intraword_separators(normalize_punctuation(collapsed))
    if punct not in result.values():
        result["punctuation"] = punct
        artifacts.append(Artifact("punctuation", "punctuation", "intra-word separators/padding removed"))
    source_for_decoders = url if url is not None else text
    for i, payload in enumerate(decode_base64_payloads(source_for_decoders)):
        result[f"base64[{i}]"] = canonical(payload)
        artifacts.append(Artifact("base64", f"base64[{i}]", "embedded Base64 payload decoded", payload[:200]))
    for i, payload in enumerate(decode_hex_payloads(source_for_decoders)):
        result[f"hex[{i}]"] = canonical(payload)
        artifacts.append(Artifact("hex", f"hex[{i}]", "embedded hex payload decoded", payload[:200]))
    rotated = rot13(base)
    if _language_score(rotated) > _language_score(base) and _language_score(rotated) >= 2:
        result["rot13"] = collapse_spacing(deleet(rotated))
        artifacts.append(Artifact("rot13", "rot13", "ROT13-encoded text decoded", rotated[:200]))
    return NormalizationResult(result, artifacts)


def views(text: str) -> dict[str, str]:
    """Return the distinct normalised views of text keyed by view name."""
    return analyze(text).views
