from __future__ import annotations

import json
import sys
from pathlib import Path

_MAIN_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_MAIN_DIR / "src"))
sys.path.insert(0, str(_MAIN_DIR / "validation"))

from guards.publish_guard import check_publish_guards


def _make_root(tmp_path: Path, decisions_text: str = "S9 Status: PENDING\n") -> Path:
    (tmp_path / "data" / "public").mkdir(parents=True)
    (tmp_path / "docs").mkdir(parents=True)
    (tmp_path / "approvals").mkdir(parents=True)
    (tmp_path / "src").mkdir(parents=True)
    (tmp_path / "DECISIONS.md").write_text(decisions_text)
    (tmp_path / "data" / "public" / "corrections.json").write_text("[]")
    return tmp_path


def test_clean_root_passes(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    (root / "docs" / "summary.md").write_text("All checks describe internal numeric consistency.")
    assert check_publish_guards(root) == []


def test_s1_forbids_company_and_auditor_ranking(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    (root / "data" / "public" / "bad.json").write_text(json.dumps({"auditor_rank": 1, "cfo_name": "X"}))
    vs = check_publish_guards(root)
    assert any(v.safeguard == "S1" for v in vs)


def test_s2_forbids_greenwashing_and_fraud_outside_allowlist(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    (root / "docs" / "bad.md").write_text("This filing looks like greenwashing and fraud.")
    vs = check_publish_guards(root)
    assert len([v for v in vs if v.safeguard == "S2"]) == 2

    (root / "docs" / "bad.md").write_text(
        "<!-- S2-RULE-EXPLANATION:START -->\nRule forbids words like greenwashing and fraud.\n<!-- S2-RULE-EXPLANATION:END -->\n"
    )
    assert check_publish_guards(root) == []


def test_s3_and_s4_and_s9_states(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    (root / "data" / "public" / "priv.json").write_text(json.dumps({"doc_key": "A", "state": "CANDIDATE"}))
    assert any(v.safeguard == "S3" for v in check_publish_guards(root))

    (root / "data" / "public" / "priv.json").write_text(json.dumps({"doc_key": "IN_NSE_BRSR:X", "state": "PUBLIC"}))
    vs = check_publish_guards(root)
    assert any(v.safeguard == "S4" for v in vs)
    assert any(v.safeguard == "S9" for v in vs)


def test_s5_outbound_scan(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    (root / "src" / "mailer.py").write_text("import sm" + "tplib\n")
    assert any(v.safeguard == "S5" for v in check_publish_guards(root))


def test_s6_rate_guard(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    (root / "data" / "public" / "rates.json").write_text(
        json.dumps([{"assurance_tier": "reasonable", "flagged_rate": 0.1, "n": 50}])
    )
    vs = check_publish_guards(root)
    assert any(v.safeguard == "S6" for v in vs)


def test_s7_and_s8(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    (root / "data" / "public" / "f.json").write_text(json.dumps({"detector_id": "T1", "rule_code": "R1"}))
    assert any(v.safeguard == "S7" for v in check_publish_guards(root))

    (root / "data" / "public" / "corrections.json").write_text(json.dumps([{"id": "c1", "status": "open"}]))
    assert any(v.safeguard == "S8" for v in check_publish_guards(root))
