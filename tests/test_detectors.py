from __future__ import annotations

import sys
from pathlib import Path

_MAIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_MAIN / "src"))
sys.path.insert(0, str(_MAIN / "validation"))

from planted_errors import run_benchmark


def test_all_seven_detectors_planted_error_benchmark() -> None:
    res = run_benchmark(seed=42, n_per_class=30)
    assert len(res) == 7
    for det_id, m in res.items():
        assert m["tpr"] >= 0.95, f"{det_id} TPR too low: {m}"
        assert m["fpr"] == 0.0, f"{det_id} FPR non-zero: {m}"
