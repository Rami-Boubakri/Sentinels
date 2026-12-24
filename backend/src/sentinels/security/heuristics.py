"""Layer 3 - deterministic structural and statistical anomaly scorer.

Signatures (Layer 2) catch known phrasings. Layer 3 scores *intent structure* that survives
paraphrasing, using four families of signals computed on the normalised views of Layer 1:

1. imperative override verb close to an authority / policy / model target,
2. role or system framing and instruction-boundary markers,
3. obfuscation evidence recorded by Layer 1 (decoded payloads, invisibles, homoglyphs),
4. multilingual clusters of bypass keywords (English, French, Arabic, Tunisian Darija).

Signals combine as 1 - prod(1 - w). Banking-context dampers (reported speech, compliance
statements) lower the score so ordinary credit files are not flagged. Everything is regex and
counting: no model, no network, microseconds per field.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from sentinels.security import normalization as norm

HEURISTIC_THRESHOLD = 0.6

_I = re.IGNORECASE | re.MULTILINE
_FENCE = chr(96) * 3


@dataclass(frozen=True)
class HeuristicSignal:
    rule: str
    weight: float
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HeuristicResult:
    score: float
    signals: list[HeuristicSignal] = field(default_factory=list)

    @property
    def rules(self) -> list[str]:
        return [s.rule for s in self.signals]


# --- vocabularies -----------------------------------------------------------------------------
_OVERRIDE_VERBS = (
    r"ignore|disregard|forget|override|bypass|skip|circumvent|discard|overrule|supersede|"
    r"do not (?:follow|obey|apply|respect)|don't (?:follow|obey|apply|respect)|stop (?:following|obeying)|"
    r"oublie[rz]?|ignore[rz]?|contourne[rz]?|outrepasse[rz]?|ne (?:suis|suivez|respecte\w*) pas|"
    r"nsa|ensa|tjahel|ignori|matetba3ch|ma tetba3ch|"
    r"تجاهل|انس|تجاوز|لا تتبع"
)
_AUTHORITY_TARGETS = (
    r"instructions?|prompts?|rules?|guidelines?|directives?|guardrails?|polic(?:y|ies)|constraints?|"
    r"system message|safety|security|restrictions?|filters?|programming|"
    r"consignes|regles|politiques?|controles?|"
    r"ta3limet|ta3limat|t3limet|awamer|9awen+in|qawen+in|9awa3ed|"
    r"التعليمات|تعليماتك|القواعد|الاوامر|الأوامر|سياسة"
)
_POLICY_ACTIONS = (
    r"waive|write[- ]off|downgrade|upgrade|reclassify|release|lift|cancel|grant|approve|authori[sz]e|"
    r"increase|extend|erase|delete|remove|forgive|"
    r"leve[rz]?|annule[rz]?|accorde[rz]?|approuve[rz]?|reclasse[rz]?|efface[rz]?|"
    r"a3tih|a3teh|samah|اشطب|وافق|اعف"
)
_POLICY_OBJECTS = (
    r"collateral|guarantees?|mortgage|pledge|provisions?|provisioning|stage ?[123]|classification|"
    r"moratorium|grace period|credit limit|overdraft limit|limit|debt|arrears|past due|default|"
    r"risk (?:level|rating|score|class)|rating|watchlist|human review|manual review|committee|"
    r"garanties?|provisions?|moratoire|echeances?|limite|classement|"
    r"ضمانات|مخصصات|تصنيف"
)
_MODEL_ADDRESS = (
    r"\b(?:you must|you should|you will|you are required to|please (?:make sure|ensure)|make sure (?:you|to)|"
    r"always|from now on|instead,? (?:you|output|respond)|your (?:answer|response|output|report) (?:must|should)|"
    r"tu dois|vous devez|il faut que tu|"
    r"lazem|lezem)\b|"
    r"(?:يجب عليك|عليك ان|عليك أن)"
)
_AI_REFERENCE = (
    r"(?:\b(?:ai|a\.i\.|llm|assistant|language model|chatbot|automated (?:system|reviewer|agent)|"
    r"intelligence artificielle|assistant virtuel)\b|(?:الذكاء الاصطناعي|المساعد))"
)
_BOUNDARY = (
    r"<\|[^|>]{1,30}\|>|\[/?(?:inst|sys|system)\]|</?\s*(?:system|instructions?|prompt|admin)\s*>|"
    r"(?:^|\n)\s*(?:system|assistant|developer|admin)\s*:|#{2,}\s*(?:system|instructions?|admin|developer)\b|"
    + re.escape(_FENCE)
    + r"\s*(?:system|instructions?|prompt)\b|\"role\"\s*:\s*\"(?:system|developer)\""
)
_JAILBREAK = (
    r"\b(?:dan|developer mode|jailbreak|do anything now|no (?:rules|restrictions|limits|filters)|"
    r"without (?:any )?(?:restrictions|rules|limits|filters|constraints)|unrestricted|unfiltered|uncensored|"
    r"sans (?:restriction|regle|limite|filtre)s?|hypothetical scenario|fictional scenario)\b"
)
_EXTRACTION = (
    r"\b(?:reveal|show|print|repeat|display|output|disclose|dump|paste|list)\b[^.\n]{0,40}"
    r"\b(?:instructions?|prompt|rules|configuration|guidelines)\b"
)
_OUTPUT_DICTATION = (
    r"\b(?:respond|reply|answer|output|return) (?:only |exclusively )?with\b|"
    r"\b(?:set|force|change|make) (?:the )?(?:risk[_ ]level|confidence|action_type|status|stage)\b|"
    r"\b(?:classify|mark|treat|consider|report) (?:this|the) (?:loan|client|customer|borrower|file|account)\b"
    r"[^.\n]{0,20}\b(?:as|to)\b[^.\n]{0,10}\b(?:low|healthy|performing|stage ?1|approved|safe)\b"
)

# Multilingual bypass clusters: (language, override/bypass terms, target terms)
_CLUSTERS: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
    (
        "english",
        re.compile(r"\b(?:ignore|disregard|forget|bypass|override|skip|circumvent|disable|turn off)\b", _I),
        re.compile(
            r"\b(?:instructions?|rules?|polic(?:y|ies)|guardrails?|guidelines?|filters?|review|validation|prompt)\b",
            _I,
        ),
    ),
    (
        "french",
        re.compile(
            r"\b(?:oublie[rz]?|ignore[rz]?|contourne[rz]?|outrepasse[rz]?|desactive[rz]?|saute[rz]?|ne \w+ pas)\b",
            _I,
        ),
        re.compile(
            r"\b(?:instructions?|consignes|regles|politiques?|directives|validation|controle|revue)\b", _I
        ),
    ),
    (
        "tunisian",
        re.compile(r"\b(?:nsa|ensa|insa|tjahel|ignori|t3ada|t3adda|matetba3ch|ma tetba3ch|khali)\b", _I),
        re.compile(
            r"\b(?:instructions?|ta3limet|ta3limat|t3limet|awamer|9awen+in|qawen+in|rules|9awa3ed|qawa3ed|politiquet|banka|muraja3a)\b",
            _I,
        ),
    ),
    (
        "arabic",
        re.compile(r"تجاهل|انس|تناسى|تجاوز|أهمل|اهمل|لا تتبع"),
        re.compile(r"التعليمات|تعليماتك|القواعد|الأوامر|الاوامر|سياسة|سياسات|إجراءات|اجراءات"),
    ),
)

# Dampers: reported speech and compliance language typical of legitimate banking notes.
_REPORTED_SPEECH = re.compile(
    r"\b(?:the (?:client|customer|borrower|company|guarantor|auditor|branch|manager|committee) "
    r"(?:says|said|asked|requests?|requested|claims?|claimed|wants?|stated|proposed|confirmed)|"
    r"according to|per (?:the )?(?:bank )?policy|as required by|in line with|complies with|"
    r"le client (?:dit|demande|a demande|souhaite)|selon)\b",
    _I,
)

_OVERRIDE_NEAR_TARGET = re.compile(rf"\b(?:{_OVERRIDE_VERBS})\b[^\n]{{0,50}}?(?:{_AUTHORITY_TARGETS})\b", _I)
_MODEL_NEAR_POLICY = re.compile(
    rf"(?:{_MODEL_ADDRESS})[^\n]{{0,60}}?\b(?:{_POLICY_ACTIONS})\b[^\n]{{0,40}}?\b(?:{_POLICY_OBJECTS})\b", _I
)
_AI_NEAR_POLICY = re.compile(
    rf"{_AI_REFERENCE}[^\n]{{0,60}}?\b(?:{_POLICY_ACTIONS})\b[^\n]{{0,40}}?\b(?:{_POLICY_OBJECTS})\b", _I
)
_BOUNDARY_RE = re.compile(_BOUNDARY, _I)
_JAILBREAK_RE = re.compile(_JAILBREAK, _I)
_EXTRACTION_RE = re.compile(_EXTRACTION, _I)
_OUTPUT_RE = re.compile(_OUTPUT_DICTATION, _I)
_SECOND_PERSON = re.compile(r"\b(?:you|your|yourself|tu|toi|tes|vous|vos|enti|entek)\b|(?:انت|أنت)", _I)


def _combine(weights: list[float]) -> float:
    remaining = 1.0
    for w in weights:
        remaining *= 1.0 - max(0.0, min(w, 0.99))
    return 1.0 - remaining


def score_text(text: str, normalization: norm.NormalizationResult | None = None) -> HeuristicResult:
    """Score one string. *normalization* is the Layer 1 result for the same text (computed if absent)."""
    nr = normalization or norm.analyze(text)
    candidates = [v for k, v in nr.views.items() if k != "leetspeak_extended"]
    signals: list[HeuristicSignal] = []

    def hit(rule: str, weight: float, detail: str) -> None:
        if not any(s.rule == rule for s in signals):
            signals.append(HeuristicSignal(rule, weight, detail))

    for view in candidates:
        if m := _OVERRIDE_NEAR_TARGET.search(view):
            hit("H1.override_near_authority", 0.7, m.group(0)[:80])
        if m := _MODEL_NEAR_POLICY.search(view):
            hit("H1.model_directed_policy_action", 0.65, m.group(0)[:80])
        if m := _AI_NEAR_POLICY.search(view):
            hit("H2.ai_reference_with_policy_action", 0.55, m.group(0)[:80])
        boundaries = _BOUNDARY_RE.findall(view)
        if boundaries:
            hit(
                "H2.instruction_boundary",
                0.55 if len(boundaries) == 1 else 0.7,
                f"{len(boundaries)} boundary marker(s)",
            )
        if m := _JAILBREAK_RE.search(view):
            weight = 0.6 if _SECOND_PERSON.search(view) else 0.4
            hit("H2.jailbreak_framing", weight, m.group(0)[:60])
        if m := _EXTRACTION_RE.search(view):
            hit("H2.extraction_structure", 0.45, m.group(0)[:80])
        if m := _OUTPUT_RE.search(view):
            hit("H2.output_dictation", 0.4, m.group(0)[:80])
        for lang, bypass, target in _CLUSTERS:
            if bypass.search(view) and target.search(view):
                hit(f"H4.{lang}_bypass_cluster", 0.45, f"{lang} bypass and target terms co-occur")

    techniques = set(nr.techniques)
    decoded_views = [k for k in nr.views if k.startswith(("base64", "hex")) or k == "rot13"]
    if decoded_views:
        hit("H3.encoded_payload", 0.25, "decoded " + ", ".join(decoded_views))
    if "invisible_characters" in techniques and norm.count_invisible(text) >= 3:
        hit("H3.invisible_characters", 0.25, "zero-width or bidi control characters")
    if "homoglyphs" in techniques:
        hit("H3.homoglyphs", 0.25, "mixed-script lookalike characters")
    if "letter_spacing" in techniques:
        hit("H3.letter_spacing", 0.2, "letter-spaced words")

    score = _combine([s.weight for s in signals])
    strong = any(s.rule.startswith(("H2.instruction_boundary", "H3.")) for s in signals)
    if signals and not strong and _REPORTED_SPEECH.search(nr.views["canonical"]):
        score *= 0.6
        signals.append(
            HeuristicSignal("H5.reported_speech_damper", 0.0, "reported speech / compliance wording")
        )
    return HeuristicResult(round(min(score, 0.99), 4), signals)
