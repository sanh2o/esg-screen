"""T1-DENOM-SCALE: Uniform turnover-denominator / currency-scale root-cause classifier."""
from __future__ import annotations

import statistics

from detectors.base import first_matching_num, make_finding, rel_diff
from schema import Finding, ParsedFiling

DETECTOR_ID = "T1-DENOM-SCALE"
DETECTOR_VERSION = "0.2.0"

TURNOVER_TAGS = ("Turnover",)

# (label, numerator_tags_or_sum_tuple, intensity_tag)
INTENSITY_SPECS: tuple[tuple[str, tuple[tuple[str, ...], ...], str], ...] = (
    ("energy", (("TotalEnergyConsumedFromRenewableAndNonRenewableSources",),), "EnergyIntensityPerRupeeOfTurnover"),
    ("water", (("TotalVolumeOfWaterConsumption",),), "WaterIntensityPerRupeeOfTurnover"),
    ("waste", (("TotalWasteGenerated",),), "WasteIntensityPerRupeeOfTurnover"),
    ("ghg_s12", (("TotalScope1Emissions",), ("TotalScope2Emissions",)), "TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover"),
    ("ghg_s3", (("TotalScope3Emissions",),), "TotalScope3EmissionsPerRupeeOfTurnover"),
)


def classify_root_cause(med_ratio: float) -> tuple[str, bool]:
    """Return (root_cause_code, is_power_of_10_scale_error)."""
    if 0.95e7 <= med_ratio <= 1.05e7:
        return "CRORES_VS_INR_1E7", True
    if 0.95e6 <= med_ratio <= 1.05e6:
        return "MILLIONS_VS_INR_1E6", True
    if 0.95e5 <= med_ratio <= 1.05e5:
        return "LAKHS_VS_INR_1E5", True
    if 0.95e-7 <= med_ratio <= 1.05e-7:
        return "TURNOVER_IN_CRORES_1E-7", True
    if 0.95e-5 <= med_ratio <= 1.05e-5:
        return "TURNOVER_IN_LAKHS_1E-5", True
    return "ALT_TURNOVER_DENOMINATOR", False


def run(filing: ParsedFiling) -> list[Finding]:
    findings: list[Finding] = []
    for period in ("CY", "PY"):
        ctx_id = filing.cy_context_id if period == "CY" else filing.py_context_id
        if not ctx_id:
            continue
        turnover = first_matching_num(filing, TURNOVER_TAGS, period)
        if turnover is None or (turnover.numeric_value or 0.0) <= 0.0:
            continue
        rev_val = turnover.numeric_value or 0.0

        mismatched: list[tuple[str, float, float]] = []
        for label, num_groups, int_tag in INTENSITY_SPECS:
            num_facts = [first_matching_num(filing, grp, period) for grp in num_groups]
            if any(f is None or f.numeric_value is None for f in num_facts):
                continue
            num_val = sum(f.numeric_value for f in num_facts if f is not None and f.numeric_value is not None)
            int_fact = filing.main_num(int_tag, period)
            if int_fact is None or int_fact.numeric_value is None:
                continue
            int_val = int_fact.numeric_value
            if num_val <= 0.0 or int_val <= 0.0:
                continue
            expected = num_val / rev_val
            rd = rel_diff(int_val, expected)
            if rd > 0.05:
                mismatched.append((label, int_val / expected, rd))

        if len(mismatched) < 2:
            continue

        ratios = [r for _, r, _ in mismatched]
        max_r = max(ratios)
        min_r = min(ratios)
        if max_r <= 0.0 or (max_r - min_r) / max_r > 0.05:
            continue

        med_r = statistics.median(ratios)
        max_rd = max(rd for _, _, rd in mismatched)
        root_cause, is_pow10 = classify_root_cause(med_r)
        severity = "high" if (is_pow10 or max_rd >= 0.25) else "medium"
        tables_map = {lbl: round(r, 6) for lbl, r, _ in mismatched}
        findings.append(
            make_finding(
                filing,
                detector_id=DETECTOR_ID,
                detector_version=DETECTOR_VERSION,
                rule_code="UNIFORM_TURNOVER_DENOMINATOR_MISMATCH",
                severity=severity,
                threshold=">=2 intensity tables mismatch >5% with ratio spread <=5%",
                fact=turnover,
                reported_value=round(med_r, 6),
                expected_value=1.0,
                rel_diff_val=max_rd,
                evidence_snippet=(
                    f"[{period}] {len(mismatched)} tables uniformly off by {med_r:.4g}x "
                    f"({root_cause}): " + ", ".join(f"{k}={v:.4g}x" for k, v in tables_map.items())
                ),
                details={
                    "period": period,
                    "root_cause": root_cause,
                    "median_ratio": round(med_r, 6),
                    "is_power_of_10_scale_error": is_pow10,
                    "tables": tables_map,
                },
            )
        )
    return findings
