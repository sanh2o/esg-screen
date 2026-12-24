"""T1-SCALE-UNIT: xbrli:pure fraction vs percentage contradictions and impossible >100% shares."""
from __future__ import annotations

import re

from detectors.base import first_matching_num, make_finding, rel_diff
from schema import ESGFact, Finding, ParsedFiling

DETECTOR_ID = "T1-SCALE-UNIT"
DETECTOR_VERSION = "0.1.1"

# Match genuine percentage/rate/proportion CamelCase terms without matching "Generated" or "Separate".
RATE_TAG_RE = re.compile(
    r"(Percentage|Proportion|ReturnToWorkRate|RetentionRate|TurnoverRate|RateOf|Rate$)",
)
EXCLUDE_RATE_RE = re.compile(
    r"(LTIFR|LostTime|FrequencyRate|InjuryRate|FatalityRate|TurnoverRate|Growth|Change|Intensity|Ratio|Multiplier|Median|GreenCredits|Generated)",
    re.I,
)


def _is_bounded_pct_tag(fact: ESGFact) -> bool:
    if fact.numeric_value is None or not fact.is_main:
        return False
    if fact.unit_ref and "pure" not in fact.unit_ref.lower():
        if not any("pure" in m.lower() for m in fact.unit_measures):
            return False
    if not RATE_TAG_RE.search(fact.tag):
        return False
    if EXCLUDE_RATE_RE.search(fact.tag):
        return False
    return True


def run(filing: ParsedFiling) -> list[Finding]:
    findings: list[Finding] = []
    if not filing.cy_context_id:
        return findings

    bounded_cy = [
        f
        for f in filing.facts
        if f.context_id == filing.cy_context_id and _is_bounded_pct_tag(f)
    ]

    # Impossible >100% bounded share
    for f in bounded_cy:
        assert f.numeric_value is not None
        if f.numeric_value > 100.5:
            findings.append(
                make_finding(
                    filing,
                    detector_id=DETECTOR_ID,
                    detector_version=DETECTOR_VERSION,
                    rule_code="IMPOSSIBLE_SHARE_GT_100",
                    severity="high",
                    threshold="bounded percentage > 100.5",
                    fact=f,
                    reported_value=f.numeric_value,
                    expected_value=100.0,
                    rel_diff_val=rel_diff(f.numeric_value, 100.0),
                    evidence_snippet=f"[CY] {f.tag}={f.numeric_value} exceeds 100%",
                    details={"unit_ref": f.unit_ref},
                )
            )

    # Pure-unit mixing: fraction (0, 1] vs percentage (> 1.5) inside same filing
    # Ignore exact 1.0 unless paired with fractional (0, 1) to avoid treating 1% as fraction.
    fracs = [f for f in bounded_cy if f.numeric_value is not None and 0.0 < f.numeric_value < 0.999]
    pcts = [f for f in bounded_cy if f.numeric_value is not None and 1.5 < f.numeric_value <= 100.0]
    if fracs and pcts:
        sample_frac = fracs[0]
        sample_pct = pcts[0]
        findings.append(
            make_finding(
                filing,
                detector_id=DETECTOR_ID,
                detector_version=DETECTOR_VERSION,
                rule_code="PURE_UNIT_SCALE_CONTRADICTION",
                severity="medium",
                threshold="same filing mixes (0, 1) decimals and (1.5, 100] percentages on bounded xbrli:pure tags",
                fact=sample_pct,
                reported_value=sample_pct.numeric_value,
                expected_value=sample_frac.numeric_value,
                rel_diff_val=None,
                evidence_snippet=(
                    f"[CY] mixed xbrli:pure scales: fraction {sample_frac.tag}={sample_frac.numeric_value} "
                    f"(L{sample_frac.xml_line}) vs pct {sample_pct.tag}={sample_pct.numeric_value} "
                    f"(L{sample_pct.xml_line})"
                ),
                details={
                    "fraction_examples": [(f.tag, f.numeric_value, f.xml_line) for f in fracs[:4]],
                    "percent_examples": [(f.tag, f.numeric_value, f.xml_line) for f in pcts[:4]],
                },
            )
        )

    # Renewable energy > Total energy
    ren = first_matching_num(filing, ("TotalEnergyConsumedFromRenewableSources",), "CY")
    tot = first_matching_num(filing, ("TotalEnergyConsumedFromRenewableAndNonRenewableSources",), "CY")
    if ren and tot and (tot.numeric_value or 0.0) > 0 and (ren.numeric_value or 0.0) > (tot.numeric_value or 0.0) * 1.01:
        r_val = ren.numeric_value or 0.0
        t_val = tot.numeric_value or 0.0
        findings.append(
            make_finding(
                filing,
                detector_id=DETECTOR_ID,
                detector_version=DETECTOR_VERSION,
                rule_code="IMPOSSIBLE_SHARE_GT_100",
                severity="high",
                threshold="renewable_energy > total_energy * 1.01",
                fact=ren,
                reported_value=r_val,
                expected_value=t_val,
                rel_diff_val=rel_diff(r_val, t_val),
                evidence_snippet=f"[CY] renewable={r_val:.4g} GJ > total={t_val:.4g} GJ",
                details={"renewable": r_val, "total": t_val},
            )
        )

    return findings
