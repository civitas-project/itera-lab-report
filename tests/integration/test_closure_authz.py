"""Closure C4: exact dedup reauthorization (B10), capability staging (B16)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.adapters.transport.auth import CredentialEntry
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.domain import (
    AcademicPolicyStatus,
    ActorRole,
    CommandKind,
    DomainError,
    ProtectionDomain,
)
from itera_lab_report.infrastructure.clock import ManualClock, UuidIdGenerator
from itera_lab_report.services.authority import AuthorityRuntime

if TYPE_CHECKING:
    from pathlib import Path

SCOPE = "ws/ws1/sem/sem1/course/c1/report/r1"
NOW = "2026-12-02T03:00:00+00:00"


def _seed(tmp_path: Path):
    db_path = tmp_path / "authority" / "events.sqlite3"
    cas = CasProtectedStore(tmp_path / "authority" / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    clock = ManualClock()
    svc = AuthorityService(store, cas, clock, UuidIdGenerator())
    runtime = AuthorityRuntime(service=svc, clock=clock, id_gen=UuidIdGenerator())
    for cid, kind, scope, payload in [
        (
            "c_ws",
            CommandKind.CREATE_WORKSPACE,
            "ws/ws1",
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
            {
                "workspace_id": "ws1",
                "semester_id": "sem1",
                "label": "2026-1",
            },
        ),
        (
            "c_course",
            CommandKind.CREATE_COURSE_INSTANCE,
            "ws/ws1/sem/sem1",
            {
                "semester_id": "sem1",
                "course_instance_id": "c1",
                "course_key": "computer-networks",
                "plugin_pin": "cn@1.0.0",
                "academic_policy": AcademicPolicyStatus.ALLOWED.value,
            },
        ),
        (
            "c_rep",
            CommandKind.CREATE_REPORT,
            "ws/ws1/sem/sem1/course/c1",
            {
                "course_instance_id": "c1",
                "report_id": "r1",
                "module_id": "mod1",
                "template_version": "1.0.0",
            },
        ),
    ]:
        res = svc.submit_command(
            CommandRequest(
                command_id=cid,
                correlation_id="corr",
                scope_ref=scope,
                command_kind=kind,
                payload=payload,
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED, res
    return svc, runtime, cas


def _issue(svc: AuthorityService, gid: str, actor: str, ops: list[str]) -> None:
    res = svc.submit_command(
        CommandRequest(
            command_id=f"issue_{gid}",
            correlation_id="corr",
            scope_ref=SCOPE,
            command_kind=CommandKind.ISSUE_GRANT,
            payload={
                "workspace_id": "ws1",
                "scope_ref": SCOPE,
                "grant_id": gid,
                "target_actor_ref": actor,
                "role": "human_operator",
                "ops": ops,
                "max_risk": "critical",
                "expires_at_utc": "2028-01-01T00:00:00+00:00",
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert res.status == ResultStatus.ACCEPTED, res


@pytest.mark.integration
def test_dedup_replay_requires_exact_capability_not_any_live_grant(tmp_path: Path) -> None:
    svc, _runtime, _cas = _seed(tmp_path)
    _issue(svc, "grant_plan", "actor_a", ["report_plan"])

    req = CommandRequest(
        command_id="cmd_task_a",
        correlation_id="corr",
        scope_ref=SCOPE,
        expected_revisions={"report:r1": 1},
        command_kind=CommandKind.ADD_TASK,
        payload={
            "report_id": "r1",
            "task_id": "t_a",
            "kind": "step",
            "risk": "low",
            "dimensions": ["semantic"],
            "input_fingerprint": "fp1",
        },
    )
    first = svc.submit_command(req, authenticated_actor_ref="actor_a")
    assert first.status == ResultStatus.ACCEPTED, first
    retry = svc.submit_command(req, authenticated_actor_ref="actor_a")
    assert retry.status == ResultStatus.ACCEPTED, retry

    # Revoke the exact capability; replace with an unrelated live grant.
    revoke = svc.submit_command(
        CommandRequest(
            command_id="revoke_plan",
            correlation_id="corr",
            scope_ref=SCOPE,
            command_kind=CommandKind.REVOKE_GRANT,
            payload={"workspace_id": "ws1", "grant_id": "grant_plan"},
        ),
        authenticated_actor_ref="human_1",
    )
    assert revoke.status == ResultStatus.ACCEPTED, revoke
    _issue(svc, "grant_readonly", "actor_a", ["report_read"])

    replay = svc.submit_command(req, authenticated_actor_ref="actor_a")
    assert replay.status != ResultStatus.ACCEPTED, replay


@pytest.mark.integration
def test_staging_requires_capability_specific_grant(tmp_path: Path) -> None:
    _svc, runtime, _cas = _seed(tmp_path)
    _issue(_svc, "grant_readonly2", "reader_1", ["report_read"])
    reader = CredentialEntry(
        actor_ref="reader_1",
        role=ActorRole.HUMAN_OPERATOR,
        token_id="tok_reader",
        token_sha256_bytes=b"r" * 32,
    )
    with pytest.raises(DomainError) as exc:
        runtime.stage_protected_bytes(
            b"bytes",
            domain="workspace",
            content_type="text/plain",
            actor=reader,
            scope_ref=SCOPE,
            purpose="evidence",
        )
    assert exc.value.code == "UNAUTHORIZED"

    owner = CredentialEntry(
        actor_ref="human_1",
        role=ActorRole.HUMAN_OPERATOR,
        token_id="tok_owner",
        token_sha256_bytes=b"o" * 32,
    )
    staged = runtime.stage_protected_bytes(
        b"bytes",
        domain="workspace",
        content_type="text/plain",
        actor=owner,
        scope_ref=SCOPE,
        purpose="evidence",
    )
    assert staged.protected_ref.domain == ProtectionDomain.WORKSPACE


@pytest.mark.integration
def test_remote_overview_parity_and_scope_denial(tmp_path: Path) -> None:
    from itera_lab_report.adapters.transport import AuthorityClientConfig, HttpAuthorityClient
    from itera_lab_report.adapters.transport.server import run_authority_server
    from itera_lab_report.interfaces.sdk import IteraLabReportClient

    _svc, runtime, _cas = _seed(tmp_path)
    # human_2 has no grants at all.
    human_tok = runtime.credentials.issue_ephemeral_token(
        actor_ref="human_1", role=ActorRole.HUMAN_OPERATOR
    )
    foreign_tok = runtime.credentials.issue_ephemeral_token(
        actor_ref="human_2", role=ActorRole.HUMAN_OPERATOR
    )
    with run_authority_server(runtime, host="127.0.0.1", port=0) as srv:
        transport = HttpAuthorityClient(
            AuthorityClientConfig(base_url=srv.base_url, bearer_token=human_tok)
        )
        remote = IteraLabReportClient(remote_transport=transport, actor_ref="human_1")
        overview = remote.get_report_overview("r1", max_events=10, max_bytes=4096)
        assert overview.report_id == "r1"
        assert overview.projection_watermark >= 4
        for ev in overview.changes_since_events:
            payload = ev.get("payload")
            payload_report = payload.get("report_id") if isinstance(payload, dict) else None
            assert ev.get("stream_id") == "report:r1" or payload_report == "r1"
        transport.close()

        foreign = HttpAuthorityClient(
            AuthorityClientConfig(base_url=srv.base_url, bearer_token=foreign_tok)
        )
        remote_foreign = IteraLabReportClient(remote_transport=foreign, actor_ref="human_2")
        with pytest.raises(DomainError):
            remote_foreign.get_report_overview("r1")
        foreign.close()


@pytest.mark.integration
def test_fabricated_artifact_refs_cannot_verify_task(tmp_path: Path) -> None:
    """CRIT-02: artifact_refs must be staged refs, never caller-invented ids."""
    from itera_lab_report.contracts.worker import ClaimLeaseRequest, SubmitAttemptOutcomeRequest
    from itera_lab_report.domain import canonical_sha256_hex

    svc, runtime, _cas = _seed(tmp_path)
    # Task + ready + intent with pin (mirror lease seed flow).
    spec = runtime.stage_protected_bytes(
        b'{"task": "crit02"}', domain="workspace", content_type="application/json"
    )
    rev = int(svc.get_report("r1")["revision"])  # type: ignore[index-arg-type]
    for cid, kind, revs, payload in [
        (
            "t_task",
            CommandKind.ADD_TASK,
            {"report:r1": rev},
            {
                "report_id": "r1",
                "task_id": "t1",
                "kind": "verify",
                "risk": "low",
                "dimensions": ["semantic"],
                "input_fingerprint": "fp1",
            },
        ),
        ("t_ready", CommandKind.REFRESH_TASK_READINESS, {}, {"report_id": "r1"}),
        (
            "t_op",
            CommandKind.ISSUE_OPERATION_INTENT,
            {"report:r1": rev + 2},
            {
                "task_id": "t1",
                "operation_id": "op1",
                "capability_name": "produce",
                "idempotent": True,
                "spec_ref": {"ref_id": spec.protected_ref.ref_id, "domain": "workspace"},
                "spec_sha256": spec.sha256_hex,
                "plugin_id": "computer-networks",
                "plugin_hash": canonical_sha256_hex({"p": "crit02"}),
            },
        ),
    ]:
        res = svc.submit_command(
            CommandRequest(
                command_id=cid,
                correlation_id="corr",
                scope_ref=SCOPE,
                expected_revisions=revs,
                command_kind=kind,
                payload=payload,
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED, res
    _issue(svc, "grant_worker_crit", "worker_1", ["task_execute"])
    # worker grant issued above is human_operator role; domain authorize uses ops only.
    env, lease = runtime.claim_lease(
        ClaimLeaseRequest(
            command_id="claim_crit",
            correlation_id="corr",
            operation_id="op1",
            attempt_id="att1",
            worker_id="w1",
            expected_operation_revision=1,
            lease_ttl_seconds=600,
        ),
        authenticated_actor_ref="worker_1",
    )
    assert env.status == ResultStatus.ACCEPTED, env
    assert lease is not None
    res = runtime.submit_attempt_outcome(
        SubmitAttemptOutcomeRequest(
            command_id="sub_fake",
            correlation_id="corr",
            operation_id="op1",
            attempt_id="att1",
            fence_token=lease.fence_token,
            expected_operation_revision=lease.expected_operation_revision,
            outcome="verified",
            artifact_refs=({"ref_id": "pref_never_staged", "domain": "workspace"},),
        ),
        authenticated_actor_ref="worker_1",
    )
    assert res.status != ResultStatus.ACCEPTED, res
    assert svc.replay_canonical_state().tasks["t1"].state.value != "verified"


@pytest.mark.integration
def test_cli_fresh_target_restore_refused_without_ack(tmp_path: Path) -> None:
    """CRIT-04: CLI must check freshness BEFORE opening/creating the bundle."""
    from typer.testing import CliRunner

    from itera_lab_report.infrastructure.bootstrap import backup_authority
    from itera_lab_report.interfaces.cli.app import app as cli_app
    from itera_lab_report.interfaces.sdk import IteraLabReportClient

    src_dir = tmp_path / "srcdata"
    client = IteraLabReportClient.from_data_dir(src_dir, actor_ref="human_1")
    assert client.create_workspace(workspace_id="ws1").status == ResultStatus.ACCEPTED
    backup_dir = tmp_path / "backup1"
    backup_authority(src_dir, backup_dir)

    runner = CliRunner()
    fresh_dir = tmp_path / "freshdata"
    res = runner.invoke(
        cli_app,
        ["service", "restore", str(backup_dir), "--data-dir", str(fresh_dir), "--json"],
    )
    assert res.exit_code != 0, res.stdout
    assert "SECURITY_ERROR" in res.stdout, res.stdout
    assert not (fresh_dir / "authority.sqlite3").exists()

    ok = runner.invoke(
        cli_app,
        [
            "service",
            "restore",
            str(backup_dir),
            "--data-dir",
            str(fresh_dir),
            "--fresh-target-erasure-ack",
            "--json",
        ],
    )
    assert ok.exit_code == 0, ok.stdout
    assert (fresh_dir / "authority.sqlite3").exists()


@pytest.mark.integration
def test_claim_gate_block_returns_envelope_not_exception(tmp_path: Path) -> None:
    """NEW-02: G0/G1 blocks on claim return a BLOCKED envelope, not a raise."""
    from itera_lab_report.contracts.worker import ClaimLeaseRequest

    _svc, runtime, _cas = _seed(tmp_path)
    env, lease = runtime.claim_lease(
        ClaimLeaseRequest(
            command_id="claim_stranger",
            correlation_id="corr",
            operation_id="op_missing",
            attempt_id="att_x",
            worker_id="w1",
            expected_operation_revision=1,
            lease_ttl_seconds=60,
        ),
        authenticated_actor_ref="stranger_1",
    )
    assert lease is None
    assert env.status != ResultStatus.ACCEPTED
