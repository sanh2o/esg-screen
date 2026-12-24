"""Primary live adapter: India NSE SEBI BRSR XBRL filings (FY25-26 & FY24-25)."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from capacity import PoliteRateLimiter, check_capacity
from schema import ESGFiling
from sources.base import SourceAdapter

BRSR_PAGE_URL = "https://www.nseindia.com/companies-listing/corporate-filings-bussiness-sustainabilitiy-reports"
BRSR_API_URL = "https://www.nseindia.com/api/corporate-bussiness-sustainabilitiy"
DEFAULT_CACHE_DIR = Path(os.environ.get("ESGDATA_DIR", str(Path.home() / "esgdata"))) / "cache" / "nse_brsr_in"

SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


class NSEBRSRAdapter(SourceAdapter):
    jurisdiction = "IN_NSE_BRSR"
    source_name = "nse_brsr_in"

    def __init__(self, cache_dir: Path | str = DEFAULT_CACHE_DIR) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.limiter = PoliteRateLimiter(
            min_interval_sec=0.8,
            jitter_sec=0.25,
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            ),
            extra_headers={
                "Accept": "application/json,text/html,*/*",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        self._warmed = False
        self._req_count = 0

    def _warm_cookies(self, force: bool = False) -> None:
        if force or not self._warmed or (self._req_count > 0 and self._req_count % 250 == 0):
            self.limiter.get(BRSR_PAGE_URL, timeout=20)
            self._warmed = True

    def fetch_raw_index(
        self,
        *,
        from_date: str | None = None,
        to_date: str | None = None,
        use_cache: bool = True,
    ) -> list[dict[str, Any]]:
        tag = f"index_{from_date or 'latest'}_{to_date or 'latest'}.json"
        cache_path = self.cache_dir / SAFE_NAME_RE.sub("_", tag)
        if use_cache and cache_path.is_file():
            return json.loads(cache_path.read_text(encoding="utf-8"))

        self._warm_cookies()
        params: dict[str, Any] | None = None
        if from_date and to_date:
            params = {"index": "equities", "from_date": from_date, "to_date": to_date}
        resp = self.limiter.get(BRSR_API_URL, params=params, timeout=30)
        rows = resp.json().get("data", [])
        cache_path.write_text(json.dumps(rows), encoding="utf-8")
        return rows

    def row_to_filing(self, row: dict[str, Any]) -> ESGFiling | None:
        xbrl_url = row.get("xbrlFile") or ""
        if not xbrl_url:
            return None
        symbol = str(row.get("symbol") or "").strip().upper()
        fy_from = str(row.get("fyFrom") or "").strip()
        fy_to = str(row.get("fyTo") or "").strip()
        sub_date = str(row.get("submissionDate") or "").strip()
        rev_date = str(row.get("revisionDate") or "").strip()
        source_doc_id = SAFE_NAME_RE.sub("_", f"{symbol}_{fy_from}_{fy_to}")
        return ESGFiling(
            doc_key=f"{self.jurisdiction}:{source_doc_id}",
            jurisdiction=self.jurisdiction,
            source_name=self.source_name,
            source_doc_id=source_doc_id,
            entity_id=symbol,
            entity_name=str(row.get("companyName") or symbol).strip(),
            country="IN",
            fiscal_year_start=fy_from or None,
            fiscal_year_end=fy_to or None,
            submission_date=rev_date or sub_date or None,
            source_url=xbrl_url,
            file_format="xbrl_xml",
            metadata={
                "xbrl_file_size": row.get("xbrlFileSize"),
                "submission_date": sub_date,
                "revision_date": rev_date,
                "has_ixbrl": bool(row.get("brsrIxbrlFile")),
            },
        )

    def fetch_index(
        self,
        *,
        from_date: str | None = None,
        to_date: str | None = None,
        use_cache: bool = True,
        **_: Any,
    ) -> list[ESGFiling]:
        rows = self.fetch_raw_index(from_date=from_date, to_date=to_date, use_cache=use_cache)
        out: list[ESGFiling] = []
        # Deduplicate by doc_key keeping latest revision/submission
        by_key: dict[str, ESGFiling] = {}
        for row in rows:
            f = self.row_to_filing(row)
            if f is None:
                continue
            prev = by_key.get(f.doc_key)
            if prev is None or (f.submission_date or "") >= (prev.submission_date or ""):
                by_key[f.doc_key] = f
        out.extend(sorted(by_key.values(), key=lambda x: x.doc_key))
        return out

    def cache_path_for(self, filing: ESGFiling) -> Path:
        return self.cache_dir / f"{filing.source_doc_id}.xml.gz"

    def download_xbrl_gz(self, filing: ESGFiling) -> Path:
        """Download XBRL XML ONLY (never PDF), verify disk floor, store gzipped."""
        if not filing.source_url.lower().endswith(".xml"):
            raise ValueError(f"Refusing non-XML download: {filing.source_url}")
        target = self.cache_path_for(filing)
        if target.is_file() and target.stat().st_size > 100:
            raw = gzip.decompress(target.read_bytes())
            filing.file_sha256 = hashlib.sha256(raw).hexdigest()
            filing.file_bytes = len(raw)
            return target

        check_capacity()
        self._warm_cookies()
        self._req_count += 1
        try:
            resp = self.limiter.get(filing.source_url, timeout=30)
        except Exception as exc:
            msg = str(exc)
            if "401" in msg or "403" in msg:
                self._warm_cookies(force=True)
                resp = self.limiter.get(filing.source_url, timeout=30)
            else:
                raise
        raw = resp.content
        filing.file_sha256 = hashlib.sha256(raw).hexdigest()
        filing.file_bytes = len(raw)
        target.write_bytes(gzip.compress(raw, compresslevel=6))
        return target

    def smoke_test(self, limit: int = 3) -> dict[str, Any]:
        filings = self.fetch_index()
        return {
            "source": self.source_name,
            "status": "ok",
            "index_count": len(filings),
            "sample_keys": [f.doc_key for f in filings[:limit]],
        }
