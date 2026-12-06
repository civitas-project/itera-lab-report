"""Remediation regression tests for temp.md §7 durable leases (B1-B4, B7, B9, B11)."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import pytest

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.adapters.transport.auth import CredentialEntry
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultEnvelope, ResultStatus
from itera_lab_report.contracts.worker import (
    ClaimLeaseRequest,
    LeaseHeartbeatRequest,
    LeaseHeartbeatResponse,
    PluginManifestContract,
    PluginTier,
    StageBlobResponse,
    SubmitAttemptOutcomeRequest,
)
from itera_lab_report.domain import (
    AcademicPolicyStatus,
    ActorRole,
    CommandKind,
    DomainError,
    ProtectionDomain,
    RiskTier,
    TaskState,
    canonical_sha256_hex,
)
from itera_lab_report.domain.values import InvalidationDimension
from itera_lab_report.infrastructure.clock import ManualClock, UuidIdGenerator
from itera_lab_report.plugins import PluginExecutionResult, PluginRegistry
from itera_lab_report.services.authority import AuthorityRuntime
from itera_lab_report.services.worker.runner import WorkerRuntime, worker_exit_code

if TYPE_CHECKING:
    from pathlib import Path

    from itera_lab_report.contracts.worker import ClaimLeaseResponse
    from itera_lab_report.plugins import PluginInvocationContext


def _seed(tmp_path: Path):
    db_path = tmp_path / "authority" / "events.sqlite3"
    cas = CasProtectedStore(tmp_path / "authority" / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    clock = ManualClock()
    id_gen = UuidIdGenerator()
    svc = AuthorityService(store, cas, clock, id_gen)
    runtime = AuthorityRuntime(
        service=svc, clock=clock, id_gen=id_gen, supervisor_actor_ref="human_1"
    )

    spec_staged = runtime.stage_protected_bytes(
        b'{"task": "remed"}', domain="workspace", content_type="application/json"
    )
    commands = [
        (
            "c_ws",
            CommandKind.CREATE_WORKSPACE,
            "ws/ws1",
            {},
            {
                "workspace_id": "ws1",
                "owner_actor": "human_1",
                "active_profile_id": "linux-x86_64",
                "grant_expires_at_utc": "2028-01-01T00:00:00+00:00",
                "owner_grant_id": "grant_owner",
            },
        ),
        (
            "c_sem",
            CommandKind.CREATE_SEMESTER,
            "ws/ws1",
            {},
            {"workspace_id": "ws1", "semester_id": "sem1", "label": "2026-1"},
        ),
        (
            "c_course",
            CommandKind.CREATE_COURSE_INSTANCE,
            "ws/ws1/sem/sem1",
            {},
            {
                "semester_id": "sem1",
                "course_instance_id": "crs1",
                "course_key": "computer-networks",
                "plugin_pin": "cn@1.0.0",
                "academic_policy": AcademicPolicyStatus.ALLOWED.value,
            },
        ),
        (
            "c_rep",
            CommandKind.CREATE_REPORT,
            "ws/ws1/sem/sem1/course/crs1",
            {},
            {
                "course_instance_id": "crs1",
                "report_id": "rep1",
                "module_id": "mod1",
                "template_version": "1.0.0",
            },
        ),
        (
            "c_grant_worker",
            CommandKind.ISSUE_GRANT,
            "ws/ws1/sem/sem1/course/crs1/report/rep1",
            {},
            {
                "workspace_id": "ws1",
                "scope_ref": "ws/ws1/sem/sem1/course/crs1/report/rep1",
                "grant_id": "grant_worker",
                "target_actor_ref": "worker_1",
                "role": "worker_node",
                "ops": ["task_execute"],
                "max_risk": "low",
                "expires_at_utc": "2028-01-01T00:00:00+00:00",
            },
        ),
    ]
    for cid, kind, scope, revs, payload in commands:
        res = runtime.submit_command(
            CommandRequest(
                command_id=cid,
                correlation_id="corr_seed",
                scope_ref=scope,
                expected_revisions=revs,
                command_kind=kind,
                payload=payload,
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED, res

    rep_rev = int(runtime.query_report("rep1")["revision"])  # type: ignore[index-arg-type]
    for cid, kind, revs, payload in [
        (
            "c_task",
            CommandKind.ADD_TASK,
            {"report:rep1": rep_rev},
            {
                "report_id": "rep1",
                "task_id": "t1",
                "kind": "verify",
                "risk": RiskTier.LOW.value,
                "dimensions": [InvalidationDimension.SEMANTIC.value],
                "input_fingerprint": "fp1",
            },
        ),
        ("c_ready", CommandKind.REFRESH_TASK_READINESS, {}, {"report_id": "rep1"}),
        (
            "c_op",
            CommandKind.ISSUE_OPERATION_INTENT,
            {"report:rep1": rep_rev + 2},
            {
                "task_id": "t1",
                "operation_id": "op1",
                "capability_name": "produce",
                "idempotent": True,
                "spec_ref": {
                    "ref_id": spec_staged.protected_ref.ref_id,
                    "domain": ProtectionDomain.WORKSPACE.value,
                },
                "spec_sha256": spec_staged.sha256_hex,
                "plugin_id": "computer-networks",
                "plugin_hash": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            },
        ),
    ]:
        res = runtime.submit_command(
            CommandRequest(
                command_id=cid,
                correlation_id="corr_seed",
                scope_ref="ws/ws1/sem/sem1/course/crs1/report/rep1",
                expected_revisions=revs,
                command_kind=kind,
                payload=payload,
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED, res
    return runtime, clock, svc, spec_staged


def _claim(runtime: AuthorityRuntime, *, ttl: int = 60, attempt: str = "att1"):
    return runtime.claim_lease(
        ClaimLeaseRequest(
            command_id=f"claim_{attempt}",
            correlation_id="corr_claim",
            operation_id="op1",
            attempt_id=attempt,
            worker_id="w1",
            expected_operation_revision=1,
            lease_ttl_seconds=ttl,
        ),
        authenticated_actor_ref="worker_1",
    )


@pytest.mark.fault
def test_lease_survives_runtime_restart_and_expires_durably(tmp_path: Path) -> None:
    runtime, clock, svc, _spec = _seed(tmp_path)
    env, lease = _claim(runtime, ttl=60)
    assert env.status == ResultStatus.ACCEPTED
    assert lease is not None

    # Simulate authority restart: fresh runtime over the same service/clock.
    restarted = AuthorityRuntime(
        service=svc, clock=clock, id_gen=UuidIdGenerator(), supervisor_actor_ref="human_1"
    )
    hb = restarted.heartbeat_lease(
        LeaseHeartbeatRequest(
            attempt_id="att1", fence_token=lease.fence_token, worker_id="w1", lease_ttl_seconds=60
        ),
        authenticated_actor_ref="worker_1",
    )
    assert hb.active is True, hb.reason

    # A different actor cannot heartbeat the durable lease.
    hb_foreign = restarted.heartbeat_lease(
        LeaseHeartbeatRequest(
            attempt_id="att1", fence_token=lease.fence_token, worker_id="w1", lease_ttl_seconds=60
        ),
        authenticated_actor_ref="worker_2",
    )
    assert hb_foreign.active is False

    # After expiry, a restarted authority sweeps from durable state alone —
    # startup reconciliation in the constructor already transitions the attempt.
    clock.advance(seconds=3600)
    restarted2 = AuthorityRuntime(
        service=svc, clock=clock, id_gen=UuidIdGenerator(), supervisor_actor_ref="human_1"
    )
    _ = restarted2
    assert svc.replay_canonical_state().tasks["t1"].state == TaskState.OUTCOME_UNKNOWN
    assert svc.replay_canonical_state().attempts["att1"].state.value == "outcome_unknown"


@pytest.mark.fault
def test_submit_after_lease_expiry_is_rejected(tmp_path: Path) -> None:
    runtime, clock, svc, _spec = _seed(tmp_path)
    _env, lease = _claim(runtime, ttl=30)
    assert lease is not None
    artifact = runtime.stage_protected_bytes(b"out", domain="workspace", content_type="text/plain")
    clock.advance(seconds=120)
    res = runtime.submit_attempt_outcome(
        SubmitAttemptOutcomeRequest(
            command_id="sub_expired",
            correlation_id="corr_exp",
            operation_id="op1",
            attempt_id="att1",
            fence_token=lease.fence_token,
            expected_operation_revision=lease.expected_operation_revision,
            outcome="verified",
            artifact_refs=({"ref_id": artifact.protected_ref.ref_id, "domain": "workspace"},),
        ),
        authenticated_actor_ref="worker_1",
    )
    assert res.status != ResultStatus.ACCEPTED
    assert svc.replay_canonical_state().tasks["t1"].state != TaskState.VERIFIED


@pytest.mark.fault
def test_invalidated_attempt_loses_blob_read_immediately(tmp_path: Path) -> None:
    runtime, _clock, svc, spec = _seed(tmp_path)
    _env, lease = _claim(runtime, ttl=600)
    assert lease is not None
    worker_cred = CredentialEntry(
        actor_ref="worker_1",
        role=ActorRole.WORKER_NODE,
        token_id="tok_test",
        token_sha256_bytes=b"x" * 32,
    )
    # Active lease: spec blob readable.
    assert runtime.read_blob_authorized(
        domain="workspace", ref_id=spec.protected_ref.ref_id, actor=worker_cred
    )

    res = runtime.submit_command(
        CommandRequest(
            command_id="inv_1",
            correlation_id="corr_inv",
            scope_ref="ws/ws1/sem/sem1/course/crs1/report/rep1",
            expected_revisions={"report:rep1": svc.get_report("rep1")["revision"]},  # type: ignore[arg-type]
            command_kind=CommandKind.TRIGGER_INVALIDATION,
            payload={
                "report_id": "rep1",
                "root_task_id": "t1",
                "dimension": InvalidationDimension.SEMANTIC.value,
                "new_fingerprint": "fp2",
                "reason": "remediation invalidation",
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert res.status == ResultStatus.ACCEPTED, res
    with pytest.raises(DomainError) as exc:
        runtime.read_blob_authorized(
            domain="workspace", ref_id=spec.protected_ref.ref_id, actor=worker_cred
        )
    assert exc.value.code == "UNAUTHORIZED"


class _FakeTransport:
    """AuthorityTransportPort fake recording heartbeat cadence during execution."""

    def __init__(self, lease: ClaimLeaseResponse) -> None:
        self._lease = lease
        self.heartbeats = 0
        self.submitted: SubmitAttemptOutcomeRequest | None = None
        self._rev = lease.expected_operation_revision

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
        _ = (data, content_type, pin_ttl_seconds, scope_ref, purpose, attempt_id)
        return StageBlobResponse(
            ref_id="pref_fake_out",
            domain=ProtectionDomain(domain),
            pin_id="pin_fake",
            size_bytes=len(data),
            sha256_hex="a" * 64,
        )

    def download_blob(self, *, domain: str, ref_id: str) -> bytes:
        _ = (domain, ref_id)
        return b'{"task": "remed"}'

    def claim_lease(
        self, request: ClaimLeaseRequest
    ) -> tuple[ResultEnvelope | None, ClaimLeaseResponse | None]:
        _ = request
        return None, self._lease

    def heartbeat_lease(self, request: LeaseHeartbeatRequest) -> LeaseHeartbeatResponse:
        _ = request
        self.heartbeats += 1
        self._rev += 1
        return LeaseHeartbeatResponse(
            attempt_id=request.attempt_id,
            fence_token=request.fence_token,
            active=True,
            operation_revision=self._rev,
        )

    def submit_attempt_outcome(self, request: SubmitAttemptOutcomeRequest) -> ResultEnvelope:
        self.submitted = request
        return ResultEnvelope(
            request_id=request.command_id,
            status=ResultStatus.ACCEPTED,
            data={"attempt_id": request.attempt_id, "task_state": "verified"},
        )


@pytest.mark.fault
def test_worker_heartbeats_continuously_during_long_plugin(tmp_path: Path) -> None:
    from itera_lab_report.contracts.worker import ClaimLeaseResponse

    lease = ClaimLeaseResponse(
        attempt_id="att1",
        operation_id="op1",
        report_id="rep1",
        task_id="t1",
        capability_name="produce",
        fence_token=1,
        input_fingerprint="fp1",
        lease_expires_at_utc="2026-06-01T12:01:00+00:00",
        expected_operation_revision=1,
    )
    transport = _FakeTransport(lease)

    def _slow(ctx: PluginInvocationContext) -> PluginExecutionResult:
        time.sleep(0.6)
        return PluginExecutionResult(
            plugin_id="p_slow",
            capability_name=ctx.capability_name,
            outcome="verified",
            output_artifacts={"result.json": b"{}"},
        )

    registry = PluginRegistry(host_platform="linux-x86_64")
    registry.register(
        PluginManifestContract(
            plugin_id="p_slow",
            version="1.0.0",
            api_version="1.0.0",
            plugin_hash=canonical_sha256_hex({"p": "slow"}),
            course_keys=("computer-networks",),
            tier=PluginTier.TIER_0_NATIVE,
            requested_capabilities=("produce",),
            supported_platforms=("linux-x86_64",),
        ),
        _slow,
    )
    worker = WorkerRuntime(
        worker_id="w1",
        transport=transport,  # type: ignore[arg-type]
        plugins=registry,
    )
    outcome = worker.execute_leased_operation(
        operation_id="op1",
        attempt_id="att1",
        expected_operation_revision=1,
        plugin_id="p_slow",
        work_root=tmp_path / "worker",
        granted_capabilities=frozenset({"produce"}),
        lease_ttl_seconds=1,
    )
    assert outcome.claimed is True
    # Heartbeats fired while the plugin was still running (plus the final one).
    assert transport.heartbeats >= 2, transport.heartbeats
    assert transport.submitted is not None
    assert transport.submitted.outcome == "verified"
    assert transport.submitted.artifact_refs == (
        {"ref_id": "pref_fake_out", "domain": "workspace"},
    )
    assert worker_exit_code(outcome) == 0


@pytest.mark.unit
def test_worker_exit_code_matrix() -> None:
    from itera_lab_report.services.worker.runner import WorkerExecutionOutcome

    def outcome(
        *, claimed: bool, status: ResultStatus, task_state: str = ""
    ) -> WorkerExecutionOutcome:
        return WorkerExecutionOutcome(
            claimed=claimed,
            attempt_id="att1",
            fence_token=1 if claimed else None,
            staged_artifacts=(),
            outcome_envelope=ResultEnvelope(
                request_id="r1",
                status=status,
                data={"task_state": task_state} if task_state else {},
            ),
        )

    assert (
        worker_exit_code(outcome(claimed=True, status=ResultStatus.ACCEPTED, task_state="verified"))
        == 0
    )
    assert (
        worker_exit_code(
            outcome(claimed=True, status=ResultStatus.ACCEPTED, task_state="result_candidate")
        )
        == 0
    )
    assert (
        worker_exit_code(outcome(claimed=True, status=ResultStatus.ACCEPTED, task_state="failed"))
        == 5
    )
    assert (
        worker_exit_code(
            outcome(claimed=True, status=ResultStatus.ACCEPTED, task_state="outcome_unknown")
        )
        == 6
    )
    assert worker_exit_code(outcome(claimed=False, status=ResultStatus.BLOCKED)) == 3
    assert worker_exit_code(outcome(claimed=False, status=ResultStatus.CONFLICT)) == 4
    assert worker_exit_code(outcome(claimed=False, status=ResultStatus.REJECTED)) == 2
    assert worker_exit_code(outcome(claimed=True, status=ResultStatus.UNKNOWN)) == 6
