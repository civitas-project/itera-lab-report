"""M1 integration tests for SQLite atomicity, concurrency, CAS pins, corruption, and erasure."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import pytest

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.domain import (
    AcademicPolicyStatus,
    CommandKind,
    DomainError,
    ProtectionDomain,
    ReportState,
)
from itera_lab_report.infrastructure.clock import UuidIdGenerator

if TYPE_CHECKING:
    from pathlib import Path


class _ManualClock:
    def __init__(self, current: str = "2026-12-02T03:00:00+00:00") -> None:
        self.current = current

    def now_utc_iso(self) -> str:
        return self.current


def _make_service(
    tmp_path: Path,
) -> tuple[AuthorityService, SQLiteEventStore, CasProtectedStore, _ManualClock]:
    db_path = tmp_path / "authority.db"
    store = SQLiteEventStore(db_path, wal_mode=True)
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    store.attach_cas_store(cas)
    clock = _ManualClock()
    svc = AuthorityService(store, cas, clock, UuidIdGenerator())
    return svc, store, cas, clock


def _bootstrap_report(svc: AuthorityService) -> None:
    setup = [
        (
            CommandKind.CREATE_WORKSPACE,
            "ws/ws1",
            {
                "workspace_id": "ws1",
                "owner_actor": "human_1",
                "active_profile_id": "linux-x86_64",
                "grant_expires_at_utc": "2027-12-02T00:00:00+00:00",
                "owner_grant_id": "grant_owner",
            },
        ),
        (
            CommandKind.CREATE_SEMESTER,
            "ws/ws1",
            {"workspace_id": "ws1", "semester_id": "sem1", "label": "2026-1"},
        ),
        (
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
            CommandKind.CREATE_REPORT,
            "ws/ws1/sem/sem1/course/c1",
            {
                "course_instance_id": "c1",
                "report_id": "r1",
                "module_id": "mod5",
                "template_version": "b5@1.0.0",
            },
        ),
    ]
    for i, (kind, scope, payload) in enumerate(setup):
        res = svc.submit_command(
            CommandRequest(
                command_id=f"boot_{i}",
                correlation_id="corr_boot",
                scope_ref=scope,
                command_kind=kind,
                payload=payload,
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED


@pytest.mark.integration
def test_atomic_multi_stream_rollback_on_pre_commit_crash(tmp_path: Path) -> None:
    svc, store, _cas, _clock = _make_service(tmp_path)
    _bootstrap_report(svc)
    before_events = len(store.list_events())
    before_wm = store.get_projection_watermark()

    def crash_hook() -> None:
        raise OSError("Simulated power loss before COMMIT")

    with pytest.raises(OSError, match="Simulated power loss"):
        svc.submit_command(
            CommandRequest(
                command_id="cmd_crash",
                correlation_id="corr_crash",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={"report:r1": 1},
                command_kind=CommandKind.ADD_TASK,
                payload={
                    "report_id": "r1",
                    "task_id": "t_lost",
                    "kind": "step",
                    "risk": "low",
                    "dimensions": ["semantic"],
                    "input_fingerprint": "fp1",
                },
            ),
            authenticated_actor_ref="human_1",
            pre_commit_hook=crash_hook,
        )

    assert len(store.list_events()) == before_events
    assert store.get_projection_watermark() == before_wm
    assert svc.get_report_tasks("r1") == ()
    assert store.verify_projections_match_replay()


@pytest.mark.integration
def test_command_dedup_idempotency_and_conflicting_payload_rejection(tmp_path: Path) -> None:
    svc, store, _cas, _clock = _make_service(tmp_path)
    _bootstrap_report(svc)

    req = CommandRequest(
        command_id="cmd_same",
        correlation_id="corr_dedup",
        scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
        expected_revisions={"report:r1": 1},
        command_kind=CommandKind.ADD_TASK,
        payload={
            "report_id": "r1",
            "task_id": "t1",
            "kind": "step",
            "risk": "low",
            "dimensions": ["semantic"],
            "input_fingerprint": "fp1",
        },
    )
    first = svc.submit_command(req, authenticated_actor_ref="human_1")
    second = svc.submit_command(req, authenticated_actor_ref="human_1")
    assert first.status == ResultStatus.ACCEPTED
    assert second.status == ResultStatus.ACCEPTED
    assert first.data == second.data
    assert first.committed_revisions == second.committed_revisions
    assert len(svc.get_report_tasks("r1")) == 1

    conflicting = CommandRequest(
        command_id="cmd_same",
        correlation_id="corr_dedup",
        scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
        expected_revisions={"report:r1": 1},
        command_kind=CommandKind.ADD_TASK,
        payload={
            "report_id": "r1",
            "task_id": "t2_different",
            "kind": "step",
            "risk": "low",
            "dimensions": ["semantic"],
            "input_fingerprint": "fp2",
        },
    )
    conflict_res = svc.submit_command(conflicting, authenticated_actor_ref="human_1")
    assert conflict_res.status == ResultStatus.CONFLICT
    assert conflict_res.diagnostics[0].code == "DUPLICATE_CONFLICT"
    assert store.verify_projections_match_replay()


@pytest.mark.integration
def test_concurrent_same_revision_only_one_wins_while_independent_streams_succeed(
    tmp_path: Path,
) -> None:
    svc, store, _cas, _clock = _make_service(tmp_path)
    _bootstrap_report(svc)

    # Race two commands expecting report:r1 == 1
    results: list[ResultStatus] = []
    barrier = threading.Barrier(2)

    def submit_task(idx: int) -> None:
        barrier.wait()
        res = svc.submit_command(
            CommandRequest(
                command_id=f"race_cmd_{idx}",
                correlation_id="corr_race",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={"report:r1": 1},
                command_kind=CommandKind.ADD_TASK,
                payload={
                    "report_id": "r1",
                    "task_id": f"t_{idx}",
                    "kind": "step",
                    "risk": "low",
                    "dimensions": ["semantic"],
                    "input_fingerprint": "fp",
                },
            ),
            authenticated_actor_ref="human_1",
        )
        results.append(res.status)

    threads = [threading.Thread(target=submit_task, args=(i,)) for i in (1, 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(r.value for r in results) == ["accepted", "conflict"]

    # Add second task and mark both ready, then issue two independent operation intents
    svc.submit_command(
        CommandRequest(
            command_id="add_t2",
            correlation_id="corr_ind",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            expected_revisions={"report:r1": 2},
            command_kind=CommandKind.ADD_TASK,
            payload={
                "report_id": "r1",
                "task_id": "t_ind_2",
                "kind": "step",
                "risk": "low",
                "dimensions": ["semantic"],
                "input_fingerprint": "fp2",
            },
        ),
        authenticated_actor_ref="human_1",
    )
    svc.submit_command(
        CommandRequest(
            command_id="ready_both",
            correlation_id="corr_ind",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            command_kind=CommandKind.REFRESH_TASK_READINESS,
            payload={"report_id": "r1"},
        ),
        authenticated_actor_ref="human_1",
    )
    tasks = svc.get_report_tasks("r1")
    assert len(tasks) == 2
    tids = [str(row["task_id"]) for row in tasks]

    # Issue intents, then concurrently claim independent operation:opA and operation:opB!
    for i, tid in enumerate(tids):
        r_rev = int(svc.get_report("r1")["revision"])  # type: ignore[index, arg-type]
        assert (
            svc.submit_command(
                CommandRequest(
                    command_id=f"issue_{i}",
                    correlation_id="corr_ind",
                    scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                    expected_revisions={"report:r1": r_rev},
                    command_kind=CommandKind.ISSUE_OPERATION_INTENT,
                    payload={
                        "task_id": tid,
                        "operation_id": f"op_{i}",
                        "capability_name": "exec",
                        "idempotent": True,
                    },
                ),
                authenticated_actor_ref="human_1",
            ).status
            == ResultStatus.ACCEPTED
        )

    claim_results: list[ResultStatus] = []
    barrier2 = threading.Barrier(2)

    def claim_op(idx: int) -> None:
        barrier2.wait()
        res = svc.submit_command(
            CommandRequest(
                command_id=f"claim_{idx}",
                correlation_id="corr_ind",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={f"operation:op_{idx}": 1},
                command_kind=CommandKind.CLAIM_ATTEMPT,
                payload={"operation_id": f"op_{idx}", "attempt_id": f"att_{idx}"},
            ),
            authenticated_actor_ref="human_1",
        )
        claim_results.append(res.status)

    c_threads = [threading.Thread(target=claim_op, args=(i,)) for i in (0, 1)]
    for t in c_threads:
        t.start()
    for t in c_threads:
        t.join()

    assert claim_results == [ResultStatus.ACCEPTED, ResultStatus.ACCEPTED]
    assert store.verify_projections_match_replay()


@pytest.mark.integration
def test_cas_blob_before_reference_gc_pin_corruption_and_erasure(tmp_path: Path) -> None:
    svc, store, cas, clock = _make_service(tmp_path)
    _bootstrap_report(svc)

    # Add and verify one task so report can advance to verification_pending
    svc.submit_command(
        CommandRequest(
            command_id="t_add",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            expected_revisions={"report:r1": 1},
            command_kind=CommandKind.ADD_TASK,
            payload={
                "report_id": "r1",
                "task_id": "t1",
                "kind": "exec",
                "risk": "low",
                "dimensions": ["semantic", "evidence"],
                "input_fingerprint": "fp1",
            },
        ),
        authenticated_actor_ref="human_1",
    )
    svc.submit_command(
        CommandRequest(
            command_id="t_ready",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            command_kind=CommandKind.REFRESH_TASK_READINESS,
            payload={"report_id": "r1"},
        ),
        authenticated_actor_ref="human_1",
    )

    # Reject dangling non-staged ProtectedRef
    dangling = svc.submit_command(
        CommandRequest(
            command_id="ev_bad",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            command_kind=CommandKind.ATTACH_EVIDENCE,
            payload={
                "report_id": "r1",
                "task_id": "t1",
                "evidence_id": "ev_bad",
                "evidence_kind": "cli-transcript",
                "capture_origin": "host",
                "protected_ref": {"ref_id": "pref_missing", "domain": "sensitive"},
                "verified": True,
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert dangling.status == ResultStatus.REJECTED

    # Stage sensitive bytes and orphan staging blob; pin protects active staged blob from GC!
    staged_ev = svc.stage_protected_bytes(
        b"authentic-cli-output",
        domain=ProtectionDomain.SENSITIVE,
        content_type="text/plain",
        pin_ttl_seconds=600,
    )
    staged_orphan = svc.stage_protected_bytes(
        b"orphan-crash-bytes",
        domain=ProtectionDomain.WORKSPACE,
        content_type="text/plain",
        pin_ttl_seconds=10,
    )

    # Advance clock by 20s: orphan expires, active pin survives GC!
    clock.current = "2026-12-02T03:00:20+00:00"
    gc_report = svc.run_cas_gc(dry_run=False)
    assert gc_report.pinned_blobs == 1
    assert gc_report.deleted_blobs == 1
    assert cas.read_bytes(staged_ev.protected_ref) == b"authentic-cli-output"
    with pytest.raises(DomainError) as orphan_err:
        cas.read_bytes(staged_orphan.protected_ref)
    assert orphan_err.value.code == "NOT_FOUND"

    # Cross-domain separation: identical bytes in PUBLIC domain stay untouched when SENSITIVE erased
    staged_pub = svc.stage_protected_bytes(
        b"authentic-cli-output",
        domain=ProtectionDomain.PUBLIC,
        content_type="text/plain",
        pin_ttl_seconds=600,
    )
    assert staged_pub.protected_ref.ref_id != staged_ev.protected_ref.ref_id

    # Commit evidence referencing staged_ev
    attach_res = svc.submit_command(
        CommandRequest(
            command_id="ev_ok",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            command_kind=CommandKind.ATTACH_EVIDENCE,
            payload={
                "report_id": "r1",
                "task_id": "t1",
                "evidence_id": "ev_1",
                "evidence_kind": "cli-transcript",
                "capture_origin": "host",
                "protected_ref": {
                    "ref_id": staged_ev.protected_ref.ref_id,
                    "domain": ProtectionDomain.SENSITIVE.value,
                },
                "verified": True,
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert attach_res.status == ResultStatus.ACCEPTED

    # Stage and corrupt a manifest blob on disk -> corruption quarantined and blocks finalization!
    bad_manifest = svc.stage_protected_bytes(
        b'{"manifest":"valid"}',
        domain=ProtectionDomain.WORKSPACE,
        content_type="application/json",
    )
    blob_file = cas.blob_path_for(ProtectionDomain.WORKSPACE, bad_manifest.sha256_hex)
    blob_file.chmod(0o600)
    blob_file.write_bytes(b"corrupted-by-disk-bitrot")

    # Complete task & advance report to verification_pending
    for kind, cid, revs, payload in [
        (
            CommandKind.ISSUE_OPERATION_INTENT,
            "op_i",
            {"report:r1": int(svc.get_report("r1")["revision"])},  # type: ignore[index, arg-type]
            {"task_id": "t1", "operation_id": "op1", "capability_name": "exec", "idempotent": True},
        ),
        (
            CommandKind.CLAIM_ATTEMPT,
            "op_c",
            {"operation:op1": 1},
            {"operation_id": "op1", "attempt_id": "att1"},
        ),
        (
            CommandKind.SUBMIT_ATTEMPT_OUTCOME,
            "op_s",
            {"operation:op1": 2},
            {
                "attempt_id": "att1",
                "fence_token": 1,
                "outcome": "verified",
                "artifact_refs": [
                    {
                        "ref_id": staged_ev.protected_ref.ref_id,
                        "domain": ProtectionDomain.SENSITIVE.value,
                    }
                ],
            },
        ),
        (
            CommandKind.TRANSITION_REPORT,
            "tr_1",
            {"report:r1": int(svc.get_report("r1")["revision"])},  # type: ignore[index, arg-type]
            {"report_id": "r1", "new_state": ReportState.ACTIVE.value},
        ),
        (
            CommandKind.TRANSITION_REPORT,
            "tr_2",
            {"report:r1": int(svc.get_report("r1")["revision"]) + 1},  # type: ignore[index, arg-type]
            {"report_id": "r1", "new_state": ReportState.CANDIDATE.value},
        ),
        (
            CommandKind.TRANSITION_REPORT,
            "tr_3",
            {"report:r1": int(svc.get_report("r1")["revision"]) + 2},  # type: ignore[index, arg-type]
            {"report_id": "r1", "new_state": ReportState.VERIFICATION_PENDING.value},
        ),
    ]:
        res = svc.submit_command(
            CommandRequest(
                command_id=cid,
                correlation_id="c",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions=revs,
                command_kind=kind,
                payload=payload,
            ),
            authenticated_actor_ref="human_1",
        )
        assert res.status == ResultStatus.ACCEPTED, res

    _vg = svc.submit_command(
        CommandRequest(
            command_id="issue_verifier_m1",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            command_kind=CommandKind.ISSUE_GRANT,
            payload={
                "workspace_id": "ws1",
                "scope_ref": "ws/ws1/sem/sem1/course/c1/report/r1",
                "grant_id": "grant_verifier_m1",
                "target_actor_ref": "verifier_1",
                "role": "verifier_actor",
                "ops": ["gate_verdict_record"],
                "max_risk": "critical",
                "expires_at_utc": "2027-12-02T00:00:00+00:00",
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert _vg.status == ResultStatus.ACCEPTED, _vg
    # Durable G3/G4 verdicts bound to current revision + package digest (closure C1).
    _rev_now = int(svc.get_report("r1")["revision"])  # type: ignore[index, arg-type]
    for _vid, _gate, _target in (
        ("v_g3_m1", "G3", "r1"),
        ("v_g4_m1", "G4", "doc_r1"),
    ):
        _gate_rev = svc.replay_canonical_state().stream_revisions.get("gate:r1", 0)
        _vr = svc.submit_command(
            CommandRequest(
                command_id=f"verdict_{_vid}",
                correlation_id="c",
                scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
                expected_revisions={"gate:r1": _gate_rev},
                command_kind=CommandKind.RECORD_GATE_VERDICT,
                payload={
                    "verdict_id": _vid,
                    "report_id": "r1",
                    "gate": _gate,
                    "target_id": _target,
                    "target_revision": _rev_now,
                    "method": "closure-test",
                    "verifier_type": "deterministic",
                    "artifact_digest": staged_pub.sha256_hex,
                    "result": "pass",
                    "diagnostics": [],
                },
            ),
            authenticated_actor_ref="verifier_1",
        )
        assert _vr.status == ResultStatus.ACCEPTED, _vr

    corrupted_fin = svc.submit_command(
        CommandRequest(
            command_id="fin_corrupt",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            expected_revisions={"report:r1": int(svc.get_report("r1")["revision"])},  # type: ignore[index, arg-type]
            command_kind=CommandKind.FINALIZE_REPORT,
            payload={
                "report_id": "r1",
                "release_id": "rel1",
                "manifest_ref": {
                    "ref_id": bad_manifest.protected_ref.ref_id,
                    "domain": ProtectionDomain.WORKSPACE.value,
                },
                "package_ref": {
                    "ref_id": staged_pub.protected_ref.ref_id,
                    "domain": ProtectionDomain.PUBLIC.value,
                },
                "package_sha256": staged_pub.sha256_hex,
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert corrupted_fin.status == ResultStatus.FAILED
    assert corrupted_fin.diagnostics[0].code == "BLOB_CORRUPTED"

    # Valid manifest allows clean finalization!
    good_manifest = svc.stage_protected_bytes(
        b'{"manifest":"valid"}',
        domain=ProtectionDomain.WORKSPACE,
        content_type="application/json",
    )
    good_fin = svc.submit_command(
        CommandRequest(
            command_id="fin_ok",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            expected_revisions={"report:r1": int(svc.get_report("r1")["revision"])},  # type: ignore[index, arg-type]
            command_kind=CommandKind.FINALIZE_REPORT,
            payload={
                "report_id": "r1",
                "release_id": "rel1",
                "manifest_ref": {
                    "ref_id": good_manifest.protected_ref.ref_id,
                    "domain": ProtectionDomain.WORKSPACE.value,
                },
                "package_ref": {
                    "ref_id": staged_pub.protected_ref.ref_id,
                    "domain": ProtectionDomain.PUBLIC.value,
                },
                "package_sha256": staged_pub.sha256_hex,
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert good_fin.status == ResultStatus.ACCEPTED

    # Erase SENSITIVE evidence + record erasure event -> PUBLIC intact, release records lost repro!
    erasure = svc.erase_protected_ref(staged_ev.protected_ref)
    assert erasure.removed_files == 1
    assert cas.read_bytes(staged_pub.protected_ref) == b"authentic-cli-output"
    with pytest.raises(DomainError) as erased_err:
        cas.read_bytes(staged_ev.protected_ref)
    assert erased_err.value.code == "BLOB_ERASED"

    svc.erase_protected_ref(good_manifest.protected_ref)
    erase_cmd_res = svc.submit_command(
        CommandRequest(
            command_id="erase_evt",
            correlation_id="c",
            scope_ref="ws/ws1",
            command_kind=CommandKind.ERASE_PROTECTED_PAYLOAD,
            payload={
                "workspace_id": "ws1",
                "ref_id": good_manifest.protected_ref.ref_id,
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert erase_cmd_res.status == ResultStatus.ACCEPTED
    replayed = store.replay_state()
    assert replayed.releases["rel1"].reproducibility_intact is False
    assert store.rebuild_projections() == replayed.last_commit_position
    assert store.verify_projections_match_replay()
