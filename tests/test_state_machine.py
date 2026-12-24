from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from state_machine import StateTransitionError, validate_transition


def test_valid_linear_progression(tmp_path: Path) -> None:
    validate_transition("QUEUED", "FETCHED")
    validate_transition("FETCHED", "SCREENED")
    validate_transition("SCREENED", "CANDIDATE")
    validate_transition("CANDIDATE", "AGENT_TRIAGED")
    validate_transition("AGENT_TRIAGED", "HUMAN_REVIEWED")
    validate_transition("HUMAN_REVIEWED", "EXTERNAL_REVIEWED")

    app = tmp_path / "IN_NSE_BRSR_X.md"
    app.write_text("doc_key: IN_NSE_BRSR:X\nreviewer: Sandeep Patil\ndecision: APPROVE\ndate: 2026-12-24\n")
    validate_transition("EXTERNAL_REVIEWED", "DISCLOSED_PRIVATE", approval_file=app)
    validate_transition("DISCLOSED_PRIVATE", "PUBLIC", approval_file=app, days_since_disclosure=60)


def test_rejects_ai_approval_and_early_public(tmp_path: Path) -> None:
    ai_app = tmp_path / "ai.md"
    ai_app.write_text("doc_key: X\nreviewer: Gemini Assistant\ndecision: APPROVE\ndate: 2026-12-24\n")
    with pytest.raises(StateTransitionError):
        validate_transition("EXTERNAL_REVIEWED", "DISCLOSED_PRIVATE", approval_file=ai_app)

    human_app = tmp_path / "h.md"
    human_app.write_text("doc_key: X\nreviewer: Sandeep Patil\ndecision: APPROVE\ndate: 2026-12-24\n")
    with pytest.raises(StateTransitionError):
        validate_transition("DISCLOSED_PRIVATE", "PUBLIC", approval_file=human_app, days_since_disclosure=30)


def test_not_screened_only_from_queued_or_fetched() -> None:
    validate_transition("QUEUED", "NOT_SCREENED:fetch_blocked")
    validate_transition("FETCHED", "NOT_SCREENED:corrupt_xml")
    with pytest.raises(StateTransitionError):
        validate_transition("CANDIDATE", "NOT_SCREENED:corrupt_xml")
