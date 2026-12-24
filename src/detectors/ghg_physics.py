"""T1-GHG-PHYSICS: GHG intensity arithmetic, implied tCO2e/GJ bounds, and PPP-factor consistency."""
from __future__ import annotations

from detectors.base import first_matching_num, make_finding, rel_diff
from schema import Finding, ParsedFiling

DETECTOR_ID = "T1-GHG-PHYSICS"
DETECTOR_VERSION = "0.2.0"

SCOPE1_TAGS = ("TotalScope1Emissions",)
SCOPE2_TAGS = ("TotalScope2Emissions",)
SCOPE3_TAGS = ("TotalScope3Emissions",)
S12_INTENSITY_TAGS = ("TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover",)
S3_INTENSITY_TAGS = ("TotalScope3EmissionsPerRupeeOfTurnover",)
NON_RENEWABLE_TAGS = ("TotalEnergyConsumedFromNonRenewableSources",)
TURNOVER_TAGS = ("Turnover",)

PPP_PAIRS = (
    ("energy", "EnergyIntensityPerRupeeOfTurnover", "EnergyIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity"),
    ("water", "WaterIntensityPerRupeeOfTurnover", "WaterIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity"),
    ("ghg", "TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnover", "TotalScope1AndScope2EmissionsIntensityPerRupeeOfTurnoverAdjustedForPurchasingPowerParity"),
    ("waste", "WasteIntensityPerRupeeOfTurnover", "WasteIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity"),
)


def run(filing: ParsedFiling) -> list[Finding]:
    findings: list[Finding] = []
    for period in ("CY", "PY"):
        ctx_id = filing.cy_context_id if period == "CY" else filing.py_context_id
        if not ctx_id:
            continue

        s1 = first_matching_num(filing, SCOPE1_TAGS, period)
        s2 = first_matching_num(filing, SCOPE2_TAGS, period)
        s3 = first_matching_num(filing, SCOPE3_TAGS, period)
        s12_int = first_matching_num(filing, S12_INTENSITY_TAGS, period)
        s3_int = first_matching_num(filing, S3_INTENSITY_TAGS, period)
        non_ren = first_matching_num(filing, NON_RENEWABLE_TAGS, period)
        turnover = first_matching_num(filing, TURNOVER_TAGS, period)

        # Scope 1 + Scope 2 intensity vs turnover
        if s1 is not None and s2 is not None and turnover and s12_int:
            total_s12 = (s1.numeric_value or 0.0) + (s2.numeric_value or 0.0)
            rev_val = turnover.numeric_value or 0.0
            int_val = s12_int.numeric_value or 0.0
            if total_s12 > 0 and rev_val > 0 and int_val > 0:
                expected_int = total_s12 / rev_val
                rd = rel_diff(int_val, expected_int)
                if rd > 0.05:
                    ratio = int_val / expected_int
                    sev = "high" if (ratio >= 5.0 or ratio <= 0.2 or rd >= 0.25) else "medium"
                    findings.append(
                        make_finding(
                            filing,
                            detector_id=DETECTOR_ID,
                            detector_version=DETECTOR_VERSION,
                            rule_code="GHG_INTENSITY_MISMATCH",
                            severity=sev,
                            threshold="rel_diff > 0.05",
                            fact=s12_int,
                            reported_value=int_val,
                            expected_value=expected_int,
                            rel_diff_val=rd,
                            evidence_snippet=(
                                f"[{period}] S1+S2 intensity={int_val:.6g} vs "
                                f"({s1.numeric_value:.4g}+{s2.numeric_value:.4g})/{rev_val:.4g}={expected_int:.6g} "
                                f"(ratio={ratio:.4g}x)"
                            ),
                            details={"period": period, "scope1": s1.numeric_value, "scope2": s2.numeric_value, "turnover": rev_val},
                        )
                    )

        # Scope 3 intensity vs turnover
        if s3 and turnover and s3_int:
            s3_val = s3.numeric_value or 0.0
            rev_val = turnover.numeric_value or 0.0
            int_val = s3_int.numeric_value or 0.0
            if s3_val > 0 and rev_val > 0 and int_val > 0:
                expected_int = s3_val / rev_val
                rd = rel_diff(int_val, expected_int)
                if rd > 0.05:
                    ratio = int_val / expected_int
                    sev = "high" if (ratio >= 5.0 or ratio <= 0.2 or rd >= 0.25) else "medium"
                    findings.append(
                        make_finding(
                            filing,
                            detector_id=DETECTOR_ID,
                            detector_version=DETECTOR_VERSION,
                            rule_code="GHG_SCOPE3_INTENSITY_MISMATCH",
                            severity=sev,
                            threshold="rel_diff > 0.05",
                            fact=s3_int,
                            reported_value=int_val,
                            expected_value=expected_int,
                            rel_diff_val=rd,
                            evidence_snippet=(
                                f"[{period}] S3 intensity={int_val:.6g} vs "
                                f"{s3_val:.4g}/{rev_val:.4g}={expected_int:.6g} (ratio={ratio:.4g}x)"
                            ),
                            details={"period": period, "scope3": s3_val, "turnover": rev_val},
                        )
                    )

        # Implied emission factor physics: (Scope1 + Scope2 tCO2e) / Non-renewable energy (GJ)
        # Note: in SEBI BRSR taxonomy, Non-SI:MtCO2e denotes metric tonnes CO2e (tCO2e).
        if s1 is not None and s2 is not None and non_ren is not None:
            total_s12 = (s1.numeric_value or 0.0) + (s2.numeric_value or 0.0)
            nr_val = non_ren.numeric_value or 0.0
            if nr_val > 100.0 and total_s12 > 0.0:
                ef = total_s12 / nr_val
                if ef > 2.5 or ef < 0.002:
                    likely_unit_error = "LIKELY_TJ_AS_GJ_OR_KG_AS_T" if ef > 2.5 else "LIKELY_MJ_AS_GJ"
                    findings.append(
                        make_finding(
                            filing,
                            detector_id=DETECTOR_ID,
                            detector_version=DETECTOR_VERSION,
                            rule_code="GHG_ENERGY_EF_IMPOSSIBLE",
                            severity="high",
                            threshold="implied_ef outside [0.002, 2.5] tCO2e/GJ (non_ren > 100 GJ)",
                            fact=s1,
                            reported_value=round(ef, 6),
                            expected_value=0.12,
                            rel_diff_val=rel_diff(ef, 0.12),
                            evidence_snippet=(
                                f"[{period}] implied EF=(S1+S2)/NonRenEnergy = "
                                f"{total_s12:.4g}/{nr_val:.4g} = {ef:.5g} tCO2e/GJ "
                                f"({likely_unit_error}; typical combustion/grid ~0.05-0.25)"
                            ),
                            details={
                                "period": period,
                                "scope1": s1.numeric_value,
                                "scope2": s2.numeric_value,
                                "non_renewable_gj": nr_val,
                                "implied_ef_tco2e_per_gj": round(ef, 6),
                                "likely_unit_error": likely_unit_error,
                            },
                        )
                    )

        # PPP factor internal consistency & plausible India INR/PPP range [10, 40]
        ppp_ratios: list[tuple[str, float, object]] = []
        for label, inr_tag, ppp_tag in PPP_PAIRS:
            fi = filing.main_num(inr_tag, period)
            fp = filing.main_num(ppp_tag, period)
            if fi and fp and (fi.numeric_value or 0.0) > 0 and (fp.numeric_value or 0.0) > 0:
                ratio = (fp.numeric_value or 0.0) / (fi.numeric_value or 1.0)
                ppp_ratios.append((label, ratio, fp))
                if ratio < 10.0 or ratio > 40.0:
                    findings.append(
                        make_finding(
                            filing,
                            detector_id=DETECTOR_ID,
                            detector_version=DETECTOR_VERSION,
                            rule_code="PPP_FACTOR_OUT_OF_RANGE",
                            severity="high" if (ratio < 1.0 or ratio > 100.0) else "medium",
                            threshold="PPP/INR intensity ratio outside [10.0, 40.0]",
                            fact=fp,
                            reported_value=round(ratio, 4),
                            expected_value=20.4,
                            rel_diff_val=rel_diff(ratio, 20.4),
                            evidence_snippet=(
                                f"[{period}] {label} PPP/INR ratio={ratio:.4g} "
                                f"(expected ~18-25 INR per intl $ PPP)"
                            ),
                            details={"period": period, "table": label, "ratio": round(ratio, 6)},
                        )
                    )
        if len(ppp_ratios) >= 2:
            vals = [r[1] for r in ppp_ratios]
            mn, mx = min(vals), max(vals)
            if mx > 0 and (mx - mn) / mx > 0.10:
                anchor = ppp_ratios[0][2]
                findings.append(
                    make_finding(
                        filing,
                        detector_id=DETECTOR_ID,
                        detector_version=DETECTOR_VERSION,
                        rule_code="PPP_CROSS_TABLE_DISAGREEMENT",
                        severity="medium",
                        threshold="max PPP ratio spread > 10% across tables in same filing",
                        fact=anchor,  # type: ignore[arg-type]
                        reported_value=round(mx, 4),
                        expected_value=round(mn, 4),
                        rel_diff_val=(mx - mn) / mx,
                        evidence_snippet=(
                            f"[{period}] PPP ratios disagree across tables: "
                            + ", ".join(f"{lbl}={rt:.3g}" for lbl, rt, _ in ppp_ratios)
                        ),
                        details={
                            "period": period,
                            "ratios": {lbl: round(rt, 6) for lbl, rt, _ in ppp_ratios},
                        },
                    )
                )
    return findings
