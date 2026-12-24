"""SQLite WAL storage and Parquet summary exporter for ESG-Screen."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from schema import ESGFiling, Finding

_DATA_ROOT = Path(os.environ.get("ESGDATA_DIR", str(Path.home() / "esgdata")))
DEFAULT_DB_PATH = _DATA_ROOT / "esg_screen.sqlite"
DEFAULT_EXPORTS_DIR = _DATA_ROOT / "exports"

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    description TEXT NOT NULL,
    detector_versions_json TEXT NOT NULL DEFAULT '{}',
    metrics_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS filings (
    doc_key TEXT PRIMARY KEY,
    jurisdiction TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_doc_id TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    entity_name TEXT NOT NULL,
    country TEXT NOT NULL,
    fiscal_year_start TEXT,
    fiscal_year_end TEXT,
    submission_date TEXT,
    source_url TEXT NOT NULL DEFAULT '',
    file_format TEXT NOT NULL DEFAULT 'xbrl_xml',
    file_sha256 TEXT NOT NULL DEFAULT '',
    file_bytes INTEGER NOT NULL DEFAULT 0,
    assurance_tier TEXT NOT NULL DEFAULT 'unknown',
    state TEXT NOT NULL DEFAULT 'QUEUED',
    not_screened_reason TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    doc_key TEXT NOT NULL REFERENCES filings(doc_key) ON DELETE CASCADE,
    detector_id TEXT NOT NULL,
    detector_version TEXT NOT NULL,
    rule_code TEXT NOT NULL,
    severity TEXT NOT NULL,
    threshold TEXT NOT NULL,
    tag TEXT NOT NULL,
    context_id TEXT NOT NULL,
    xml_line INTEGER NOT NULL,
    reported_value REAL,
    expected_value REAL,
    rel_diff REAL,
    evidence_snippet TEXT NOT NULL,
    source_url TEXT NOT NULL DEFAULT '',
    file_sha256 TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_findings_run ON findings(run_id);
CREATE INDEX IF NOT EXISTS idx_findings_doc ON findings(doc_key);
CREATE INDEX IF NOT EXISTS idx_findings_det ON findings(detector_id, rule_code);

CREATE TABLE IF NOT EXISTS state_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_key TEXT NOT NULL REFERENCES filings(doc_key) ON DELETE CASCADE,
    from_state TEXT,
    to_state TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL
);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ESGDatabase:
    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "ESGDatabase":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    def start_run(
        self,
        run_id: str,
        description: str,
        detector_versions: dict[str, str],
    ) -> None:
        now = utc_now_iso()
        self.conn.execute(
            """
            INSERT OR REPLACE INTO runs (run_id, started_at, description, detector_versions_json, metrics_json)
            VALUES (?, ?, ?, ?, '{}')
            """,
            (run_id, now, description, json.dumps(detector_versions, sort_keys=True)),
        )
        # Keep reruns idempotent for findings under the same run_id
        self.conn.execute("DELETE FROM findings WHERE run_id = ?", (run_id,))
        self.conn.commit()

    def finish_run(self, run_id: str, metrics: dict[str, Any]) -> None:
        self.conn.execute(
            "UPDATE runs SET finished_at = ?, metrics_json = ? WHERE run_id = ?",
            (utc_now_iso(), json.dumps(metrics, sort_keys=True), run_id),
        )
        self.conn.commit()

    def upsert_filing(self, filing: ESGFiling) -> None:
        now = utc_now_iso()
        prev = self.conn.execute(
            "SELECT state FROM filings WHERE doc_key = ?", (filing.doc_key,)
        ).fetchone()
        self.conn.execute(
            """
            INSERT INTO filings (
                doc_key, jurisdiction, source_name, source_doc_id, entity_id, entity_name,
                country, fiscal_year_start, fiscal_year_end, submission_date, source_url,
                file_format, file_sha256, file_bytes, assurance_tier, state,
                not_screened_reason, metadata_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(doc_key) DO UPDATE SET
                fiscal_year_start=excluded.fiscal_year_start,
                fiscal_year_end=excluded.fiscal_year_end,
                submission_date=excluded.submission_date,
                source_url=excluded.source_url,
                file_sha256=excluded.file_sha256,
                file_bytes=excluded.file_bytes,
                assurance_tier=excluded.assurance_tier,
                state=excluded.state,
                not_screened_reason=excluded.not_screened_reason,
                metadata_json=excluded.metadata_json,
                updated_at=excluded.updated_at
            """,
            (
                filing.doc_key,
                filing.jurisdiction,
                filing.source_name,
                filing.source_doc_id,
                filing.entity_id,
                filing.entity_name,
                filing.country,
                filing.fiscal_year_start,
                filing.fiscal_year_end,
                filing.submission_date,
                filing.source_url,
                filing.file_format,
                filing.file_sha256,
                filing.file_bytes,
                filing.assurance_tier,
                filing.state,
                filing.not_screened_reason,
                json.dumps(filing.metadata, sort_keys=True),
                now,
            ),
        )
        if prev is None or prev["state"] != filing.state:
            self.conn.execute(
                """
                INSERT INTO state_history (doc_key, from_state, to_state, note, recorded_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    filing.doc_key,
                    prev["state"] if prev else None,
                    filing.state,
                    filing.not_screened_reason or "",
                    now,
                ),
            )
        self.conn.commit()

    def insert_findings(self, run_id: str, findings: list[Finding]) -> None:
        if not findings:
            return
        self.conn.executemany(
            """
            INSERT INTO findings (
                run_id, doc_key, detector_id, detector_version, rule_code, severity,
                threshold, tag, context_id, xml_line, reported_value, expected_value,
                rel_diff, evidence_snippet, source_url, file_sha256, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    run_id,
                    f.doc_key,
                    f.detector_id,
                    f.detector_version,
                    f.rule_code,
                    f.severity,
                    f.threshold,
                    f.tag,
                    f.context_id,
                    f.xml_line,
                    f.reported_value,
                    f.expected_value,
                    f.rel_diff,
                    f.evidence_snippet,
                    f.source_url,
                    f.file_sha256,
                    json.dumps(f.details, sort_keys=True),
                )
                for f in findings
            ],
        )
        self.conn.commit()

    def export_parquet(self, run_id: str, out_dir: Path | str = DEFAULT_EXPORTS_DIR) -> dict[str, Path]:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        filings_rows = [dict(r) for r in self.conn.execute("SELECT * FROM filings ORDER BY doc_key").fetchall()]
        findings_rows = [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM findings WHERE run_id = ? ORDER BY doc_key, detector_id, xml_line",
                (run_id,),
            ).fetchall()
        ]
        filings_path = out / f"{run_id}_filings.parquet"
        findings_path = out / f"{run_id}_findings.parquet"
        pq.write_table(
            pa.Table.from_pylist(filings_rows)
            if filings_rows
            else pa.table({"doc_key": pa.array([], type=pa.string())}),
            str(filings_path),
        )
        pq.write_table(
            pa.Table.from_pylist(findings_rows)
            if findings_rows
            else pa.table({"doc_key": pa.array([], type=pa.string())}),
            str(findings_path),
        )
        return {"filings": filings_path, "findings": findings_path}
