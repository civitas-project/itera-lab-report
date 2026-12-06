"""Authority client transport port for isolated worker and interface clients."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from itera_lab_report.contracts import CommandRequest, ResultEnvelope
    from itera_lab_report.contracts.worker import (
        ClaimLeaseRequest,
        ClaimLeaseResponse,
        LeaseHeartbeatRequest,
        LeaseHeartbeatResponse,
        StageBlobResponse,
        SubmitAttemptOutcomeRequest,
    )


class AuthorityTransportPort(Protocol):
    """Transport abstraction used by isolated workers and remote clients."""

    def health(self) -> dict[str, object]:
        """Query authenticated authority health and projection watermark."""
        ...

    def submit_command(self, request: CommandRequest) -> ResultEnvelope:
        """Submit an authoritative mutating command envelope."""
        ...

    def stage_blob(
        self,
        data: bytes,
        *,
        domain: str = "workspace",
        content_type: str = "application/octet-stream",
        pin_ttl_seconds: int = 300,
        scope_ref: str | None = None,
        purpose: str = "evidence",
        attempt_id: str | None = None,
    ) -> StageBlobResponse:
        """Upload raw payload bytes into authority CAS staging before committing references."""
        ...

    def get_report(self, report_id: str) -> dict[str, object] | None:
        """Fetch one report projection row (scoped authorization server-side)."""
        ...

    def get_report_tasks(self, report_id: str) -> tuple[dict[str, object], ...]:
        """Fetch projected tasks for one report."""
        ...

    def get_report_gaps(self, report_id: str) -> tuple[dict[str, object], ...]:
        """Fetch projected gaps for one report."""
        ...

    def get_report_decisions(self, report_id: str) -> tuple[dict[str, object], ...]:
        """Fetch projected decisions for one report."""
        ...

    def get_report_overview(
        self,
        report_id: str,
        *,
        changes_since_position: int = 0,
        max_events: int = 25,
        max_bytes: int = 65536,
    ) -> dict[str, object]:
        """Fetch the bounded report-scoped overview over the remote transport."""
        ...

    def download_blob(self, *, domain: str, ref_id: str) -> bytes:
        """Download authorized blob bytes by ProtectedRef coordinates."""
        ...

    def claim_lease(
        self, request: ClaimLeaseRequest
    ) -> tuple[ResultEnvelope | None, ClaimLeaseResponse | None]:
        """Request a fenced attempt lease from authority."""
        ...

    def heartbeat_lease(self, request: LeaseHeartbeatRequest) -> LeaseHeartbeatResponse:
        """Renew an active lease; returns ``active=False`` if fenced/canceled."""
        ...

    def submit_attempt_outcome(self, request: SubmitAttemptOutcomeRequest) -> ResultEnvelope:
        """Submit terminal or unknown outcome gated by fence token."""
        ...
