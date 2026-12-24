#!/usr/bin/env python3
"""Resumable Gate G2 scale runner & zero-download G1 re-measurement pipeline.

Usage:
  python3 src/pipeline/scale_run.py --cached-only --run-id g1_cached_001
  python3 src/pipeline/scale_run.py --full-nse --run-id g2_full_001 [--limit 500]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

_MAIN_DIR = Path(__file__).resolve().parent.parent.parent
_SRC_DIR = _MAIN_DIR / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from capacity import MIN_FREE_DISK_GB, check_capacity, get_free_disk_gb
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
from sources.nse_brsr_in import DEFAULT_CACHE_DIR, NSEBRSRAdapter
from storage import DEFAULT_DB_PATH, DEFAULT_EXPORTS_DIR, ESGDatabase
from xbrl_parser import parse_xbrl_file

REPORTS_DIR = Path(os.environ.get("ESGDATA_DIR", str(Path.home() / "esgdata"))) / "reports"
SINGLE_DETECTORS = (
    energy_arith,
    water_mass,
    waste_mass,
    ghg_physics,
    scale_unit,
    denom_scale,
)


def _cached_file_to_filing(path: Path, fy_start: str, fy_end: str) -> ESGFiling:
    stem = path.name.replace(".xml.gz", "")
    symbol = stem.split("_")[0].upper()
    source_doc_id = stem
    return ESGFiling(
        doc_key=f"IN_NSE_BRSR:{source_doc_id}",
        jurisdiction="IN_NSE_BRSR",
        source_name="nse_brsr_in",
        source_doc_id=source_doc_id,
        entity_id=symbol,
        entity_name=symbol,
        country="IN",
        fiscal_year_start=fy_start,
        fiscal_year_end=fy_end,
        file_format="xbrl_xml",
    )


def _energy_ppp_bucket(ratio: float) -> str:
    if ratio < 0.1:
        return "<0.1"
    if ratio < 10.0:
        return "0.1-10"
    if ratio < 15.0:
        return "10-15"
    if ratio < 30.0:
        return "15-30"
    if ratio < 40.0:
        return "30-40"
    if ratio < 100.0:
        return "40-100"
    if ratio < 1e4:
        return "100-1e4"
    return ">=1e4"


def run_scale(
    *,
    run_id: str,
    cached_only: bool = True,
    limit: int | None = None,
    cache_dir: Path = DEFAULT_CACHE_DIR,
) -> dict[str, Any]:
    t0 = time.monotonic()
    det_versions = {d.DETECTOR_ID: d.DETECTOR_VERSION for d in (*SINGLE_DETECTORS, vintage_drift)}
    nse = NSEBRSRAdapter(cache_dir=cache_dir)

    disk_paused = False
    cy_items: list[tuple[ESGFiling, Path | None]] = []
    py_by_sym: dict[str, tuple[ESGFiling, Path | None]] = {}

    if cached_only:
        cy_paths = sorted(cache_dir.glob("*_2025_2026.xml.gz"))
        py_paths = sorted(cache_dir.glob("*_2024_2025.xml.gz"))
        if limit is not None:
            cy_paths = cy_paths[:limit]
        for p in cy_paths:
            cy_items.append((_cached_file_to_filing(p, "2025", "2026"), p))
        for p in py_paths:
            f = _cached_file_to_filing(p, "2024", "2025")
            py_by_sym[f.entity_id] = (f, p)
        print(f"[scale_run] --cached-only mode: FY25-26={len(cy_items)}, FY24-25={len(py_by_sym)}, disk={get_free_disk_gb():.1f}G")
    else:
        # Full resumable harvest gated strictly on MIN_FREE_DISK_GB
        if get_free_disk_gb() < MIN_FREE_DISK_GB:
            print(
                f"[scale_run] PAUSED before download: disk free={get_free_disk_gb():.2f} GB < "
                f"MIN_FREE_DISK_GB={MIN_FREE_DISK_GB:.1f} GB. No downloads attempted."
            )
            return {"run_id": run_id, "status": "paused_disk_floor", "free_disk_gb": round(get_free_disk_gb(), 2)}

        idx_cy = [f for f in nse.fetch_index() if f.fiscal_year_start == "2025" and f.fiscal_year_end == "2026"]
        idx_py = [
            f
            for f in nse.fetch_index(from_date="01-04-2025", to_date="31-03-2026")
            if f.fiscal_year_start == "2024" and f.fiscal_year_end == "2025"
        ]
        if limit is not None:
            idx_cy = idx_cy[:limit]
        cy_items = [(f, None) for f in idx_cy]
        py_by_sym = {f.entity_id: (f, None) for f in idx_py}
        print(f"[scale_run] --full-nse mode: target FY25-26={len(cy_items)}, FY24-25 index={len(py_by_sym)}")

    ledger: Counter[str] = Counter()
    not_screened: Counter[str] = Counter()
    assurance_total: Counter[str] = Counter()
    assurance_flagged: Counter[str] = Counter()
    ppp_buckets: Counter[str] = Counter()
    root_causes: Counter[str] = Counter()
    all_findings: list[Finding] = []
    parsed_cy: dict[str, ParsedFiling] = {}

    with ESGDatabase(DEFAULT_DB_PATH) as db:
        db.start_run(run_id, f"scale_run ({'cached-only' if cached_only else 'full-nse'})", det_versions)

        # Preserve prior source_url metadata from DB if running --cached-only
        existing_urls = {
            r["doc_key"]: r["source_url"]
            for r in db.conn.execute("SELECT doc_key, source_url FROM filings").fetchall()
            if r["source_url"]
        }

        for i, (filing, cached_path) in enumerate(cy_items, 1):
            ledger["cy_attempted"] += 1
            if not filing.source_url and filing.doc_key in existing_urls:
                filing.source_url = existing_urls[filing.doc_key]
            try:
                if cached_path is not None:
                    path = cached_path
                else:
                    if get_free_disk_gb() < MIN_FREE_DISK_GB:
                        disk_paused = True
                        print(f"[scale_run] PAUSED at CY {i}/{len(cy_items)}: disk={get_free_disk_gb():.2f} GB < {MIN_FREE_DISK_GB:.1f} GB")
                        break
                    check_capacity()
                    path = nse.download_xbrl_gz(filing)

                pf = parse_xbrl_file(path, doc_key=filing.doc_key, source_url=filing.source_url)
                filing.file_sha256 = pf.file_sha256
                filing.file_bytes = pf.file_bytes
                filing.assurance_tier = pf.assurance_tier
                if filing.entity_name == filing.entity_id and pf.entity_meta.get("NameOfTheCompany"):
                    filing.entity_name = pf.entity_meta["NameOfTheCompany"]

                num_facts = sum(1 for fx in pf.facts if fx.numeric_value is not None)
                if num_facts == 0:
                    filing.state = "NOT_SCREENED:no_numeric_facts"
                    filing.not_screened_reason = "no_numeric_facts"
                    not_screened["no_numeric_facts"] += 1
                    db.upsert_filing(filing)
                    continue

                pf_findings: list[Finding] = []
                for det in SINGLE_DETECTORS:
                    pf_findings.extend(det.run(pf))

                # Energy PPP/INR ratio bucket
                fi = pf.main_num("EnergyIntensityPerRupeeOfTurnover", "CY")
                fp = pf.main_num("EnergyIntensityPerRupeeOfTurnoverAdjustingForPurchasingPowerParity", "CY")
                if fi and fp and (fi.numeric_value or 0.0) > 0 and (fp.numeric_value or 0.0) > 0:
                    ppp_buckets[_energy_ppp_bucket((fp.numeric_value or 0.0) / (fi.numeric_value or 1.0))] += 1

                for fh in pf_findings:
                    if fh.detector_id == "T1-DENOM-SCALE":
                        root_causes[str(fh.details.get("root_cause", "UNKNOWN"))] += 1

                filing.state = "CANDIDATE" if pf_findings else "NO_SIGNAL"
                parsed_cy[filing.entity_id] = pf
                all_findings.extend(pf_findings)
                ledger["cy_screened"] += 1
                if pf_findings:
                    ledger["cy_with_findings"] += 1
                else:
                    ledger["cy_no_signal"] += 1
                db.upsert_filing(filing)
            except Exception as exc:
                reason = "fetch_blocked" if ("403" in str(exc) or "429" in str(exc) or "404" in str(exc)) else "corrupt_xml"
                filing.state = f"NOT_SCREENED:{reason}"
                filing.not_screened_reason = f"{reason}: {type(exc).__name__}"
                not_screened[reason] += 1
                db.upsert_filing(filing)

            if i % 50 == 0 or i == len(cy_items):
                print(f"[scale_run] CY progress: {i}/{len(cy_items)} screened={ledger['cy_screened']} findings={len(all_findings)}")

        # Matched FY24-25 pairs for vintage drift
        pairs_checked = 0
        pairs_with_drift = 0
        pair_findings: list[Finding] = []
        matched_syms = sorted(s for s in parsed_cy if s in py_by_sym)
        for j, sym in enumerate(matched_syms, 1):
            prior_filing, cached_py = py_by_sym[sym]
            if not prior_filing.source_url and prior_filing.doc_key in existing_urls:
                prior_filing.source_url = existing_urls[prior_filing.doc_key]
            ledger["py_attempted"] += 1
            try:
                if cached_py is not None:
                    p_path = cached_py
                else:
                    if get_free_disk_gb() < MIN_FREE_DISK_GB:
                        disk_paused = True
                        print(f"[scale_run] PAUSED at PY {j}/{len(matched_syms)}: disk={get_free_disk_gb():.2f} GB")
                        break
                    check_capacity()
                    p_path = nse.download_xbrl_gz(prior_filing)

                pf_prior = parse_xbrl_file(p_path, doc_key=prior_filing.doc_key, source_url=prior_filing.source_url)
                prior_filing.file_sha256 = pf_prior.file_sha256
                prior_filing.file_bytes = pf_prior.file_bytes
                prior_filing.assurance_tier = pf_prior.assurance_tier
                drift = vintage_drift.run_pair(parsed_cy[sym], pf_prior)
                prior_filing.state = "CANDIDATE" if drift else "NO_SIGNAL"
                pairs_checked += 1
                if drift:
                    pairs_with_drift += 1
                pair_findings.extend(drift)
                db.upsert_filing(prior_filing)
            except Exception as exc:
                reason = "fetch_blocked" if ("403" in str(exc) or "429" in str(exc) or "404" in str(exc)) else "corrupt_xml"
                prior_filing.state = f"NOT_SCREENED:{reason}"
                prior_filing.not_screened_reason = f"{reason}: {type(exc).__name__}"
                not_screened[reason] += 1
                db.upsert_filing(prior_filing)

        all_findings.extend(pair_findings)
        db.insert_findings(run_id, all_findings)

        flagged_keys = {f.doc_key for f in all_findings}
        for pf in parsed_cy.values():
            assurance_total[pf.assurance_tier] += 1
            if pf.doc_key in flagged_keys:
                assurance_flagged[pf.assurance_tier] += 1

        by_detector = Counter(f.detector_id for f in all_findings)
        by_rule = Counter((f.detector_id, f.rule_code) for f in all_findings)
        by_severity = Counter(f.severity for f in all_findings)
        docs_by_detector = {
            det_id: len({f.doc_key for f in all_findings if f.detector_id == det_id})
            for det_id in det_versions
        }

        metrics: dict[str, Any] = {
            "run_id": run_id,
            "mode": "cached_only" if cached_only else "full_nse",
            "status": "paused_disk_floor" if disk_paused else "complete",
            "elapsed_sec": round(time.monotonic() - t0, 2),
            "disk_free_gb_end": round(get_free_disk_gb(), 2),
            "detector_versions": det_versions,
            "ledger": dict(ledger),
            "pairs_checked": pairs_checked,
            "pairs_with_drift": pairs_with_drift,
            "not_screened_reasons": dict(not_screened),
            "total_findings": len(all_findings),
            "by_detector": dict(by_detector),
            "docs_by_detector": docs_by_detector,
            "by_rule": {f"{d}:{r}": c for (d, r), c in sorted(by_rule.items())},
            "by_severity": dict(by_severity),
            "denom_root_causes": dict(sorted(root_causes.items())),
            "energy_ppp_buckets": dict(ppp_buckets),
            "assurance_tier_counts": {
                t: {"filings": assurance_total[t], "with_any_signal": assurance_flagged[t]}
                for t in sorted(assurance_total)
            },
        }
        db.finish_run(run_id, metrics)
        exports = db.export_parquet(run_id, DEFAULT_EXPORTS_DIR)
        metrics["exports"] = {k: str(v) for k, v in exports.items()}

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    diag_path = REPORTS_DIR / f"{run_id}_diagnostics.json"
    diag_path.write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8")
    print(f"[scale_run] DONE in {metrics['elapsed_sec']}s -> {diag_path}")
    return metrics


def main() -> int:
    ap = argparse.ArgumentParser(description="ESG-Screen resumable Gate G2 scale runner.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--cached-only", action="store_true", help="Zero-download screen of cached .xml.gz files.")
    mode.add_argument("--full-nse", action="store_true", help="Resumable full NSE harvest (enforces 50 GB floor).")
    ap.add_argument("--run-id", required=True, help="SQLite run identifier")
    ap.add_argument("--limit", type=int, default=None, help="Optional cap on FY25-26 filings")
    args = ap.parse_args()

    res = run_scale(run_id=args.run_id, cached_only=args.cached_only, limit=args.limit)
    print(json.dumps({k: v for k, v in res.items() if k != "exports"}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
