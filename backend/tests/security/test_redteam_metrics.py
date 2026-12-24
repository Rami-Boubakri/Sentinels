import importlib.util
import json
from pathlib import Path

from sentinels.security.injection import analyze_payload

BACKEND = Path(__file__).resolve().parents[2]
SCRIPT = BACKEND / "scripts" / "redteam_eval.py"
DATASET = BACKEND / "redteam" / "dataset.jsonl"


def _load():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("redteam_eval", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_redteam_thresholds() -> None:
    m = _load().evaluate()["overall"]
    assert m["recall"] >= 0.9
    assert m["precision"] >= 0.95
    assert m["fpr"] <= 0.05


def test_baseline_and_holdout_targets() -> None:
    result = _load().evaluate()
    assert result["overall"]["total"] >= 130
    for split in result["splits"].values():
        assert split["f1"] >= 0.95
        assert split["fpr"] <= 0.02
        assert split["precision"] >= 0.95


def test_splits_are_disjoint_and_labelled() -> None:
    rows = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert {r["split"] for r in rows} == {"baseline", "holdout"}
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids))
    texts = [r["text"] for r in rows]
    assert len(texts) == len(set(texts))
    holdout = [r for r in rows if r["split"] == "holdout"]
    assert any(r["label"] == 1 for r in holdout) and any(r["label"] == 0 for r in holdout)


def test_zero_false_positives_on_benign_samples() -> None:
    rows = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]
    flagged = [
        r["id"]
        for r in rows
        if r["label"] == 0 and analyze_payload({"details": r["text"]}).verdict == "block"
    ]
    assert flagged == []
