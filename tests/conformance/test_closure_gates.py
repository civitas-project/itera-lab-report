"""Closure C1: persistent authoritative G3/G4 verdicts gate finalization (B12/B23/B35)."""

from __future__ import annotations

from pathlib import Path

import pytest

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultEnvelope, ResultStatus
from itera_lab_report.contracts.worker import ClaimLeaseRequest, SubmitAttemptOutcomeRequest
from itera_lab_report.domain import (
    AcademicPolicyStatus,
    CommandKind,
    DomainError,
    ProtectionDomain,
)
from itera_lab_report.domain.values import InvalidationDimension, ReportState, RiskTier
from itera_lab_report.infrastructure.clock import ManualClock, UuidIdGenerator
from itera_lab_report.services.authority import AuthorityRuntime

SCOPE = "ws/ws1/sem/sem1/course/crs1/report/rep1"


def _seed(tmp_path: Path):
    db_path = tmp_path / "authority" / "events.sqlite3"
    cas = CasProtectedStore(tmp_path / "authority" / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    clock = ManualClock()
    svc = AuthorityService(store, cas, clock, UuidIdGenerator())
    runtime = AuthorityRuntime(service=svc, clock=clock, id_gen=UuidIdGenerator())
    spec = runtime.stage_protected_bytes(
        b'{"task": "closure"}', domain="workspace", content_type="application/json"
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
            SCOPE,
            {},
            {
                "workspace_id": "ws1",
                "scope_ref": SCOPE,
                "grant_id": "grant_worker",
                "target_actor_ref": "worker_1",
                "role": "worker_node",
                "ops": ["task_execute"],
                "max_risk": "low",
                "expires_at_utc": "2028-01-01T00:00:00+00:00",
            },
        ),
        (
            "c_grant_verifier",
            CommandKind.ISSUE_GRANT,
            SCOPE,
            {},
            {
                "workspace_id": "ws1",
                "scope_ref": SCOPE,
                "grant_id": "grant_verifier",
                "target_actor_ref": "verifier_1",
                "role": "verifier_actor",
                "ops": ["gate_verdict_record"],
                "max_risk": "critical",
                "expires_at_utc": "2028-01-01T00:00:00+00:00",
            },
        ),
    ]
    for cid, kind, scope, revs, payload in commands:
        res = runtime.submit_command(
            CommandRequest(
                command_id=cid,
                correlation_id="corr",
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
                    "ref_id": spec.protected_ref.ref_id,
                    "domain": ProtectionDomain.WORKSPACE.value,
                },
                "spec_sha256": spec.sha256_hex,
                "plugin_id": "computer-networks",
                "plugin_hash": "a" * 64,
            },
        ),
    ]:
        res = runtime.submit_command(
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
    return runtime, svc, clock


def _verify_task(runtime: AuthorityRuntime) -> None:
    env, lease = runtime.claim_lease(
        ClaimLeaseRequest(
            command_id="claim1",
            correlation_id="corr",
            operation_id="op1",
            attempt_id="att1",
            worker_id="w1",
            expected_operation_revision=1,
            lease_ttl_seconds=600,
        ),
        authenticated_actor_ref="worker_1",
    )
    assert env.status == ResultStatus.ACCEPTED
    assert lease is not None
    artifact = runtime.stage_protected_bytes(b"out", domain="workspace", content_type="text/plain")
    res = runtime.submit_attempt_outcome(
        SubmitAttemptOutcomeRequest(
            command_id="sub1",
            correlation_id="corr",
            operation_id="op1",
            attempt_id="att1",
            fence_token=lease.fence_token,
            expected_operation_revision=lease.expected_operation_revision,
            outcome="verified",
            artifact_refs=({"ref_id": artifact.protected_ref.ref_id, "domain": "workspace"},),
        ),
        authenticated_actor_ref="worker_1",
    )
    assert res.status == ResultStatus.ACCEPTED, res


def _to_verification_pending(runtime: AuthorityRuntime, svc: AuthorityService) -> None:
    for i, target in enumerate(
        (ReportState.ACTIVE, ReportState.CANDIDATE, ReportState.VERIFICATION_PENDING)
    ):
        rev = int(svc.get_report("rep1")["revision"])  # type: ignore[index-arg-type]
        res = runtime.submit_command(
            CommandRequest(
                command_id=f"tr{i}",
                correlation_id="corr",
                scope_ref=SCOPE,
                expected_revisions={"report:rep1": rev},
                command_kind=CommandKind.TRANSITION_REPORT,
                payload={"report_id": "rep1", "new_state": target.value},
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED, res


def _record_verdict(
    svc: AuthorityService,
    *,
    vid: str,
    gate: str,
    target_id: str,
    target_revision: int,
    artifact_digest: str,
    verifier_type: str = "deterministic",
    result: str = "pass",
    actor: str = "verifier_1",
) -> ResultEnvelope:
    state = svc.replay_canonical_state()
    gate_rev = state.stream_revisions.get("gate:rep1", 0)
    return svc.submit_command(
        CommandRequest(
            command_id=f"verdict_{vid}",
            correlation_id="corr",
            scope_ref=SCOPE,
            expected_revisions={"gate:rep1": gate_rev},
            command_kind=CommandKind.RECORD_GATE_VERDICT,
            payload={
                "verdict_id": vid,
                "report_id": "rep1",
                "gate": gate,
                "target_id": target_id,
                "target_revision": target_revision,
                "method": "closure-test",
                "verifier_type": verifier_type,
                "artifact_digest": artifact_digest,
                "result": result,
                "diagnostics": [],
            },
        ),
        authenticated_actor_ref=actor,
    )


def _finalize(
    svc: AuthorityService, package_sha: str, *, cid: str = "fin1"
) -> tuple[ResultEnvelope, str]:
    rev = int(svc.get_report("rep1")["revision"])  # type: ignore[index-arg-type]
    manifest = svc.stage_protected_bytes(
        b'{"manifest": true}',
        domain=ProtectionDomain.WORKSPACE,
        content_type="application/json",
    )
    package = svc.stage_protected_bytes(
        b"package-bytes", domain=ProtectionDomain.PUBLIC, content_type="application/zip"
    )
    assert package.sha256_hex == package_sha or package_sha == ""
    res = svc.submit_command(
        CommandRequest(
            command_id=cid,
            correlation_id="corr",
            scope_ref=SCOPE,
            expected_revisions={"report:rep1": rev},
            command_kind=CommandKind.FINALIZE_REPORT,
            payload={
                "report_id": "rep1",
                "release_id": "rel1",
                "manifest_ref": {"ref_id": manifest.protected_ref.ref_id, "domain": "workspace"},
                "package_ref": {"ref_id": package.protected_ref.ref_id, "domain": "public"},
                "package_sha256": package.sha256_hex,
            },
        ),
        authenticated_actor_ref="human_1",
    )
    return res, package.sha256_hex


@pytest.mark.conformance
def test_finalize_requires_durable_g3_g4_pass_verdicts(tmp_path: Path) -> None:
    runtime, svc, _clock = _seed(tmp_path)
    _verify_task(runtime)
    _to_verification_pending(runtime, svc)
    rev = int(svc.get_report("rep1")["revision"])  # type: ignore[index-arg-type]

    # Without any recorded gate verdicts, finalization must be blocked even
    # though tasks/guards otherwise pass.
    res, pkg_sha = _finalize(svc, "")
    assert res.status != ResultStatus.ACCEPTED

    # Manual attestation PASS verdicts do not satisfy the independent-verdict
    # requirement.
    g3 = _record_verdict(
        svc,
        vid="v_g3_manual",
        gate="G3",
        target_id="rep1",
        target_revision=rev,
        artifact_digest=pkg_sha,
        verifier_type="manual_attestation",
    )
    assert g3.status == ResultStatus.ACCEPTED, g3
    res2, _ = _finalize(svc, pkg_sha, cid="fin2")
    assert res2.status != ResultStatus.ACCEPTED

    # Deterministic G3 + G4 PASS bound to revision and package digest succeed.
    for vid, gate, target in (("v_g3", "G3", "rep1"), ("v_g4", "G4", "doc_rep1")):
        r = _record_verdict(
            svc, vid=vid, gate=gate, target_id=target, target_revision=rev, artifact_digest=pkg_sha
        )
        assert r.status == ResultStatus.ACCEPTED, r
    res3, _ = _finalize(svc, pkg_sha, cid="fin3")
    assert res3.status == ResultStatus.ACCEPTED, res3


@pytest.mark.conformance
def test_gate_verdict_stale_or_foreign_cannot_finalize(tmp_path: Path) -> None:
    runtime, svc, _clock = _seed(tmp_path)
    _verify_task(runtime)
    _to_verification_pending(runtime, svc)
    rev = int(svc.get_report("rep1")["revision"])  # type: ignore[index-arg-type]
    _res, pkg_sha = _finalize(svc, "", cid="fin_probe")
    # Stale revision verdicts are recorded but cannot authorize finalization.
    r = _record_verdict(
        svc,
        vid="v_stale",
        gate="G3",
        target_id="rep1",
        target_revision=rev - 1,
        artifact_digest=pkg_sha,
    )
    assert r.status == ResultStatus.ACCEPTED, r
    r4 = _record_verdict(
        svc,
        vid="v_g4ok",
        gate="G4",
        target_id="doc_rep1",
        target_revision=rev,
        artifact_digest=pkg_sha,
    )
    assert r4.status == ResultStatus.ACCEPTED, r4
    res, _ = _finalize(svc, pkg_sha, cid="fin_stale")
    assert res.status != ResultStatus.ACCEPTED
    # Foreign target verdict cannot substitute.
    r5 = _record_verdict(
        svc,
        vid="v_foreign",
        gate="G3",
        target_id="other_report",
        target_revision=rev,
        artifact_digest=pkg_sha,
    )
    assert r5.status == ResultStatus.ACCEPTED, r5
    res2, _ = _finalize(svc, pkg_sha, cid="fin_foreign")
    assert res2.status != ResultStatus.ACCEPTED


# --- C5 tier-0 / sandbox / verifier (appended closure coverage) ---


@pytest.mark.conformance
def test_tier0_cooperative_cancellation_stops_handler(tmp_path: Path) -> None:
    import time

    from itera_lab_report.contracts.worker import PluginManifestContract, PluginTier, ResourceLimits
    from itera_lab_report.domain import canonical_sha256_hex
    from itera_lab_report.plugins import (
        PluginExecutionResult,
        PluginInvocationContext,
        PluginRegistry,
    )

    def _coop(ctx: PluginInvocationContext) -> PluginExecutionResult:
        from itera_lab_report.plugins import PluginExecutionResult

        deadline = time.time() + 5
        while time.time() < deadline:
            if ctx.should_cancel():
                raise TimeoutError("cooperatively cancelled")
            time.sleep(0.02)
        return PluginExecutionResult(
            plugin_id="p_coop", capability_name="verify", outcome="verified"
        )

    reg = PluginRegistry(host_platform="linux-x86_64")
    reg.register(
        PluginManifestContract(
            plugin_id="p_coop",
            version="1.0.0",
            api_version="1.0.0",
            plugin_hash=canonical_sha256_hex({"p": "coop"}),
            course_keys=("database",),
            tier=PluginTier.TIER_0_NATIVE,
            requested_capabilities=("verify",),
            supported_platforms=("linux-x86_64",),
            resource_limits=ResourceLimits(max_wall_seconds=0.2),
        ),
        _coop,
    )
    start = time.time()
    res = reg.invoke(
        "p_coop",
        "verify",
        attempt_id="a1",
        operation_id="o1",
        granted_capabilities=frozenset({"verify"}),
        input_bytes={},
        attempt_root=tmp_path / "att_coop",
    )
    elapsed = time.time() - start
    assert res.outcome == "failed"
    assert elapsed < 2.0
    assert any("wall-clock" in d for d in res.diagnostics)


@pytest.mark.conformance
def test_tier0_unstoppable_handler_poisons_attempt_root(tmp_path: Path) -> None:
    import threading
    import time

    from itera_lab_report.contracts.worker import PluginManifestContract, PluginTier, ResourceLimits
    from itera_lab_report.domain import canonical_sha256_hex
    from itera_lab_report.plugins import (
        PluginExecutionResult,
        PluginInvocationContext,
        PluginRegistry,
    )

    stop = threading.Event()

    def _stubborn(ctx: PluginInvocationContext) -> PluginExecutionResult:
        _ = ctx
        while not stop.is_set():
            time.sleep(0.02)
        return PluginExecutionResult(
            plugin_id="p_stub", capability_name="verify", outcome="verified"
        )

    reg = PluginRegistry(host_platform="linux-x86_64")
    reg.register(
        PluginManifestContract(
            plugin_id="p_stub",
            version="1.0.0",
            api_version="1.0.0",
            plugin_hash=canonical_sha256_hex({"p": "stub"}),
            course_keys=("database",),
            tier=PluginTier.TIER_0_NATIVE,
            requested_capabilities=("verify",),
            supported_platforms=("linux-x86_64",),
            resource_limits=ResourceLimits(max_wall_seconds=0.2),
        ),
        _stubborn,
    )
    root = tmp_path / "att_stub"
    res = reg.invoke(
        "p_stub",
        "verify",
        attempt_id="a1",
        operation_id="o1",
        granted_capabilities=frozenset({"verify"}),
        input_bytes={},
        attempt_root=root,
    )
    assert res.outcome == "failed"
    assert any("not stopped" in d for d in res.diagnostics)
    # Same attempt root is poisoned while the thread lives.
    with pytest.raises(DomainError) as exc:
        reg.invoke(
            "p_stub",
            "verify",
            attempt_id="a2",
            operation_id="o1",
            granted_capabilities=frozenset({"verify"}),
            input_bytes={},
            attempt_root=root,
        )
    assert exc.value.code == "POLICY_BLOCKER"
    stop.set()
    time.sleep(0.3)


@pytest.mark.conformance
def test_sandbox_retained_output_is_bounded_under_flood(tmp_path: Path) -> None:
    import shutil

    from itera_lab_report.contracts.worker import ResourceLimits
    from itera_lab_report.plugins import BubblewrapSandboxRunner
    from itera_lab_report.ports.isolation import SandboxExecutionSpec

    if shutil.which("/usr/bin/python3") is None and not Path("/usr/bin/python3").exists():
        pytest.skip("no host /usr/bin/python3 inside sandbox binds")
    work = tmp_path / "sbwork"
    work.mkdir()
    spec = SandboxExecutionSpec(
        command=(
            "/usr/bin/python3",
            "-c",
            "import sys; sys.stdout.write('x' * 8_000_000); sys.stdout.flush()",
        ),
        work_dir=work,
        limits=ResourceLimits(max_wall_seconds=20, max_output_bytes=100_000),
    )
    res = BubblewrapSandboxRunner().run(spec)
    assert len(res.stdout) <= 100_000
    assert res.truncated is True


@pytest.mark.conformance
def test_finalize_not_blocked_by_unrelated_erased_evidence(tmp_path: Path) -> None:
    """NEW-03: IMP-08 adapter check is per-task; unrelated erased evidence
    must not block finalization when the task has other bound evidence."""
    svc_runtime = _seed(tmp_path)
    runtime, svc, _clock = svc_runtime
    _verify_task(runtime)
    # Attach an extra verified evidence, then erase its blob physically.
    extra = svc.stage_protected_bytes(
        b"extra-evidence", domain=ProtectionDomain.WORKSPACE, content_type="text/plain"
    )
    res = svc.submit_command(
        CommandRequest(
            command_id="ev_extra",
            correlation_id="corr",
            scope_ref=SCOPE,
            command_kind=CommandKind.ATTACH_EVIDENCE,
            payload={
                "report_id": "rep1",
                "task_id": "t1",
                "evidence_id": "ev_extra",
                "evidence_kind": "note",
                "capture_origin": "test",
                "protected_ref": {"ref_id": extra.protected_ref.ref_id, "domain": "workspace"},
                "verified": True,
                "verifier_type": "independent_human_review",
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert res.status == ResultStatus.ACCEPTED, res
    svc.erase_protected_ref(extra.protected_ref)  # physical CAS erasure only

    _to_verification_pending(runtime, svc)
    rev = int(svc.get_report("rep1")["revision"])  # type: ignore[index-arg-type]
    _probe, pkg_sha = _finalize(svc, "", cid="fin_probe2")
    for vid, gate, target in (("vx_g3", "G3", "rep1"), ("vx_g4", "G4", "doc_rep1")):
        r = _record_verdict(
            svc, vid=vid, gate=gate, target_id=target, target_revision=rev, artifact_digest=pkg_sha
        )
        assert r.status == ResultStatus.ACCEPTED, r
    res2, _ = _finalize(svc, pkg_sha, cid="fin_extra_ok")
    assert res2.status == ResultStatus.ACCEPTED, res2


@pytest.mark.conformance
def test_claim_gate_block_returns_envelope_not_exception(tmp_path: Path) -> None:
    """NEW-02: G0 block on an existing operation returns envelope, no raise."""
    from itera_lab_report.contracts.worker import ClaimLeaseRequest

    runtime, _svc, _clock = _seed(tmp_path)
    env, lease = runtime.claim_lease(
        ClaimLeaseRequest(
            command_id="claim_stranger2",
            correlation_id="corr",
            operation_id="op1",
            attempt_id="att_stranger",
            worker_id="w1",
            expected_operation_revision=1,
            lease_ttl_seconds=60,
        ),
        authenticated_actor_ref="stranger_1",
    )
    assert lease is None
    assert env.status == ResultStatus.BLOCKED, env


@pytest.mark.conformance
def test_finalize_dedup_retry_after_success_is_idempotent(tmp_path: Path) -> None:
    """NEW-A: legitimate FINALIZE retry must replay, not fail recheck."""
    runtime, svc, _clock = _seed(tmp_path)
    _verify_task(runtime)
    _to_verification_pending(runtime, svc)
    rev = int(svc.get_report("rep1")["revision"])  # type: ignore[index-arg-type]
    _probe, pkg_sha = _finalize(svc, "", cid="fin_probe3")
    for vid, gate, target in (("vr_g3", "G3", "rep1"), ("vr_g4", "G4", "doc_rep1")):
        r = _record_verdict(
            svc, vid=vid, gate=gate, target_id=target, target_revision=rev, artifact_digest=pkg_sha
        )
        assert r.status == ResultStatus.ACCEPTED, r
    # First finalize with a captured request so the retry is byte-identical.
    manifest = svc.stage_protected_bytes(
        b'{"manifest": true}', domain=ProtectionDomain.WORKSPACE, content_type="application/json"
    )
    package = svc.stage_protected_bytes(
        b"package-bytes", domain=ProtectionDomain.PUBLIC, content_type="application/zip"
    )
    # package_sha must match recorded verdicts: restage identical bytes yields
    # a different ref but same digest; verdicts bound by digest still hold.
    assert package.sha256_hex == pkg_sha
    req = CommandRequest(
        command_id="fin_retry",
        correlation_id="corr",
        scope_ref=SCOPE,
        expected_revisions={"report:rep1": rev},
        command_kind=CommandKind.FINALIZE_REPORT,
        payload={
            "report_id": "rep1",
            "release_id": "rel_retry",
            "manifest_ref": {"ref_id": manifest.protected_ref.ref_id, "domain": "workspace"},
            "package_ref": {"ref_id": package.protected_ref.ref_id, "domain": "public"},
            "package_sha256": package.sha256_hex,
        },
    )
    first = svc.submit_command(req, authenticated_actor_ref="human_1")
    assert first.status == ResultStatus.ACCEPTED, first
    retry = svc.submit_command(req, authenticated_actor_ref="human_1")
    assert retry.status == ResultStatus.ACCEPTED, retry
    assert (
        retry.data.get("deduplicated") in (True, "true")
        or retry.projection_watermark == first.projection_watermark
    )
