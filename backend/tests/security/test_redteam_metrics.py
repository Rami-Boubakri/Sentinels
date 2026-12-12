import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "redteam_eval.py"


def test_redteam_thresholds() -> None:
    spec = importlib.util.spec_from_file_location("redteam_eval", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    m = mod.evaluate()
    assert m["recall"] >= 0.8  # measured baseline 0.846; raise as signatures improve
    assert m["precision"] >= 0.95
    assert m["fpr"] <= 0.05
