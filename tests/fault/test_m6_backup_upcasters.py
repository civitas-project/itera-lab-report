"""Backup/restore with erasure-barrier enforcement and event schema upcasters (M6)."""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING

import pytest
from typer.testing import CliRunner

from laprak.adapters.persistence import (
    CasProtectedStore,
    SQLiteEventStore,
    create_consistent_backup,
    restore_backup_with_erasure_barrier,
)
from laprak.application.authority_service import AuthorityService
from laprak.contracts import CommandRequest, ResultStatus
from laprak.domain import (
    AcademicPolicyStatus,
    CommandKind,
    DomainError,
    EventEnvelope,
    EventKind,
    ProtectedRef,
    ProtectionDomain,
    SchemaVersion,
    UpcasterRegistry,
)
from laprak.infrastructure.clock import ManualClock, UuidIdGenerator
from laprak.interfaces.cli.app import app as cli_app

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.fault
def test_backup_restore_enforces_erasure_barrier_against_older_backup(tmp_path: Path) -> None:
    data_dir = tmp_path / "live_data"
    backup_dir = tmp_path / "backup_snap"
    runner = CliRunner()

    assert (
        runner.invoke(
            cli_app,
            ["init", "--workspace-id", "ws1", "--data-dir", str(data_dir), "--json"],
        ).exit_code
        == 0
    )

    db_path = data_dir / "authority.sqlite3"
    cas_root = data_dir / "cas"
    cas = CasProtectedStore(cas_root, db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    clock = ManualClock()
    svc = AuthorityService(store, cas, clock, UuidIdGenerator())

    keep_blob = svc.stage_protected_bytes(
        b"NON_PII_LAB_CONFIG=1",
        domain=ProtectionDomain.WORKSPACE,
        content_type="text/plain",
    )
    pii_blob = svc.stage_protected_bytes(
        b"SECRET_NIM=999888777",
        domain=ProtectionDomain.SENSITIVE,
        content_type="text/plain",
    )
    assert (
        svc.submit_command(
            CommandRequest(
                command_id="c_sem",
                correlation_id="corr1",
                scope_ref="ws/ws1",
                expected_revisions={"workspace:ws1": 1},
                command_kind=CommandKind.CREATE_SEMESTER,
                payload={"workspace_id": "ws1", "semester_id": "sem1", "label": "2026-1"},
            ),
            authenticated_actor_ref="human_operator",
        ).status
        == ResultStatus.ACCEPTED
    )
    assert (
        svc.submit_command(
            CommandRequest(
                command_id="c_crs",
                correlation_id="corr1",
                scope_ref="ws/ws1",
                expected_revisions={},
                command_kind=CommandKind.CREATE_COURSE_INSTANCE,
                payload={
                    "semester_id": "sem1",
                    "course_instance_id": "c1",
                    "course_key": "database",
                    "plugin_pin": "1.0.0",
                    "academic_policy": AcademicPolicyStatus.ALLOWED.value,
                },
            ),
            authenticated_actor_ref="human_operator",
        ).status
        == ResultStatus.ACCEPTED
    )
    assert (
        svc.submit_command(
            CommandRequest(
                command_id="c_rep",
                correlation_id="corr1",
                scope_ref="ws/ws1",
                expected_revisions={},
                command_kind=CommandKind.CREATE_REPORT,
                payload={
                    "course_instance_id": "c1",
                    "report_id": "rep1",
                    "module_id": "m1",
                    "template_version": "1.0.0",
                },
            ),
            authenticated_actor_ref="human_operator",
        ).status
        == ResultStatus.ACCEPTED
    )
    assert (
        svc.submit_command(
            CommandRequest(
                command_id="c_task",
                correlation_id="corr1",
                scope_ref="ws/ws1",
                expected_revisions={"report:rep1": 1},
                command_kind=CommandKind.ADD_TASK,
                payload={
                    "report_id": "rep1",
                    "task_id": "t1",
                    "kind": "verify",
                    "risk": "low",
                    "dimensions": ["semantic"],
                    "input_fingerprint": "fp_1",
                },
            ),
            authenticated_actor_ref="human_operator",
        ).status
        == ResultStatus.ACCEPTED
    )
    # Bind both protected refs into committed events before backup
    assert (
        svc.submit_command(
            CommandRequest(
                command_id="c_ev_keep",
                correlation_id="corr1",
                scope_ref="ws/ws1",
                expected_revisions={},
                command_kind=CommandKind.ATTACH_EVIDENCE,
                payload={
                    "evidence_id": "ev_keep",
                    "report_id": "rep1",
                    "task_id": "t1",
                    "evidence_kind": "config",
                    "capture_origin": "test",
                    "protected_ref": {
                        "ref_id": keep_blob.protected_ref.ref_id,
                        "domain": ProtectionDomain.WORKSPACE.value,
                    },
                    "verified": True,
                },
            ),
            authenticated_actor_ref="human_operator",
        ).status
        == ResultStatus.ACCEPTED
    )
    assert (
        svc.submit_command(
            CommandRequest(
                command_id="c_ev_pii",
                correlation_id="corr1",
                scope_ref="ws/ws1",
                expected_revisions={},
                command_kind=CommandKind.ATTACH_EVIDENCE,
                payload={
                    "evidence_id": "ev_pii",
                    "report_id": "rep1",
                    "task_id": "t1",
                    "evidence_kind": "identity",
                    "capture_origin": "test",
                    "protected_ref": {
                        "ref_id": pii_blob.protected_ref.ref_id,
                        "domain": ProtectionDomain.SENSITIVE.value,
                    },
                    "verified": True,
                },
            ),
            authenticated_actor_ref="human_operator",
        ).status
        == ResultStatus.ACCEPTED
    )

    # 1. Create consistent online backup BEFORE erasing pii_blob!
    bkp_cli = runner.invoke(
        cli_app,
        ["service", "backup", str(backup_dir), "--data-dir", str(data_dir), "--json"],
    )
    assert bkp_cli.exit_code == 0, bkp_cli.stdout
    bkp_json = json.loads(bkp_cli.stdout)
    assert len(bkp_json["cas_blobs"]) == 2

    # 2. Operator erases pii_blob AFTER backup was taken!
    svc.erase_protected_ref(pii_blob.protected_ref)
    assert (
        svc.submit_command(
            CommandRequest(
                command_id="c_erase",
                correlation_id="corr2",
                scope_ref="ws/ws1",
                expected_revisions={},
                command_kind=CommandKind.ERASE_PROTECTED_PAYLOAD,
                payload={"workspace_id": "ws1", "ref_id": pii_blob.protected_ref.ref_id},
            ),
            authenticated_actor_ref="human_operator",
        ).status
        == ResultStatus.ACCEPTED
    )

    # 3. Restore from OLDER backup -> erasure barrier MUST prevent resurrection of pii_blob!
    rst_cli = runner.invoke(
        cli_app,
        ["service", "restore", str(backup_dir), "--data-dir", str(data_dir), "--json"],
    )
    assert rst_cli.exit_code == 0, rst_cli.stdout
    rst_json = json.loads(rst_cli.stdout)
    assert rst_json["projections_verified"] is True
    assert pii_blob.protected_ref.ref_id in rst_json["suppressed_erased_refs"]

    restored_cas = CasProtectedStore(cas_root, db_path)
    # Non-erased blob restored cleanly
    assert restored_cas.read_bytes(keep_blob.protected_ref) == b"NON_PII_LAB_CONFIG=1"
    # Erased PII blob MUST NOT be readable!
    with pytest.raises(DomainError) as gone_exc:
        restored_cas.read_bytes(pii_blob.protected_ref)
    assert gone_exc.value.code == "BLOB_ERASED"


@pytest.mark.fault
def test_corrupted_backup_rejected_before_touching_live_state(tmp_path: Path) -> None:
    live = tmp_path / "live"
    bkp = tmp_path / "bkp"
    db_path = live / "authority.sqlite3"
    cas_root = live / "cas"
    cas = CasProtectedStore(cas_root, db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    svc = AuthorityService(store, cas, ManualClock(), UuidIdGenerator())
    blob = svc.stage_protected_bytes(
        b"important_artifact", domain=ProtectionDomain.WORKSPACE, content_type="text/plain"
    )
    assert (
        svc.submit_command(
            CommandRequest(
                command_id="c1",
                correlation_id="corr1",
                scope_ref="ws/ws1",
                expected_revisions={},
                command_kind=CommandKind.CREATE_WORKSPACE,
                payload={
                    "workspace_id": "ws1",
                    "owner_actor": "human_1",
                    "grant_expires_at_utc": "2030-01-01T00:00:00+00:00",
                    "active_profile_id": "linux-x86_64",
                },
            ),
            authenticated_actor_ref="human_1",
        ).status
        == ResultStatus.ACCEPTED
    )

    manifest = create_consistent_backup(
        db_path=db_path, cas_root=cas_root, backup_dir=bkp, now_utc="2026-12-02T00:00:00+00:00"
    )
    assert manifest.snapshot_position == 2

    # Tamper one backed-up CAS file (backup files retain 0o444 read-only mode)
    first_rel = next(iter(manifest.cas_blobs))
    tamper_target = bkp / "cas_blobs" / first_rel
    tamper_target.chmod(0o644)
    tamper_target.write_bytes(b"TAMPERED_BYTES")

    with pytest.raises(DomainError) as corrupt_exc:
        restore_backup_with_erasure_barrier(
            backup_dir=bkp,
            target_db_path=db_path,
            target_cas_root=cas_root,
            now_utc="2026-12-02T00:01:00+00:00",
        )
    assert corrupt_exc.value.code == "CORRUPT_BACKUP"
    # Live store remains untouched!
    assert cas.read_bytes(blob.protected_ref) == b"important_artifact"


@pytest.mark.fault
def test_legacy_v09_events_in_sqlite_upcast_cleanly_without_mutating_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.sqlite3"
    store = SQLiteEventStore(db_path)

    # Insert historical v0.9.0 rows directly into events log (omitting active_profile_id & policy)
    conn = sqlite3.connect(db_path, timeout=5.0)
    try:
        conn.executemany(
            "INSERT INTO streams (stream_id, revision) VALUES (?, ?)",
            [("workspace:ws1", 2), ("course:c1", 1)],
        )
        conn.executemany(
            "INSERT INTO events (event_id, transaction_id, stream_id, stream_revision, "
            "causation_id, correlation_id, actor_ref, occurred_at_utc, schema_version, "
            "event_kind, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    "ev_1",
                    "tx_1",
                    "workspace:ws1",
                    1,
                    "cmd_1",
                    "corr_1",
                    "human_1",
                    "2026-01-01T00:00:00+00:00",
                    "0.9.0",
                    EventKind.WORKSPACE_CREATED.value,
                    json.dumps({"workspace_id": "ws1", "owner_actor": "human_1"}),
                ),
                (
                    "ev_2",
                    "tx_2",
                    "workspace:ws1",
                    2,
                    "cmd_2",
                    "corr_2",
                    "human_1",
                    "2026-01-01T00:01:00+00:00",
                    "1.0.0",
                    EventKind.SEMESTER_CREATED.value,
                    json.dumps({"semester_id": "sem1", "workspace_id": "ws1", "label": "2026-1"}),
                ),
                (
                    "ev_3",
                    "tx_3",
                    "course:c1",
                    1,
                    "cmd_3",
                    "corr_3",
                    "human_1",
                    "2026-01-01T00:02:00+00:00",
                    "0.9.0",
                    EventKind.COURSE_INSTANCE_CREATED.value,
                    json.dumps(
                        {
                            "course_instance_id": "c1",
                            "semester_id": "sem1",
                            "workspace_id": "ws1",
                            "course_key": "database",
                        }
                    ),
                ),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    wm = store.rebuild_projections()
    assert wm == 3
    state = store.replay_state()
    assert state.workspaces["ws1"].active_profile_id == "linux-x86_64"
    assert state.courses["c1"].academic_policy == AcademicPolicyStatus.UNKNOWN

    # Historical persisted row remains untouched at '0.9.0'
    rconn = sqlite3.connect(db_path)
    vers = [
        r[0] for r in rconn.execute("SELECT schema_version FROM events ORDER BY commit_position")
    ]
    rconn.close()
    assert vers == ["0.9.0", "1.0.0", "0.9.0"]

    # Custom multi-hop upcaster chain v1.0.0 -> v1.1.0 -> v2.0.0 works monotonically
    reg = UpcasterRegistry()
    reg.register(
        event_kind=EventKind.SEMESTER_CREATED,
        from_version=SchemaVersion(1, 0, 0),
        to_version=SchemaVersion(1, 1, 0),
        fn=lambda e: EventEnvelope(
            schema_version=e.schema_version,
            event_id=e.event_id,
            transaction_id=e.transaction_id,
            stream_id=e.stream_id,
            stream_revision=e.stream_revision,
            commit_position=e.commit_position,
            causation_id=e.causation_id,
            correlation_id=e.correlation_id,
            actor_ref=e.actor_ref,
            occurred_at_utc=e.occurred_at_utc,
            event_kind=e.event_kind,
            payload={**e.payload, "step1": True},
        ),
    )
    reg.register(
        event_kind=EventKind.SEMESTER_CREATED,
        from_version=SchemaVersion(1, 1, 0),
        to_version=SchemaVersion(2, 0, 0),
        fn=lambda e: EventEnvelope(
            schema_version=e.schema_version,
            event_id=e.event_id,
            transaction_id=e.transaction_id,
            stream_id=e.stream_id,
            stream_revision=e.stream_revision,
            commit_position=e.commit_position,
            causation_id=e.causation_id,
            correlation_id=e.correlation_id,
            actor_ref=e.actor_ref,
            occurred_at_utc=e.occurred_at_utc,
            event_kind=e.event_kind,
            payload={**e.payload, "step2": True},
        ),
    )
    sem_ev = store.list_events()[1]
    up2 = reg.upcast(sem_ev)
    assert up2.schema_version == SchemaVersion(2, 0, 0)
    assert up2.payload["step1"] is True
    assert up2.payload["step2"] is True
    _ = ProtectedRef
