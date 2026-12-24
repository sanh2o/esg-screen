"""T1-WATER-MASS: Water conservation of mass, withdrawal sub-sums, and intensity arithmetic."""
from __future__ import annotations

from detectors.base import first_matching_num, make_finding, rel_diff
from schema import Finding, ParsedFiling

DETECTOR_ID = "T1-WATER-MASS"
DETECTOR_VERSION = "0.1.1"

WITHDRAWAL_TOTAL_TAGS = (
    "TotalVolumeOfWaterWithdrawal",
    "TotalWaterWithdrawal",
)
CONSUMPTION_TOTAL_TAGS = ("TotalVolumeOfWaterConsumption",)
DISCHARGE_TOTAL_TAGS = ("TotalWaterDischargedInKilolitres",)
INTENSITY_INR_TAGS = ("WaterIntensityPerRupeeOfTurnover",)
TURNOVER_TAGS = ("Turnover",)

WITHDRAWAL_SUB_TAG_GROUPS = (
    ("WaterWithdrawalBySurfaceWater", "WaterWithdrawalFromSurfaceWater"),
    ("WaterWithdrawalByGroundwater", "WaterWithdrawalFromGroundWater"),
    ("WaterWithdrawalByThirdPartyWater", "WaterWithdrawalFromThirdPartyWater"),
    ("WaterWithdrawalBySeawaterOrDesalinatedWater", "WaterWithdrawalFromSeawaterOrDesalinatedWater"),
    ("WaterWithdrawalByOthers", "WaterWithdrawalFromOthers"),
)


def run(filing: ParsedFiling) -> list[Finding]:
    findings: list[Finding] = []
    for period in ("CY", "PY"):
        ctx_id = filing.cy_context_id if period == "CY" else filing.py_context_id
        if not ctx_id:
            continue

        wd = first_matching_num(filing, WITHDRAWAL_TOTAL_TAGS, period)
        cons = first_matching_num(filing, CONSUMPTION_TOTAL_TAGS, period)
        dis = first_matching_num(filing, DISCHARGE_TOTAL_TAGS, period)
        turnover = first_matching_num(filing, TURNOVER_TAGS, period)
        intensity = first_matching_num(filing, INTENSITY_INR_TAGS, period)

        # Sub-source sum vs withdrawal total
        if wd is not None and wd.numeric_value is not None:
            parts = [
                f
                for grp in WITHDRAWAL_SUB_TAG_GROUPS
                if (f := first_matching_num(filing, grp, period)) is not None
            ]
            if len(parts) >= 2:
                ssum = sum(p.numeric_value for p in parts if p.numeric_value is not None)
                diff = abs(wd.numeric_value - ssum)
                rd = rel_diff(wd.numeric_value, ssum)
                if rd > 0.02 and diff > 1.0:
                    sev = "high" if rd >= 0.10 else "medium"
                    findings.append(
                        make_finding(
                            filing,
                            detector_id=DETECTOR_ID,
                            detector_version=DETECTOR_VERSION,
                            rule_code="WATER_SUBSOURCE_MISMATCH",
                            severity=sev,
                            threshold="rel_diff > 0.02 AND abs_diff > 1.0 kL",
                            fact=wd,
                            reported_value=wd.numeric_value,
                            expected_value=round(ssum, 4),
                            rel_diff_val=rd,
                            evidence_snippet=(
                                f"[{period}] withdrawal={wd.numeric_value:.4g} vs "
                                f"source_sum={ssum:.4g} ({len(parts)} sources, rel_diff={rd:.2%})"
                            ),
                            details={"period": period, "components": {p.tag: p.numeric_value for p in parts}},
                        )
                    )

        # Consumption <= Withdrawal (conservation of mass)
        if wd and cons:
            wd_val = wd.numeric_value or 0.0
            cons_val = cons.numeric_value or 0.0
            if wd_val > 0 and cons_val > wd_val * 1.02 and (cons_val - wd_val) > 1.0:
                rd = rel_diff(cons_val, wd_val)
                findings.append(
                    make_finding(
                        filing,
                        detector_id=DETECTOR_ID,
                        detector_version=DETECTOR_VERSION,
                        rule_code="WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL",
                        severity="high" if cons_val > wd_val * 1.10 else "medium",
                        threshold="consumption > withdrawal * 1.02 AND diff > 1.0 kL",
                        fact=cons,
                        reported_value=cons_val,
                        expected_value=wd_val,
                        rel_diff_val=rd,
                        evidence_snippet=(
                            f"[{period}] consumption={cons_val:.4g} kL > "
                            f"withdrawal={wd_val:.4g} kL (excess={cons_val - wd_val:.4g} kL)"
                        ),
                        details={"period": period, "withdrawal": wd_val, "consumption": cons_val},
                    )
                )

        # Discharge <= Withdrawal
        if wd and dis:
            wd_val = wd.numeric_value or 0.0
            dis_val = dis.numeric_value or 0.0
            if wd_val > 0 and dis_val > wd_val * 1.02 and (dis_val - wd_val) > 1.0:
                rd = rel_diff(dis_val, wd_val)
                findings.append(
                    make_finding(
                        filing,
                        detector_id=DETECTOR_ID,
                        detector_version=DETECTOR_VERSION,
                        rule_code="WATER_DISCHARGE_EXCEEDS_WITHDRAWAL",
                        severity="high" if dis_val > wd_val * 1.10 else "medium",
                        threshold="discharge > withdrawal * 1.02 AND diff > 1.0 kL",
                        fact=dis,
                        reported_value=dis_val,
                        expected_value=wd_val,
                        rel_diff_val=rd,
                        evidence_snippet=(
                            f"[{period}] discharge={dis_val:.4g} kL > "
                            f"withdrawal={wd_val:.4g} kL (excess={dis_val - wd_val:.4g} kL)"
                        ),
                        details={"period": period, "withdrawal": wd_val, "discharge": dis_val},
                    )
                )

        # Water intensity == Consumption / Turnover
        if cons and turnover and intensity:
            c_val = cons.numeric_value or 0.0
            rev_val = turnover.numeric_value or 0.0
            int_val = intensity.numeric_value or 0.0
            if c_val > 0 and rev_val > 0 and int_val > 0:
                expected_int = c_val / rev_val
                rd = rel_diff(int_val, expected_int)
                if rd > 0.05:
                    ratio = int_val / expected_int
                    sev = "high" if (ratio >= 5.0 or ratio <= 0.2 or rd >= 0.25) else "medium"
                    findings.append(
                        make_finding(
                            filing,
                            detector_id=DETECTOR_ID,
                            detector_version=DETECTOR_VERSION,
                            rule_code="WATER_INTENSITY_MISMATCH",
                            severity=sev,
                            threshold="rel_diff > 0.05",
                            fact=intensity,
                            reported_value=int_val,
                            expected_value=expected_int,
                            rel_diff_val=rd,
                            evidence_snippet=(
                                f"[{period}] reported={int_val:.6g} vs "
                                f"consumption/turnover={expected_int:.6g} "
                                f"(ratio={ratio:.4g}x, rel_diff={rd:.2%})"
                            ),
                            details={
                                "period": period,
                                "consumption": c_val,
                                "turnover": rev_val,
                                "ratio_reported_over_expected": round(ratio, 6),
                            },
                        )
                    )
    return findings
