#!/usr/bin/env python3
"""esg-lint: Standalone zero-upload local CLI linter for ESG XBRL filings."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_SRC_DIR = Path(__file__).resolve().parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from detectors import (
    denom_scale,
    energy_arith,
    ghg_physics,
    scale_unit,
    vintage_drift,
    waste_mass,
    water_mass,
)
from schema import Finding, ParsedFiling
from xbrl_parser import parse_xbrl_file

SINGLE_DETECTORS = (
    energy_arith,
    water_mass,
    waste_mass,
    ghg_physics,
    scale_unit,
    denom_scale,
)


def lint_filing(
    path: Path | str,
    *,
    prior_path: Path | str | None = None,
) -> tuple[ParsedFiling, list[Finding]]:
    """Run all deterministic T1 detectors locally on an XBRL XML / .xml.gz file."""
    pf = parse_xbrl_file(path)
    findings: list[Finding] = []
    for det in SINGLE_DETECTORS:
        findings.extend(det.run(pf))
    if prior_path is not None:
        prior_pf = parse_xbrl_file(prior_path)
        findings.extend(vintage_drift.run_pair(pf, prior_pf))
    return pf, findings


def _format_text(pf: ParsedFiling, findings: list[Finding]) -> str:
    lines = [
        f"ESG-Lint Report — {pf.doc_key}",
        f"  SHA-256: {pf.file_sha256}",
        f"  Size: {pf.file_bytes:,} bytes | Facts: {len(pf.facts)} | CY={pf.cy_context_id} PY={pf.py_context_id}",
        f"  Assurance tier: {pf.assurance_tier}",
    ]
    if not findings:
        lines.append("  Result: PASS (0 findings — no deterministic inconsistency detected)")
        return "\n".join(lines)

    denom_hits = [f for f in findings if f.detector_id == "T1-DENOM-SCALE"]
    if denom_hits:
        lines.append("  Root-Cause Diagnosis:")
        for dh in denom_hits:
            rc = dh.details.get("root_cause", "UNKNOWN")
            per = dh.details.get("period", "?")
            med = dh.details.get("median_ratio", "?")
            lines.append(f"    - [{per}] {rc} (median ratio={med}x across {len(dh.details.get('tables', {}))} tables)")
    lines.append(f"  Result: {len(findings)} finding(s)")
    lines.append("")
    lines.append(f"{'SEV':<6} {'DETECTOR':<16} {'LINE':>6} {'RULE':<34} EVIDENCE")
    lines.append("-" * 110)
    for f in findings:
        lines.append(
            f"{f.severity.upper():<6} {f.detector_id:<16} {f.xml_line:>6} {f.rule_code:<34} {f.evidence_snippet}"
        )
    return "\n".join(lines)


def _format_json(pf: ParsedFiling, findings: list[Finding]) -> str:
    payload: dict[str, Any] = {
        "doc_key": pf.doc_key,
        "file_sha256": pf.file_sha256,
        "file_bytes": pf.file_bytes,
        "fact_count": len(pf.facts),
        "cy_context_id": pf.cy_context_id,
        "py_context_id": pf.py_context_id,
        "assurance_tier": pf.assurance_tier,
        "finding_count": len(findings),
        "findings": [f.to_dict() for f in findings],
    }
    return json.dumps(payload, indent=2, sort_keys=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="esg-lint",
        description="Zero-upload deterministic integrity linter for ESG XBRL XML filings.",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_lint = sub.add_parser("lint", help="Lint an XBRL XML or .xml.gz filing locally.")
    p_lint.add_argument("file", help="Path to current-year XBRL .xml or .xml.gz file")
    p_lint.add_argument("--prior", default=None, help="Optional prior-year XBRL .xml or .xml.gz for vintage drift")
    p_lint.add_argument("--json", action="store_true", help="Emit structured JSON output")

    args = ap.parse_args(argv)
    if args.cmd == "lint":
        pf, findings = lint_filing(args.file, prior_path=args.prior)
        if args.json:
            print(_format_json(pf, findings))
        else:
            print(_format_text(pf, findings))
        return 2 if findings else 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
