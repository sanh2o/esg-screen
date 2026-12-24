"""T1-WASTE-MASS: Waste category sums, recovery/disposal sub-sums, mass balance, and intensity."""
from __future__ import annotations

from detectors.base import first_matching_num, make_finding, rel_diff
from schema import Finding, ParsedFiling

DETECTOR_ID = "T1-WASTE-MASS"
DETECTOR_VERSION = "0.1.1"

# Each entry is a tuple of alternate SEBI taxonomy tag names for the same category.
CATEGORY_TAG_GROUPS = (
    ("PlasticWaste",),
    ("EWaste",),
    ("BioMedicalWaste",),
    ("ConstructionAndDemolitionWaste",),
    ("BatteryWaste",),
    ("RadioactiveWaste",),
    ("OtherHazardousWaste", "OtherHazardousWasteGenerated"),
    ("OtherNonHazardousWasteGenerated", "OtherNonHazardousWaste"),
)
TOTAL_GENERATED_TAGS = ("TotalWasteGenerated",)

RECOVERED_SUB_TAGS = (
    "WasteRecoveredThroughRecycled",
    "WasteRecoveredThroughReUsed",
    "WasteRecoveredThroughOtherRecoveryOperations",
)
TOTAL_RECOVERED_TAGS = ("TotalWasteRecovered",)

DISPOSED_SUB_TAGS = (
    "WasteDisposedByIncineration",
    "WasteDisposedByLandfilling",
    "WasteDisposedByOtherDisposalOperations",
)
TOTAL_DISPOSED_TAGS = ("TotalWasteDisposed",)

INTENSITY_INR_TAGS = ("WasteIntensityPerRupeeOfTurnover",)
TURNOVER_TAGS = ("Turnover",)


def run(filing: ParsedFiling) -> list[Finding]:
    findings: list[Finding] = []
    for period in ("CY", "PY"):
        ctx_id = filing.cy_context_id if period == "CY" else filing.py_context_id
        if not ctx_id:
            continue

        gen = first_matching_num(filing, TOTAL_GENERATED_TAGS, period)
        rec = first_matching_num(filing, TOTAL_RECOVERED_TAGS, period)
        disp = first_matching_num(filing, TOTAL_DISPOSED_TAGS, period)
        turnover = first_matching_num(filing, TURNOVER_TAGS, period)
        intensity = first_matching_num(filing, INTENSITY_INR_TAGS, period)

        # Category sum vs TotalWasteGenerated
        if gen is not None and gen.numeric_value is not None:
            cats = [
                f
                for grp in CATEGORY_TAG_GROUPS
                if (f := first_matching_num(filing, grp, period)) is not None
            ]
            if len(cats) >= 2:
                csum = sum(c.numeric_value for c in cats if c.numeric_value is not None)
                diff = abs(gen.numeric_value - csum)
                rd = rel_diff(gen.numeric_value, csum)
                if rd > 0.02 and diff > 0.5:
                    findings.append(
                        make_finding(
                            filing,
                            detector_id=DETECTOR_ID,
                            detector_version=DETECTOR_VERSION,
                            rule_code="WASTE_CATEGORY_SUM_MISMATCH",
                            severity="high" if rd >= 0.10 else "medium",
                            threshold="rel_diff > 0.02 AND abs_diff > 0.5 t",
                            fact=gen,
                            reported_value=gen.numeric_value,
                            expected_value=round(csum, 4),
                            rel_diff_val=rd,
                            evidence_snippet=(
                                f"[{period}] total_generated={gen.numeric_value:.4g} t vs "
                                f"category_sum={csum:.4g} t ({len(cats)} categories, rel_diff={rd:.2%})"
                            ),
                            details={"period": period, "components": {c.tag: c.numeric_value for c in cats}},
                        )
                    )

        # Recovery and disposal sub-sums
        for rule_code, sub_tags, tot_fact in (
            ("WASTE_RECOVERED_SUM_MISMATCH", RECOVERED_SUB_TAGS, rec),
            ("WASTE_DISPOSED_SUM_MISMATCH", DISPOSED_SUB_TAGS, disp),
        ):
            if tot_fact is None or tot_fact.numeric_value is None:
                continue
            parts = [f for t in sub_tags if (f := filing.main_num(t, period)) is not None]
            if len(parts) < 2:
                continue
            ssum = sum(p.numeric_value for p in parts if p.numeric_value is not None)
            diff = abs(tot_fact.numeric_value - ssum)
            rd = rel_diff(tot_fact.numeric_value, ssum)
            if rd > 0.02 and diff > 0.5:
                findings.append(
                    make_finding(
                        filing,
                        detector_id=DETECTOR_ID,
                        detector_version=DETECTOR_VERSION,
                        rule_code=rule_code,
                        severity="high" if rd >= 0.10 else "medium",
                        threshold="rel_diff > 0.02 AND abs_diff > 0.5 t",
                        fact=tot_fact,
                        reported_value=tot_fact.numeric_value,
                        expected_value=round(ssum, 4),
                        rel_diff_val=rd,
                        evidence_snippet=(
                            f"[{period}] {tot_fact.tag}={tot_fact.numeric_value:.4g} t vs "
                            f"sub_sum={ssum:.4g} t (rel_diff={rd:.2%})"
                        ),
                        details={"period": period, "components": {p.tag: p.numeric_value for p in parts}},
                    )
                )

        # Mass balance: Recovered + Disposed vs Generated
        if gen and rec and disp:
            g_val = gen.numeric_value or 0.0
            r_val = rec.numeric_value or 0.0
            d_val = disp.numeric_value or 0.0
            handled = r_val + d_val
            if g_val > 0 and handled > g_val * 1.05 and (handled - g_val) > 1.0:
                rd = rel_diff(handled, g_val)
                findings.append(
                    make_finding(
                        filing,
                        detector_id=DETECTOR_ID,
                        detector_version=DETECTOR_VERSION,
                        rule_code="WASTE_MASS_BALANCE_VIOLATION",
                        severity="high",
                        threshold="recovered + disposed > generated * 1.05 AND diff > 1.0 t",
                        fact=gen,
                        reported_value=round(handled, 4),
                        expected_value=g_val,
                        rel_diff_val=rd,
                        evidence_snippet=(
                            f"[{period}] rec({r_val:.4g})+disp({d_val:.4g})={handled:.4g} t > "
                            f"generated={g_val:.4g} t (excess={handled - g_val:.4g} t)"
                        ),
                        details={"period": period, "generated": g_val, "recovered": r_val, "disposed": d_val},
                    )
                )

        # Waste intensity == TotalWasteGenerated / Turnover
        if gen and turnover and intensity:
            g_val = gen.numeric_value or 0.0
            rev_val = turnover.numeric_value or 0.0
            int_val = intensity.numeric_value or 0.0
            if g_val > 0 and rev_val > 0 and int_val > 0:
                expected_int = g_val / rev_val
                rd = rel_diff(int_val, expected_int)
                if rd > 0.05:
                    ratio = int_val / expected_int
                    sev = "high" if (ratio >= 5.0 or ratio <= 0.2 or rd >= 0.25) else "medium"
                    findings.append(
                        make_finding(
                            filing,
                            detector_id=DETECTOR_ID,
                            detector_version=DETECTOR_VERSION,
                            rule_code="WASTE_INTENSITY_MISMATCH",
                            severity=sev,
                            threshold="rel_diff > 0.05",
                            fact=intensity,
                            reported_value=int_val,
                            expected_value=expected_int,
                            rel_diff_val=rd,
                            evidence_snippet=(
                                f"[{period}] reported={int_val:.6g} vs "
                                f"generated/turnover={expected_int:.6g} "
                                f"(ratio={ratio:.4g}x, rel_diff={rd:.2%})"
                            ),
                            details={
                                "period": period,
                                "generated": g_val,
                                "turnover": rev_val,
                                "ratio_reported_over_expected": round(ratio, 6),
                            },
                        )
                    )
    return findings
