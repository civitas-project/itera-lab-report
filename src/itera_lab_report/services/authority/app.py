"""Stateful single-authority runtime managing commands, leases, and blob access."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from itera_lab_report.adapters.transport.auth import CredentialEntry, CredentialRegistry
from itera_lab_report.contracts import CommandRequest, ResultEnvelope, ResultStatus
from itera_lab_report.contracts.worker import (
    ClaimLeaseRequest,
    ClaimLeaseResponse,
    LeaseHeartbeatRequest,
    LeaseHeartbeatResponse,
    SubmitAttemptOutcomeRequest,
)
from itera_lab_report.domain import (
    ActorRole,
    AttemptState,
    CommandKind,
    DomainError,
    ProtectedRef,
    parse_utc_timestamp,
)
from itera_lab_report.domain.values import RiskTier

if TYPE_CHECKING:
    from collections.abc import Mapping

    from itera_lab_report.application.authority_service import AuthorityService
    from itera_lab_report.ports.clock import ClockPort, IdGeneratorPort
    from itera_lab_report.ports.store import StagedBlobResult


@dataclass(frozen=True, slots=True)
class ActiveLease:
    """In-memory authority tracking for a leased attempt pending worker execution."""

    attempt_id: str
    operation_id: str
    report_id: str
    task_id: str
    worker_id: str
    actor_ref: str
    fence_token: int
    spec_ref: ProtectedRef | None
    expires_at: datetime


class AuthorityRuntime:
    """Thread-safe coordinator wrapping ``AuthorityService`` with fenced worker leases."""

    def __init__(
        self,
        *,
        service: AuthorityService,
        clock: ClockPort,
        id_gen: IdGeneratorPort,
        credentials: CredentialRegistry | None = None,
        supervisor_actor_ref: str = "authority_supervisor",
    ) -> None:
        self._service = service
        self._clock = clock
        self._id_gen = id_gen
        self._credentials = credentials or CredentialRegistry()
        self._supervisor_actor_ref = supervisor_actor_ref
        self._lock = threading.RLock()
        self._leases: dict[str, ActiveLease] = {}

    @property
    def service(self) -> AuthorityService:
        return self._service

    @property
    def credentials(self) -> CredentialRegistry:
        return self._credentials

    @property
    def clock(self) -> ClockPort:
        return self._clock

    def authenticate_bearer(self, authorization_header: str | None) -> CredentialEntry:
        """Resolve authenticated actor from bearer credential or raise UNAUTHORIZED."""
        return self._credentials.authenticate_bearer(authorization_header)

    def submit_command(
        self,
        request: CommandRequest,
        *,
        authenticated_actor_ref: str,
    ) -> ResultEnvelope:
        """Execute a command atomically via AuthorityService under lock."""
        with self._lock:
            return self._service.submit_command(
                request,
                authenticated_actor_ref=authenticated_actor_ref,
            )

    def stage_protected_bytes(
        self,
        data: bytes,
        *,
        domain: str,
        content_type: str,
        pin_ttl_seconds: int = 300,
    ) -> StagedBlobResult:
        """Stage bytes into CAS and return metadata."""
        from itera_lab_report.domain.ids import ProtectionDomain

        prot_domain = ProtectionDomain(domain)
        with self._lock:
            return self._service.stage_protected_bytes(
                data,
                domain=prot_domain,
                content_type=content_type,
                pin_ttl_seconds=pin_ttl_seconds,
            )

    def read_blob_authorized(
        self,
        *,
        domain: str,
        ref_id: str,
        actor: CredentialEntry,
    ) -> bytes:
        """Read CAS bytes only if actor holds human operator grants or an active bound lease."""
        from itera_lab_report.domain.ids import ProtectionDomain

        ref = ProtectedRef(ref_id=ref_id, domain=ProtectionDomain(domain))
        now = parse_utc_timestamp(self._clock.now_utc_iso())
        with self._lock:
            self.sweep_expired_leases()
            state = self._service.replay_canonical_state()
            if ref.ref_id in state.erased_ref_ids:
                raise DomainError("NOT_FOUND", f"ProtectedRef {ref.ref_id!r} was erased")

            if actor.role == ActorRole.HUMAN_OPERATOR:
                has_grant = any(
                    g.actor_ref == actor.actor_ref
                    and not g.revoked
                    and parse_utc_timestamp(g.expires_at_utc) >= now
                    for g in state.grants
                )
                if not has_grant:
                    raise DomainError("UNAUTHORIZED", "Human actor lacks active grant for blob")
                return self._service.read_protected_bytes(ref)

            for lease in self._leases.values():
                if (
                    lease.actor_ref == actor.actor_ref
                    and lease.spec_ref is not None
                    and lease.spec_ref.ref_id == ref.ref_id
                    and lease.spec_ref.domain == ref.domain
                    and lease.expires_at >= now
                ):
                    return self._service.read_protected_bytes(ref)

            raise DomainError(
                "UNAUTHORIZED",
                f"Actor {actor.actor_ref!r} has no active leased entitlement for blob {ref_id!r}",
            )

    def sweep_expired_leases(self) -> tuple[str, ...]:
        """Mark overdue LEASED attempts as OUTCOME_UNKNOWN via authoritative event append."""
        now = parse_utc_timestamp(self._clock.now_utc_iso())
        swept: list[str] = []
        with self._lock:
            expired_ids = [aid for aid, lease in self._leases.items() if lease.expires_at < now]
            if not expired_ids:
                return ()
            state = self._service.replay_canonical_state()
            for aid in expired_ids:
                lease = self._leases.pop(aid)
                att = state.attempts.get(aid)
                if att is None or att.state != AttemptState.LEASED:
                    continue
                op_rev = state.stream_revisions.get(f"operation:{lease.operation_id}", 0)
                req = CommandRequest(
                    command_id=self._id_gen.next_id("sweep"),
                    correlation_id=self._id_gen.next_id("corr"),
                    scope_ref=f"op/{lease.operation_id}",
                    expected_revisions={f"operation:{lease.operation_id}": op_rev},
                    command_kind=CommandKind.SUBMIT_ATTEMPT_OUTCOME,
                    payload={
                        "attempt_id": aid,
                        "fence_token": lease.fence_token,
                        "outcome": "unknown",
                    },
                )
                res = self._service.submit_command(
                    req,
                    authenticated_actor_ref=self._supervisor_actor_ref,
                )
                if res.status == ResultStatus.ACCEPTED:
                    swept.append(aid)
                    state = self._service.replay_canonical_state()
        return tuple(swept)

    def claim_lease(
        self,
        request: ClaimLeaseRequest,
        *,
        authenticated_actor_ref: str,
    ) -> tuple[ResultEnvelope, ClaimLeaseResponse | None]:
        """Claim an attempt on ``operation_id`` and record an expiring worker lease."""
        with self._lock:
            self.sweep_expired_leases()
            state = self._service.replay_canonical_state()
            op = state.operations.get(request.operation_id)
            scope = f"op/{request.operation_id}"
            if op is not None and op.report_id in state.reports:
                rep = state.reports[op.report_id]
                scope = (
                    f"ws/{rep.workspace_id}/sem/{rep.semester_id}/"
                    f"course/{rep.course_instance_id}/report/{rep.report_id}"
                )
            cmd_req = CommandRequest(
                command_id=request.command_id,
                correlation_id=request.correlation_id,
                scope_ref=scope,
                expected_revisions={
                    f"operation:{request.operation_id}": request.expected_operation_revision
                },
                command_kind=CommandKind.CLAIM_ATTEMPT,
                payload={
                    "operation_id": request.operation_id,
                    "attempt_id": request.attempt_id,
                },
            )
            res = self._service.submit_command(
                cmd_req,
                authenticated_actor_ref=authenticated_actor_ref,
            )
            if res.status != ResultStatus.ACCEPTED:
                return res, None

            new_state = self._service.replay_canonical_state()
            claimed_op = new_state.operations[request.operation_id]
            new_rev = new_state.stream_revisions[f"operation:{request.operation_id}"]
            fence_token = int(str(res.data["fence_token"]))
            now = parse_utc_timestamp(self._clock.now_utc_iso())
            expires_at = now + timedelta(seconds=request.lease_ttl_seconds)

            lease = ActiveLease(
                attempt_id=request.attempt_id,
                operation_id=request.operation_id,
                report_id=claimed_op.report_id,
                task_id=claimed_op.task_id,
                worker_id=request.worker_id,
                actor_ref=authenticated_actor_ref,
                fence_token=fence_token,
                spec_ref=claimed_op.spec_ref,
                expires_at=expires_at,
            )
            self._leases[request.attempt_id] = lease
            spec_dict = (
                {
                    "ref_id": claimed_op.spec_ref.ref_id,
                    "domain": claimed_op.spec_ref.domain.value,
                }
                if claimed_op.spec_ref is not None
                else None
            )
            lease_resp = ClaimLeaseResponse(
                attempt_id=request.attempt_id,
                operation_id=request.operation_id,
                report_id=claimed_op.report_id,
                task_id=claimed_op.task_id,
                capability_name=claimed_op.capability_name,
                fence_token=fence_token,
                input_fingerprint=claimed_op.input_fingerprint,
                lease_expires_at_utc=expires_at.isoformat(),
                expected_operation_revision=new_rev,
                spec_ref=spec_dict,
                committed_revisions=dict(res.committed_revisions),
            )
            return res, lease_resp

    def heartbeat_lease(
        self,
        request: LeaseHeartbeatRequest,
        *,
        authenticated_actor_ref: str,
    ) -> LeaseHeartbeatResponse:
        """Renew worker lease only if attempt is still leased by same actor and fence token."""
        now = parse_utc_timestamp(self._clock.now_utc_iso())
        with self._lock:
            self.sweep_expired_leases()
            lease = self._leases.get(request.attempt_id)
            if lease is None:
                return LeaseHeartbeatResponse(
                    attempt_id=request.attempt_id,
                    fence_token=request.fence_token,
                    active=False,
                    reason="Lease not found or expired",
                )
            if lease.fence_token != request.fence_token:
                return LeaseHeartbeatResponse(
                    attempt_id=request.attempt_id,
                    fence_token=request.fence_token,
                    active=False,
                    reason="Stale fence token",
                )
            if lease.worker_id != request.worker_id or lease.actor_ref != authenticated_actor_ref:
                return LeaseHeartbeatResponse(
                    attempt_id=request.attempt_id,
                    fence_token=request.fence_token,
                    active=False,
                    reason="Worker or actor identity mismatch",
                )
            state = self._service.replay_canonical_state()
            att = state.attempts.get(request.attempt_id)
            if att is None or att.state != AttemptState.LEASED:
                self._leases.pop(request.attempt_id, None)
                return LeaseHeartbeatResponse(
                    attempt_id=request.attempt_id,
                    fence_token=request.fence_token,
                    active=False,
                    reason=(f"Attempt not active (state={att.state.value if att else 'missing'})"),
                )
            new_exp = now + timedelta(seconds=request.lease_ttl_seconds)
            self._leases[request.attempt_id] = ActiveLease(
                attempt_id=lease.attempt_id,
                operation_id=lease.operation_id,
                report_id=lease.report_id,
                task_id=lease.task_id,
                worker_id=lease.worker_id,
                actor_ref=lease.actor_ref,
                fence_token=lease.fence_token,
                spec_ref=lease.spec_ref,
                expires_at=new_exp,
            )
            return LeaseHeartbeatResponse(
                attempt_id=request.attempt_id,
                fence_token=request.fence_token,
                active=True,
                lease_expires_at_utc=new_exp.isoformat(),
                reason="renewed",
            )

    def submit_attempt_outcome(
        self,
        request: SubmitAttemptOutcomeRequest,
        *,
        authenticated_actor_ref: str,
    ) -> ResultEnvelope:
        """Submit outcome via AuthorityService ensuring stale fences and expired attempts fail."""
        with self._lock:
            self.sweep_expired_leases()
            cmd_req = CommandRequest(
                command_id=request.command_id,
                correlation_id=request.correlation_id,
                scope_ref=f"op/{request.operation_id}",
                expected_revisions={
                    f"operation:{request.operation_id}": request.expected_operation_revision
                },
                command_kind=CommandKind.SUBMIT_ATTEMPT_OUTCOME,
                payload={
                    "attempt_id": request.attempt_id,
                    "fence_token": request.fence_token,
                    "outcome": request.outcome,
                },
            )
            res = self._service.submit_command(
                cmd_req,
                authenticated_actor_ref=authenticated_actor_ref,
            )
            if res.status == ResultStatus.ACCEPTED:
                self._leases.pop(request.attempt_id, None)
            return res

    def query_report(self, report_id: str) -> Mapping[str, object] | None:
        return self._service.get_report(report_id)

    def query_report_tasks(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        return self._service.get_report_tasks(report_id)

    def query_report_gaps(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        return self._service.get_report_gaps(report_id)

    def query_report_decisions(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        return self._service.get_report_decisions(report_id)

    def get_health(self) -> dict[str, object]:
        """Return non-sensitive health telemetry and projection watermark."""
        state = self._service.replay_canonical_state()
        return {
            "status": "ok",
            "projection_watermark": state.last_commit_position,
            "active_leases": len(self._leases),
            "default_risk_tier": RiskTier.LOW.value,
        }
