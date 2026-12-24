#!/usr/bin/env python3
"""H1 Turnover-Quartile & Reporting-Boundary Stratification + web g2_summary.json exporter."""
from __future__ import annotations

import csv
import json
import math
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_MAIN_DIR = Path(__file__).resolve().parent.parent.parent
_SRC_DIR = _MAIN_DIR / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from analysis.build_tables import PPP_BUCKET_ORDER, wilson_ci
from xbrl_parser import parse_xbrl_file

_DATA_ROOT = Path(os.environ.get("ESGDATA_DIR", str(Path.home() / "esgdata")))
DEFAULT_DB = _DATA_ROOT / "esg_screen.sqlite"
DEFAULT_CACHE = _DATA_ROOT / "cache" / "nse_brsr_in"
DEFAULT_TABLES = _DATA_ROOT / "reports" / "tables"
DEFAULT_WEB_JSON = _MAIN_DIR / "web" / "data" / "g2_summary.json"
RUN_ID = "g2_full_001"


def _sig3(val: float | None) -> str:
    """Round a raw physical figure to 3 significant figures with compact suffix."""
    if val is None or not math.isfinite(val):
        return "—"
    if val == 0:
        return "0"
    neg = "-" if val < 0 else ""
    av = abs(val)
    # Round to 3 significant figures first
    mag = int(math.floor(math.log10(av)))
    rv = round(av, 2 - mag)
    for thresh, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "k")):
        if rv >= thresh:
            s = f"{rv / thresh:.3g}"
            return f"{neg}{s}{suffix}"
    if rv < 0.001:
        return f"{neg}{rv:.2e}"
    return f"{neg}{rv:.3g}"


def _build_serious_cases(
    all_f: list[sqlite3.Row],
    tier_by_doc: dict[str, str],
    boundary_by_doc: dict[str, str],
    cy_keys: set[str],
) -> list[dict[str, Any]]:
    """Select 16 strictly anonymized real-world serious cases (S9 PENDING safe).

    Only rounded 3-sig-fig metrics, category, rule_code, assurance_tier, boundary,
    and methodological prose are exported — zero doc_keys, tickers, entity names,
    source URLs, or file SHA-256 hashes.
    """
    used_docs: set[str] = set()
    cases: list[dict[str, Any]] = []

    def _meta(dk: str) -> tuple[str, str]:
        return (tier_by_doc.get(dk, "unknown"), boundary_by_doc.get(dk, "other_or_missing"))

    def _parse_details(row: sqlite3.Row) -> dict[str, Any]:
        try:
            return json.loads(row["details_json"] or "{}")
        except json.JSONDecodeError:
            return {}

    # 1. GHG-to-energy physics: 2 extreme high EF, 2 extreme low EF
    ef_high_rows = [
        f for f in all_f
        if f["doc_key"] in cy_keys
        and f["rule_code"] == "GHG_ENERGY_EF_IMPOSSIBLE"
        and (f["reported_value"] or 0) > 100
        and _parse_details(f).get("period", "CY") == "CY"
    ]
    ef_high_rows.sort(key=lambda r: float(r["reported_value"] or 0), reverse=True)
    idx = 0
    for r in ef_high_rows:
        if r["doc_key"] in used_docs:
            continue
        dets = _parse_details(r)
        s1 = dets.get("scope1")
        s2 = dets.get("scope2")
        tot_ghg = (s1 + s2) if (isinstance(s1, (int, float)) and isinstance(s2, (int, float))) else dets.get("total_s1_s2")
        nr_gj = dets.get("non_renewable_gj")
        ef = float(r["reported_value"] or 0)
        tier, bnd = _meta(r["doc_key"])
        used_docs.add(r["doc_key"])
        idx += 1
        cases.append({
            "case_id": f"CASE-EF-0{idx}",
            "category": "ghg_physics",
            "category_label": "GHG–Energy Physics",
            "rule_code": "GHG_ENERGY_EF_IMPOSSIBLE",
            "detector_id": "T1-GHG-PHYSICS",
            "severity": "high",
            "assurance_tier": tier,
            "boundary": bnd,
            "summary_metric": f"~{_sig3(tot_ghg)} tCO2e vs. ~{_sig3(nr_gj)} GJ",
            "magnitude_label": f"~{_sig3(ef)} tCO2e/GJ",
            "formula_note": f"(S1 + S2) / Non-renewable energy ≈ {_sig3(ef)} tCO2e/GJ vs. physical band 0.002–2.5 tCO2e/GJ",
            "gravity_why": (
                "Standard combustion and grid electricity yield roughly 0.05–0.25 tCO2e per GJ. "
                "An implied factor orders of magnitude above 2.5 tCO2e/GJ typically indicates a unit mismatch "
                "(e.g., energy entered in TJ or MWh instead of GJ, or emissions entered in kg instead of tonnes), "
                "rendering absolute emissions and energy totals mutually incompatible for automated investors."
            ),
            "could_be_wrong_if": (
                "A small denominator of fuel combustion alongside very large industrial process emissions "
                "(e.g., clinker calcination, chemical feedstocks, or fugitive refrigerants) can legitimately push "
                "the ratio above 2.5 tCO2e/GJ. However, extreme ratios (>1,000 tCO2e/GJ) rarely occur from process emissions alone."
            ),
        })
        if idx >= 2:
            break

    ef_low_rows = [
        f for f in all_f
        if f["doc_key"] in cy_keys
        and f["rule_code"] == "GHG_ENERGY_EF_IMPOSSIBLE"
        and _parse_details(f).get("period", "CY") == "CY"
        and "LIKELY_MJ_AS_GJ" in str(f["evidence_snippet"] or "")
    ]
    ef_low_rows.sort(key=lambda r: float(_parse_details(r).get("non_renewable_gj") or 0), reverse=True)
    for r in ef_low_rows:
        if r["doc_key"] in used_docs:
            continue
        dets = _parse_details(r)
        s1 = dets.get("scope1")
        s2 = dets.get("scope2")
        tot_ghg = (s1 + s2) if (isinstance(s1, (int, float)) and isinstance(s2, (int, float))) else dets.get("total_s1_s2")
        nr_gj = dets.get("non_renewable_gj")
        ef_val = (tot_ghg / nr_gj) if (tot_ghg and nr_gj) else None
        tier, bnd = _meta(r["doc_key"])
        used_docs.add(r["doc_key"])
        idx += 1
        cases.append({
            "case_id": f"CASE-EF-0{idx}",
            "category": "ghg_physics",
            "category_label": "GHG–Energy Physics",
            "rule_code": "GHG_ENERGY_EF_IMPOSSIBLE",
            "detector_id": "T1-GHG-PHYSICS",
            "severity": "high",
            "assurance_tier": tier,
            "boundary": bnd,
            "summary_metric": f"~{_sig3(tot_ghg)} tCO2e vs. ~{_sig3(nr_gj)} GJ",
            "magnitude_label": f"~{_sig3(ef_val)} tCO2e/GJ",
            "formula_note": f"(S1 + S2) / Non-renewable energy ≈ {_sig3(ef_val)} tCO2e/GJ (expected 0.002–2.5 tCO2e/GJ)",
            "gravity_why": (
                "Even the cleanest grid power or natural gas produces ~0.05 tCO2e/GJ. An implied factor near 10⁻⁷ tCO2e/GJ "
                "is a textbook signature of energy entered in Joules or MJ while tagged as GJ (a 1,000×–1,000,000× scale error), "
                "which would massively distort national or sector-level energy aggregation."
            ),
            "could_be_wrong_if": (
                "If a firm purchases near-zero-emission nuclear/hydro electricity tagged under a non-renewable bucket, "
                "implied intensity can drop below 0.002 tCO2e/GJ — though rarely down to 10⁻⁷ tCO2e/GJ unless paired with a unit-scale error."
            ),
        })
        if idx >= 4:
            break

    # 2. Mass-balance violations: 2 waste, 2 water (prefer non-trivial distinct filings)
    waste_rows = [
        f for f in all_f
        if f["doc_key"] in cy_keys
        and f["rule_code"] == "WASTE_MASS_BALANCE_VIOLATION"
        and _parse_details(f).get("period", "CY") == "CY"
    ]
    # Prefer rows where recovered != generated (avoiding obvious copy-paste duplicates first)
    waste_rows.sort(
        key=lambda r: (
            1 if (
                abs((_parse_details(r).get("recovered") or 0) - (_parse_details(r).get("generated") or -1))
                > max(1.0, 0.02 * (_parse_details(r).get("generated") or 1))
            ) else 0,
            float(r["reported_value"] or 0) - float(r["expected_value"] or 0),
        ),
        reverse=True,
    )
    mb_idx = 0
    for r in waste_rows:
        if r["doc_key"] in used_docs:
            continue
        dets = _parse_details(r)
        rec = dets.get("recovered")
        disp = dets.get("disposed")
        gen = dets.get("generated")
        handled = (rec + disp) if (isinstance(rec, (int, float)) and isinstance(disp, (int, float))) else r["reported_value"]
        excess = (handled - gen) if (handled is not None and gen is not None) else None
        pct_over = (100.0 * excess / gen) if (excess is not None and gen) else None
        tier, bnd = _meta(r["doc_key"])
        used_docs.add(r["doc_key"])
        mb_idx += 1
        cases.append({
            "case_id": f"CASE-MB-0{mb_idx}",
            "category": "mass_balance",
            "category_label": "Mass Balance",
            "rule_code": "WASTE_MASS_BALANCE_VIOLATION",
            "detector_id": "T1-WASTE-MASS",
            "severity": "high",
            "assurance_tier": tier,
            "boundary": bnd,
            "summary_metric": f"~{_sig3(handled)} t handled vs. ~{_sig3(gen)} t generated",
            "magnitude_label": f"+{_sig3(excess)} t (+{_sig3(pct_over)}%)",
            "formula_note": f"Recovered (~{_sig3(rec)} t) + Disposed (~{_sig3(disp)} t) > Generated (~{_sig3(gen)} t)",
            "gravity_why": (
                "Under basic conservation of mass within a single year, waste recovered plus waste disposed should not exceed "
                "waste generated. A multi-million-tonne surplus either double-counts material across recycling/disposal rows "
                "or breaks the link between reported waste generation and end-of-life tracking."
            ),
            "could_be_wrong_if": (
                "A facility drawing down a legacy waste stockpile (e.g., historic fly ash, slag, or tailings ponds) can legitimately "
                "recover or dispose of more tonnes than it generated in the current year. BRSR XBRL tags do not yet separate legacy stock drawdowns cleanly."
            ),
        })
        if mb_idx >= 2:
            break

    water_rows = [
        f for f in all_f
        if f["doc_key"] in cy_keys
        and f["rule_code"] == "WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL"
        and _parse_details(f).get("period", "CY") == "CY"
    ]
    water_rows.sort(key=lambda r: float(r["reported_value"] or 0) - float(r["expected_value"] or 0), reverse=True)
    for r in water_rows:
        if r["doc_key"] in used_docs:
            continue
        cons = float(r["reported_value"] or 0)
        wd = float(r["expected_value"] or 0)
        excess = cons - wd
        pct_over = (100.0 * excess / wd) if wd > 0 else None
        tier, bnd = _meta(r["doc_key"])
        used_docs.add(r["doc_key"])
        mb_idx += 1
        cases.append({
            "case_id": f"CASE-MB-0{mb_idx}",
            "category": "mass_balance",
            "category_label": "Mass Balance",
            "rule_code": "WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL",
            "detector_id": "T1-WATER-MASS",
            "severity": "high",
            "assurance_tier": tier,
            "boundary": bnd,
            "summary_metric": f"~{_sig3(cons)} kL consumed vs. ~{_sig3(wd)} kL withdrawn",
            "magnitude_label": f"+{_sig3(excess)} kL (+{_sig3(pct_over)}%)",
            "formula_note": f"Total water consumption (~{_sig3(cons)} kL) exceeds total water withdrawal (~{_sig3(wd)} kL)",
            "gravity_why": (
                "Under standard water-accounting definitions (GRI 303 / SEBI BRSR), consumption = withdrawal minus discharge. "
                "Reporting consumption higher than withdrawal signals either a swapped field, an omitted withdrawal source, "
                "or unit inconsistency — skewing water-stress benchmarks for downstream users."
            ),
            "could_be_wrong_if": (
                "A plant that captures un-metered rainwater, uses third-party recycled greywater, or draws down on-site reservoir storage "
                "without including that volume in the withdrawal subtotal can report consumption above metered withdrawal."
            ),
        })
        if mb_idx >= 4:
            break

    # 3. Uniform denominator / scale errors: 1 of each distinct root cause
    denom_specs = [
        ("CRORES_VS_INR_1E7", "Crores vs. INR (10⁷×)", "Intensity ratios across multiple tables are uniformly ~10⁷× above total ÷ turnover — the classic signature of reporting intensity per Crore of INR while tagging the turnover fact in full INR."),
        ("TURNOVER_IN_CRORES_1E-7", "Turnover in Crores (10⁻⁷×)", "Intensity ratios across multiple tables are uniformly ~10⁻⁷× below total ÷ turnover — typically when the denominator uses Crore units in one place and raw INR in another."),
        ("LAKHS_VS_INR_1E5", "Lakhs vs. INR (10⁵×)", "Intensity ratios across multiple tables are uniformly ~10⁵× above total ÷ turnover — matching the exact Lakhs-to-INR conversion factor (100,000×)."),
        ("ALT_TURNOVER_DENOMINATOR", "Alternative Denominator", "Intensity ratios across multiple tables disagree with total ÷ reported turnover by the exact same non-power-of-10 multiplier — indicating a different revenue figure was pasted into the intensity calculator than in the XBRL Turnover tag."),
    ]
    den_idx = 0
    for rc_code, rc_short, why_text in denom_specs:
        cands = [
            f for f in all_f
            if f["doc_key"] in cy_keys
            and f["detector_id"] == "T1-DENOM-SCALE"
            and _parse_details(f).get("period", "CY") == "CY"
            and _parse_details(f).get("root_cause") == rc_code
            and (rc_code != "ALT_TURNOVER_DENOMINATOR" or (1.4 <= float(f["reported_value"] or 0) <= 5.0))
        ]
        cands.sort(key=lambda r: len(_parse_details(r).get("tables") or {}), reverse=True)
        for r in cands:
            if r["doc_key"] in used_docs:
                continue
            dets = _parse_details(r)
            tables_map = dets.get("tables") or {}
            tc = len(tables_map)
            med_raw = dets.get("median_ratio")
            med = float(med_raw) if isinstance(med_raw, (int, float)) and med_raw > 0 else float(r["reported_value"] or 0)
            if rc_code == "TURNOVER_IN_CRORES_1E-7" and med == 0:
                med_str = "1e-7"
            elif rc_code == "TURNOVER_IN_LAKHS_1E-5" and med == 0:
                med_str = "1e-5"
            else:
                med_str = _sig3(med)
            tier, bnd = _meta(r["doc_key"])
            used_docs.add(r["doc_key"])
            den_idx += 1
            cases.append({
                "case_id": f"CASE-DEN-0{den_idx}",
                "category": "denom_scale",
                "category_label": "Scale / Denominator",
                "rule_code": rc_code,
                "detector_id": "T1-DENOM-SCALE",
                "severity": "high" if rc_code != "ALT_TURNOVER_DENOMINATOR" else "medium",
                "assurance_tier": tier,
                "boundary": bnd,
                "summary_metric": f"{tc} tables uniformly off by ~{med_str}×",
                "magnitude_label": f"{rc_short}",
                "formula_note": f"Reported intensity ÷ (Physical total ÷ XBRL Turnover) ≈ {med_str}× across {tc} BRSR tables",
                "gravity_why": (
                    why_text + " Because investors and ESG data vendors ingest intensity ratios programmatically, "
                    "a silent 10⁵×–10⁷× or ~2× shift distorts cross-company comparability."
                ),
                "could_be_wrong_if": (
                    "For ALT_TURNOVER_DENOMINATOR specifically, companies sometimes legitimately compute intensity using "
                    "total income (including other income), revenue from a specific operating boundary, or consolidated vs. standalone turnover "
                    "while tagging the opposite revenue tag in Turnover. Power-of-10 errors (10⁵×, 10⁷×, 10⁻⁷×) are almost always pure unit/scale mismatches."
                ),
            })
            break

    # 4. Extreme cross-year restatements (SILENT_RESTATEMENT >= 10x / <= 0.1x), 4 distinct filings
    drift_rows = [
        f for f in all_f
        if f["detector_id"] == "T1-VINTAGE-DRIFT"
        and f["severity"] == "high"
        and (f["expected_value"] or 0) > 100
        and (f["reported_value"] or 0) > 0
    ]
    # Compute log shift magnitude and prefer diversity of tags
    drift_rows.sort(
        key=lambda r: abs(math.log10(max(float(r["reported_value"]), 1e-12) / max(float(r["expected_value"]), 1e-12))),
        reverse=True,
    )
    tag_units = {
        "TotalEnergyConsumedFromRenewableAndNonRenewableSources": ("Energy", "GJ"),
        "TotalVolumeOfWaterConsumption": ("Water consumption", "kL"),
        "TotalWasteGenerated": ("Waste generated", "t"),
        "TotalScope1Emissions": ("Scope 1 GHG", "tCO2e"),
        "TotalScope2Emissions": ("Scope 2 GHG", "tCO2e"),
        "Turnover": ("Turnover", "INR"),
    }
    dr_idx = 0
    seen_tags: set[str] = set()
    # First pass: prefer distinct tags across distinct filings
    for pass_num in (1, 2):
        for r in drift_rows:
            if dr_idx >= 4:
                break
            if r["doc_key"] in used_docs:
                continue
            tag = str(r["tag"] or "")
            if pass_num == 1 and tag in seen_tags:
                continue
            seen_tags.add(tag)
            rep = float(r["reported_value"])
            exp = float(r["expected_value"])
            ratio = rep / exp
            label, unit = tag_units.get(tag, (tag, "units"))
            tier, bnd = _meta(r["doc_key"])
            used_docs.add(r["doc_key"])
            dr_idx += 1
            cases.append({
                "case_id": f"CASE-DRIFT-0{dr_idx}",
                "category": "vintage_drift",
                "category_label": "Cross-Year Drift",
                "rule_code": "SILENT_RESTATEMENT",
                "detector_id": "T1-VINTAGE-DRIFT",
                "severity": "high",
                "assurance_tier": tier,
                "boundary": bnd,
                "summary_metric": f"{label}: ~{_sig3(exp)} → ~{_sig3(rep)} {unit}",
                "magnitude_label": f"~{_sig3(ratio)}× shift",
                "formula_note": f"FY25–26 filing's prior-year column (DPYMain) vs. original FY24–25 filing's current-year column (DCYMain) for {label}",
                "gravity_why": (
                    "The same historical year (FY2024–25) changed by an order of magnitude or more between the original filing "
                    "and the next year's comparative column. Without structured restatement flags in XBRL, automated time-series "
                    "charts either report spurious decarbonization breakthroughs or break multi-year trend baselines."
                ),
                "could_be_wrong_if": (
                    "A legitimate restatement (for example, correcting a prior-year unit error discovered during assurance onboarding, "
                    "expanding the boundary to cover a newly consolidated subsidiary, or updating emission factors) explains the change. "
                    "Our detector flags the magnitude of the unflagged gap — not whether the restatement itself was improper."
                ),
            })

    # Strict S9 anonymization safety assertions
    serialized = json.dumps(cases)
    forbidden_keys = {"doc_key", "symbol", "entity_name", "source_url", "file_sha256", "prior_doc_key", "prior_file_sha256"}
    for c in cases:
        assert not (set(c.keys()) & forbidden_keys), f"Forbidden key in serious_cases: {c.keys()}"
    assert "http://" not in serialized and "https://" not in serialized, "URL leaked into serious_cases"
    assert "IN_NSE_BRSR:" not in serialized, "doc_key leaked into serious_cases"
    return cases


def _normalize_boundary(raw: str) -> str:
    low = raw.strip().lower()
    if "consolidated" in low:
        return "consolidated"
    if "standalone" in low:
        return "standalone"
    return "other_or_missing"


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def _metric_cell(k: int, n: int) -> dict[str, Any]:
    if n >= 200:
        lo, hi = wilson_ci(k, n)
        return {
            "n": n,
            "k": k,
            "rate": round(k / n, 4),
            "ci_low": round(lo, 4),
            "ci_high": round(hi, 4),
            "s6_status": "OK_N_GE_200",
        }
    return {
        "n": n,
        "k": k,
        "rate": None,
        "ci_low": None,
        "ci_high": None,
        "s6_status": "BELOW_N200_COUNTS_ONLY",
    }


def _extract_boundary(pf) -> str:
    cy = pf.main_facts("CY")
    for f in cy.get("ReportingBoundary", []):
        norm = _normalize_boundary(f.raw_text)
        if norm != "other_or_missing":
            return norm
    return "other_or_missing"


def main() -> int:
    conn = sqlite3.connect(str(DEFAULT_DB))
    conn.row_factory = sqlite3.Row
    try:
        run_row = conn.execute(
            "SELECT metrics_json, detector_versions_json FROM runs WHERE run_id = ?",
            (RUN_ID,),
        ).fetchone()
        if run_row is None:
            raise SystemExit(f"{RUN_ID} missing in {DEFAULT_DB}")
        metrics = json.loads(run_row["metrics_json"])
        det_versions = json.loads(run_row["detector_versions_json"])

        cy_rows = conn.execute(
            """
            SELECT doc_key, source_doc_id, assurance_tier, state
            FROM filings
            WHERE fiscal_year_start='2025' AND fiscal_year_end='2026'
              AND state IN ('NO_SIGNAL', 'CANDIDATE')
            ORDER BY doc_key
            """
        ).fetchall()

        # Precompute rule -> doc_key sets
        all_f = conn.execute(
            "SELECT doc_key, detector_id, rule_code, severity, tag, reported_value, expected_value, evidence_snippet, details_json FROM findings WHERE run_id = ?",
            (RUN_ID,),
        ).fetchall()
    finally:
        conn.close()

    cy_keys = {r["doc_key"] for r in cy_rows}
    sig_any: set[str] = set()
    sig_non_ppp: set[str] = set()
    sig_single_any: set[str] = set()
    sig_single_non_ppp: set[str] = set()
    sig_ppp_only: set[str] = set()
    sig_phys_mass: set[str] = set()
    sig_ww_mass: set[str] = set()
    sig_severe_ratio: set[str] = set()
    sig_pow10_denom: set[str] = set()
    sig_denom: set[str] = set()
    sig_alt_denom: set[str] = set()
    sig_ef: set[str] = set()
    sig_waste_mb: set[str] = set()
    sig_water_cons: set[str] = set()
    sig_water_dis: set[str] = set()
    sig_pure_mix: set[str] = set()
    sig_drift: set[str] = set()
    sig_drift_20: set[str] = set()
    sig_drift_10x: set[str] = set()
    sig_ppp_out: set[str] = set()
    sig_ppp_cross: set[str] = set()
    doc_single_rules: dict[str, set[str]] = {}

    ppp_rules = {"PPP_FACTOR_OUT_OF_RANGE", "PPP_CROSS_TABLE_DISAGREEMENT"}
    phys_mass_rules = {
        "GHG_ENERGY_EF_IMPOSSIBLE",
        "WASTE_MASS_BALANCE_VIOLATION",
        "WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL",
        "WATER_DISCHARGE_EXCEEDS_WITHDRAWAL",
    }
    ww_mass_rules = {
        "WASTE_MASS_BALANCE_VIOLATION",
        "WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL",
        "WATER_DISCHARGE_EXCEEDS_WITHDRAWAL",
    }
    severe_ratio_rules = {
        "UNIFORM_TURNOVER_DENOMINATOR_MISMATCH",
        "ENERGY_INTENSITY_MISMATCH",
        "WATER_INTENSITY_MISMATCH",
        "WASTE_INTENSITY_MISMATCH",
        "GHG_INTENSITY_MISMATCH",
        "GHG_SCOPE3_INTENSITY_MISMATCH",
    }

    drift_by_sev: Counter[str] = Counter()
    drift_by_tag: Counter[str] = Counter()

    for f in all_f:
        dk = f["doc_key"]
        rc = f["rule_code"]
        det = f["detector_id"]
        if det == "T1-VINTAGE-DRIFT":
            drift_by_sev[f["severity"]] += 1
            drift_by_tag[f["tag"]] += 1
            sig_drift.add(dk)
            rep = f["reported_value"]
            exp = f["expected_value"]
            if rep is not None and exp is not None:
                if exp == 0:
                    sig_drift_20.add(dk)
                    sig_drift_10x.add(dk)
                else:
                    ratio = rep / exp
                    rd = abs(rep - exp) / max(abs(rep), abs(exp), 1e-18)
                    if rd >= 0.20:
                        sig_drift_20.add(dk)
                    if ratio >= 10 or (0 < ratio <= 0.1):
                        sig_drift_10x.add(dk)
            if dk in cy_keys:
                sig_any.add(dk)
                sig_non_ppp.add(dk)
            continue
        if dk not in cy_keys:
            continue
        sig_any.add(dk)
        sig_single_any.add(dk)
        doc_single_rules.setdefault(dk, set()).add(rc)
        if rc not in ppp_rules:
            sig_non_ppp.add(dk)
            sig_single_non_ppp.add(dk)
        if rc in phys_mass_rules:
            sig_phys_mass.add(dk)
        if rc in ww_mass_rules:
            sig_ww_mass.add(dk)
        if rc in severe_ratio_rules:
            sig_severe_ratio.add(dk)
        if det == "T1-DENOM-SCALE":
            sig_denom.add(dk)
            dets = json.loads(f["details_json"])
            if dets.get("root_cause") == "ALT_TURNOVER_DENOMINATOR":
                sig_alt_denom.add(dk)
            else:
                sig_pow10_denom.add(dk)
        elif rc == "GHG_ENERGY_EF_IMPOSSIBLE":
            sig_ef.add(dk)
        elif rc == "WASTE_MASS_BALANCE_VIOLATION":
            sig_waste_mb.add(dk)
        elif rc == "WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL":
            sig_water_cons.add(dk)
        elif rc == "WATER_DISCHARGE_EXCEEDS_WITHDRAWAL":
            sig_water_dis.add(dk)
        elif rc == "PURE_UNIT_SCALE_CONTRADICTION":
            sig_pure_mix.add(dk)
        elif rc == "PPP_FACTOR_OUT_OF_RANGE":
            sig_ppp_out.add(dk)
        elif rc == "PPP_CROSS_TABLE_DISAGREEMENT":
            sig_ppp_cross.add(dk)

    for dk in cy_keys:
        rs = doc_single_rules.get(dk, set())
        if rs and rs.issubset(ppp_rules):
            sig_ppp_only.add(dk)

    # Parse CY turnover & ReportingBoundary from cached .xml.gz
    records: list[dict[str, Any]] = []
    missing_turnover = 0
    for r in cy_rows:
        gz = DEFAULT_CACHE / f"{r['source_doc_id']}.xml.gz"
        if not gz.is_file():
            missing_turnover += 1
            continue
        pf = parse_xbrl_file(gz, doc_key=r["doc_key"])
        t_fact = pf.main_num("Turnover", "CY")
        t_val = t_fact.numeric_value if (t_fact and t_fact.numeric_value is not None and t_fact.numeric_value > 0) else None
        if t_val is None:
            missing_turnover += 1
        boundary = _extract_boundary(pf)
        records.append(
            {
                "doc_key": r["doc_key"],
                "assurance_tier": r["assurance_tier"],
                "turnover": t_val,
                "boundary": boundary,
            }
        )

    valid_t = sorted([x for x in records if x["turnover"] is not None], key=lambda x: x["turnover"])
    n_t = len(valid_t)
    q_size = n_t // 4
    half_idx = n_t // 2

    def _q_label(idx: int) -> str:
        if idx < q_size:
            return "Q1_smallest"
        if idx < 2 * q_size:
            return "Q2_lower_mid"
        if idx < 3 * q_size:
            return "Q3_upper_mid"
        return "Q4_largest"

    quartiles: dict[str, list[dict[str, Any]]] = {}
    halves: dict[str, list[dict[str, Any]]] = {"above_median": [], "below_median": []}
    for i, rec in enumerate(valid_t):
        quartiles.setdefault(_q_label(i), []).append(rec)
        halves["below_median" if i < half_idx else "above_median"].append(rec)

    # Table 6: Turnover quartiles + Half x Assurance (none vs reasonable)
    t6_rows: list[dict[str, Any]] = []
    t6_json_quartiles: list[dict[str, Any]] = []
    for ql in sorted(quartiles.keys()):
        grp = quartiles[ql]
        dks = {x["doc_key"] for x in grp}
        n = len(grp)
        min_cr = min(x["turnover"] for x in grp) / 1e7
        max_cr = max(x["turnover"] for x in grp) / 1e7
        row_out = {
            "stratum_type": "turnover_quartile",
            "stratum": ql,
            "assurance_tier": "all",
            "turnover_range_inr_cr": f"{min_cr:.1f}-{max_cr:.1f}",
        }
        q_obj: dict[str, Any] = {
            "stratum": ql,
            "turnover_range_inr_cr": f"{min_cr:.1f}–{max_cr:.1f}",
            "n": n,
        }
        for col, sset in (
            ("any_signal", sig_any),
            ("non_ppp_any_signal", sig_non_ppp),
            ("denom_scale", sig_denom),
            ("ghg_ef_impossible", sig_ef),
        ):
            c = _metric_cell(len(dks & sset), n)
            row_out[f"{col}_k"] = c["k"]
            row_out[f"{col}_rate"] = "" if c["rate"] is None else c["rate"]
            row_out[f"{col}_ci_low"] = "" if c["ci_low"] is None else c["ci_low"]
            row_out[f"{col}_ci_high"] = "" if c["ci_high"] is None else c["ci_high"]
            q_obj[col] = c
        row_out["n"] = n
        row_out["s6_status"] = "OK_N_GE_200" if n >= 200 else "BELOW_N200_COUNTS_ONLY"
        t6_rows.append(row_out)
        t6_json_quartiles.append(q_obj)

    t6_json_halves: list[dict[str, Any]] = []
    for hl in ("above_median", "below_median"):
        hgrp = halves[hl]
        for tier in ("none", "reasonable"):
            sub = [x for x in hgrp if x["assurance_tier"] == tier]
            dks = {x["doc_key"] for x in sub}
            n = len(sub)
            row_out = {
                "stratum_type": "half_x_assurance",
                "stratum": hl,
                "assurance_tier": tier,
                "turnover_range_inr_cr": "",
                "n": n,
                "s6_status": "OK_N_GE_200" if n >= 200 else "BELOW_N200_COUNTS_ONLY",
            }
            h_obj: dict[str, Any] = {"half": hl, "assurance_tier": tier, "n": n}
            for col, sset in (
                ("any_signal", sig_any),
                ("non_ppp_any_signal", sig_non_ppp),
                ("denom_scale", sig_denom),
                ("ghg_ef_impossible", sig_ef),
            ):
                c = _metric_cell(len(dks & sset), n)
                row_out[f"{col}_k"] = c["k"]
                row_out[f"{col}_rate"] = "" if c["rate"] is None else c["rate"]
                row_out[f"{col}_ci_low"] = "" if c["ci_low"] is None else c["ci_low"]
                row_out[f"{col}_ci_high"] = "" if c["ci_high"] is None else c["ci_high"]
                h_obj[col] = c
            t6_rows.append(row_out)
            t6_json_halves.append(h_obj)

    t6_fields = [
        "stratum_type", "stratum", "assurance_tier", "turnover_range_inr_cr", "n",
        "any_signal_k", "any_signal_rate", "any_signal_ci_low", "any_signal_ci_high",
        "non_ppp_any_signal_k", "non_ppp_any_signal_rate", "non_ppp_any_signal_ci_low", "non_ppp_any_signal_ci_high",
        "denom_scale_k", "denom_scale_rate", "denom_scale_ci_low", "denom_scale_ci_high",
        "ghg_ef_impossible_k", "ghg_ef_impossible_rate", "ghg_ef_impossible_ci_low", "ghg_ef_impossible_ci_high",
        "s6_status",
    ]
    _write_csv(DEFAULT_TABLES / "table6_h1_turnover_stratified.csv", t6_fields, t6_rows)

    # Table 7: Reporting boundary stratification
    b_groups: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        b_groups.setdefault(rec["boundary"], []).append(rec)

    t7_rows: list[dict[str, Any]] = []
    t7_json: list[dict[str, Any]] = []
    for b_name in sorted(b_groups.keys()):
        grp = b_groups[b_name]
        dks = {x["doc_key"] for x in grp}
        n = len(grp)
        row_out: dict[str, Any] = {
            "boundary": b_name,
            "n": n,
            "s6_status": "OK_N_GE_200" if n >= 200 else "BELOW_N200_COUNTS_ONLY",
        }
        b_obj: dict[str, Any] = {"boundary": b_name, "n": n, "s6_status": row_out["s6_status"]}
        for col, sset in (
            ("any_signal", sig_any),
            ("non_ppp_any_signal", sig_non_ppp),
            ("denom_scale", sig_denom),
            ("alt_turnover_denom", sig_alt_denom),
            ("waste_mass_balance", sig_waste_mb),
            ("water_cons_gt_wd", sig_water_cons),
        ):
            c = _metric_cell(len(dks & sset), n)
            row_out[f"{col}_k"] = c["k"]
            row_out[f"{col}_rate"] = "" if c["rate"] is None else c["rate"]
            row_out[f"{col}_ci_low"] = "" if c["ci_low"] is None else c["ci_low"]
            row_out[f"{col}_ci_high"] = "" if c["ci_high"] is None else c["ci_high"]
            b_obj[col] = c
        t7_rows.append(row_out)
        t7_json.append(b_obj)

    t7_fields = [
        "boundary", "n",
        "any_signal_k", "any_signal_rate", "any_signal_ci_low", "any_signal_ci_high",
        "non_ppp_any_signal_k", "non_ppp_any_signal_rate", "non_ppp_any_signal_ci_low", "non_ppp_any_signal_ci_high",
        "denom_scale_k", "denom_scale_rate", "denom_scale_ci_low", "denom_scale_ci_high",
        "alt_turnover_denom_k", "alt_turnover_denom_rate", "alt_turnover_denom_ci_low", "alt_turnover_denom_ci_high",
        "waste_mass_balance_k", "waste_mass_balance_rate", "waste_mass_balance_ci_low", "waste_mass_balance_ci_high",
        "water_cons_gt_wd_k", "water_cons_gt_wd_rate", "water_cons_gt_wd_ci_low", "water_cons_gt_wd_ci_high",
        "s6_status",
    ]
    _write_csv(DEFAULT_TABLES / "table7_boundary_stratified.csv", t7_fields, t7_rows)

    # Append table6 & table7 notes to README.md if not present
    readme_p = DEFAULT_TABLES / "README.md"
    if readme_p.is_file():
        rt = readme_p.read_text(encoding="utf-8")
        if "table6_h1_turnover_stratified.csv" not in rt:
            rt += (
                "- `table6_h1_turnover_stratified.csv` — H1 stratified by CY turnover quartile & half × assurance tier\n"
                "- `table7_boundary_stratified.csv` — `consolidated` vs `standalone` reporting-boundary stratification\n"
            )
            readme_p.write_text(rt, encoding="utf-8")

    # Export strictly aggregate S1/S2/S3/S6-clean JSON for the owner-only web observatory
    tier_counts = metrics.get("assurance_tier_counts", {})
    h1_overall = []
    for tname in sorted(tier_counts.keys()):
        n = int(tier_counts[tname]["filings"])
        k = int(tier_counts[tname]["with_any_signal"])
        cell = _metric_cell(k, n)
        h1_overall.append({"assurance_tier": tname, "comparator": "all_other_tiers", **cell})

    h1_per_rule = []
    tier_by_doc = {x["doc_key"]: x["assurance_tier"] for x in records}
    tier_n = Counter(tier_by_doc.values())
    for label, sset in (
        ("ANY_SIGNAL", sig_any),
        ("NON_PPP_ANY_SIGNAL", sig_non_ppp),
        ("UNIFORM_TURNOVER_DENOMINATOR_MISMATCH", sig_denom),
        ("PPP_FACTOR_OUT_OF_RANGE", sig_ppp_out),
        ("PPP_CROSS_TABLE_DISAGREEMENT", sig_ppp_cross),
        ("GHG_ENERGY_EF_IMPOSSIBLE", sig_ef),
        ("WASTE_MASS_BALANCE_VIOLATION", sig_waste_mb),
        ("WATER_CONSUMPTION_EXCEEDS_WITHDRAWAL", sig_water_cons),
        ("WATER_DISCHARGE_EXCEEDS_WITHDRAWAL", sig_water_dis),
        ("PURE_UNIT_SCALE_CONTRADICTION", sig_pure_mix),
        ("SILENT_RESTATEMENT", sig_drift),
    ):
        row = {"rule": label, "tiers": {}}
        for tname in ("none", "reasonable"):
            k = sum(1 for dk in sset if tier_by_doc.get(dk) == tname)
            row["tiers"][tname] = _metric_cell(k, tier_n[tname])
        h1_per_rule.append(row)

    ep = metrics.get("energy_ppp_buckets", {})
    ep_tot = sum(ep.values())
    ep_in = ep.get("15-30", 0)
    ds_k = metrics["docs_by_detector"]["T1-DENOM-SCALE"]
    ds_n = metrics["ledger"]["cy_screened"]
    p_k, p_n = metrics["pairs_with_drift"], metrics["pairs_checked"]

    # Query PY doc_keys to compute exact matched-pair denominators per CY assurance tier
    conn_py = sqlite3.connect(str(DEFAULT_DB))
    try:
        py_keys_rows = conn_py.execute(
            """
            SELECT doc_key FROM filings
            WHERE fiscal_year_start='2024' AND fiscal_year_end='2025'
              AND state IN ('NO_SIGNAL', 'CANDIDATE')
            """
        ).fetchall()
    finally:
        conn_py.close()
    py_syms = {row[0].split(":")[1].rsplit("_", 2)[0] for row in py_keys_rows}
    pair_tier_n: Counter[str] = Counter()
    for dk in cy_keys:
        sym = dk.split(":")[1].rsplit("_", 2)[0]
        if sym in py_syms:
            pair_tier_n[tier_by_doc.get(dk, "unknown")] += 1

    boundary_by_doc = {x["doc_key"]: x["boundary"] for x in records}
    cy_n = len(cy_keys)
    clean_n = len(cy_keys - sig_single_any)
    alarm_summary: dict[str, Any] = {
        "n_cy": cy_n,
        "n_pairs": p_n,
        "clean": _metric_cell(clean_n, cy_n),
        "ppp_only_quirks": _metric_cell(len(sig_ppp_only), cy_n),
        "hard_physical_mass": {
            **_metric_cell(len(sig_phys_mass), cy_n),
            "sub": {
                "water_waste_mass": len(sig_ww_mass),
                "ghg_energy_physics": len(sig_ef),
            },
        },
        "severe_ratio_denom": {
            **_metric_cell(len(sig_severe_ratio), cy_n),
            "sub": {
                "uniform_denom": len(sig_denom),
                "pow10": len(sig_pow10_denom),
                "alt_denom": len(sig_alt_denom),
            },
        },
        "combined_serious_single": _metric_cell(len(sig_single_non_ppp), cy_n),
        "yoy_drift_any_5pct": _metric_cell(len(sig_drift), p_n),
        "yoy_drift_material_20pct": _metric_cell(len(sig_drift_20), p_n),
        "yoy_drift_extreme_10x": _metric_cell(len(sig_drift_10x), p_n),
        "assurance_serious_compare": [
            {
                "metric": m_key,
                "label": m_lbl,
                "denom_type": m_dtype,
                "rows": [
                    {
                        "assurance_tier": "none",
                        "comparator": "reasonable",
                        **_metric_cell(
                            sum(1 for dk in sset if tier_by_doc.get(dk) == "none"),
                            pair_tier_n["none"] if m_is_pair else tier_n["none"],
                        ),
                    },
                    {
                        "assurance_tier": "reasonable",
                        "comparator": "none",
                        **_metric_cell(
                            sum(1 for dk in sset if tier_by_doc.get(dk) == "reasonable"),
                            pair_tier_n["reasonable"] if m_is_pair else tier_n["reasonable"],
                        ),
                    },
                ],
            }
            for m_key, m_lbl, m_dtype, sset, m_is_pair in (
                ("hard_physical_mass", "Hard Physical / Mass-Balance Violations", "FY25–26 filing", sig_phys_mass, False),
                ("uniform_denom_scale", "Uniform Multi-Table Denominator / Scale Error", "FY25–26 filing", sig_denom, False),
                ("combined_serious_single", "Any Non-PPP Single-Filing Alarm", "FY25–26 filing", sig_single_non_ppp, False),
                ("yoy_drift_extreme_10x", "Extreme YoY Restatement (≥10× / ≤0.1× / from 0)", "Matched FY24–25 pair", sig_drift_10x, True),
            )
        ],
    }

    serious_cases = _build_serious_cases(all_f, tier_by_doc, boundary_by_doc, cy_keys)

    summary_json: dict[str, Any] = {
        "schema_version": "1.1",
        "run_id": RUN_ID,
        "prereg_tag": "prereg-v1",
        "generated_date": "2026-12-24",
        "s9_status": "PENDING",
        "detector_versions": det_versions,
        "alarm_summary": alarm_summary,
        "serious_cases": serious_cases,
        "denominator": {
            "fy25_26_index": 1248,
            "fy25_26_screened": metrics["ledger"]["cy_screened"],
            "fy25_26_no_signal": metrics["ledger"]["cy_no_signal"],
            "fy25_26_with_signals": metrics["ledger"]["cy_with_findings"],
            "fy25_26_not_screened": metrics.get("not_screened_reasons", {}),
            "fy24_25_pairs_checked": p_n,
            "fy24_25_pairs_with_drift": p_k,
            "valid_turnover_n": n_t,
            "missing_turnover_n": missing_turnover,
            "total_findings": metrics["total_findings"],
            "severity_counts": metrics.get("by_severity", {}),
        },
        "h1_overall": h1_overall,
        "h1_per_rule": h1_per_rule,
        "h1_turnover_quartiles": t6_json_quartiles,
        "h1_half_x_assurance": t6_json_halves,
        "boundary_stratified": t7_json,
        "h2_denom_scale": {
            "summary": _metric_cell(ds_k, ds_n),
            "root_causes": [
                {"code": code, "count": cnt}
                for code, cnt in sorted(metrics.get("denom_root_causes", {}).items())
            ],
        },
        "h2_energy_ppp": {
            "total": ep_tot,
            "in_15_30": _metric_cell(ep_in, ep_tot),
            "outside_15_30": _metric_cell(ep_tot - ep_in, ep_tot),
            "buckets": [{"bucket": b, "filings": ep.get(b, 0)} for b in PPP_BUCKET_ORDER],
        },
        "h3_vintage_drift": {
            "pairs": _metric_cell(p_k, p_n),
            "total_shifts": sum(drift_by_sev.values()),
            "by_severity": dict(sorted(drift_by_sev.items())),
            "by_metric": [
                {"tag": t, "count": c}
                for t, c in drift_by_tag.most_common()
            ],
        },
        "by_rule": [
            {"rule": k, "count": v}
            for k, v in sorted(metrics.get("by_rule", {}).items())
        ],
        "comparators": [
            {"source": "sec_edgar_us", "jurisdiction": "US", "status": "ok", "note": "AAPL FY26 $478.8B, MSFT FY26 $331.8B, XOM FY25 $332.2B"},
            {"source": "epa_ghgrp_us", "jurisdiction": "US", "status": "ok", "note": "Facility/year dimension endpoint verified (deduplicated)"},
            {"source": "xbrl_eu_esrs", "jurisdiction": "EU", "status": "pending_egress", "note": "TLS timeout to filings.xbrl.org from orch"},
        ],
    }

    DEFAULT_WEB_JSON.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_WEB_JSON.write_text(json.dumps(summary_json, indent=2, sort_keys=True), encoding="utf-8")

    print(f"wrote {DEFAULT_TABLES / 'table6_h1_turnover_stratified.csv'}")
    print(f"wrote {DEFAULT_TABLES / 'table7_boundary_stratified.csv'}")
    print(f"wrote {DEFAULT_WEB_JSON}")
    print("\n=== TURNOVER QUARTILES ===")
    for q in t6_json_quartiles:
        print(f"  {q['stratum']:<14} INR {q['turnover_range_inr_cr']:<18} Cr  n={q['n']:>3} | any={100*q['any_signal']['rate']:5.1f}% | non_ppp={100*q['non_ppp_any_signal']['rate']:5.1f}% | denom={100*q['denom_scale']['rate']:5.1f}% | ef={100*q['ghg_ef_impossible']['rate']:5.1f}%")
    print("\n=== HALF x ASSURANCE ===")
    for h in t6_json_halves:
        r = h["any_signal"]["rate"]
        rs = f"{100*r:5.1f}% [{100*h['any_signal']['ci_low']:4.1f}-{100*h['any_signal']['ci_high']:4.1f}%]" if r is not None else f"counts only ({h['any_signal']['k']}/{h['n']})"
        dr = h["denom_scale"]["rate"]
        ds = f"{100*dr:5.1f}%" if dr is not None else f"{h['denom_scale']['k']}/{h['n']}"
        print(f"  {h['half']:<14} {h['assurance_tier']:<11} n={h['n']:>3} | any={rs} | denom={ds}")
    print("\n=== REPORTING BOUNDARY ===")
    for b in t7_json:
        if b["any_signal"]["rate"] is not None:
            print(f"  {b['boundary']:<18} n={b['n']:>3} | any={100*b['any_signal']['rate']:5.1f}% | non_ppp={100*b['non_ppp_any_signal']['rate']:5.1f}% | denom={100*b['denom_scale']['rate']:5.1f}% | alt_denom={100*b['alt_turnover_denom']['rate']:5.1f}% | waste_mb={100*b['waste_mass_balance']['rate']:4.1f}%")
        else:
            print(f"  {b['boundary']:<18} n={b['n']:>3} | counts only: any={b['any_signal']['k']}, denom={b['denom_scale']['k']}, alt_denom={b['alt_turnover_denom']['k']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
