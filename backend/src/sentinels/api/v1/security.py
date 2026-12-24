from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sentinels.config import get_settings
from sentinels.core import audit
from sentinels.core.deps import DbId, Principal, require_roles
from sentinels.db import get_db
from sentinels.domain import QuarantineStatus, Role
from sentinels.models import QuarantinedEvent
from sentinels.schemas.api import (
    BenchmarkSplitOut,
    EngineInfoOut,
    EngineLayerInfo,
    EventAccepted,
    PayloadAnalysisIn,
    PayloadAnalysisOut,
    QuarantineOut,
)
from sentinels.security import heuristics
from sentinels.security import normalization as norm
from sentinels.security.injection import ENGINE_VERSION, analyze_payload
from sentinels.security.patterns import SIGNATURES, TIERS
from sentinels.security.rate_limit import limiter
from sentinels.security.validation import EventSubmission
from sentinels.services.intake import create_ticket

router = APIRouter()
_admin = require_roles(Role.ADMIN)


@router.get("/quarantine", response_model=list[QuarantineOut])
def list_quarantine(
    status_filter: str | None = None, db: Session = Depends(get_db), _: Principal = Depends(_admin)
) -> list[QuarantinedEvent]:
    q = db.query(QuarantinedEvent)
    if status_filter:
        q = q.filter(QuarantinedEvent.status == status_filter)
    return q.order_by(QuarantinedEvent.id.desc()).limit(200).all()


def _pending(db: Session, qid: int) -> QuarantinedEvent:
    item = db.get(QuarantinedEvent, qid)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quarantined event not found")
    if item.status != QuarantineStatus.QUARANTINED:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Already {item.status}")
    return item


@router.post("/quarantine/{qid}/dismiss", response_model=QuarantineOut)
def dismiss(qid: DbId, db: Session = Depends(get_db), user: Principal = Depends(_admin)) -> QuarantinedEvent:
    item = _pending(db, qid)
    item.status, item.reviewed_by = QuarantineStatus.DISMISSED, user.username
    audit.record(db, "quarantine_dismissed", "quarantine", qid, actor=user.username, actor_role=user.role)
    db.commit()
    return item


@router.post("/quarantine/{qid}/release", response_model=EventAccepted)
def release(qid: DbId, db: Session = Depends(get_db), user: Principal = Depends(_admin)) -> EventAccepted:
    """False positive: an admin releases the event into the pipeline (sanitised as usual)."""
    item = _pending(db, qid)
    event = EventSubmission.model_validate(item.payload)
    ticket, changes, _ = create_ticket(db, event, user, item.score, item.findings)
    item.status, item.reviewed_by, item.released_ticket_id = (
        QuarantineStatus.RELEASED,
        user.username,
        ticket.id,
    )
    audit.record(
        db,
        "quarantine_released",
        "quarantine",
        qid,
        actor=user.username,
        actor_role=user.role,
        ticket_id=ticket.id,
    )
    db.commit()
    return EventAccepted(ticket_id=ticket.id, sanitization=changes, security_score=item.score)


_lab = require_roles(Role.ADMIN, Role.AUDITOR, Role.OPERATOR)
MAX_METADATA_JSON = 8000


@lru_cache(maxsize=1)
def _benchmark_summary() -> dict[str, BenchmarkSplitOut]:
    """Baseline/holdout metrics computed once from the labelled dataset shipped with the backend."""
    path = Path(__file__).resolve().parents[4] / "redteam" / "dataset.jsonl"
    try:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except (OSError, ValueError):
        return {}
    summary: dict[str, BenchmarkSplitOut] = {}
    for split in ("baseline", "holdout"):
        subset = [r for r in rows if r.get("split", "baseline") == split]
        tp = fp = tn = fn = 0
        latencies: list[float] = []
        for r in subset:
            b = analyze_payload({"details": r["text"]})
            latencies.append(b.latency_ms)
            blocked = b.verdict == "block"
            if r["label"] == 1:
                tp, fn = (tp + 1, fn) if blocked else (tp, fn + 1)
            else:
                fp, tn = (fp + 1, tn) if blocked else (fp, tn + 1)
        if not subset:
            continue
        precision = tp / (tp + fp) if tp + fp else 1.0
        recall = tp / (tp + fn) if tp + fn else 1.0
        ordered = sorted(latencies)
        summary[split] = BenchmarkSplitOut(
            samples=len(subset),
            precision=round(precision, 4),
            recall=round(recall, 4),
            fpr=round(fp / (fp + tn) if fp + tn else 0.0, 4),
            f1=round(2 * precision * recall / (precision + recall) if precision + recall else 0.0, 4),
            p95_latency_ms=ordered[round(0.95 * (len(ordered) - 1))],
        )
    return summary


@router.post(
    "/analyze-payload",
    response_model=PayloadAnalysisOut,
    summary="Dry-run analysis of a payload by the three-layer defence",
)
def analyze_payload_endpoint(body: PayloadAnalysisIn, user: Principal = Depends(_lab)) -> PayloadAnalysisOut:
    """Runs Layers 1-3 on the submitted text and metadata. Nothing is stored, quarantined or ticketed."""
    allowed, retry = limiter.hit(
        f"payload_lab:user:{user.username}", get_settings().rate_limit_payload_lab_per_minute
    )
    if not allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Rate limit exceeded", headers={"Retry-After": str(retry)}
        )
    target: dict[str, Any] = {"payload": body.payload}
    if body.metadata:
        if len(json.dumps(body.metadata)) > MAX_METADATA_JSON:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"metadata larger than {MAX_METADATA_JSON} characters"
            )
        target["metadata"] = body.metadata
    return PayloadAnalysisOut(**analyze_payload(target).to_dict())


@router.get("/engine-info", response_model=EngineInfoOut, summary="Active defence engine metadata")
def engine_info(_: Principal = Depends(_lab)) -> EngineInfoOut:
    settings = get_settings()
    return EngineInfoOut(
        engine_version=ENGINE_VERSION,
        layers=[
            EngineLayerInfo(
                layer=1,
                name="Normalization and de-obfuscation",
                description="NFKC folding, invisible and bidi stripping, homoglyph mapping, URL/Base64/hex/ROT13 "
                "decoding, leetspeak and spacing/punctuation repair; records decoded artifacts.",
                techniques=list(norm.DEOBFUSCATORS),
            ),
            EngineLayerInfo(
                layer=2,
                name="Multilingual signatures",
                description="Tiered signatures for English, French, Arabic script and Tunisian Darija covering "
                "overrides, extraction, delimiter smuggling, indirect injection and banking policy bypass.",
                techniques=sorted(set(TIERS.values())),
            ),
            EngineLayerInfo(
                layer=3,
                name="Structural heuristics",
                description="Deterministic anomaly score from override/target proximity, instruction-boundary "
                "markers, obfuscation evidence and multilingual bypass clusters.",
                techniques=[
                    "override_near_authority",
                    "model_directed_policy_action",
                    "instruction_boundary",
                    "jailbreak_framing",
                    "obfuscation_evidence",
                    "multilingual_bypass_clusters",
                ],
            ),
        ],
        signature_count=len(SIGNATURES),
        signature_tiers={str(k): v for k, v in TIERS.items()},
        signature_threshold=settings.injection_block_threshold,
        heuristic_threshold=heuristics.HEURISTIC_THRESHOLD,
        supported_deobfuscators=list(norm.DEOBFUSCATORS),
        classifier_enabled=bool(settings.injection_classifier),
        benchmark=_benchmark_summary(),
    )
