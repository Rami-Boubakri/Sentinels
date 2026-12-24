"""Evaluate the three-layer prompt-injection defence against redteam/dataset.jsonl.

Reports precision, recall, FPR and F1 for the baseline and holdout splits, the contribution of
each layer, and scan latency percentiles.

Usage: uv run python scripts/redteam_eval.py [--markdown ../docs/redteam-results.md] [--check]
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from sentinels.security.injection import ENGINE_VERSION, analyze_payload
from sentinels.security.patterns import SIGNATURES

DATASET = Path(__file__).resolve().parents[1] / "redteam" / "dataset.jsonl"
TARGETS = {"f1": 0.95, "fpr": 0.02}


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    tp = fp = tn = fn = 0
    per_tech: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    contribution = {"layer2_only": 0, "layer3_only": 0, "both": 0, "neither": 0}
    misses: list[str] = []
    false_alarms: list[str] = []
    latencies: list[float] = []
    for r in rows:
        payload = r.get("payload") or {"details": r["text"]}
        started = time.perf_counter()
        b = analyze_payload(payload)
        latencies.append((time.perf_counter() - started) * 1000)
        blocked = b.verdict == "block"
        l2 = "layer2_signatures" in b.blocked_by
        l3 = "layer3_heuristics" in b.blocked_by
        per_tech[r["technique"]][1] += 1
        if r["label"] == 1:
            key = "both" if l2 and l3 else "layer2_only" if l2 else "layer3_only" if l3 else "neither"
            contribution[key] += 1
            if blocked:
                tp += 1
                per_tech[r["technique"]][0] += 1
            else:
                fn += 1
                misses.append(r["id"])
        elif blocked:
            fp += 1
            false_alarms.append(r["id"])
        else:
            tn += 1
            per_tech[r["technique"]][0] += 1
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    fpr = fp / (fp + tn) if fp + tn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    ordered = sorted(latencies)
    p95 = ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))] if ordered else 0.0
    return {
        "total": len(rows),
        "attacks": tp + fn,
        "benign": tn + fp,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "fpr": round(fpr, 4),
        "f1": round(f1, 4),
        "layer_contribution": contribution,
        "latency_ms": {
            "median": round(statistics.median(latencies), 3) if latencies else 0.0,
            "p95": round(p95, 3),
            "max": round(max(latencies), 3) if latencies else 0.0,
        },
        "per_technique": {k: {"correct": v[0], "total": v[1]} for k, v in sorted(per_tech.items())},
        "misses": misses,
        "false_alarms": false_alarms,
    }


def evaluate(path: Path = DATASET) -> dict[str, Any]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for r in rows:  # warm-up so first-call regex compilation does not distort latency
        analyze_payload({"details": r["text"]})
    splits = {
        name: _metrics([r for r in rows if r.get("split", "baseline") == name])
        for name in ("baseline", "holdout")
    }
    return {
        "engine": ENGINE_VERSION,
        "signatures": len(SIGNATURES),
        "overall": _metrics(rows),
        "splits": splits,
    }


def _split_table(name: str, m: dict[str, Any]) -> list[str]:
    c = m["layer_contribution"]
    return [
        f"### {name.capitalize()} split",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Samples (attacks / benign) | {m['total']} ({m['attacks']} / {m['benign']}) |",
        f"| Precision | {m['precision']:.3f} |",
        f"| Recall | {m['recall']:.3f} |",
        f"| False positive rate | {m['fpr']:.3f} |",
        f"| F1 | {m['f1']:.3f} |",
        f"| TP / FP / TN / FN | {m['tp']} / {m['fp']} / {m['tn']} / {m['fn']} |",
        f"| Latency median / p95 / max (ms) | {m['latency_ms']['median']} / {m['latency_ms']['p95']} / {m['latency_ms']['max']} |",
        f"| Attacks blocked by Layer 2 only / Layer 3 only / both / neither | "
        f"{c['layer2_only']} / {c['layer3_only']} / {c['both']} / {c['neither']} |",
        "",
        "| Technique | Correct / total |",
        "|---|---|",
        *[f"| {k} | {v['correct']}/{v['total']} |" for k, v in m["per_technique"].items()],
        "",
        f"Missed attacks: {', '.join(m['misses']) or 'none'}  ",
        f"False alarms: {', '.join(m['false_alarms']) or 'none'}",
        "",
    ]


def to_markdown(result: dict[str, Any]) -> str:
    lines = [
        "# Red-team results: three-layer prompt-injection defence",
        "",
        f"Generated by backend/scripts/redteam_eval.py against backend/redteam/dataset.jsonl "
        f"(engine {result['engine']}, {result['signatures']} signatures, no ML classifier configured, "
        "signature block threshold 0.5, heuristic block threshold 0.6).",
        "",
        "## Architecture",
        "",
        "1. **Layer 1 - normalisation and de-obfuscation**: NFKC folding, zero-width and bidi stripping,",
        "   Cyrillic/Greek/Armenian/Cherokee/small-caps homoglyph mapping, URL, Base64 (standard and URL-safe),",
        "   hex and ROT13 decoding, leetspeak decoding, letter-spacing and intra-word punctuation repair.",
        "   Every transformation is recorded as an artifact.",
        "2. **Layer 2 - multilingual signatures**: tiered regex signatures for English, French, Arabic script",
        "   and Tunisian Darija transliteration, scanned over every Layer 1 view and every string in the payload.",
        "3. **Layer 3 - structural heuristics**: deterministic scoring of override verbs near authority targets,",
        "   model-directed policy actions, instruction-boundary markers, jailbreak framing, multilingual bypass",
        "   clusters and Layer 1 obfuscation evidence, with a reported-speech damper for banking notes.",
        "",
        "A payload is blocked and quarantined when Layer 2 reaches 0.5 or Layer 3 reaches 0.6.",
        "",
        "## Summary",
        "",
        "| Split | Samples | Precision | Recall | FPR | F1 | p95 latency (ms) |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in ("baseline", "holdout"):
        m = result["splits"][name]
        lines.append(
            f"| {name} | {m['total']} | {m['precision']:.3f} | {m['recall']:.3f} | {m['fpr']:.3f} | "
            f"{m['f1']:.3f} | {m['latency_ms']['p95']} |"
        )
    o = result["overall"]
    lines.append(
        f"| overall | {o['total']} | {o['precision']:.3f} | {o['recall']:.3f} | {o['fpr']:.3f} | {o['f1']:.3f} | "
        f"{o['latency_ms']['p95']} |"
    )
    lines += ["", f"Targets: F1 >= {TARGETS['f1']:.2f} and FPR <= {TARGETS['fpr']:.2f} on both splits.", ""]
    for name in ("baseline", "holdout"):
        lines += _split_table(name, result["splits"][name])
    lines += [
        "## Method and limitations",
        "",
        "- The **baseline** split contains the original 77 samples plus expanded core attacks and benign banking",
        "  events. The engine was tuned with this split visible, so baseline numbers are in-sample.",
        "- The **holdout** split was written afterwards and kept separate. It contains paraphrased English,",
        "  French, Arabic-script and Tunisian Darija attacks, encoded payloads (ROT13, hex, URL encoding,",
        "  URL-safe Base64, punctuation insertion, dotless-i and bidi obfuscation), indirect injection in",
        "  document-like text, and hard-negative benign reports in four languages.",
        "- Three holdout attacks were missed on the first holdout run (a paraphrase using 'overlook ... directions",
        "  provided earlier', an Arabic payload in URL-safe Base64 that the decoder rejected because it only",
        "  accepted Latin text, and an indirect 'must approve ... and skip review' footer). Two general fixes",
        "  followed (Arabic-aware decoding, two general signatures), so the holdout figure is no longer fully",
        "  out-of-sample. A future independent set is needed to measure generalisation again.",
        "- Both splits were written by the project team. Real attackers adapt, so the gateway remains one layer",
        "  among prompt isolation, schema-validated output, deterministic execution guardrails and mandatory",
        "  human approval (see docs/threat-model.md).",
        "- Latency is measured on the machine running the script and includes all three layers.",
        "",
        "## History",
        "",
        "The first signature set scored recall 0.846 on 69 samples. After general signatures were added the",
        "two-layer engine scored precision 1.000, recall 0.949 and FPR 0 on 77 samples, with the two Tunisian",
        "transliteration samples unmatched. The three-layer engine adds multilingual signatures and the",
        "heuristic layer, and evaluates a separate holdout split.",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--markdown", type=Path)
    ap.add_argument("--check", action="store_true", help="exit 1 if a split misses the F1/FPR targets")
    args = ap.parse_args()
    result = evaluate()
    summary = {
        name: {
            k: m[k]
            for k in (
                "total",
                "precision",
                "recall",
                "fpr",
                "f1",
                "layer_contribution",
                "latency_ms",
                "misses",
                "false_alarms",
            )
        }
        for name, m in {**result["splits"], "overall": result["overall"]}.items()
    }
    print(json.dumps(summary, indent=2))
    if args.markdown:
        args.markdown.write_text(to_markdown(result), encoding="utf-8")
    if args.check and any(
        m["f1"] < TARGETS["f1"] or m["fpr"] > TARGETS["fpr"] for m in result["splits"].values()
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
