from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

_MAIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_MAIN / "src"))
sys.path.insert(0, str(_MAIN / "validation"))

from cli import main as cli_main
from planted_errors import build_brsr_xml


def test_cli_clean_and_flagged(tmp_path: Path, capsys) -> None:
    clean_p = tmp_path / "clean.xml.gz"
    clean_p.write_bytes(gzip.compress(build_brsr_xml()))
    rc = cli_main(["lint", str(clean_p), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["finding_count"] == 0

    bad_p = tmp_path / "bad.xml"
    bad_p.write_bytes(build_brsr_xml(energy_total=99_999.0))
    rc2 = cli_main(["lint", str(bad_p), "--json"])
    assert rc2 == 2
    payload2 = json.loads(capsys.readouterr().out)
    assert payload2["finding_count"] >= 1
    assert payload2["findings"][0]["xml_line"] > 1
