"""Comparator adapter: US SEC EDGAR XBRL companyfacts API."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from capacity import PoliteRateLimiter, check_capacity
from schema import ESGFiling
from sources.base import SourceAdapter

COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
DEFAULT_CACHE_DIR = Path(os.environ.get("ESGDATA_DIR", str(Path.home() / "esgdata"))) / "cache" / "sec_edgar_us"

SMOKE_CIKS = (
    (320193, "AAPL", "Apple Inc."),
    (789019, "MSFT", "Microsoft Corporation"),
    (34088, "XOM", "Exxon Mobil Corporation"),
)


class SECEDGARAdapter(SourceAdapter):
    jurisdiction = "US_SEC_EDGAR"
    source_name = "sec_edgar_us"

    def __init__(self, cache_dir: Path | str = DEFAULT_CACHE_DIR) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.limiter = PoliteRateLimiter(
            min_interval_sec=0.5,
            jitter_sec=0.1,
            user_agent="ESGScreenResearch sanh2o@proton.me",
        )

    def fetch_company_facts(self, cik: int, *, use_cache: bool = True) -> dict[str, Any]:
        cache_path = self.cache_dir / f"CIK{cik:010d}.json"
        if use_cache and cache_path.is_file():
            return json.loads(cache_path.read_text(encoding="utf-8"))
        check_capacity()
        url = COMPANYFACTS_URL.format(cik=cik)
        resp = self.limiter.get(url, timeout=25)
        data = resp.json()
        cache_path.write_text(json.dumps(data), encoding="utf-8")
        return data

    def extract_latest_revenue(self, data: dict[str, Any]) -> dict[str, Any] | None:
        gaap = data.get("facts", {}).get("us-gaap", {})
        candidates: list[dict[str, Any]] = []
        for tag in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"):
            units = gaap.get(tag, {}).get("units", {}).get("USD", [])
            for u in units:
                if u.get("form") == "10-K" and u.get("fp") == "FY" and u.get("end"):
                    candidates.append(
                        {
                            "tag": tag,
                            "end": str(u.get("end")),
                            "filed": str(u.get("filed") or ""),
                            "val_usd": u.get("val"),
                            "fy": u.get("fy"),
                        }
                    )
        if not candidates:
            return None
        latest = max(candidates, key=lambda x: (x["end"], x["filed"]))
        return {
            "tag": latest["tag"],
            "end": latest["end"],
            "val_usd": latest["val_usd"],
            "fy": latest["fy"],
        }

    def fetch_index(self, **_: Any) -> list[ESGFiling]:
        return [
            ESGFiling(
                doc_key=f"{self.jurisdiction}:CIK{cik:010d}",
                jurisdiction=self.jurisdiction,
                source_name=self.source_name,
                source_doc_id=f"CIK{cik:010d}",
                entity_id=ticker,
                entity_name=name,
                country="US",
                source_url=COMPANYFACTS_URL.format(cik=cik),
                file_format="json",
            )
            for cik, ticker, name in SMOKE_CIKS
        ]

    def smoke_test(self, limit: int = 3) -> dict[str, Any]:
        results = []
        for cik, ticker, name in SMOKE_CIKS[:limit]:
            try:
                data = self.fetch_company_facts(cik)
                rev = self.extract_latest_revenue(data)
                results.append(
                    {
                        "cik": f"{cik:010d}",
                        "ticker": ticker,
                        "entity": data.get("entityName", name),
                        "us_gaap_tags": len(data.get("facts", {}).get("us-gaap", {})),
                        "latest_revenue": rev,
                        "status": "ok",
                    }
                )
            except Exception as exc:
                results.append({"cik": f"{cik:010d}", "ticker": ticker, "status": "error", "error": str(exc)})
        return {"source": self.source_name, "results": results}
