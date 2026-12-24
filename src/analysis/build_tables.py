#!/usr/bin/env python3
"""Push-button reproducible S1/S2/S6-clean CSV table builder for ESG-Screen."""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sqlite3
from pathlib import Path
from typing import Any

_DATA_ROOT = Path(os.environ.get("ESGDATA_DIR", str(Path.home() / "esgdata")))
DEFAULT_DB = _DATA_ROOT / "esg_screen.sqlite"
DEFAULT_OUT = _DATA_ROOT / "reports" / "tables"

PPP_BUCKET_ORDER = ("<0.1", "0.1-10", "10-15", "15-30", "30-40", "40-100", "100-1e4", ">=1e4")


def wilson_ci(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def build_tables(run_id: str, db_path: Path = DEFAULT_DB, out_dir: Path = DEFAULT_OUT) -> list[Path]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT metrics_json, detector_versions_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise SystemExit(f"run_id {run_id!r} not found in {db_path}")
        metrics = json.loads(row["metrics_json"])
        det_versions = json.loads(row["detector_versions_json"])

        # Unique filings per (detector, rule)
        rule_docs = {
            f"{r['detector_id']}:{r['rule_code']}": r["docs"]
            for r in conn.execute(
                "SELECT detector_id, rule_code, COUNT(DISTINCT doc_key) AS docs FROM findings WHERE run_id = ? GROUP BY detector_id, rule_code",
                (run_id,),
            ).fetchall()
        }
    finally:
        conn.close()

    written: list[Path] = []

    # Table 1: Denominator ledger
    ledger = metrics.get("ledger", {})
    t1_rows = [
        {"stage": "fy25_26_attempted", "count": ledger.get("cy_attempted", 0)},
        {"stage": "fy25_26_screened", "count": ledger.get("cy_screened", 0)},
        {"stage": "fy25_26_no_signal", "count": ledger.get("cy_no_signal", 0)},
        {"stage": "fy25_26_with_findings", "count": ledger.get("cy_with_findings", 0)},
        {"stage": "fy24_25_pairs_attempted", "count": ledger.get("py_attempted", 0)},
        {"stage": "fy24_25_pairs_checked", "count": metrics.get("pairs_checked", 0)},
        {"stage": "fy24_25_pairs_with_drift_gt_5pct", "count": metrics.get("pairs_with_drift", 0)},
        {"stage": "total_findings", "count": metrics.get("total_findings", 0)},
    ]
    p1 = out_dir / "table1_denominator.csv"
    _write_csv(p1, ["stage", "count"], t1_rows)
    written.append(p1)

    # Table 2: Detectors and rules
    t2_rows = []
    for key, cnt in sorted(metrics.get("by_rule", {}).items()):
        det_id, rule_code = key.split(":", 1)
        t2_rows.append(
            {
                "detector_id": det_id,
                "detector_version": det_versions.get(det_id, ""),
                "rule_code": rule_code,
                "findings": cnt,
                "unique_filings": rule_docs.get(key, 0),
            }
        )
    p2 = out_dir / "table2_detectors_and_rules.csv"
    _write_csv(p2, ["detector_id", "detector_version", "rule_code", "findings", "unique_filings"], t2_rows)
    written.append(p2)

    # Table 3: Uniform turnover-denominator root causes
    t3_rows = [
        {"root_cause": rc, "context_findings": cnt}
        for rc, cnt in sorted(metrics.get("denom_root_causes", {}).items())
    ]
    p3 = out_dir / "table3_denom_root_causes.csv"
    _write_csv(p3, ["root_cause", "context_findings"], t3_rows)
    written.append(p3)

    # Table 4: Energy PPP/INR ratio buckets
    buckets = metrics.get("energy_ppp_buckets", {})
    t4_rows = [{"ppp_inr_ratio_bucket": b, "filings": buckets.get(b, 0)} for b in PPP_BUCKET_ORDER]
    p4 = out_dir / "table4_energy_ppp_buckets.csv"
    _write_csv(p4, ["ppp_inr_ratio_bucket", "filings"], t4_rows)
    written.append(p4)

    # Table 5: Assurance tiers (S6-enforced: alphabetical sort, rates & Wilson 95% CIs ONLY if n >= 200)
    tiers = metrics.get("assurance_tier_counts", {})
    t5_rows = []
    for tier_name in sorted(tiers.keys()):
        n = int(tiers[tier_name].get("filings", 0))
        k = int(tiers[tier_name].get("with_any_signal", 0))
        if n >= 200:
            lo, hi = wilson_ci(k, n)
            t5_rows.append(
                {
                    "assurance_tier": tier_name,
                    "n": n,
                    "with_any_signal": k,
                    "flagged_rate": round(k / n, 4),
                    "ci_low": round(lo, 4),
                    "ci_high": round(hi, 4),
                    "comparator": "all_other_tiers",
                    "s6_status": "OK_N_GE_200",
                }
            )
        else:
            t5_rows.append(
                {
                    "assurance_tier": tier_name,
                    "n": n,
                    "with_any_signal": k,
                    "flagged_rate": "",
                    "ci_low": "",
                    "ci_high": "",
                    "comparator": "all_other_tiers",
                    "s6_status": "BELOW_N200_COUNTS_ONLY",
                }
            )
    p5 = out_dir / "table5_assurance_tiers.csv"
    _write_csv(
        p5,
        ["assurance_tier", "n", "with_any_signal", "flagged_rate", "ci_low", "ci_high", "comparator", "s6_status"],
        t5_rows,
    )
    written.append(p5)

    # README
    readme = out_dir / "README.md"
    readme.write_text(
        "\n".join(
            [
                f"# Reproducible Tables — `{run_id}`",
                "",
                "Generated deterministically by `src/analysis/build_tables.py` from `esg_screen.sqlite`.",
                "All tables enforce S1 (no company/auditor rankings), S2 (neutral evidence language), and S6 (`n >= 200` before computing rates or Wilson 95% CIs).",
                "",
                "- `table1_denominator.csv` — exact screening denominator ledger",
                "- `table2_detectors_and_rules.csv` — finding and unique-filing counts per detector rule",
                "- `table3_denom_root_causes.csv` — `T1-DENOM-SCALE` root-cause classification counts",
                "- `table4_energy_ppp_buckets.csv` — FY2025–26 Energy PPP/INR ratio distribution",
                "- `table5_assurance_tiers.csv` — alphabetically sorted assurance tiers (`BELOW_N200_COUNTS_ONLY` until G2)",
                "",
            ]
        ),
        encoding="utf-8",
    )
    written.append(readme)
    return written


def main() -> int:
    ap = argparse.ArgumentParser(description="Build S1/S2/S6-clean CSV tables from ESG-Screen SQLite DB.")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    args = ap.parse_args()
    paths = build_tables(args.run_id, Path(args.db), Path(args.out_dir))
    for p in paths:
        print("wrote", p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
