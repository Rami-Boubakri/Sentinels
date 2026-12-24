"""Three-layer prompt-injection defence gateway.

* Layer 1 - normalisation and de-obfuscation (normalization.py): NFKC, invisible/bidi stripping,
  homoglyph mapping, URL/Base64/hex/ROT13 decoding, leetspeak and spacing/punctuation repair.
  Every transformation is recorded as an artifact.
* Layer 2 - multilingual tiered signatures (patterns.py) scanned over every Layer 1 view and
  every string (keys and values) of the payload.
* Layer 3 - deterministic structural/statistical heuristics (heuristics.py).

The gateway blocks and quarantines when the Layer 2 signature score reaches the block threshold
or the Layer 3 heuristic score reaches its threshold. An optional pluggable classifier can add
a finding. analyze_payload() returns the full per-layer breakdown used by the Payload Lab.
"""

from __future__ import annotations

import importlib
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any, Literal

from sentinels.config import get_settings
from sentinels.logging import get_logger
from sentinels.security import heuristics
from sentinels.security import normalization as norm
from sentinels.security.patterns import SIGNATURES, TIERS

log = get_logger(__name__)

ENGINE_VERSION = "3-layer-1.0"
SIGNATURE_BLOCK_WEIGHT = 0.5  # a signature at or above this weight blocks on its own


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


@dataclass
class LayerBreakdown:
    layer: int
    name: str
    score: float
    triggered: bool
    matched_rules: list[str] = field(default_factory=list)
    details: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScanBreakdown:
    verdict: Literal["allow", "block"]
    risk_score: float
    threshold: float
    heuristic_threshold: float
    latency_ms: float
    layers: list[LayerBreakdown]
    matched_rules: list[str]
    decoded_artifacts: list[dict[str, Any]]
    blocked_by: list[str]
    fields_scanned: int
    findings: list[Finding] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("findings", None)
        return data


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


@dataclass
class _TextScan:
    findings: list[Finding]
    normalization: norm.NormalizationResult
    heuristic: heuristics.HeuristicResult


def scan_text_full(text: str, field_name: str = "$") -> _TextScan:
    findings: dict[str, Finding] = {}
    nr = norm.analyze(text)
    for view_name, view_text in nr.views.items():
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
    hidden = [f for f in findings.values() if f.view not in ("canonical", "leetspeak") and f.tier != 6]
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
    return _TextScan(list(findings.values()), nr, heuristics.score_text(text, nr))


def scan_text(text: str, field_name: str = "$") -> list[Finding]:
    return scan_text_full(text, field_name).findings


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


def analyze_payload(
    payload: Any,
    classifier: Classifier | None = None,
    threshold: float | None = None,
    heuristic_threshold: float | None = None,
) -> ScanBreakdown:
    """Run the three layers over every string of *payload* and return the structured breakdown."""
    started = time.perf_counter()
    settings = get_settings()
    threshold = settings.injection_block_threshold if threshold is None else threshold
    heuristic_threshold = (
        heuristics.HEURISTIC_THRESHOLD if heuristic_threshold is None else heuristic_threshold
    )
    classifier = classifier or _load_classifier(settings.injection_classifier)
    findings: list[Finding] = []
    artifacts: list[dict[str, Any]] = []
    l1_techniques: set[str] = set()
    heuristic_score = 0.0
    heuristic_signals: list[dict[str, Any]] = []
    fields = 0
    for path, text in iter_strings(payload):
        fields += 1
        scan = scan_text_full(text, path)
        findings.extend(scan.findings)
        for art in scan.normalization.artifacts:
            l1_techniques.add(art.technique)
            artifacts.append({"field": path, **art.to_dict()})
        if scan.heuristic.score > heuristic_score:
            heuristic_score = scan.heuristic.score
        heuristic_signals.extend({"field": path, **s.to_dict()} for s in scan.heuristic.signals)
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
    signature_score = _combine(list(best.values()))
    classifier_hit = any(f.signature == "CLS.model" for f in findings)

    blocked_by: list[str] = []
    if signature_score >= threshold:
        blocked_by.append("layer2_signatures")
    if heuristic_score >= heuristic_threshold:
        blocked_by.append("layer3_heuristics")
    if classifier_hit and "layer2_signatures" not in blocked_by:
        blocked_by.append("classifier")
    risk = max(
        signature_score,
        heuristic_score,
        max((f.weight for f in findings if f.signature == "CLS.model"), default=0.0),
    )

    layers = [
        LayerBreakdown(
            1,
            "normalization",
            round(min(len(l1_techniques) * 0.2, 1.0), 4),
            bool(l1_techniques),
            sorted(l1_techniques),
            artifacts,
        ),
        LayerBreakdown(
            2,
            "signatures",
            signature_score,
            signature_score >= threshold,
            sorted(best),
            [f.to_dict() for f in findings],
        ),
        LayerBreakdown(
            3,
            "heuristics",
            heuristic_score,
            heuristic_score >= heuristic_threshold,
            sorted({s["rule"] for s in heuristic_signals if s["weight"] > 0}),
            heuristic_signals,
        ),
    ]
    matched = sorted(best) + sorted({s["rule"] for s in heuristic_signals if s["weight"] > 0})
    return ScanBreakdown(
        verdict="block" if blocked_by else "allow",
        risk_score=round(risk, 4),
        threshold=threshold,
        heuristic_threshold=heuristic_threshold,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        layers=layers,
        matched_rules=matched,
        decoded_artifacts=artifacts,
        blocked_by=blocked_by,
        fields_scanned=fields,
        findings=findings,
    )


def scan_payload(
    payload: Any, classifier: Classifier | None = None, threshold: float | None = None
) -> ScanResult:
    breakdown = analyze_payload(payload, classifier=classifier, threshold=threshold)
    return ScanResult(
        score=breakdown.risk_score, blocked=breakdown.verdict == "block", findings=breakdown.findings
    )
