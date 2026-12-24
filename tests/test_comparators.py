from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sources.epa_ghgrp_us import EPAGHGRPAdapter
from sources.sec_edgar_us import SECEDGARAdapter


def test_sec_edgar_picks_latest_end_across_aliases(tmp_path: Path) -> None:
    adapter = SECEDGARAdapter(cache_dir=tmp_path)
    sample = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {"form": "10-K", "fp": "FY", "end": "2018-09-29", "filed": "2018-11-05", "val": 265_000, "fy": 2018}
                        ]
                    }
                },
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {
                        "USD": [
                            {"form": "10-K", "fp": "FY", "end": "2025-09-27", "filed": "2025-11-01", "val": 416_000, "fy": 2025},
                            {"form": "10-K", "fp": "FY", "end": "2025-09-27", "filed": "2025-11-10", "val": 416_100, "fy": 2025},
                        ]
                    }
                },
            }
        }
    }
    rev = adapter.extract_latest_revenue(sample)
    assert rev == {
        "tag": "RevenueFromContractWithCustomerExcludingAssessedTax",
        "end": "2025-09-27",
        "val_usd": 416_100,
        "fy": 2025,
    }


def test_epa_ghgrp_smoke_deduplicates_facility_year(tmp_path: Path) -> None:
    adapter = EPAGHGRPAdapter(cache_dir=tmp_path)
    cache_file = tmp_path / "facilities_0_5.json"
    cache_file.write_text(
        json.dumps(
            [
                {"facility_id": 1001, "year": 2023, "facility_name": "Plant A", "state": "WA", "naics_code": "221112"},
                {"facility_id": 1001, "year": 2023, "facility_name": "Plant A", "state": "WA", "naics_code": "221112"},
                {"facility_id": 1001, "year": 2022, "facility_name": "Plant A", "state": "WA", "naics_code": "221112"},
            ]
        )
    )
    res = adapter.smoke_test(limit=5)
    assert res["status"] == "ok"
    assert res["raw_row_count"] == 3
    assert res["facility_count"] == 2
