"""Shared helpers for ESG-Screen deterministic T1 detectors."""
from __future__ import annotations

from typing import Any

from schema import ESGFact, Finding, ParsedFiling


def rel_diff(reported: float, expected: float) -> float:
    denom = max(abs(expected), abs(reported), 1e-18)
    return abs(reported - expected) / denom


def make_finding(
    filing: ParsedFiling,
    *,
    detector_id: str,
    detector_version: str,
    rule_code: str,
    severity: str,
    threshold: str,
    fact: ESGFact,
    reported_value: float | None,
    expected_value: float | None,
    rel_diff_val: float | None,
    evidence_snippet: str,
    details: dict[str, Any] | None = None,
) -> Finding:
    return Finding(
        doc_key=filing.doc_key,
        detector_id=detector_id,
        detector_version=detector_version,
        rule_code=rule_code,
        severity=severity,
        threshold=threshold,
        tag=fact.tag,
        context_id=fact.context_id,
        xml_line=fact.xml_line,
        reported_value=reported_value,
        expected_value=expected_value,
        rel_diff=round(rel_diff_val, 6) if rel_diff_val is not None else None,
        evidence_snippet=evidence_snippet[:400],
        source_url=filing.source_url,
        file_sha256=filing.file_sha256,
        details=details or {},
    )


def first_matching_num(filing: ParsedFiling, tags: tuple[str, ...], period: str) -> ESGFact | None:
    for t in tags:
        f = filing.main_num(t, period)
        if f is not None:
            return f
    return None
