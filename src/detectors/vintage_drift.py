"""T1-VINTAGE-DRIFT: Cross-year silent restatement detector (Year t PY vs Year t-1 CY)."""
from __future__ import annotations

from detectors.base import make_finding, rel_diff
from schema import Finding, ParsedFiling

DETECTOR_ID = "T1-VINTAGE-DRIFT"
DETECTOR_VERSION = "0.1.0"

TRACKED_METRICS = (
    ("TotalEnergyConsumedFromRenewableAndNonRenewableSources", "GJ"),
    ("TotalVolumeOfWaterConsumption", "kL"),
    ("TotalWasteGenerated", "t"),
    ("TotalScope1Emissions", "tCO2e"),
    ("TotalScope2Emissions", "tCO2e"),
    ("Turnover", "INR"),
)


def run_pair(current_filing: ParsedFiling, prior_filing: ParsedFiling) -> list[Finding]:
    """Compare current_filing's PY main facts against prior_filing's CY main facts."""
    findings: list[Finding] = []
    if not current_filing.py_context_id or not prior_filing.cy_context_id:
        return findings

    for tag, unit_label in TRACKED_METRICS:
        restated = current_filing.main_num(tag, "PY")
        original = prior_filing.main_num(tag, "CY")
        if restated is None or original is None:
            continue
        r_val = restated.numeric_value
        o_val = original.numeric_value
        if r_val is None or o_val is None:
            continue
        if o_val == 0.0 and r_val == 0.0:
            continue

        rd = rel_diff(r_val, o_val)
        if rd > 0.05:
            ratio = (r_val / o_val) if o_val != 0 else float("inf")
            if ratio >= 10.0 or (0.0 < ratio <= 0.1) or o_val == 0.0:
                sev = "high"
            elif rd >= 0.20:
                sev = "medium"
            else:
                sev = "low"
            findings.append(
                make_finding(
                    current_filing,
                    detector_id=DETECTOR_ID,
                    detector_version=DETECTOR_VERSION,
                    rule_code="SILENT_RESTATEMENT",
                    severity=sev,
                    threshold="rel_diff > 0.05 (PY in FY_t vs CY in FY_{t-1})",
                    fact=restated,
                    reported_value=r_val,
                    expected_value=o_val,
                    rel_diff_val=rd,
                    evidence_snippet=(
                        f"{tag}: FY_t PY={r_val:.4g} {unit_label} (L{restated.xml_line}) vs "
                        f"prior FY_t-1 CY={o_val:.4g} {unit_label} (L{original.xml_line}, "
                        f"diff={rd:.1%}, ratio={ratio:.3g}x)"
                    ),
                    details={
                        "prior_doc_key": prior_filing.doc_key,
                        "prior_file_sha256": prior_filing.file_sha256,
                        "prior_xml_line": original.xml_line,
                        "prior_value": o_val,
                        "restated_value": r_val,
                        "ratio_restated_over_prior": round(ratio, 6) if o_val != 0 else None,
                    },
                )
            )
    return findings
