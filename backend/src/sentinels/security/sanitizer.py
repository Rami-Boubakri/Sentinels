"""Output-safe sanitisation of free text before it is stored, shown or sent to an LLM."""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass, field

from sentinels.security.normalization import INVISIBLE_CHARS

_SCRIPT_STYLE = re.compile(
    r"<\s*(script|style|iframe|object|embed)\b[^>]*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL
)
_TAG = re.compile(r"<\s*/?\s*[a-zA-Z!][^>]*>")
_JS_SCHEME = re.compile(r"\b(javascript|vbscript|data)\s*:", re.IGNORECASE)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_NL = re.compile(r"\n{3,}")
_TRAILING_WS = re.compile(r"[ \t]+\n")


@dataclass
class SanitizeResult:
    text: str
    changes: list[str] = field(default_factory=list)


def sanitize_text(text: str, max_length: int = 8000) -> SanitizeResult:
    changes: list[str] = []
    out = unicodedata.normalize("NFKC", text)
    if out != text:
        changes.append("unicode_normalized")
    for regex, label, repl in (
        (INVISIBLE_CHARS, "invisible_chars_removed", ""),
        (_CONTROL, "control_chars_removed", ""),
        (_SCRIPT_STYLE, "active_content_removed", ""),
        (_TAG, "html_tags_removed", ""),
        (_JS_SCHEME, "script_scheme_neutralized", "[removed]:"),
    ):
        new = regex.sub(repl, out)
        if new != out:
            changes.append(label)
            out = new
    unescaped = html.unescape(out)
    if unescaped != out:
        # Entities could smuggle tags back in; strip again after decoding.
        out = _TAG.sub("", unescaped)
        changes.append("html_entities_decoded")
    out = _MULTI_NL.sub("\n\n", _TRAILING_WS.sub("\n", out.replace("\r\n", "\n"))).strip()
    if len(out) > max_length:
        out = out[:max_length]
        changes.append("truncated")
    return SanitizeResult(out, changes)


def sanitize_llm_output(text: str, max_length: int = 2000) -> str:
    """LLM output is untrusted too: strip markup and links-as-images before it reaches the UI."""
    cleaned = sanitize_text(text, max_length).text
    return re.sub(r"!\[[^\]]*\]\([^)]*\)", "[image removed]", cleaned)
