#!/usr/bin/env python3
"""Gate G0 Live Multi-Year Pilot Runner for ESG-Screen.

Fetches & screens:
  - 60 real FY2025-26 India NSE SEBI BRSR XBRL filings (stratified/random, seed=42)
  - 25 matched FY2024-25 XBRL filings for the same symbols (for T1-VINTAGE-DRIFT)
  - Smoke checks for sec_edgar_us, epa_ghgrp_us, and xbrl_eu_esrs

Stores exact denominator ledger & findings in $ESGDATA_DIR/esg_screen.sqlite,
exports Parquet summaries, inspects real-world tag variants, and writes a JSON
diagnostics file for report generation.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

_MAIN_DIR = Path(__file__).resolve().parent.parent.parent
_SRC_DIR = _MAIN_DIR / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from capacity import check_capacity, get_free_disk_gb
from detectors import (
    denom_scale,
    energy_arith,
    ghg_physics,
    scale_unit,
    vintage_drift,
    waste_mass,
    water_mass,
)
from schema import ESGFiling, Finding, ParsedFiling
from sources.epa_ghgrp_us import EPAGHGRPAdapter
from sources.nse_brsr_in import NSEBRSRAdapter
from sources.sec_edgar_us import SECEDGARAdapter
from sources.xbrl_eu_esrs import XBRLEUESRSAdapter
from storage import DEFAULT_DB_PATH, DEFAULT_EXPORTS_DIR, ESGDatabase
from xbrl_parser import discover_tag_inventory, parse_xbrl_file

RUN_ID = "pilot_g0_002"
REPORTS_DIR = Path(os.environ.get("ESGDATA_DIR", str(Path.home() / "esgdata"))) / "reports"
SINGLE_DETECTORS = (energy_arith, water_mass, waste_mass, ghg_physics, scale_unit, denom_scale)


def run_pilot(
    *,
    n_cy: int = 60,
    n_matched_py: int = 25,
    seed: int = 42,
) -> dict[str, Any]:
    t0 = time.monotonic()
    cap0 = check_capacity()
    print(f"[pilot] start capacity: disk={cap0['free_disk_gb']} GB, ram={cap0['free_ram_gb']} GB")

    nse = NSEBRSRAdapter()
    print("[pilot] fetching FY2025-26 and FY2024-25 NSE BRSR indexes...")
    idx_cy = [f for f in nse.fetch_index() if f.fiscal_year_start == "2025" and f.fiscal_year_end == "2026"]
    # FY2024-25 filings are submitted during 2025-04-01..2026-03-31 on NSE.
    idx_py = [
        f
        for f in nse.fetch_index(from_date="01-04-2025", to_date="31-03-2026")
        if f.fiscal_year_start == "2024" and f.fiscal_year_end == "2025"
    ]
    py_by_sym: dict[str, ESGFiling] = {f.entity_id: f for f in idx_py}
    print(f"[pilot] index counts: FY25-26={len(idx_cy)}, FY24-25={len(idx_py)}")

    # Select symbols present in both years first for matched pairs, then fill remaining CY sample
    both_syms = sorted(f.entity_id for f in idx_cy if f.entity_id in py_by_sym)
    cy_only_syms = sorted(f.entity_id for f in idx_cy if f.entity_id not in py_by_sym)
    cy_by_sym = {f.entity_id: f for f in idx_cy}

    rng = random.Random(seed)
    matched_syms = sorted(rng.sample(both_syms, min(n_matched_py, len(both_syms))))
    remaining_pool = [s for s in both_syms if s not in set(matched_syms)] + cy_only_syms
    extra_needed = max(0, n_cy - len(matched_syms))
    extra_syms = sorted(rng.sample(remaining_pool, min(extra_needed, len(remaining_pool))))
    selected_cy_syms = sorted(matched_syms + extra_syms)

    print(f"[pilot] selected {len(selected_cy_syms)} FY25-26 symbols ({len(matched_syms)} matched with FY24-25)")

    det_versions = {d.DETECTOR_ID: d.DETECTOR_VERSION for d in (*SINGLE_DETECTORS, vintage_drift)}
    all_findings: list[Finding] = []
    parsed_cy: dict[str, ParsedFiling] = {}
    parsed_py: dict[str, ParsedFiling] = {}
    ledger: Counter[str] = Counter()
    assurance_counts: Counter[str] = Counter()
    not_screened_reasons: Counter[str] = Counter()

    with ESGDatabase(DEFAULT_DB_PATH) as db:
        db.start_run(RUN_ID, f"Gate G0 pilot: {len(selected_cy_syms)} FY25-26 + {len(matched_syms)} FY24-25 NSE BRSR XBRL", det_versions)

        # Download & screen FY25-26 filings
        for i, sym in enumerate(selected_cy_syms, 1):
            filing = cy_by_sym[sym]
            ledger["cy_attempted"] += 1
            try:
                path = nse.download_xbrl_gz(filing)
                pf = parse_xbrl_file(path, doc_key=filing.doc_key, source_url=filing.source_url)
                pf.file_sha256 = filing.file_sha256
                filing.assurance_tier = pf.assurance_tier
                num_facts = sum(1 for fx in pf.facts if fx.numeric_value is not None)
                if num_facts == 0:
                    filing.state = "NOT_SCREENED:no_numeric_facts"
                    filing.not_screened_reason = "no_numeric_facts"
                    not_screened_reasons["no_numeric_facts"] += 1
                    db.upsert_filing(filing)
                    continue
                filing.state = "SCREENED"
                pf_findings: list[Finding] = []
                for det in SINGLE_DETECTORS:
                    pf_findings.extend(det.run(pf))
                filing.state = "CANDIDATE" if pf_findings else "NO_SIGNAL"
                parsed_cy[sym] = pf
                all_findings.extend(pf_findings)
                assurance_counts[pf.assurance_tier] += 1
                ledger["cy_screened"] += 1
                if pf_findings:
                    ledger["cy_with_findings"] += 1
                else:
                    ledger["cy_no_signal"] += 1
                db.upsert_filing(filing)
                if i % 15 == 0 or i == len(selected_cy_syms):
                    print(f"[pilot] FY25-26 progress: {i}/{len(selected_cy_syms)} screened={ledger['cy_screened']} findings={len(all_findings)} disk={get_free_disk_gb():.1f}G")
            except Exception as exc:
                reason = "fetch_blocked" if "403" in str(exc) or "429" in str(exc) else "corrupt_xml"
                filing.state = f"NOT_SCREENED:{reason}"
                filing.not_screened_reason = f"{reason}: {type(exc).__name__}"
                not_screened_reasons[reason] += 1
                db.upsert_filing(filing)
                print(f"[pilot] WARN CY {sym}: {type(exc).__name__}: {exc}")

        # Download & screen matched FY24-25 filings for vintage drift
        pair_findings: list[Finding] = []
        pairs_checked = 0
        pairs_with_drift = 0
        for j, sym in enumerate(matched_syms, 1):
            pf_cur = parsed_cy.get(sym)
            if pf_cur is None:
                continue
            prior_filing = py_by_sym[sym]
            ledger["py_attempted"] += 1
            try:
                path = nse.download_xbrl_gz(prior_filing)
                pf_prior = parse_xbrl_file(path, doc_key=prior_filing.doc_key, source_url=prior_filing.source_url)
                pf_prior.file_sha256 = prior_filing.file_sha256
                prior_filing.assurance_tier = pf_prior.assurance_tier
                prior_filing.state = "SCREENED"
                drift_hits = vintage_drift.run_pair(pf_cur, pf_prior)
                prior_filing.state = "CANDIDATE" if drift_hits else "NO_SIGNAL"
                parsed_py[sym] = pf_prior
                pairs_checked += 1
                if drift_hits:
                    pairs_with_drift += 1
                pair_findings.extend(drift_hits)
                db.upsert_filing(prior_filing)
                if j % 10 == 0 or j == len(matched_syms):
                    print(f"[pilot] FY24-25 matched progress: {j}/{len(matched_syms)} pairs_checked={pairs_checked} drift_hits={len(pair_findings)}")
            except Exception as exc:
                reason = "fetch_blocked" if "403" in str(exc) or "429" in str(exc) else "corrupt_xml"
                prior_filing.state = f"NOT_SCREENED:{reason}"
                prior_filing.not_screened_reason = f"{reason}: {type(exc).__name__}"
                not_screened_reasons[reason] += 1
                db.upsert_filing(prior_filing)
                print(f"[pilot] WARN PY {sym}: {type(exc).__name__}: {exc}")

        all_findings.extend(pair_findings)
        db.insert_findings(RUN_ID, all_findings)

        # Comparator adapter smoke checks
        print("[pilot] running comparator smoke tests (SEC EDGAR, EPA GHGRP, EU ESRS)...")
        sec_smoke = SECEDGARAdapter().smoke_test(limit=3)
        epa_smoke = EPAGHGRPAdapter().smoke_test(limit=5)
        eu_smoke = XBRLEUESRSAdapter().smoke_test(limit=3)

        # Summaries
        by_detector = Counter(f.detector_id for f in all_findings)
        by_rule = Counter((f.detector_id, f.rule_code) for f in all_findings)
        by_severity = Counter(f.severity for f in all_findings)
        docs_by_detector: dict[str, int] = {}
        for det_id in det_versions:
            docs_by_detector[det_id] = len({f.doc_key for f in all_findings if f.detector_id == det_id})

        # Assurance-tier raw counts (NO rates below S6 n>=200!)
        tier_docs: Counter[str] = Counter()
        tier_flagged: Counter[str] = Counter()
        flagged_keys = {f.doc_key for f in all_findings}
        for sym, pf in parsed_cy.items():
            tier_docs[pf.assurance_tier] += 1
            if pf.doc_key in flagged_keys:
                tier_flagged[pf.assurance_tier] += 1

        tag_inv = discover_tag_inventory(
            list(parsed_cy.values()),
            ("TotalEnergy", "WaterWithdrawal", "TotalVolumeOfWater", "TotalWater", "TotalWaste", "Scope1", "Scope2", "Scope3", "Turnover"),
        )

        # Sample findings per rule for manual raw-XML triage (private diagnostics only)
        samples_by_rule: dict[str, list[dict[str, Any]]] = {}
        for f in all_findings:
            k = f"{f.detector_id}:{f.rule_code}"
            lst = samples_by_rule.setdefault(k, [])
            if len(lst) < 4:
                lst.append(f.to_dict())

        metrics: dict[str, Any] = {
            "run_id": RUN_ID,
            "seed": seed,
            "elapsed_sec": round(time.monotonic() - t0, 2),
            "disk_free_gb_end": round(get_free_disk_gb(), 2),
            "index_counts": {"fy25_26": len(idx_cy), "fy24_25": len(idx_py), "matched_symbols_available": len(both_syms)},
            "ledger": dict(ledger),
            "pairs_checked": pairs_checked,
            "pairs_with_drift": pairs_with_drift,
            "not_screened_reasons": dict(not_screened_reasons),
            "total_findings": len(all_findings),
            "by_detector": dict(by_detector),
            "docs_by_detector": docs_by_detector,
            "by_rule": {f"{d}:{r}": c for (d, r), c in sorted(by_rule.items())},
            "by_severity": dict(by_severity),
            "assurance_tier_counts": {
                t: {"filings": tier_docs[t], "with_any_signal": tier_flagged[t]}
                for t in sorted(tier_docs)
            },
            "comparators": {
                "sec_edgar_us": sec_smoke,
                "epa_ghgrp_us": epa_smoke,
                "xbrl_eu_esrs": eu_smoke,
            },
            "tag_inventory_top": dict(list(tag_inv.items())[:40]),
            "samples_by_rule": samples_by_rule,
        }
        db.finish_run(RUN_ID, metrics)
        exports = db.export_parquet(RUN_ID, DEFAULT_EXPORTS_DIR)
        metrics["exports"] = {k: str(v) for k, v in exports.items()}

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    diag_path = REPORTS_DIR / f"{RUN_ID}_diagnostics.json"
    diag_path.write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8")
    print(f"[pilot] DONE in {metrics['elapsed_sec']}s | diagnostics -> {diag_path}")
    return metrics


if __name__ == "__main__":
    res = run_pilot(n_cy=60, n_matched_py=25, seed=42)
    print("\n=== SUMMARY ===")
    print("Ledger:", res["ledger"], "| pairs_checked:", res["pairs_checked"], "drift_pairs:", res["pairs_with_drift"])
    print("Total findings:", res["total_findings"], "| by_severity:", res["by_severity"])
    print("By detector (hits / unique filings):")
    for d, c in sorted(res["by_detector"].items()):
        print(f"  {d:<18} {c:>4} hits / {res['docs_by_detector'].get(d, 0):>3} filings")
    print("By rule:")
    for r, c in sorted(res["by_rule"].items()):
        print(f"  {r:<52} {c:>4}")
    print("Assurance tiers (counts only, S6 n>=200):")
    for t, v in sorted(res["assurance_tier_counts"].items()):
        print(f"  {t:<12} filings={v['filings']} with_signal={v['with_any_signal']}")
    print("Comparators:", {k: v.get("status", "ok") for k, v in res["comparators"].items()})
