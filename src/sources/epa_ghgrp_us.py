"""Comparator adapter: US EPA GHGRP Envirofacts API."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from capacity import PoliteRateLimiter, check_capacity
from schema import ESGFiling
from sources.base import SourceAdapter

FACILITY_URL = "https://data.epa.gov/efservice/PUB_DIM_FACILITY/ROWS/0:{end}/JSON"
DEFAULT_CACHE_DIR = Path(os.environ.get("ESGDATA_DIR", str(Path.home() / "esgdata"))) / "cache" / "epa_ghgrp_us"


class EPAGHGRPAdapter(SourceAdapter):
    jurisdiction = "US_EPA_GHGRP"
    source_name = "epa_ghgrp_us"

    def __init__(self, cache_dir: Path | str = DEFAULT_CACHE_DIR) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.limiter = PoliteRateLimiter(min_interval_sec=0.5, jitter_sec=0.1)

    def fetch_sample_facilities(self, limit: int = 5, *, use_cache: bool = True) -> list[dict[str, Any]]:
        cache_path = self.cache_dir / f"facilities_0_{limit}.json"
        if use_cache and cache_path.is_file():
            return json.loads(cache_path.read_text(encoding="utf-8"))
        check_capacity()
        url = FACILITY_URL.format(end=max(1, limit - 1))
        resp = self.limiter.get(url, timeout=25)
        rows = resp.json()
        cache_path.write_text(json.dumps(rows), encoding="utf-8")
        return rows

    def fetch_index(self, limit: int = 5, **_: Any) -> list[ESGFiling]:
        rows = self.fetch_sample_facilities(limit=limit)
        out: list[ESGFiling] = []
        for r in rows:
            fid = str(r.get("facility_id"))
            out.append(
                ESGFiling(
                    doc_key=f"{self.jurisdiction}:{fid}",
                    jurisdiction=self.jurisdiction,
                    source_name=self.source_name,
                    source_doc_id=fid,
                    entity_id=fid,
                    entity_name=str(r.get("facility_name") or fid),
                    country="US",
                    source_url=FACILITY_URL.format(end=max(1, limit - 1)),
                    file_format="json",
                    metadata={"state": r.get("state"), "naics_code": r.get("naics_code"), "year": r.get("year")},
                )
            )
        return out

    def smoke_test(self, limit: int = 5) -> dict[str, Any]:
        try:
            rows = self.fetch_sample_facilities(limit=limit)
            seen: set[tuple[Any, Any]] = set()
            unique_sample = []
            for r in rows:
                key = (r.get("facility_id"), r.get("year"))
                if key in seen:
                    continue
                seen.add(key)
                unique_sample.append(
                    {
                        "facility_id": r.get("facility_id"),
                        "year": r.get("year"),
                        "name": r.get("facility_name"),
                        "state": r.get("state"),
                        "naics": r.get("naics_code"),
                    }
                )
                if len(unique_sample) >= limit:
                    break
            return {
                "source": self.source_name,
                "status": "ok",
                "facility_count": len(unique_sample),
                "raw_row_count": len(rows),
                "sample": unique_sample,
            }
        except Exception as exc:
            return {"source": self.source_name, "status": "error", "error": str(exc)}
