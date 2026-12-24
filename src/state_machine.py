"""Single-state-at-a-time finite state machine for ESG-Screen filings."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

CORE_STATES = {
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
    "PUBLIC",
    "RESOLVED",
}

NOT_SCREENED_REASONS = {
    "fetch_blocked",
    "corrupt_xml",
    "no_numeric_facts",
    "unsupported_schema",
    "duplicate_revision",
}

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "QUEUED": {"FETCHED"},
    "FETCHED": {"SCREENED"},
    "SCREENED": {"NO_SIGNAL", "CANDIDATE"},
    "CANDIDATE": {"AGENT_TRIAGED"},
    "AGENT_TRIAGED": {"HUMAN_REVIEWED"},
    "HUMAN_REVIEWED": {"DISMISSED", "EXTERNAL_REVIEWED"},
    "EXTERNAL_REVIEWED": {"DISCLOSED_PRIVATE"},
    "DISCLOSED_PRIVATE": {"PUBLIC", "RESOLVED"},
    "PUBLIC": {"RESOLVED"},
    "NO_SIGNAL": set(),
    "DISMISSED": set(),
    "RESOLVED": set(),
}

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
AGENT_NAME_PATTERN = re.compile(
    r"\b(claude|codex|gemini|antigravity|cline|chatgpt|gpt-\d|llm|ai agent|assistant)\b",
    re.I,
)
SAFE_ID_RE = re.compile(r"[^A-Za-z0-9._-]+")


class StateTransitionError(ValueError):
    """Raised on illegal FSM transitions or invalid human approval files."""


def safe_doc_filename(doc_key: str) -> str:
    """Convert a doc_key like 'IN_NSE_BRSR:NAVNETEDUL_2025_2026' into a safe filename stem."""
    return SAFE_ID_RE.sub("_", doc_key.strip()).strip("_")


def is_valid_state(state: str) -> bool:
    if state in CORE_STATES:
        return True
    if state.startswith("NOT_SCREENED:"):
        reason = state.split(":", 1)[1]
        return reason in NOT_SCREENED_REASONS
    return False


def validate_transition(
    current: str,
    target: str,
    *,
    approval_file: Path | None = None,
    days_since_disclosure: int | None = None,
) -> None:
    """Validate a single filing state transition, enforcing S4 and 60-day gate."""
    if not is_valid_state(current):
        raise StateTransitionError(f"Unknown current state: {current!r}")
    if not is_valid_state(target):
        raise StateTransitionError(f"Unknown target state: {target!r}")

    if target.startswith("NOT_SCREENED:"):
        if current not in {"QUEUED", "FETCHED"}:
            raise StateTransitionError(
                f"Cannot enter {target} from {current}; only QUEUED/FETCHED allowed."
            )
        return

    allowed = ALLOWED_TRANSITIONS.get(current, set())
    if target not in allowed:
        raise StateTransitionError(f"Illegal transition: {current} -> {target}")

    if target in {"DISCLOSED_PRIVATE", "PUBLIC"}:
        if approval_file is None:
            raise StateTransitionError(
                f"Transition {current} -> {target} requires a human-written approval file (S4)."
            )
        validate_approval_file(approval_file)

    if target == "PUBLIC":
        if days_since_disclosure is None or days_since_disclosure < 60:
            raise StateTransitionError(
                f"Transition to PUBLIC requires >= 60 days post-disclosure wait (got {days_since_disclosure})."
            )


def validate_approval_file(path: Path) -> dict[str, str]:
    """Ensure an approval file exists, is human-authored, dated, and signed."""
    if not path.is_file():
        raise StateTransitionError(f"Approval file missing: {path}")

    raw = path.read_text(encoding="utf-8", errors="replace")
    fields: dict[str, str] = {}
    for line in raw.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fields[k.strip().lower()] = v.strip()

    required = ("doc_key", "reviewer", "decision", "date")
    for req in required:
        if not fields.get(req):
            raise StateTransitionError(f"Approval file missing required field '{req}': {path}")

    if AGENT_NAME_PATTERN.search(fields["reviewer"]):
        raise StateTransitionError(
            f"Approval reviewer cannot be an AI agent: {fields['reviewer']!r}"
        )
    if not ISO_DATE_RE.match(fields["date"]):
        raise StateTransitionError(f"Approval date must be YYYY-MM-DD: {fields['date']!r}")
    date.fromisoformat(fields["date"])

    if fields["decision"].upper() not in {"APPROVE", "APPROVED", "DISCLOSE", "PUBLISH"}:
        raise StateTransitionError(
            f"Approval decision must be APPROVE/DISCLOSE/PUBLISH, got {fields['decision']!r}"
        )
    return fields
