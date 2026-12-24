"""Unified SourceAdapter base interface for ESG-Screen."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from schema import ESGFiling


class SourceAdapter(ABC):
    jurisdiction: str
    source_name: str

    @abstractmethod
    def fetch_index(self, **kwargs: Any) -> list[ESGFiling]:
        """Fetch public filing metadata without downloading full documents."""

    @abstractmethod
    def smoke_test(self, limit: int = 3) -> dict[str, Any]:
        """Run a polite, lightweight endpoint smoke check."""
