"""Skeleton adapter: EU CSRD/ESRS filings via filings.xbrl.org API.

Note (2026-12-24): TLS handshake to filings.xbrl.org timed out from orch.
Retained as a clean SourceAdapter skeleton with graceful timeout handling.
"""
from __future__ import annotations

from typing import Any

import requests

from schema import ESGFiling
from sources.base import SourceAdapter

XBRL_ORG_API = "https://filings.xbrl.org/api/filings"


class XBRLEUESRSAdapter(SourceAdapter):
    jurisdiction = "EU_XBRL_ESRS"
    source_name = "xbrl_eu_esrs"

    def fetch_index(self, **_: Any) -> list[ESGFiling]:
        return []

    def smoke_test(self, limit: int = 3) -> dict[str, Any]:
        try:
            resp = requests.get(
                XBRL_ORG_API,
                params={"page[size]": limit, "sort": "-date_added"},
                headers={"User-Agent": "ESG-Screen/0.1 (research-audit)"},
                timeout=8,
            )
            resp.raise_for_status()
            data = resp.json()
            return {
                "source": self.source_name,
                "status": "ok",
                "meta": data.get("meta"),
                "sample_count": len(data.get("data", [])),
            }
        except Exception as exc:
            return {
                "source": self.source_name,
                "status": "unreachable_graceful",
                "error": f"{type(exc).__name__}: {exc}",
            }
