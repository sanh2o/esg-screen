"""Line-number-preserving XBRL XML / .xml.gz parser for ESG-Screen."""
from __future__ import annotations

import gzip
import hashlib
import re
from datetime import date
from pathlib import Path
from typing import Any

from lxml import etree

from schema import ESGFact, ParsedFiling, XBRLContext

XSI_NIL_ATTR = "{http://www.w3.org/2001/XMLSchema-instance}nil"
NUM_CLEAN_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")

NON_FACT_TAGS = {
    "xbrl",
    "schemaRef",
    "linkbaseRef",
    "roleRef",
    "arcroleRef",
    "context",
    "entity",
    "identifier",
    "segment",
    "scenario",
    "explicitMember",
    "typedMember",
    "period",
    "startDate",
    "endDate",
    "instant",
    "forever",
    "unit",
    "measure",
    "divide",
    "unitNumerator",
    "unitDenominator",
    "footnoteLink",
    "footnote",
    "footnoteArc",
    "loc",
}

ENTITY_META_TAGS = {
    "NameOfTheCompany",
    "CorporateIdentityNumber",
    "Symbol",
    "ISIN",
    "FinancialYear",
    "DateOfStartOfReportingPeriod",
    "DateOfEndOfReportingPeriod",
    "DateOfStartOfPreviousReportingPeriod",
    "DateOfEndOfPreviousReportingPeriod",
    "ReportingBoundary",
}


def _split_tag(tag: str) -> tuple[str, str]:
    if tag.startswith("{"):
        ns, local = tag[1:].split("}", 1)
        return ns, local
    return "", tag


def _parse_numeric(raw: str) -> float | None:
    s = raw.strip().replace(",", "")
    if not s or s.lower() in {"na", "n/a", "nil", "null", "-", "—"}:
        return None
    if NUM_CLEAN_RE.match(s):
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _duration_days(ctx: XBRLContext) -> int:
    if not ctx.period_start or not ctx.period_end:
        return 0
    try:
        d0 = date.fromisoformat(ctx.period_start[:10])
        d1 = date.fromisoformat(ctx.period_end[:10])
        return max(0, (d1 - d0).days)
    except ValueError:
        return 0


def classify_assurance(facts: list[ESGFact]) -> tuple[str, dict[str, str]]:
    """Classify SEBI BRSR assurance tier deterministically from assurance XML tags."""
    details: dict[str, str] = {}
    has_reasonable = False
    has_limited = False
    has_explicit_no = False

    for f in facts:
        if not f.is_main:
            continue
        low = f.tag.lower()
        val = f.raw_text.strip()
        if not val:
            continue
        if "assurancesubtype" in low or "typeofassurance" in low:
            details[f.tag] = val
            vlow = val.lower()
            if "reasonable" in vlow:
                has_reasonable = True
            elif "limited" in vlow:
                has_limited = True
            elif vlow in {"na", "n/a", "not applicable", "none", "no"}:
                has_explicit_no = True
        elif "anyindependentassessment" in low and ("energy" in low or "water" in low or "greenhouse" in low or "waste" in low):
            details[f.tag] = val
            if val.lower() in {"false", "no", "0"}:
                has_explicit_no = True

    if has_reasonable and has_limited:
        return "mixed", details
    if has_reasonable:
        return "reasonable", details
    if has_limited:
        return "limited", details
    if has_explicit_no:
        return "none", details
    return "unknown", details


def _select_main_periods(contexts: dict[str, XBRLContext]) -> tuple[str | None, str | None]:
    """Identify primary un-dimensioned CY and PY duration contexts."""
    if "DCYMain" in contexts and contexts["DCYMain"].is_main:
        cy = "DCYMain"
        py = "DPYMain" if ("DPYMain" in contexts and contexts["DPYMain"].is_main) else None
        if py is not None:
            return cy, py
    else:
        cy = None
        py = None

    candidates = [
        c
        for c in contexts.values()
        if c.is_main and c.period_start and c.period_end and _duration_days(c) >= 180
    ]
    # Prefer longest duration (full FY) and latest period_end
    candidates.sort(key=lambda c: (c.period_end or "", _duration_days(c)), reverse=True)
    if cy is None and candidates:
        cy = candidates[0].context_id
    if py is None and cy is not None:
        cy_end = contexts[cy].period_end or ""
        for c in candidates:
            if c.context_id != cy and (c.period_end or "") < cy_end:
                py = c.context_id
                break
    return cy, py


def parse_xbrl_bytes(
    raw_bytes: bytes,
    *,
    doc_key: str = "LOCAL:cli",
    source_url: str = "",
) -> ParsedFiling:
    """Parse raw XBRL XML bytes (uncompressed) into a ParsedFiling with exact line numbers."""
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    root = etree.fromstring(raw_bytes, parser=parser)

    units: dict[str, tuple[str, ...]] = {}
    contexts: dict[str, XBRLContext] = {}
    facts: list[ESGFact] = []
    entity_meta: dict[str, str] = {}

    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        ns, local = _split_tag(el.tag)
        if local == "unit" and el.attrib.get("id"):
            measures = tuple(
                m.text.strip()
                for m in el.iter()
                if isinstance(m.tag, str) and _split_tag(m.tag)[1] == "measure" and m.text and m.text.strip()
            )
            units[el.attrib["id"]] = measures
        elif local == "context" and el.attrib.get("id"):
            start = end = inst = None
            dims: list[tuple[str, str]] = []
            for child in el.iter():
                if not isinstance(child.tag, str):
                    continue
                _, cl = _split_tag(child.tag)
                if cl == "startDate" and child.text:
                    start = child.text.strip()
                elif cl == "endDate" and child.text:
                    end = child.text.strip()
                elif cl == "instant" and child.text:
                    inst = child.text.strip()
                elif cl in {"explicitMember", "typedMember"}:
                    dim_name = child.attrib.get("dimension", "").split(":")[-1]
                    mem_val = (child.text or "".join(child.itertext())).strip()
                    dims.append((dim_name, mem_val))
            cid = el.attrib["id"]
            contexts[cid] = XBRLContext(
                context_id=cid,
                period_start=start,
                period_end=end,
                instant=inst,
                dimensions=tuple(dims),
            )

    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        ns, local = _split_tag(el.tag)
        if local in NON_FACT_TAGS:
            continue
        ctx_ref = el.attrib.get("contextRef")
        if not ctx_ref:
            continue
        if el.attrib.get(XSI_NIL_ATTR, "").lower() == "true":
            continue
        raw_text = (el.text or "").strip()
        if not raw_text:
            continue

        unit_ref = el.attrib.get("unitRef")
        unit_measures = units.get(unit_ref, ()) if unit_ref else ()
        numeric_value = _parse_numeric(raw_text) if unit_ref else None
        ctx = contexts.get(ctx_ref)
        facts.append(
            ESGFact(
                tag=local,
                namespace=ns,
                context_id=ctx_ref,
                period_start=ctx.period_start if ctx else None,
                period_end=ctx.period_end if ctx else None,
                instant=ctx.instant if ctx else None,
                dimensions=ctx.dimensions if ctx else (),
                unit_ref=unit_ref,
                unit_measures=unit_measures,
                decimals=el.attrib.get("decimals"),
                raw_text=raw_text,
                numeric_value=numeric_value,
                xml_line=int(el.sourceline or 0),
            )
        )
        if local in ENTITY_META_TAGS and (ctx is None or ctx.is_main) and local not in entity_meta:
            entity_meta[local] = raw_text

    cy_ctx, py_ctx = _select_main_periods(contexts)
    assurance_tier, assurance_details = classify_assurance(facts)

    return ParsedFiling(
        doc_key=doc_key,
        source_url=source_url,
        file_sha256=sha256,
        file_bytes=len(raw_bytes),
        units=units,
        contexts=contexts,
        facts=facts,
        cy_context_id=cy_ctx,
        py_context_id=py_ctx,
        assurance_tier=assurance_tier,
        assurance_details=assurance_details,
        entity_meta=entity_meta,
    )


def parse_xbrl_file(
    path: Path | str,
    *,
    doc_key: str | None = None,
    source_url: str = "",
) -> ParsedFiling:
    """Parse an .xml or .xml.gz XBRL file from disk."""
    p = Path(path)
    raw = gzip.decompress(p.read_bytes()) if p.suffix == ".gz" else p.read_bytes()
    return parse_xbrl_bytes(raw, doc_key=doc_key or f"LOCAL:{p.name}", source_url=source_url)


def discover_tag_inventory(filings: list[ParsedFiling], keywords: tuple[str, ...]) -> dict[str, Any]:
    """Summarize numeric tag presence across real filings for schema diagnostics."""
    from collections import Counter

    counts: Counter[str] = Counter()
    units_seen: dict[str, set[str]] = {}
    for pf in filings:
        cy = pf.main_facts("CY")
        for tag, flist in cy.items():
            if any(f.numeric_value is not None for f in flist):
                if any(k.lower() in tag.lower() for k in keywords):
                    counts[tag] += 1
                    units_seen.setdefault(tag, set()).update(
                        f.unit_ref or "" for f in flist if f.unit_ref
                    )
    return {
        tag: {"filings": n, "units": sorted(units_seen.get(tag, set()))}
        for tag, n in counts.most_common()
    }
