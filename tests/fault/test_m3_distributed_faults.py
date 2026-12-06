"""Fault injection and real-process recovery tests for M3 distributed worker runtime."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from typing import TYPE_CHECKING

import httpx
import pytest

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.adapters.transport import (
    AuthorityClientConfig,
    CredentialRegistry,
    HttpAuthorityClient,
)
from itera_lab_report.adapters.transport.server import run_authority_server
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.contracts.worker import (
    ClaimLeaseRequest,
    LeaseHeartbeatRequest,
    PluginManifestContract,
    PluginTier,
    SubmitAttemptOutcomeRequest,
)
from itera_lab_report.domain import (
    AcademicPolicyStatus,
    ActorRole,
    AttemptState,
    CapabilityOperation,
    CommandKind,
    DomainError,
    ProtectionDomain,
    RiskTier,
    TaskState,
    canonical_sha256_hex,
)
from itera_lab_report.infrastructure.clock import ManualClock, UuidIdGenerator
from itera_lab_report.plugins import BubblewrapSandboxRunner, PluginExecutionResult, PluginRegistry
from itera_lab_report.services.authority import AuthorityRuntime
from itera_lab_report.services.worker import WorkerRuntime

if TYPE_CHECKING:
    from pathlib import Path

    from itera_lab_report.plugins import PluginInvocationContext


def _setup_authority_env(
    tmp_path: Path,
    *,
    plugin_id: str = "itera_lab_report.sandbox.echo",
    plugin_hash: str | None = None,
) -> tuple[AuthorityRuntime, ManualClock, str, str]:
    if plugin_hash is None:
        plugin_hash = canonical_sha256_hex({"id": plugin_id, "v": "1.0.0"})
    db_path = tmp_path / "authority" / "events.sqlite3"
    cas_root = tmp_path / "authority" / "cas"
    cas = CasProtectedStore(cas_root, db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    clock = ManualClock()
    id_gen = UuidIdGenerator()
    svc = AuthorityService(store, cas, clock, id_gen)

    creds = CredentialRegistry()
    human_tok = creds.issue_ephemeral_token(actor_ref="human_1", role=ActorRole.HUMAN_OPERATOR)
    worker_tok = creds.issue_ephemeral_token(actor_ref="worker_1", role=ActorRole.WORKER_NODE)

    runtime = AuthorityRuntime(
        service=svc,
        clock=clock,
        id_gen=id_gen,
        credentials=creds,
        supervisor_actor_ref="human_1",
    )

    spec_staged = runtime.stage_protected_bytes(
        json.dumps({"task": "demo_calc", "subnet": "192.0.2.0/26"}).encode("utf-8"),
        domain="workspace",
        content_type="application/json",
    )

    bootstrap_cmds: list[tuple[str, CommandKind, dict[str, int], dict[str, object]]] = [
        (
            "c_ws",
            CommandKind.CREATE_WORKSPACE,
            {},
            {
                "workspace_id": "ws1",
                "owner_actor": "human_1",
                "grant_expires_at_utc": "2030-01-01T00:00:00+00:00",
                "active_profile_id": "linux-x86_64",
            },
        ),
        (
            "c_grant_w1",
            CommandKind.ISSUE_GRANT,
            {"grants:ws1": 1},
            {
                "workspace_id": "ws1",
                "grant_id": "g_worker1",
                "target_actor_ref": "worker_1",
                "role": ActorRole.WORKER_NODE.value,
                "scope_ref": "ws/ws1",
                "ops": [
                    CapabilityOperation.TASK_EXECUTE.value,
                    CapabilityOperation.EVIDENCE_ATTACH.value,
                ],
                "max_risk": RiskTier.HIGH.value,
                "expires_at_utc": "2030-01-01T00:00:00+00:00",
            },
        ),
        (
            "c_sem",
            CommandKind.CREATE_SEMESTER,
            {"workspace:ws1": 1},
            {"workspace_id": "ws1", "semester_id": "sem1", "label": "2026-1"},
        ),
        (
            "c_course",
            CommandKind.CREATE_COURSE_INSTANCE,
            {},
            {
                "semester_id": "sem1",
                "course_instance_id": "c_cn",
                "course_key": "computer-networks",
                "plugin_pin": "1.0.0",
                "academic_policy": AcademicPolicyStatus.ALLOWED.value,
            },
        ),
        (
            "c_rep",
            CommandKind.CREATE_REPORT,
            {},
            {
                "course_instance_id": "c_cn",
                "report_id": "rep1",
                "module_id": "mod1",
                "template_version": "1.0.0",
            },
        ),
        (
            "c_task",
            CommandKind.ADD_TASK,
            {"report:rep1": 1},
            {
                "report_id": "rep1",
                "task_id": "t1",
                "kind": "verify",
                "risk": RiskTier.LOW.value,
                "dimensions": ["semantic", "render"],
                "input_fingerprint": "fp_v1",
            },
        ),
        ("c_ready", CommandKind.REFRESH_TASK_READINESS, {}, {"report_id": "rep1"}),
        (
            "c_op_idem",
            CommandKind.ISSUE_OPERATION_INTENT,
            {"report:rep1": 3},
            {
                "task_id": "t1",
                "operation_id": "op_idem",
                "capability_name": "produce",
                "idempotent": True,
                "spec_ref": {
                    "ref_id": spec_staged.protected_ref.ref_id,
                    "domain": ProtectionDomain.WORKSPACE.value,
                },
                "plugin_id": plugin_id,
                "plugin_hash": plugin_hash,
            },
        ),
    ]
    for cid, kind, revs, payload in bootstrap_cmds:
        res = runtime.submit_command(
            CommandRequest(
                command_id=cid,
                correlation_id="corr_boot",
                scope_ref="ws/ws1",
                expected_revisions=revs,
                command_kind=kind,
                payload=payload,
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED, (cid, res)

    return runtime, clock, human_tok, worker_tok


@pytest.mark.fault
def test_real_subprocess_worker_over_http_with_bubblewrap_completes_cleanly(tmp_path: Path) -> None:
    runtime, _clock, _human_tok, worker_tok = _setup_authority_env(tmp_path)

    with run_authority_server(runtime, host="127.0.0.1", port=0) as srv:
        env = dict(os.environ)
        env["ITERA_LAB_REPORT_WORKER_TOKEN"] = worker_tok
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "itera_lab_report.services.worker",
                "--url",
                srv.base_url,
                "--token-env",
                "ITERA_LAB_REPORT_WORKER_TOKEN",
                "--worker-id",
                "worker_proc_1",
                "--operation-id",
                "op_idem",
                "--attempt-id",
                "att_proc_1",
                "--expected-op-rev",
                "1",
                "--work-dir",
                str(tmp_path / "worker_scratch"),
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=15.0,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        parsed = json.loads(proc.stdout.strip())
        assert parsed["claimed"] is True
        assert parsed["fence_token"] == 1
        assert parsed["status"] == ResultStatus.ACCEPTED.value

    final_state = runtime.service.replay_canonical_state()
    assert final_state.tasks["t1"].state == TaskState.VERIFIED
    assert final_state.attempts["att_proc_1"].state == AttemptState.ACCEPTED


@pytest.mark.fault
def test_worker_sigkill_lease_expiry_reconcile_and_late_fenced_rejection(tmp_path: Path) -> None:
    runtime, clock, _human_tok, worker_tok = _setup_authority_env(tmp_path)
    # Also add a non-idempotent task + op for reconciliation test
    state = runtime.service.replay_canonical_state()
    rep_rev = state.stream_revisions["report:rep1"]
    for cid, kind, revs, payload in [
        (
            "c_task_ni",
            CommandKind.ADD_TASK,
            {"report:rep1": rep_rev},
            {
                "report_id": "rep1",
                "task_id": "t_nonidem",
                "kind": "external",
                "risk": RiskTier.MEDIUM.value,
                "dimensions": ["semantic"],
                "input_fingerprint": "fp_ni",
            },
        ),
        ("c_ready_ni", CommandKind.REFRESH_TASK_READINESS, {}, {"report_id": "rep1"}),
        (
            "c_op_ni",
            CommandKind.ISSUE_OPERATION_INTENT,
            {"report:rep1": rep_rev + 2},
            {
                "task_id": "t_nonidem",
                "operation_id": "op_nonidem",
                "capability_name": "produce",
                "idempotent": False,
            },
        ),
    ]:
        assert (
            runtime.submit_command(
                CommandRequest(
                    command_id=cid,
                    correlation_id="corr_ni",
                    scope_ref="ws/ws1",
                    expected_revisions=revs,
                    command_kind=kind,
                    payload=payload,
                ),
                authenticated_actor_ref="human_1",
            ).status
            == ResultStatus.ACCEPTED
        )

    with run_authority_server(runtime, host="127.0.0.1", port=0) as srv:
        env = dict(os.environ)
        env["ITERA_LAB_REPORT_WORKER_TOKEN"] = worker_tok
        # Launch real subprocess that claims lease and stalls before submit, then SIGKILL it
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "itera_lab_report.services.worker",
                "--url",
                srv.base_url,
                "--token-env",
                "ITERA_LAB_REPORT_WORKER_TOKEN",
                "--worker-id",
                "worker_crash",
                "--operation-id",
                "op_nonidem",
                "--attempt-id",
                "att_crash_1",
                "--expected-op-rev",
                "1",
                "--lease-ttl",
                "10",
                "--work-dir",
                str(tmp_path / "crash_scratch"),
                "--pre-submit-delay",
                "30.0",
            ],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        # Wait briefly until att_crash_1 appears LEASED in authority state
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if "att_crash_1" in runtime.service.replay_canonical_state().attempts:
                break
            time.sleep(0.05)
        assert "att_crash_1" in runtime.service.replay_canonical_state().attempts
        proc.kill()
        proc.wait(timeout=5.0)

        # Advance clock past lease TTL -> authority sweep transitions attempt to OUTCOME_UNKNOWN
        clock.advance(seconds=15.0)
        swept = runtime.sweep_expired_leases()
        assert swept == ("att_crash_1",)
        assert runtime.service.replay_canonical_state().tasks["t_nonidem"].state == (
            TaskState.OUTCOME_UNKNOWN
        )

        # Non-idempotent attempt in outcome_unknown cannot be re-claimed without reconciliation.
        with HttpAuthorityClient(
            AuthorityClientConfig(base_url=srv.base_url, bearer_token=worker_tok)
        ) as cli:
            op_rev = runtime.service.replay_canonical_state().stream_revisions[
                "operation:op_nonidem"
            ]
            rej, _ = cli.claim_lease(
                ClaimLeaseRequest(
                    command_id="reclaim_blind",
                    correlation_id="corr_ni2",
                    operation_id="op_nonidem",
                    attempt_id="att_blind_2",
                    worker_id="worker_1",
                    expected_operation_revision=op_rev,
                )
            )
            assert rej is not None
            assert rej.status == ResultStatus.BLOCKED

            # Late outcome carrying expired fence_token=1 fails with conflict.
            stale_sub = cli.submit_attempt_outcome(
                SubmitAttemptOutcomeRequest(
                    command_id="late_fenced",
                    correlation_id="corr_ni2",
                    operation_id="op_nonidem",
                    attempt_id="att_crash_1",
                    fence_token=1,
                    expected_operation_revision=op_rev,
                    outcome="verified",
                )
            )
            assert stale_sub.status == ResultStatus.CONFLICT

        # Human reconciles non-idempotent attempt back to PENDING -> READY -> fence 2
        rec_res = runtime.submit_command(
            CommandRequest(
                command_id="rec_ni",
                correlation_id="corr_rec",
                scope_ref="ws/ws1",
                expected_revisions={"operation:op_nonidem": op_rev},
                command_kind=CommandKind.RECONCILE_ATTEMPT,
                payload={"attempt_id": "att_crash_1", "resolution": "retryable"},
            ),
            authenticated_actor_ref="human_1",
        )
        assert rec_res.status == ResultStatus.ACCEPTED
        assert (
            runtime.submit_command(
                CommandRequest(
                    command_id="ref_ni",
                    correlation_id="corr_rec",
                    scope_ref="ws/ws1",
                    expected_revisions={},
                    command_kind=CommandKind.REFRESH_TASK_READINESS,
                    payload={"report_id": "rep1"},
                ),
                authenticated_actor_ref="human_1",
            ).status
            == ResultStatus.ACCEPTED
        )

        # Now idempotent retry succeeds on fence=2
        op_rev2 = runtime.service.replay_canonical_state().stream_revisions["operation:op_nonidem"]
        with HttpAuthorityClient(
            AuthorityClientConfig(base_url=srv.base_url, bearer_token=worker_tok)
        ) as cli:
            _err, lease2 = cli.claim_lease(
                ClaimLeaseRequest(
                    command_id="claim_2",
                    correlation_id="corr_rec",
                    operation_id="op_nonidem",
                    attempt_id="att_crash_2",
                    worker_id="worker_1",
                    expected_operation_revision=op_rev2,
                )
            )
            assert lease2 is not None
            assert lease2.fence_token == 2
            staged_out = cli.stage_blob(
                b"reconciled-output",
                domain="workspace",
                content_type="text/plain",
                scope_ref=lease2.scope_ref,
            )
            done2 = cli.submit_attempt_outcome(
                SubmitAttemptOutcomeRequest(
                    command_id="sub_2",
                    correlation_id="corr_rec",
                    operation_id="op_nonidem",
                    attempt_id="att_crash_2",
                    fence_token=2,
                    expected_operation_revision=lease2.expected_operation_revision,
                    outcome="verified",
                    artifact_refs=(
                        {"ref_id": staged_out.ref_id, "domain": staged_out.domain.value},
                    ),
                )
            )
            assert done2.status == ResultStatus.ACCEPTED
    assert runtime.service.replay_canonical_state().tasks["t_nonidem"].state == TaskState.VERIFIED


@pytest.mark.fault
def test_invalidation_mid_run_cancels_heartbeat_and_blocks_stale_fence(tmp_path: Path) -> None:
    runtime, _clock, _human_tok, worker_tok = _setup_authority_env(tmp_path)

    with (
        run_authority_server(runtime, host="127.0.0.1", port=0) as srv,
        HttpAuthorityClient(
            AuthorityClientConfig(base_url=srv.base_url, bearer_token=worker_tok)
        ) as cli,
    ):
        err, lease1 = cli.claim_lease(
            ClaimLeaseRequest(
                command_id="clm_1",
                correlation_id="corr_inv",
                operation_id="op_idem",
                attempt_id="att_1",
                worker_id="w1",
                expected_operation_revision=1,
            )
        )
        assert err is None
        assert lease1 is not None

        # Upstream invalidation occurs while worker runs!
        rep_rev = runtime.service.replay_canonical_state().stream_revisions["report:rep1"]
        inv = runtime.submit_command(
            CommandRequest(
                command_id="inv_1",
                correlation_id="corr_inv",
                scope_ref="ws/ws1",
                expected_revisions={"report:rep1": rep_rev},
                command_kind=CommandKind.TRIGGER_INVALIDATION,
                payload={
                    "report_id": "rep1",
                    "root_task_id": "t1",
                    "dimension": "semantic",
                    "new_fingerprint": "fp_v2",
                },
            ),
            authenticated_actor_ref="human_1",
        )
        assert inv.status == ResultStatus.ACCEPTED

        # Worker heartbeat discovers lease is no longer active
        hb = cli.heartbeat_lease(
            LeaseHeartbeatRequest(
                attempt_id="att_1",
                fence_token=lease1.fence_token,
                worker_id="w1",
            )
        )
        assert hb.active is False

        # Invalidated attempt att_1 cannot commit outcomes after lease revocation.
        late = cli.submit_attempt_outcome(
            SubmitAttemptOutcomeRequest(
                command_id="late_inv",
                correlation_id="corr_inv",
                operation_id="op_idem",
                attempt_id="att_1",
                fence_token=lease1.fence_token,
                expected_operation_revision=lease1.expected_operation_revision,
                outcome="verified",
            )
        )
        assert late.status == ResultStatus.CONFLICT


@pytest.mark.fault
def test_transport_interruption_maps_cleanly_to_outcome_unknown(tmp_path: Path) -> None:
    runtime, _clock, _human_tok, worker_tok = _setup_authority_env(
        tmp_path,
        plugin_id="p.native",
        plugin_hash=canonical_sha256_hex({"p": "native"}),
    )

    # Custom httpx transport succeeds claim/download/heartbeat/stage then raises Timeout on outcome!
    class _DroppingTransport(httpx.BaseTransport):
        def __init__(self, real_transport: httpx.BaseTransport) -> None:
            self._real = real_transport

        def handle_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/outcome"):
                raise httpx.ReadTimeout("Simulated TCP partition during submit", request=request)
            return self._real.handle_request(request)

    plugins = PluginRegistry()
    manifest = PluginManifestContract(
        plugin_id="p.native",
        version="1.0.0",
        api_version="1.0.0",
        plugin_hash=canonical_sha256_hex({"p": "native"}),
        course_keys=("computer-networks",),
        tier=PluginTier.TIER_0_NATIVE,
        requested_capabilities=("produce",),
    )

    def _ok_handler(ctx: PluginInvocationContext) -> PluginExecutionResult:
        _ = ctx
        return PluginExecutionResult(
            plugin_id="p.native",
            capability_name="produce",
            outcome="verified",
            output_artifacts={"out.txt": b"ok"},
        )

    plugins.register(manifest, _ok_handler)

    with run_authority_server(runtime, host="127.0.0.1", port=0) as srv:
        real_transport = httpx.HTTPTransport()
        cli = HttpAuthorityClient(
            AuthorityClientConfig(base_url=srv.base_url, bearer_token=worker_tok),
            transport=_DroppingTransport(real_transport),
        )
        worker = WorkerRuntime(
            worker_id="w_drop",
            transport=cli,
            plugins=plugins,
            sandbox=BubblewrapSandboxRunner(),
        )
        with pytest.raises(DomainError) as exc_info:
            worker.execute_leased_operation(
                operation_id="op_idem",
                attempt_id="att_drop_1",
                expected_operation_revision=1,
                plugin_id="p.native",
                work_root=tmp_path / "drop_work",
                granted_capabilities=frozenset({"produce"}),
            )
        assert exc_info.value.code == "OUTCOME_UNKNOWN"
        cli.close()
        real_transport.close()
