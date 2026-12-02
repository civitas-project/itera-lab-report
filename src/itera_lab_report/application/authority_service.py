"""Single-authority command & query application gateway."""

from __future__ import annotations

from typing import TYPE_CHECKING

from itera_lab_report.contracts.envelopes import (
    CommandRequest,
    DiagnosticRecord,
    ResultEnvelope,
    ResultStatus,
    map_domain_error_to_status,
    to_domain_command,
)
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.values import thaw_value

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
    from itera_lab_report.domain.state import CanonicalState
    from itera_lab_report.ports.clock import ClockPort, IdGeneratorPort
    from itera_lab_report.ports.store import (
        ErasureRecord,
        EventStorePort,
        GcReport,
        ProtectedStorePort,
        StagedBlobResult,
    )


class AuthorityService:
    """Routes all mutating commands and reads through one transactional authority."""

    def __init__(
        self,
        event_store: EventStorePort,
        protected_store: ProtectedStorePort,
        clock: ClockPort,
        id_gen: IdGeneratorPort,
    ) -> None:
        self._event_store = event_store
        self._protected_store = protected_store
        self._clock = clock
        self._id_gen = id_gen

    def submit_command(
        self,
        request: CommandRequest,
        *,
        authenticated_actor_ref: str,
        pre_commit_hook: Callable[[], None] | None = None,
    ) -> ResultEnvelope:
        """Validate DTO, bind server-derived actor identity, and execute atomically."""
        try:
            cmd = to_domain_command(request, authenticated_actor_ref=authenticated_actor_ref)
            commit = self._event_store.execute_command(
                cmd,
                occurred_at_utc=self._clock.now_utc_iso(),
                id_gen=self._id_gen,
                pre_commit_hook=pre_commit_hook,
            )
            raw_plain = thaw_value(commit.result_data)
            plain_data: dict[str, object] = {}
            if isinstance(raw_plain, dict):
                raw_dict: dict[object, object] = raw_plain
                plain_data = {str(k): v for k, v in raw_dict.items()}
            return ResultEnvelope(
                request_id=request.command_id,
                status=ResultStatus.ACCEPTED,
                committed_revisions=dict(commit.committed_revisions),
                projection_watermark=commit.projection_watermark,
                data=plain_data,
            )
        except DomainError as exc:
            status = map_domain_error_to_status(exc.code)
            diag = DiagnosticRecord(
                code=exc.code,
                severity="error",
                reason=exc.message,
                retryable=exc.code == "REVISION_CONFLICT",
            )
            blockers = (exc.message,) if status == ResultStatus.BLOCKED else ()
            return ResultEnvelope(
                request_id=request.command_id,
                status=status,
                projection_watermark=self._event_store.get_projection_watermark(),
                diagnostics=(diag,),
                blockers=blockers,
            )

    def stage_protected_bytes(
        self,
        data: bytes,
        *,
        domain: ProtectionDomain,
        content_type: str,
        pin_ttl_seconds: int = 300,
    ) -> StagedBlobResult:
        """Stage sensitive or workspace bytes into CAS before referencing in commands."""
        return self._protected_store.stage_bytes(
            data,
            domain=domain,
            content_type=content_type,
            now_utc=self._clock.now_utc_iso(),
            pin_ttl_seconds=pin_ttl_seconds,
        )

    def read_protected_bytes(self, ref: ProtectedRef) -> bytes:
        """Read and verify CAS bytes by ProtectedRef."""
        return self._protected_store.read_bytes(ref)

    def run_cas_gc(self, *, dry_run: bool = True) -> GcReport:
        """Execute pin-aware CAS mark-and-sweep garbage collection."""
        return self._protected_store.garbage_collect(
            now_utc=self._clock.now_utc_iso(),
            dry_run=dry_run,
        )

    def erase_protected_ref(self, ref: ProtectedRef) -> ErasureRecord:
        """Delete protected CAS payload and record erasure barrier."""
        return self._protected_store.erase_payload(ref, now_utc=self._clock.now_utc_iso())

    def replay_canonical_state(self) -> CanonicalState:
        """Return full event-replayed state."""
        return self._event_store.replay_state()

    def verify_projections(self) -> bool:
        """Verify live projection rows match complete event replay."""
        return self._event_store.verify_projections_match_replay()

    def rebuild_projections(self) -> int:
        """Rebuild all projections from events."""
        return self._event_store.rebuild_projections()

    def get_report(self, report_id: str) -> Mapping[str, object] | None:
        return self._event_store.query_report_projection(report_id)

    def get_report_tasks(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        return self._event_store.query_tasks_for_report(report_id)

    def get_report_gaps(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        return self._event_store.query_gaps_for_report(report_id)

    def get_report_decisions(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        return self._event_store.query_decisions_for_report(report_id)
