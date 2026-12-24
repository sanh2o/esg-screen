#!/usr/bin/env python3
"""Automated Safeguards S1-S9 publish guard for ESG-Screen.

Adapted from ris-india & eia-screen for corporate ESG / XBRL sustainability filings:
  S1: Filing/table unit only — no person, officer, company-ranked, or auditor-ranked public tables.
  S2: Evidence, never intent — no accusatory/intent words (incl. greenwashing/deceptive/misleading).
  S3: No raw private workflow states exposed publicly.
  S4: Human-written approval file required for DISCLOSED_PRIVATE / PUBLIC named case records.
  S5: Agents never contact anyone or post externally (no outbound mail/social code in main/src/).
  S6: Aggregate rates by jurisdiction/sector/assurance tier require n >= 200, 95% CIs, comparator, alpha sort.
  S7: Every public finding links to detector_version, threshold, evidence_span, and source_url/sha256.
  S8: Unresolved corrections in data/public/corrections.json block any push/export.
  S9: Legal gate (DECISIONS.md must record independent legal clearance before formal PUBLIC named records).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_SRC_DIR = Path(__file__).resolve().parent.parent
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from state_machine import StateTransitionError, safe_doc_filename, validate_approval_file  # noqa: E402

S1_FORBIDDEN_KEYS = {
    "person",
    "person_name",
    "author",
    "authors",
    "author_name",
    "auditor_person",
    "officer_name",
    "cs_name",
    "cfo_name",
    "ceo_name",
    "company_rank",
    "worst_companies",
    "sort_by_company",
    "rank_by_company",
    "auditor_rank",
    "sort_by_auditor",
    "by_auditor",
    "group_by_auditor",
}

S2_FORBIDDEN_RE = re.compile(
    r"\b(greenwash|greenwashing|deceptive|misleading|fraud|fraudulent|fake|scam|"
    r"cheat|cheating|fabricated|fabrication|falsified|falsification|"
    r"plagiarized|plagiarism|corrupt|corruption|dishonest|dishonesty)\b",
    re.I,
)
S2_START = "<!-- S2-RULE-EXPLANATION:START -->"
S2_END = "<!-- S2-RULE-EXPLANATION:END -->"
S2_MAX_ALLOWLIST_LINES = 15

PRIVATE_STATES = {
    "QUEUED",
    "FETCHED",
    "SCREENED",
    "NO_SIGNAL",
    "CANDIDATE",
    "AGENT_TRIAGED",
    "HUMAN_REVIEWED",
    "DISMISSED",
    "EXTERNAL_REVIEWED",
    "DISCLOSED_PRIVATE",
}
PUBLIC_STATES = {"PUBLIC", "RESOLVED"}
RATE_KEYS = {"rate", "flagged_rate", "signal_rate", "candidate_rate", "anomaly_rate"}
GROUP_KEYS = {"jurisdiction", "sector", "assurance_tier", "country", "exchange"}

S5_OUTBOUND_PATTERNS = (
    ("outbound smtp import/usage", re.compile(r"\b" + "smtp" + r"lib\b")),
    ("outbound mail binary call", re.compile(r"\b" + "send" + r"mail\b")),
    ("tweepy client", re.compile(r"\b" + "twee" + r"py\b")),
    ("reddit praw client", re.compile(r"\b" + "pr" + r"aw\b")),
    ("X/Twitter API endpoint", re.compile(r"https?://api\.(twitter|x)\.com")),
    ("Bluesky API endpoint", re.compile(r"bsky\.social/xrpc")),
)


@dataclass(frozen=True)
class Violation:
    safeguard: str
    path: str
    detail: str


def _strip_s2_allowlist(text: str) -> tuple[str, list[str]]:
    errors: list[str] = []
    if S2_START not in text:
        return text, errors
    if S2_END not in text:
        return text, ["Unclosed S2 allowlist block."]
    out = text
    while S2_START in out:
        s_idx = out.index(S2_START)
        e_idx = out.find(S2_END, s_idx)
        if e_idx == -1:
            errors.append("Unclosed S2 allowlist block.")
            break
        inner = out[s_idx + len(S2_START) : e_idx]
        if len(inner.splitlines()) > S2_MAX_ALLOWLIST_LINES:
            errors.append(f"S2 allowlist block exceeds {S2_MAX_ALLOWLIST_LINES} lines.")
        out = out[:s_idx] + " " + out[e_idx + len(S2_END) :]
    return out, errors


def _iter_public_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for base in (root / "data" / "public", root / "docs"):
        if base.exists():
            for p in sorted(base.rglob("*")):
                if p.is_file() and p.suffix.lower() in {".json", ".csv", ".md", ".html", ".txt"}:
                    files.append(p)
    return files


def scan_text_s2(text: str, label: str = "<text>") -> list[Violation]:
    cleaned, errors = _strip_s2_allowlist(text)
    violations = [Violation("S2", label, err) for err in errors]
    for m in S2_FORBIDDEN_RE.finditer(cleaned):
        violations.append(Violation("S2", label, f"Forbidden intent word: {m.group(0)!r}"))
    return violations


def _check_json_obj(
    obj: Any,
    rel: str,
    root: Path,
    decisions_text: str,
    violations: list[Violation],
) -> None:
    if isinstance(obj, dict):
        keys_lower = {str(k).lower(): k for k in obj.keys()}
        for bad in S1_FORBIDDEN_KEYS:
            if bad in keys_lower:
                violations.append(Violation("S1", rel, f"Forbidden key: {keys_lower[bad]!r}"))

        state_val = str(obj.get("state", "")).strip()
        if state_val in PRIVATE_STATES or state_val.startswith("NOT_SCREENED:"):
            violations.append(Violation("S3", rel, f"Private state exposed: {state_val!r}"))

        if state_val in PUBLIC_STATES:
            doc_key = str(obj.get("doc_key", "")).strip()
            if doc_key:
                # S9 legal gate
                if "S9 Status: CLEARED" not in decisions_text:
                    violations.append(
                        Violation("S9", rel, f"Formal PUBLIC record {doc_key!r} blocked (S9 PENDING).")
                    )
                # S4 human approval file
                approval = root / "approvals" / f"{safe_doc_filename(doc_key)}.md"
                try:
                    validate_approval_file(approval)
                except StateTransitionError as exc:
                    violations.append(Violation("S4", rel, str(exc)))

        # S6 aggregate rate guard
        has_group = any(g in keys_lower for g in GROUP_KEYS)
        has_rate = any(r in keys_lower for r in RATE_KEYS)
        if has_group and has_rate:
            n_val = obj.get("n")
            if not isinstance(n_val, (int, float)) or n_val < 200:
                violations.append(
                    Violation("S6", rel, f"Aggregate rate requires n >= 200 (got {n_val!r}).")
                )
            for req in ("ci_low", "ci_high", "comparator"):
                if req not in keys_lower:
                    violations.append(
                        Violation("S6", rel, f"Aggregate rate missing required field {req!r}.")
                    )

        # S7 provenance on finding records
        if "rule_code" in keys_lower and "detector_id" in keys_lower:
            for req in ("detector_version", "threshold", "evidence_snippet", "file_sha256"):
                if not obj.get(req):
                    violations.append(
                        Violation("S7", rel, f"Public finding missing provenance field {req!r}.")
                    )

        for v in obj.values():
            _check_json_obj(v, rel, root, decisions_text, violations)
    elif isinstance(obj, list):
        # S6 default alphabetical ordering check on grouped rate lists
        if (
            len(obj) >= 2
            and all(isinstance(x, dict) for x in obj)
            and all(any(r in {k.lower() for k in x} for r in RATE_KEYS) for x in obj)
        ):
            for gk in GROUP_KEYS:
                if all(gk in {k.lower() for k in x} for x in obj):
                    vals = [str(x.get(gk, "")) for x in obj]
                    if vals != sorted(vals):
                        violations.append(
                            Violation(
                                "S6",
                                rel,
                                f"Grouped rate list must be sorted alphabetically by {gk!r}.",
                            )
                        )
                    break
        for item in obj:
            _check_json_obj(item, rel, root, decisions_text, violations)


def check_publish_guards(root: Path | str) -> list[Violation]:
    root = Path(root).resolve()
    violations: list[Violation] = []
    decisions_path = root / "DECISIONS.md"
    decisions_text = (
        decisions_path.read_text(encoding="utf-8", errors="replace")
        if decisions_path.is_file()
        else ""
    )

    # S5 static outbound scan across src/
    src_dir = root / "src"
    if src_dir.exists():
        for py in sorted(src_dir.rglob("*.py")):
            if py.name == "publish_guard.py":
                continue
            txt = py.read_text(encoding="utf-8", errors="replace")
            rel = str(py.relative_to(root))
            for label, pat in S5_OUTBOUND_PATTERNS:
                if pat.search(txt):
                    violations.append(Violation("S5", rel, f"Outbound code forbidden: {label}"))

    # S8 unresolved corrections check
    corr_path = root / "data" / "public" / "corrections.json"
    if corr_path.is_file():
        try:
            corr = json.loads(corr_path.read_text(encoding="utf-8"))
            if isinstance(corr, list):
                for item in corr:
                    if isinstance(item, dict) and str(item.get("status", "")).lower() != "resolved":
                        violations.append(
                            Violation(
                                "S8",
                                "data/public/corrections.json",
                                f"Unresolved correction blocks publish: {item.get('id', '?')}",
                            )
                        )
        except json.JSONDecodeError as exc:
            violations.append(Violation("S8", "data/public/corrections.json", f"Invalid JSON: {exc}"))

    # S1, S2, S3, S4, S6, S7, S9 across public data & docs
    for path in _iter_public_files(root):
        rel = str(path.relative_to(root))
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.name != "corrections.json":
            violations.extend(scan_text_s2(text, rel))

        if path.suffix.lower() == ".json" and path.name != "corrections.json":
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                violations.append(Violation("S7", rel, f"Invalid JSON: {exc}"))
                continue
            _check_json_obj(data, rel, root, decisions_text, violations)
        elif path.suffix.lower() == ".csv":
            lines = text.splitlines()
            if lines:
                reader = csv.DictReader(lines)
                headers = [h.strip().lower() for h in (reader.fieldnames or [])]
                for h in headers:
                    if h in S1_FORBIDDEN_KEYS:
                        violations.append(Violation("S1", rel, f"Forbidden CSV column: {h!r}"))
                for row in reader:
                    _check_json_obj(row, rel, root, decisions_text, violations)

    return violations


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify ESG-Screen S1-S9 publish safeguards.")
    ap.add_argument("--root", default=".", help="Path to esg-screen/main")
    ap.add_argument("--scan-file", action="append", default=[], help="Extra markdown/text file(s) to scan for S2")
    args = ap.parse_args()

    violations = check_publish_guards(Path(args.root))
    for extra in args.scan_file:
        p = Path(extra)
        if p.is_file():
            violations.extend(scan_text_s2(p.read_text(encoding="utf-8", errors="replace"), str(p)))

    if violations:
        print(f"FAIL: {len(violations)} safeguard violation(s):")
        for v in violations:
            print(f"  [{v.safeguard}] {v.path}: {v.detail}")
        return 1
    print("PASS: 0 safeguard violations (S1-S9 clean).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
