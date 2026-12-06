"""Stateful single-authority runtime managing commands, leases, and blob access."""

from __future__ import annotations

import contextlib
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
        # Startup reconciliation: leases are durable (claim/heartbeat events),
        # so a restarted authority sweeps attempts that expired while down.
        with contextlib.suppress(DomainError):
            self.sweep_expired_leases()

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
        authenticated_actor_role: ActorRole | None = None,
    ) -> ResultEnvelope:
        """Execute a command atomically via AuthorityService under lock."""
        with self._lock:
            return self._service.submit_command(
                request,
                authenticated_actor_ref=authenticated_actor_ref,
                authenticated_actor_role=authenticated_actor_role,
            )

    def stage_protected_bytes(
        self,
        data: bytes,
        *,
        domain: str,
        content_type: str,
        pin_ttl_seconds: int = 300,
        actor: CredentialEntry | None = None,
        scope_ref: str | None = None,
        purpose: str = "evidence",
        attempt_id: str | None = None,
    ) -> StagedBlobResult:
        """Stage bytes into CAS, enforcing purpose-specific scoped authorization.

        Untrusted transport staging always carries an authenticated actor:
        the purpose maps to a required capability on the scope, and artifact
        staging additionally requires a live lease bound to that actor and
        attempt. The staged reference is durably bound to actor + scope.
        """
        from itera_lab_report.domain.ids import ProtectionDomain
        from itera_lab_report.domain.scopes import authorize_operation

        purpose_ops = {
            "evidence": "evidence_attach",
            "artifact": "task_execute",
            "spec": "task_execute",
            "student": "report_plan",
            "manifest": "report_finalize",
            "package": "report_finalize",
        }
        if purpose not in purpose_ops:
            raise DomainError("VALIDATION_ERROR", f"Unsupported staging purpose {purpose!r}")
        prot_domain = ProtectionDomain(domain)
        with self._lock:
            staged_by = ""
            staged_scope = ""
            if actor is not None:
                if not scope_ref:
                    raise DomainError("UNAUTHORIZED", "scope_ref is required for blob staging")
                from itera_lab_report.domain.values import CapabilityOperation

                state = self._service.replay_canonical_state()
                authorize_operation(
                    state.grants,
                    actor_ref=actor.actor_ref,
                    actor_role_override=actor.role,
                    scope_ref=scope_ref,
                    operation=CapabilityOperation(purpose_ops[purpose]),
                    risk=RiskTier.LOW,
                    now_utc=self._clock.now_utc_iso(),
                )
                if purpose in ("artifact", "spec"):
                    if not attempt_id:
                        raise DomainError(
                            "UNAUTHORIZED",
                            f"Staging purpose {purpose!r} requires attempt_id binding",
                        )
                    att = state.attempts.get(attempt_id)
                    if att is None or att.actor_ref != actor.actor_ref:
                        raise DomainError(
                            "UNAUTHORIZED",
                            "Attempt is not leased to the staging actor",
                        )
                    if att.state not in (AttemptState.LEASED, AttemptState.RUNNING):
                        raise DomainError("UNAUTHORIZED", "Attempt lease is not active for staging")
                    if att.lease_expires_at_utc and parse_utc_timestamp(
                        self._clock.now_utc_iso()
                    ) >= parse_utc_timestamp(att.lease_expires_at_utc):
                        raise DomainError("UNAUTHORIZED", "Attempt lease has expired")
                staged_by = actor.actor_ref
                staged_scope = scope_ref
            return self._service.stage_protected_bytes(
                data,
                domain=prot_domain,
                content_type=content_type,
                pin_ttl_seconds=pin_ttl_seconds,
                staged_by_actor=staged_by,
                staged_scope_ref=staged_scope,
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

            if actor.role in (ActorRole.HUMAN_OPERATOR, ActorRole.SYSTEM_AUTHORITY):
                # Scoped read: the actor needs REPORT_READ on a report that
                # authoritatively references this ref — any-grant is not proof.
                from itera_lab_report.domain.scopes import authorize_report_read

                ref_scopes: set[str] = set()
                for ev in state.evidences.values():
                    if ev.protected_ref.ref_id == ref.ref_id and ev.report_id in state.reports:
                        rep = state.reports[ev.report_id]
                        ref_scopes.add(
                            f"ws/{rep.workspace_id}/sem/{rep.semester_id}/"
                            f"course/{rep.course_instance_id}/report/{rep.report_id}"
                        )
                for op in state.operations.values():
                    if (
                        op.spec_ref is not None
                        and op.spec_ref.ref_id == ref.ref_id
                        and op.report_id in state.reports
                    ):
                        rep = state.reports[op.report_id]
                        ref_scopes.add(
                            f"ws/{rep.workspace_id}/sem/{rep.semester_id}/"
                            f"course/{rep.course_instance_id}/report/{rep.report_id}"
                        )
                for rel in state.releases.values():
                    if (
                        ref.ref_id in (rel.manifest_ref.ref_id, rel.package_ref.ref_id)
                        and rel.report_id in state.reports
                    ):
                        rep = state.reports[rel.report_id]
                        ref_scopes.add(
                            f"ws/{rep.workspace_id}/sem/{rep.semester_id}/"
                            f"course/{rep.course_instance_id}/report/{rep.report_id}"
                        )
                if not ref_scopes:
                    raise DomainError(
                        "UNAUTHORIZED",
                        f"ProtectedRef {ref.ref_id!r} is not referenced by any report",
                    )
                authorized = False
                for scope in ref_scopes:
                    try:
                        authorize_report_read(
                            state.grants,
                            actor_ref=actor.actor_ref,
                            report_scope=scope,
                            now_utc=self._clock.now_utc_iso(),
                        )
                        authorized = True
                        break
                    except DomainError:
                        continue
                if not authorized:
                    raise DomainError(
                        "UNAUTHORIZED",
                        f"Actor {actor.actor_ref!r} lacks report_read on any referencing report",
                    )
                return self._service.read_protected_bytes(ref)

            # Entitlement is derived from durable canonical attempt state, so an
            # invalidated/revoked attempt loses blob access immediately (B11),
            # and a restarted authority honors still-valid leases (B1).
            for att in state.attempts.values():
                if att.state != AttemptState.LEASED or att.actor_ref != actor.actor_ref:
                    continue
                op = state.operations.get(att.operation_id)
                if op is None or op.spec_ref is None:
                    continue
                if op.spec_ref.ref_id != ref.ref_id or op.spec_ref.domain != ref.domain:
                    continue
                if att.lease_expires_at_utc:
                    if parse_utc_timestamp(att.lease_expires_at_utc) <= now:
                        continue
                elif att.attempt_id in self._leases and (
                    self._leases[att.attempt_id].expires_at <= now
                ):
                    continue
                return self._service.read_protected_bytes(ref)

            raise DomainError(
                "UNAUTHORIZED",
                f"Actor {actor.actor_ref!r} has no active leased entitlement for blob {ref_id!r}",
            )

    def sweep_expired_leases(self) -> tuple[str, ...]:
        """Mark overdue LEASED attempts OUTCOME_UNKNOWN via supervisor reconciliation.

        Candidates come from durable attempt state (survives restart) union the
        in-memory lease cache (legacy claims without durable expiry). A lease
        entry is dropped only after the reconciliation is accepted — or when
        the attempt is already terminal — never before (B4).
        """
        now = parse_utc_timestamp(self._clock.now_utc_iso())
        swept: list[str] = []
        with self._lock:
            state = self._service.replay_canonical_state()
            expired: dict[str, str] = {}  # attempt_id -> operation_id
            for att in state.attempts.values():
                if att.state != AttemptState.LEASED:
                    self._leases.pop(att.attempt_id, None)
                    continue
                if (
                    att.lease_expires_at_utc
                    and parse_utc_timestamp(att.lease_expires_at_utc) <= now
                ):
                    expired[att.attempt_id] = att.operation_id
            for aid, lease in self._leases.items():
                if lease.expires_at <= now and aid not in expired:
                    expired[aid] = lease.operation_id
            for aid, operation_id in sorted(expired.items()):
                att = state.attempts.get(aid)
                if att is None or att.state != AttemptState.LEASED:
                    self._leases.pop(aid, None)
                    continue
                op_rev = state.stream_revisions.get(f"operation:{operation_id}", 0)
                req = CommandRequest(
                    command_id=self._id_gen.next_id("sweep"),
                    correlation_id=self._id_gen.next_id("corr"),
                    scope_ref=f"op/{operation_id}",
                    expected_revisions={f"operation:{operation_id}": op_rev},
                    command_kind=CommandKind.RECONCILE_ATTEMPT,
                    payload={
                        "attempt_id": aid,
                        "resolution": "unknown",
                    },
                )
                res = self._service.submit_command(
                    req,
                    authenticated_actor_ref=self._supervisor_actor_ref,
                )
                if res.status == ResultStatus.ACCEPTED:
                    swept.append(aid)
                    self._leases.pop(aid, None)
                    state = self._service.replay_canonical_state()
        return tuple(swept)

    def _gate_blocked_envelope(self, request_id: str, reason: str) -> ResultEnvelope:
        from itera_lab_report.contracts.envelopes import (
            DiagnosticRecord,
            map_domain_error_to_status,
        )

        return ResultEnvelope(
            request_id=request_id,
            status=map_domain_error_to_status("POLICY_BLOCKER"),
            projection_watermark=self._service.replay_canonical_state().last_commit_position,
            diagnostics=(DiagnosticRecord(code="POLICY_BLOCKER", severity="error", reason=reason),),
            blockers=(reason,),
        )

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
            # G0/G1 production wiring (closure IMP-01): admission (grant +
            # pin) and readiness (DAG/upstreams) must pass before claiming.
            # Blocks return a BLOCKED envelope (NEW-02: transport contract),
            # never raise through claim_lease.
            if op is not None and op.report_id in state.reports:
                from itera_lab_report.domain.values import CapabilityOperation
                from itera_lab_report.governance import (
                    GateVerdictStatus,
                    evaluate_admission_gate,
                    evaluate_readiness_gate,
                )

                task_node = state.tasks.get(op.task_id)
                g0 = evaluate_admission_gate(
                    state=state,
                    actor_ref=authenticated_actor_ref,
                    scope_ref=scope,
                    operation=CapabilityOperation.TASK_EXECUTE,
                    risk=task_node.risk if task_node is not None else RiskTier.LOW,
                    now_utc=self._clock.now_utc_iso(),
                    platform_supported=True,
                    plugin_id=op.plugin_id,
                    plugin_hash=op.plugin_hash,
                    verifier_identity=authenticated_actor_ref,
                )
                if g0.result != GateVerdictStatus.PASS:
                    return self._gate_blocked_envelope(
                        request.command_id,
                        "G0 admission gate blocked claim: " + "; ".join(g0.diagnostics),
                    ), None
                if task_node is not None and task_node.state.value == "ready":
                    g1 = evaluate_readiness_gate(
                        state=state,
                        report_id=op.report_id,
                        task_id=op.task_id,
                        verifier_identity=authenticated_actor_ref,
                    )
                    if g1.result != GateVerdictStatus.PASS:
                        return self._gate_blocked_envelope(
                            request.command_id,
                            "G1 readiness gate blocked claim: " + "; ".join(g1.diagnostics),
                        ), None
            pin_payload: dict[str, object] = {}
            if op is not None and op.plugin_id:
                pin_payload = {"plugin_id": op.plugin_id, "plugin_hash": op.plugin_hash}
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
                    "worker_id": request.worker_id,
                    "lease_ttl_seconds": request.lease_ttl_seconds,
                    **pin_payload,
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
            # Idempotent-replay resurrection guard: only a currently LEASED
            # durable attempt bound to this actor/fence yields a live lease.
            durable_att = new_state.attempts.get(request.attempt_id)
            if (
                durable_att is None
                or durable_att.state != AttemptState.LEASED
                or durable_att.fence_token != fence_token
                or (durable_att.actor_ref and durable_att.actor_ref != authenticated_actor_ref)
            ):
                return res, None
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
                spec_sha256=claimed_op.spec_sha256,
                plugin_id=claimed_op.plugin_id,
                plugin_hash=claimed_op.plugin_hash,
                scope_ref=scope,
            )
            return res, lease_resp

    def heartbeat_lease(
        self,
        request: LeaseHeartbeatRequest,
        *,
        authenticated_actor_ref: str,
    ) -> LeaseHeartbeatResponse:
        """Renew a lease durably: actor+fence binding checked against canonical state.

        Renewal is recorded as a HEARTBEAT_ATTEMPT event, so expiry survives
        authority restart; the in-memory cache is only a convenience mirror.
        """
        now = parse_utc_timestamp(self._clock.now_utc_iso())
        with self._lock:
            self.sweep_expired_leases()
            state = self._service.replay_canonical_state()
            att = state.attempts.get(request.attempt_id)

            def inactive(reason: str) -> LeaseHeartbeatResponse:
                return LeaseHeartbeatResponse(
                    attempt_id=request.attempt_id,
                    fence_token=request.fence_token,
                    active=False,
                    reason=reason,
                )

            if att is None:
                self._leases.pop(request.attempt_id, None)
                return inactive("Attempt not found")
            if att.state != AttemptState.LEASED:
                self._leases.pop(request.attempt_id, None)
                return inactive(f"Attempt not active (state={att.state.value})")
            if att.fence_token != request.fence_token:
                return inactive("Stale fence token")
            if att.actor_ref and att.actor_ref != authenticated_actor_ref:
                return inactive("Actor identity mismatch")
            if att.worker_id and att.worker_id != request.worker_id:
                return inactive("Worker identity mismatch")
            if not att.actor_ref:
                # Legacy claim without durable actor binding: fall back to cache.
                lease = self._leases.get(request.attempt_id)
                if lease is None:
                    return inactive("Lease not found or expired")
                if (
                    lease.worker_id != request.worker_id
                    or lease.actor_ref != authenticated_actor_ref
                ):
                    return inactive("Worker or actor identity mismatch")

            op = state.operations[att.operation_id]
            rep = state.reports[op.report_id]
            scope = (
                f"ws/{rep.workspace_id}/sem/{rep.semester_id}/"
                f"course/{rep.course_instance_id}/report/{rep.report_id}"
            )
            cmd_req = CommandRequest(
                command_id=self._id_gen.next_id("heartbeat"),
                correlation_id=self._id_gen.next_id("corr"),
                scope_ref=scope,
                expected_revisions={
                    f"operation:{att.operation_id}": state.stream_revisions[
                        f"operation:{att.operation_id}"
                    ]
                },
                command_kind=CommandKind.HEARTBEAT_ATTEMPT,
                payload={
                    "attempt_id": request.attempt_id,
                    "fence_token": request.fence_token,
                    "worker_id": request.worker_id,
                    "lease_ttl_seconds": request.lease_ttl_seconds,
                },
            )
            res = self._service.submit_command(
                cmd_req,
                authenticated_actor_ref=authenticated_actor_ref,
            )
            if res.status != ResultStatus.ACCEPTED:
                reason = (
                    res.diagnostics[0].reason
                    if res.diagnostics
                    else f"Heartbeat rejected ({res.status.value})"
                )
                return inactive(reason)

            new_state = self._service.replay_canonical_state()
            new_att = new_state.attempts[request.attempt_id]
            new_rev = new_state.stream_revisions[f"operation:{att.operation_id}"]
            new_exp = (
                parse_utc_timestamp(new_att.lease_expires_at_utc)
                if new_att.lease_expires_at_utc
                else now + timedelta(seconds=request.lease_ttl_seconds)
            )
            self._leases[request.attempt_id] = ActiveLease(
                attempt_id=request.attempt_id,
                operation_id=att.operation_id,
                report_id=op.report_id,
                task_id=att.task_id,
                worker_id=request.worker_id,
                actor_ref=authenticated_actor_ref,
                fence_token=request.fence_token,
                spec_ref=op.spec_ref,
                expires_at=new_exp,
            )
            return LeaseHeartbeatResponse(
                attempt_id=request.attempt_id,
                fence_token=request.fence_token,
                active=True,
                lease_expires_at_utc=new_exp.isoformat(),
                reason="renewed",
                operation_revision=new_rev,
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
            # G2 production wiring: acceptance binding must hold pre-submit.
            from itera_lab_report.governance import (
                GateVerdictStatus,
                evaluate_acceptance_gate,
            )

            pre_state = self._service.replay_canonical_state()
            if request.attempt_id in pre_state.attempts:
                g2 = evaluate_acceptance_gate(
                    state=pre_state,
                    attempt_id=request.attempt_id,
                    actor_ref=authenticated_actor_ref,
                    now_utc=self._clock.now_utc_iso(),
                    verifier_identity=authenticated_actor_ref,
                )
                if g2.result != GateVerdictStatus.PASS:
                    from itera_lab_report.contracts.envelopes import (
                        DiagnosticRecord,
                        map_domain_error_to_status,
                    )

                    reason = "G2 acceptance gate blocked submit: " + "; ".join(g2.diagnostics)
                    return ResultEnvelope(
                        request_id=request.command_id,
                        status=map_domain_error_to_status("REVISION_CONFLICT"),
                        projection_watermark=self._service.replay_canonical_state().last_commit_position,
                        diagnostics=(
                            DiagnosticRecord(
                                code="REVISION_CONFLICT", severity="error", reason=reason
                            ),
                        ),
                        blockers=(reason,),
                    )
            # Stamp the authoritative pin from operation state when the caller
            # did not declare one; a declared mismatch is rejected by domain.
            op_state = pre_state.operations.get(request.operation_id)
            plugin_id = request.plugin_id or (op_state.plugin_id if op_state else "")
            plugin_hash = request.plugin_hash or (op_state.plugin_hash if op_state else "")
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
                    "diagnostics": list(request.diagnostics),
                    "artifact_refs": [dict(r) for r in request.artifact_refs],
                    "plugin_id": plugin_id,
                    "plugin_hash": plugin_hash,
                },
            )
            res = self._service.submit_command(
                cmd_req,
                authenticated_actor_ref=authenticated_actor_ref,
            )
            if res.status == ResultStatus.ACCEPTED:
                self._leases.pop(request.attempt_id, None)
            return res

    def query_report(
        self, report_id: str, *, actor: CredentialEntry | None = None
    ) -> Mapping[str, object] | None:
        return self._service.get_report(
            report_id, actor_ref=actor.actor_ref if actor is not None else None
        )

    def query_report_tasks(
        self, report_id: str, *, actor: CredentialEntry | None = None
    ) -> tuple[Mapping[str, object], ...]:
        return self._service.get_report_tasks(
            report_id, actor_ref=actor.actor_ref if actor is not None else None
        )

    def query_report_gaps(
        self, report_id: str, *, actor: CredentialEntry | None = None
    ) -> tuple[Mapping[str, object], ...]:
        return self._service.get_report_gaps(
            report_id, actor_ref=actor.actor_ref if actor is not None else None
        )

    def query_report_decisions(
        self, report_id: str, *, actor: CredentialEntry | None = None
    ) -> tuple[Mapping[str, object], ...]:
        return self._service.get_report_decisions(
            report_id, actor_ref=actor.actor_ref if actor is not None else None
        )

    def query_report_overview(
        self,
        report_id: str,
        *,
        actor: CredentialEntry | None = None,
        changes_since_position: int = 0,
        max_events: int = 25,
        max_bytes: int = 65536,
    ) -> dict[str, object]:
        return self._service.get_report_overview(
            report_id,
            actor_ref=actor.actor_ref if actor is not None else None,
            changes_since_position=changes_since_position,
            max_events=max_events,
            max_bytes=max_bytes,
        )

    def get_health(self) -> dict[str, object]:
        """Return non-sensitive health telemetry and projection watermark."""
        state = self._service.replay_canonical_state()
        return {
            "status": "ok",
            "projection_watermark": state.last_commit_position,
            "active_leases": len(self._leases),
            "default_risk_tier": RiskTier.LOW.value,
        }
