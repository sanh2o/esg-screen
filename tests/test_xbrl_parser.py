from __future__ import annotations

import gzip
import sys
from pathlib import Path

_MAIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_MAIN / "src"))
sys.path.insert(0, str(_MAIN / "validation"))

from planted_errors import build_brsr_xml
from xbrl_parser import parse_xbrl_bytes, parse_xbrl_file


def test_parser_extracts_line_numbers_units_and_assurance() -> None:
    raw = build_brsr_xml(assurance="Reasonable")
    pf = parse_xbrl_bytes(raw, doc_key="TEST:1")
    assert pf.cy_context_id == "DCYMain"
    assert pf.py_context_id == "DPYMain"
    assert pf.assurance_tier == "reasonable"
    t = pf.main_num("Turnover", "CY")
    assert t is not None and t.numeric_value == 10_000_000_000.0
    assert t.xml_line > 1
    assert t.unit_ref == "INR"


def test_parser_handles_gzip(tmp_path: Path) -> None:
    p = tmp_path / "sample.xml.gz"
    p.write_bytes(gzip.compress(build_brsr_xml(assurance="Limited")))
    pf = parse_xbrl_file(p)
    assert pf.assurance_tier == "limited"
    assert pf.main_num("TotalScope1Emissions", "CY") is not None
