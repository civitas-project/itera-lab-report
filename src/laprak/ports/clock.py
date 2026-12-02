"""Deterministic clock and opaque identity generator ports."""

from __future__ import annotations

from typing import Protocol


class ClockPort(Protocol):
    """Provides explicit UTC ISO-8601 timestamps outside the pure domain core."""

    def now_utc_iso(self) -> str:
        """Return current timestamp formatted as aware UTC ISO-8601 string."""
        ...


class IdGeneratorPort(Protocol):
    """Generates collision-free opaque identifiers outside the pure domain core."""

    def next_id(self, prefix: str = "id") -> str:
        """Return a new valid opaque identifier with the given prefix."""
        ...
