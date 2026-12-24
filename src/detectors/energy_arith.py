"""T1-ENERGY-ARITH: Energy totals, sub-source sums, negativity, and intensity arithmetic."""
from __future__ import annotations

from detectors.base import first_matching_num, make_finding, rel_diff
from schema import Finding, ParsedFiling

DETECTOR_ID = "T1-ENERGY-ARITH"
DETECTOR_VERSION = "0.1.0"

RENEWABLE_TOTAL_TAGS = ("TotalEnergyConsumedFromRenewableSources",)
NON_RENEWABLE_TOTAL_TAGS = ("TotalEnergyConsumedFromNonRenewableSources",)
GRAND_TOTAL_TAGS = ("TotalEnergyConsumedFromRenewableAndNonRenewableSources",)
INTENSITY_INR_TAGS = ("EnergyIntensityPerRupeeOfTurnover",)
TURNOVER_TAGS = ("Turnover",)

RENEWABLE_SUB_TAGS = (
    "TotalElectricityConsumptionFromRenewableSources",
    "TotalFuelConsumptionFromRenewableSources",
    "EnergyConsumptionThroughOtherSourcesFromRenewableSources",
)
NON_RENEWABLE_SUB_TAGS = (
    "TotalElectricityConsumptionFromNonRenewableSources",
    "TotalFuelConsumptionFromNonRenewableSources",
    "EnergyConsumptionThroughOtherSourcesFromNonRenewableSources",
)


def run(filing: ParsedFiling) -> list[Finding]:
    findings: list[Finding] = []
    for period in ("CY", "PY"):
        ctx_id = filing.cy_context_id if period == "CY" else filing.py_context_id
        if not ctx_id:
            continue

        ren = first_matching_num(filing, RENEWABLE_TOTAL_TAGS, period)
        non_ren = first_matching_num(filing, NON_RENEWABLE_TOTAL_TAGS, period)
        total = first_matching_num(filing, GRAND_TOTAL_TAGS, period)
        turnover = first_matching_num(filing, TURNOVER_TAGS, period)
        intensity = first_matching_num(filing, INTENSITY_INR_TAGS, period)

        # Negative energy check
        for label, f in (("renewable", ren), ("non_renewable", non_ren), ("total", total)):
            if f is not None and f.numeric_value is not None and f.numeric_value < 0:
                findings.append(
                    make_finding(
                        filing,
                        detector_id=DETECTOR_ID,
                        detector_version=DETECTOR_VERSION,
                        rule_code="NEGATIVE_ENERGY",
                        severity="high",
                        threshold="value >= 0",
                        fact=f,
                        reported_value=f.numeric_value,
                        expected_value=0.0,
                        rel_diff_val=1.0,
                        evidence_snippet=f"[{period}] {f.tag}={f.numeric_value} ({label} energy < 0)",
                        details={"period": period},
                    )
                )

        # Renewable + Non-Renewable == Total
        if ren and non_ren and total:
            assert ren.numeric_value is not None and non_ren.numeric_value is not None and total.numeric_value is not None
            expected = ren.numeric_value + non_ren.numeric_value
            diff = abs(total.numeric_value - expected)
            rd = rel_diff(total.numeric_value, expected)
            if rd > 0.02 and diff > 1.0:
                sev = "high" if rd >= 0.10 else "medium"
                findings.append(
                    make_finding(
                        filing,
                        detector_id=DETECTOR_ID,
                        detector_version=DETECTOR_VERSION,
                        rule_code="ENERGY_TOTAL_MISMATCH",
                        severity=sev,
                        threshold="rel_diff > 0.02 AND abs_diff > 1.0 GJ",
                        fact=total,
                        reported_value=total.numeric_value,
                        expected_value=round(expected, 4),
                        rel_diff_val=rd,
                        evidence_snippet=(
                            f"[{period}] total={total.numeric_value:.4g} vs "
                            f"ren({ren.numeric_value:.4g})+non_ren({non_ren.numeric_value:.4g})={expected:.4g} "
                            f"(rel_diff={rd:.2%})"
                        ),
                        details={
                            "period": period,
                            "renewable": ren.numeric_value,
                            "non_renewable": non_ren.numeric_value,
                            "abs_diff": round(diff, 4),
                        },
                    )
                )

        # Sub-source sums
        for group_name, sub_tags, grp_total in (
            ("renewable", RENEWABLE_SUB_TAGS, ren),
            ("non_renewable", NON_RENEWABLE_SUB_TAGS, non_ren),
        ):
            if grp_total is None or grp_total.numeric_value is None:
                continue
            parts = [f for t in sub_tags if (f := filing.main_num(t, period)) is not None]
            if len(parts) < 2:
                continue
            ssum = sum(p.numeric_value for p in parts if p.numeric_value is not None)
            diff = abs(grp_total.numeric_value - ssum)
            rd = rel_diff(grp_total.numeric_value, ssum)
            if rd > 0.02 and diff > 1.0:
                sev = "high" if rd >= 0.10 else "medium"
                findings.append(
                    make_finding(
                        filing,
                        detector_id=DETECTOR_ID,
                        detector_version=DETECTOR_VERSION,
                        rule_code="ENERGY_SUBSOURCE_MISMATCH",
                        severity=sev,
                        threshold="rel_diff > 0.02 AND abs_diff > 1.0 GJ",
                        fact=grp_total,
                        reported_value=grp_total.numeric_value,
                        expected_value=round(ssum, 4),
                        rel_diff_val=rd,
                        evidence_snippet=(
                            f"[{period}] {group_name}_total={grp_total.numeric_value:.4g} vs "
                            f"sub_sum={ssum:.4g} from {len(parts)} sub-tags (rel_diff={rd:.2%})"
                        ),
                        details={
                            "period": period,
                            "group": group_name,
                            "components": {p.tag: p.numeric_value for p in parts},
                        },
                    )
                )

        # Energy intensity == Total / Turnover
        if total and turnover and intensity:
            t_val = total.numeric_value or 0.0
            rev_val = turnover.numeric_value or 0.0
            int_val = intensity.numeric_value or 0.0
            if t_val > 0 and rev_val > 0 and int_val > 0:
                expected_int = t_val / rev_val
                rd = rel_diff(int_val, expected_int)
                if rd > 0.05:
                    ratio = int_val / expected_int
                    sev = "high" if (ratio >= 5.0 or ratio <= 0.2 or rd >= 0.25) else "medium"
                    findings.append(
                        make_finding(
                            filing,
                            detector_id=DETECTOR_ID,
                            detector_version=DETECTOR_VERSION,
                            rule_code="ENERGY_INTENSITY_MISMATCH",
                            severity=sev,
                            threshold="rel_diff > 0.05",
                            fact=intensity,
                            reported_value=int_val,
                            expected_value=expected_int,
                            rel_diff_val=rd,
                            evidence_snippet=(
                                f"[{period}] reported={int_val:.6g} vs "
                                f"total/turnover={expected_int:.6g} "
                                f"(ratio={ratio:.4g}x, rel_diff={rd:.2%})"
                            ),
                            details={
                                "period": period,
                                "total_energy": t_val,
                                "turnover": rev_val,
                                "ratio_reported_over_expected": round(ratio, 6),
                            },
                        )
                    )
    return findings
