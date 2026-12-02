"""Production UTC clock and opaque ID generators plus deterministic test adapters."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from itera_lab_report.domain.ids import validate_opaque_id


class SystemClock:
    """UTC wall-clock adapter implementing ``ClockPort``."""

    def now_utc_iso(self) -> str:
        """Return current UTC ISO-8601 timestamp."""
        return datetime.now(tz=UTC).isoformat()


class ManualClock:
    """Deterministic advanceable UTC clock implementing ``ClockPort`` for fault tests."""

    def __init__(self, initial_utc: datetime | None = None) -> None:
        self._now = initial_utc or datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)

    def now_utc_iso(self) -> str:
        """Return current simulated UTC ISO-8601 timestamp."""
        return self._now.isoformat()

    def advance(self, *, seconds: float) -> datetime:
        """Advance simulated clock forward by ``seconds``."""
        self._now = self._now + timedelta(seconds=seconds)
        return self._now


class UuidIdGenerator:
    """Collision-free opaque ID generator implementing ``IdGeneratorPort``."""

    def next_id(self, prefix: str = "id") -> str:
        """Return a new opaque identifier prefixed with ``prefix``."""
        clean = validate_opaque_id(prefix, field_name="id_prefix")
        return f"{clean}_{uuid.uuid4().hex}"
