"""Canonical dataclasses for ESG-Screen filings, XBRL facts, and findings."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class ESGFiling:
    doc_key: str
    jurisdiction: str
    source_name: str
    source_doc_id: str
    entity_id: str
    entity_name: str
    country: str
    fiscal_year_start: str | None = None
    fiscal_year_end: str | None = None
    submission_date: str | None = None
    source_url: str = ""
    file_format: str = "xbrl_xml"
    file_sha256: str = ""
    file_bytes: int = 0
    assurance_tier: str = "unknown"
    state: str = "QUEUED"
    not_screened_reason: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class XBRLContext:
    context_id: str
    period_start: str | None
    period_end: str | None
    instant: str | None
    dimensions: tuple[tuple[str, str], ...] = ()

    @property
    def is_main(self) -> bool:
        return len(self.dimensions) == 0


@dataclass(frozen=True)
class ESGFact:
    tag: str
    namespace: str
    context_id: str
    period_start: str | None
    period_end: str | None
    instant: str | None
    dimensions: tuple[tuple[str, str], ...]
    unit_ref: str | None
    unit_measures: tuple[str, ...]
    decimals: str | None
    raw_text: str
    numeric_value: float | None
    xml_line: int

    @property
    def is_main(self) -> bool:
        return len(self.dimensions) == 0


@dataclass
class ParsedFiling:
    doc_key: str
    source_url: str
    file_sha256: str
    file_bytes: int
    units: dict[str, tuple[str, ...]]
    contexts: dict[str, XBRLContext]
    facts: list[ESGFact]
    cy_context_id: str | None
    py_context_id: str | None
    assurance_tier: str
    assurance_details: dict[str, str]
    entity_meta: dict[str, str]

    def main_facts(self, period: str = "CY") -> dict[str, list[ESGFact]]:
        """Return local tag -> list[ESGFact] for the primary un-dimensioned CY or PY context."""
        target_ctx = self.cy_context_id if period == "CY" else self.py_context_id
        out: dict[str, list[ESGFact]] = {}
        if not target_ctx:
            return out
        for fact in self.facts:
            if fact.context_id == target_ctx and fact.is_main:
                out.setdefault(fact.tag, []).append(fact)
        return out

    def main_num(self, tag: str, period: str = "CY") -> ESGFact | None:
        """Return the first numeric ESGFact matching tag in the main CY/PY context."""
        target_ctx = self.cy_context_id if period == "CY" else self.py_context_id
        if not target_ctx:
            return None
        for fact in self.facts:
            if (
                fact.context_id == target_ctx
                and fact.is_main
                and fact.tag == tag
                and fact.numeric_value is not None
            ):
                return fact
        return None


@dataclass
class Finding:
    doc_key: str
    detector_id: str
    detector_version: str
    rule_code: str
    severity: str  # "high" | "medium" | "low"
    threshold: str
    tag: str
    context_id: str
    xml_line: int
    reported_value: float | None
    expected_value: float | None
    rel_diff: float | None
    evidence_snippet: str
    source_url: str = ""
    file_sha256: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
