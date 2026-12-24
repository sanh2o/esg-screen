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
            "SELECT doc_key, detector_id, rule_code, severity, tag, details_json FROM findings WHERE run_id = ?",
            (RUN_ID,),
        ).fetchall()
    finally:
        conn.close()

    cy_keys = {r["doc_key"] for r in cy_rows}
    sig_any: set[str] = set()
    sig_non_ppp: set[str] = set()
    sig_denom: set[str] = set()
    sig_alt_denom: set[str] = set()
    sig_ef: set[str] = set()
    sig_waste_mb: set[str] = set()
    sig_water_cons: set[str] = set()
    sig_water_dis: set[str] = set()
    sig_pure_mix: set[str] = set()
    sig_drift: set[str] = set()
    sig_ppp_out: set[str] = set()
    sig_ppp_cross: set[str] = set()

    drift_by_sev: Counter[str] = Counter()
    drift_by_tag: Counter[str] = Counter()

    for f in all_f:
        dk = f["doc_key"]
        rc = f["rule_code"]
        det = f["detector_id"]
        if det == "T1-VINTAGE-DRIFT":
            drift_by_sev[f["severity"]] += 1
            drift_by_tag[f["tag"]] += 1
        if dk not in cy_keys:
            continue
        sig_any.add(dk)
        if rc not in {"PPP_FACTOR_OUT_OF_RANGE", "PPP_CROSS_TABLE_DISAGREEMENT"}:
            sig_non_ppp.add(dk)
        if det == "T1-DENOM-SCALE":
            sig_denom.add(dk)
            dets = json.loads(f["details_json"])
            if dets.get("root_cause") == "ALT_TURNOVER_DENOMINATOR":
                sig_alt_denom.add(dk)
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
        elif rc == "SILENT_RESTATEMENT":
            sig_drift.add(dk)
        elif rc == "PPP_FACTOR_OUT_OF_RANGE":
            sig_ppp_out.add(dk)
        elif rc == "PPP_CROSS_TABLE_DISAGREEMENT":
            sig_ppp_cross.add(dk)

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

    summary_json: dict[str, Any] = {
        "schema_version": "1.0",
        "run_id": RUN_ID,
        "prereg_tag": "prereg-v1",
        "generated_date": "2026-12-24",
        "s9_status": "PENDING",
        "detector_versions": det_versions,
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
