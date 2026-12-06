"""Event store and content-addressed protected storage port contracts."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from itera_lab_report.domain.commands import CommandEnvelope
    from itera_lab_report.domain.events import EventEnvelope
    from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
    from itera_lab_report.domain.state import CanonicalState
    from itera_lab_report.domain.values import JsonValue
    from itera_lab_report.ports.clock import IdGeneratorPort


@dataclass(frozen=True, slots=True)
class CommandCommitResult:
    """Atomic commit outcome returned by ``EventStorePort.execute_command``."""

    command_id: str
    committed_revisions: Mapping[str, int]
    projection_watermark: int
    events: tuple[EventEnvelope, ...]
    result_data: Mapping[str, JsonValue]
    deduplicated: bool = False


@dataclass(frozen=True, slots=True)
class StagedBlobResult:
    """Metadata returned when staging protected bytes before committing event reference."""

    protected_ref: ProtectedRef
    pin_id: str
    size_bytes: int
    sha256_hex: str


@dataclass(frozen=True, slots=True)
class GcReport:
    """Result of mark-and-sweep CAS garbage collection."""

    dry_run: bool
    kept_blobs: int
    pinned_blobs: int
    deleted_blobs: int
    deleted_staging_files: int
    quarantined_blobs: int


@dataclass(frozen=True, slots=True)
class ErasureRecord:
    """Non-identifying privacy erasure confirmation and restore barrier watermark."""

    ref_id: str
    erased_at_utc: str
    restore_barrier_position: int
    removed_files: int


class EventStorePort(Protocol):
    """Single-authority transactional SQLite event store and projection gateway."""

    def execute_command(
        self,
        command: CommandEnvelope,
        *,
        occurred_at_utc: str,
        id_gen: IdGeneratorPort,
        pre_commit_hook: Callable[[], None] | None = None,
    ) -> CommandCommitResult:
        """Execute one command inside an atomic multi-stream transaction."""
        ...

    def replay_state(self) -> CanonicalState:
        """Reconstruct full ``CanonicalState`` from ordered persisted events."""
        ...

    def list_events(
        self, *, after_position: int = 0, limit: int = 1000, report_id: str | None = None
    ) -> tuple[EventEnvelope, ...]:
        """Return persisted events ordered by monotonic commit_position.

        With ``report_id`` set, only events belonging to that report (its
        ``report:{id}`` stream or a payload ``report_id``) are returned.
        """
        ...

    def get_projection_watermark(self) -> int:
        """Return monotonic commit_position watermark of correctness-critical projections."""
        ...

    def rebuild_projections(self) -> int:
        """Rebuild all projection tables solely from retained events; return new watermark."""
        ...

    def verify_projections_match_replay(self) -> bool:
        """Check whether persisted relational projections match full event replay."""
        ...

    def query_report_projection(self, report_id: str) -> Mapping[str, object] | None:
        """Read report summary row from projection."""
        ...

    def query_tasks_for_report(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        """Read task projection rows for one report ordered by task_id."""
        ...

    def query_gaps_for_report(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        """Read gap projection rows for one report ordered by gap_id."""
        ...

    def query_decisions_for_report(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        """Read decision inbox rows for one report ordered by decision_id."""
        ...


class ProtectedStorePort(Protocol):
    """Durable CAS store with domain separation, pins, corruption quarantine, and erasure."""

    def stage_bytes(
        self,
        data: bytes,
        *,
        domain: ProtectionDomain,
        content_type: str,
        now_utc: str,
        pin_ttl_seconds: int = 300,
        staged_by_actor: str = "",
        staged_scope_ref: str = "",
    ) -> StagedBlobResult:
        """Persist bytes durably, register a staged pin, and return an opaque ProtectedRef."""
        ...

    def read_bytes(self, ref: ProtectedRef) -> bytes:
        """Verify integrity and return payload bytes; quarantine and raise on corruption."""
        ...

    def verify_ref_integrity(self, ref: ProtectedRef) -> bool:
        """Verify stored bytes exist and match expected SHA-256 without returning payload."""
        ...

    def garbage_collect(self, *, now_utc: str, dry_run: bool = True) -> GcReport:
        """Sweep unpinned, unreferenced CAS blobs and expired staging files."""
        ...

    def erase_payload(self, ref: ProtectedRef, *, now_utc: str) -> ErasureRecord:
        """Delete protected bytes/derivatives and advance restore barrier watermark."""
        ...

    def reconcile_erased_refs(self, erased_ref_ids: frozenset[str], *, now_utc: str) -> int:
        """Complete CAS erasure for refs already erased in the event log (crash recovery)."""
        ...
