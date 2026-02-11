"""Domain entities and contracts for ticker universe retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Constituent:
    """One normalized company entry in a constituent universe."""

    ticker: str
    cik: str
    name: str
    source: str
    as_of: datetime | None = None


class ConstituentProvider(Protocol):
    """Interface for normalized constituent retrieval adapters."""

    def get_constituents(self) -> list[Constituent]:
        """Return normalized constituent rows for the active universe."""
