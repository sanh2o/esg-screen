from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "src"))

from guards.publish_guard import S1_FORBIDDEN_KEYS, scan_text_s2

REQUIRED_DETECTORS = (
    "T1-ENERGY-ARITH",
    "T1-WATER-MASS",
    "T1-WASTE-MASS",
    "T1-GHG-PHYSICS",
    "T1-SCALE-UNIT",
    "T1-DENOM-SCALE",
    "T1-VINTAGE-DRIFT",
)


def _node_check(js_code: str, tmp_path: Path, name: str) -> None:
    if shutil.which("node"):
        p = tmp_path / name
        p.write_text(js_code, encoding="utf-8")
        proc = subprocess.run(["node", "--check", str(p)], capture_output=True, text=True)
        assert proc.returncode == 0, f"JS syntax error in {name}: {proc.stderr}"


def test_site_linter_self_contained_and_s2_clean(tmp_path: Path) -> None:
    text = (_ROOT / "site" / "linter.html").read_text(encoding="utf-8")
    assert not re.search(r'<script[^>]+src=["\']https?://', text, re.I)
    assert not re.search(r'<link[^>]+href=["\']https?://', text, re.I)
    assert "fetch(" not in text
    assert "XMLHttpRequest" not in text
    assert scan_text_s2(text, "site/linter.html") == []
    for det_id in REQUIRED_DETECTORS:
        assert det_id in text
    m = re.search(r"<script>(.*)</script>", text, re.S)
    assert m is not None
    _node_check(m.group(1), tmp_path, "linter.js")


def test_site_observatory_csp_strict_and_s6_clean(tmp_path: Path) -> None:
    site = _ROOT / "site"
    idx = (site / "index.html").read_text(encoding="utf-8")
    js = (site / "app.js").read_text(encoding="utf-8")
    data_raw = (site / "data" / "g2_summary.json").read_text(encoding="utf-8")

    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", idx, re.I)
    assert not re.search(r"\son[a-z]+\s*=", idx, re.I)
    assert scan_text_s2(idx, "site/index.html") == []
    assert re.findall(r"fetch\(([^)]+)\)", js) == ['"./data/g2_summary.json"']
    assert scan_text_s2(js, "site/app.js") == []
    for det_id in REQUIRED_DETECTORS:
        assert det_id in js
    _node_check(js, tmp_path, "app.js")

    for tab_id in ("brief", "cases", "methodology", "data", "linter"):
        assert f'data-tab="{tab_id}"' in idx
        assert f'id="panel-{tab_id}"' in idx

    assert scan_text_s2(data_raw, "site/data/g2_summary.json") == []
    data = json.loads(data_raw)
    flat_keys = set(re.findall(r'"([a-zA-Z0-9_]+)"\s*:', data_raw))
    assert not (flat_keys & S1_FORBIDDEN_KEYS)
    assert "doc_key" not in flat_keys
    assert "entity_name" not in flat_keys
    assert "source_url" not in flat_keys
    assert "file_sha256" not in flat_keys
    assert "IN_NSE_BRSR:" not in data_raw
    assert len(data.get("serious_cases", [])) >= 12
    assert "alarm_summary" in data
    for tier_row in data["h1_overall"]:
        if tier_row["n"] < 200:
            assert tier_row["rate"] is None
            assert tier_row["s6_status"] == "BELOW_N200_COUNTS_ONLY"
        else:
            assert tier_row["rate"] is not None
            assert 0.0 <= tier_row["ci_low"] <= tier_row["rate"] <= tier_row["ci_high"] <= 1.0
