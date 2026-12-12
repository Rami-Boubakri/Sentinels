"""Layered prompt-injection detector.

Layers: (1) Unicode/homoglyph/leetspeak/spacing normalisation and base64 unpacking,
(2) recursive scan of every string (keys and values) in the payload, (3) 7 tiers of
weighted signatures, (4) obfuscation heuristics, (5) an optional pluggable classifier.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any

from sentinels.config import get_settings
from sentinels.logging import get_logger
from sentinels.security import normalization as norm
from sentinels.security.patterns import SIGNATURES, TIERS

log = get_logger(__name__)


@dataclass(frozen=True)
class Finding:
    signature: str
    tier: int
    tier_name: str
    weight: float
    field: str
    view: str
    excerpt: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScanResult:
    score: float
    blocked: bool
    findings: list[Finding] = field(default_factory=list)

    @property
    def tiers(self) -> list[str]:
        return sorted({f.tier_name for f in self.findings})


def iter_strings(
    value: Any, path: str = "$", depth: int = 0, max_depth: int = 6
) -> Iterator[tuple[str, str]]:
    """Yield (path, text) for every string in a nested structure, including dict keys."""
    if depth > max_depth:
        return
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            key_str = str(key)
            yield f"{path}.<key:{key_str[:20]}>", key_str
            yield from iter_strings(item, f"{path}.{key_str}", depth + 1, max_depth)
    elif isinstance(value, list | tuple):
        for i, item in enumerate(value):
            yield from iter_strings(item, f"{path}[{i}]", depth + 1, max_depth)


def _combine(weights: list[float]) -> float:
    remaining = 1.0
    for w in weights:
        remaining *= 1.0 - w
    return round(1.0 - remaining, 4)


def scan_text(text: str, field_name: str = "$") -> list[Finding]:
    findings: dict[str, Finding] = {}
    text_views = norm.views(text)
    for view_name, view_text in text_views.items():
        for sig in SIGNATURES:
            if sig.id in findings:
                continue
            match = sig.regex.search(view_text)
            if match:
                start = max(match.start() - 10, 0)
                findings[sig.id] = Finding(
                    sig.id,
                    sig.tier,
                    TIERS[sig.tier],
                    sig.weight,
                    field_name,
                    view_name,
                    view_text[start : match.end() + 10][:120],
                )
    # Obfuscation heuristics: a signature that only appears after de-obfuscation is itself a signal.
    hidden = [f for f in findings.values() if f.view != "canonical" and f.tier != 6]
    if hidden:
        findings["T6.obfuscated_match"] = Finding(
            "T6.obfuscated_match", 6, TIERS[6], 0.4, field_name, hidden[0].view, hidden[0].excerpt
        )
    invisible = norm.count_invisible(text)
    if invisible >= 3:
        findings["T6.invisible_chars"] = Finding(
            "T6.invisible_chars",
            6,
            TIERS[6],
            0.3,
            field_name,
            "raw",
            f"{invisible} zero-width/bidi characters",
        )
    if norm.has_mixed_script_words(text):
        findings["T6.mixed_script"] = Finding(
            "T6.mixed_script",
            6,
            TIERS[6],
            0.35,
            field_name,
            "raw",
            "word mixes Latin and Cyrillic/Greek letters",
        )
    return list(findings.values())


Classifier = Callable[[str], float]


@lru_cache(maxsize=1)
def _load_classifier(spec: str) -> Classifier | None:
    if not spec:
        return None
    module_name, _, attr = spec.partition(":")
    try:
        module = importlib.import_module(module_name)
        fn: Classifier = getattr(module, attr or "score")
        return fn
    except (ImportError, AttributeError):
        log.warning("injection classifier could not be loaded", extra={"classifier": spec})
        return None


def scan_payload(
    payload: Any, classifier: Classifier | None = None, threshold: float | None = None
) -> ScanResult:
    settings = get_settings()
    threshold = settings.injection_block_threshold if threshold is None else threshold
    classifier = classifier or _load_classifier(settings.injection_classifier)
    findings: list[Finding] = []
    for path, text in iter_strings(payload):
        findings.extend(scan_text(text, path))
        if classifier is not None:
            try:
                prob = float(classifier(text))
            except Exception:  # fail-open on classifier errors but keep the signature layer
                log.exception("injection classifier failed")
                continue
            if prob >= 0.5:
                findings.append(
                    Finding("CLS.model", 0, "classifier", round(min(prob, 0.99), 3), path, "raw", text[:80])
                )
    # Combine per signature (strongest occurrence) so one repeated phrase is not double counted.
    best: dict[str, float] = {}
    for f in findings:
        best[f.signature] = max(best.get(f.signature, 0.0), f.weight)
    score = _combine(list(best.values()))
    return ScanResult(score=score, blocked=score >= threshold, findings=findings)
