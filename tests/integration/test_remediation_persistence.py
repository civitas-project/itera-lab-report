"""Remediation regression tests for temp.md §5 transactional persistence (P1-01..P1-15)."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import stat
import subprocess
import sys
import textwrap
from typing import TYPE_CHECKING

import pytest

from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.adapters.persistence.backup import (
    create_consistent_backup,
    restore_backup_with_erasure_barrier,
)
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.domain import AcademicPolicyStatus, CommandKind, DomainError
from itera_lab_report.domain.ids import ProtectionDomain
from itera_lab_report.domain.values import canonical_sha256_hex
from itera_lab_report.infrastructure.clock import UuidIdGenerator

if TYPE_CHECKING:
    from pathlib import Path

NOW = "2026-12-02T03:00:00+00:00"


class _Clock:
    def now_utc_iso(self) -> str:
        return NOW


def _make(tmp_path: Path):
    db_path = tmp_path / "authority.db"
    store = SQLiteEventStore(db_path, wal_mode=True)
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    store.attach_cas_store(cas)
    svc = AuthorityService(store, cas, _Clock(), UuidIdGenerator())
    return svc, store, cas, db_path


def _bootstrap(svc: AuthorityService) -> None:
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
        assert res.status == ResultStatus.ACCEPTED, res


def _stage(
    svc: AuthorityService, data: bytes, domain: ProtectionDomain = ProtectionDomain.SENSITIVE
):
    return svc.stage_protected_bytes(data, domain=domain, content_type="text/plain")


@pytest.mark.integration
def test_p1_07_backup_restore_preserves_shared_digest_survivor(tmp_path: Path) -> None:
    svc, _store, _cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    a = _stage(svc, b"shared-payload")
    b = _stage(svc, b"shared-payload")
    assert a.sha256_hex == b.sha256_hex
    assert a.protected_ref.ref_id != b.protected_ref.ref_id
    svc.erase_protected_ref(a.protected_ref)

    backup_dir = tmp_path / "backup"
    create_consistent_backup(
        db_path=db_path, cas_root=tmp_path / "cas", backup_dir=backup_dir, now_utc=NOW
    )
    target_db = tmp_path / "restored" / "authority.db"
    target_cas = tmp_path / "restored" / "cas"
    restore_backup_with_erasure_barrier(
        backup_dir=backup_dir,
        target_db_path=target_db,
        target_cas_root=target_cas,
        now_utc=NOW,
        fresh_target_erasure_ack=True,
    )
    cas2 = CasProtectedStore(target_cas, target_db)
    assert cas2.read_bytes(b.protected_ref) == b"shared-payload"
    with pytest.raises(DomainError) as exc:
        cas2.read_bytes(a.protected_ref)
    assert exc.value.code == "BLOB_ERASED"


@pytest.mark.integration
def test_p1_09_failed_backup_preserves_previous_and_destination_guard(tmp_path: Path) -> None:
    svc, _store, cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    staged = _stage(svc, b"live-bytes")
    backup_dir = tmp_path / "backup"
    create_consistent_backup(
        db_path=db_path, cas_root=tmp_path / "cas", backup_dir=backup_dir, now_utc=NOW
    )
    manifest_before = (backup_dir / "backup_manifest.json").read_bytes()
    db_before = (backup_dir / "authority.sqlite3").read_bytes()

    # Corrupt the live blob: next backup must fail without destroying the old one.
    blob = cas.blob_path_for(ProtectionDomain.SENSITIVE, staged.sha256_hex)
    blob.chmod(0o600)
    blob.write_bytes(b"corrupted")
    with pytest.raises(DomainError):
        create_consistent_backup(
            db_path=db_path, cas_root=tmp_path / "cas", backup_dir=backup_dir, now_utc=NOW
        )
    assert (backup_dir / "backup_manifest.json").read_bytes() == manifest_before
    assert (backup_dir / "authority.sqlite3").read_bytes() == db_before

    # Backup destination colliding with live CAS directory is refused.
    with pytest.raises(DomainError) as exc:
        create_consistent_backup(
            db_path=db_path, cas_root=tmp_path / "cas", backup_dir=tmp_path / "cas", now_utc=NOW
        )
    assert exc.value.code == "SECURITY_ERROR"


@pytest.mark.integration
def test_p1_12_restore_rejects_traversal_manifest(tmp_path: Path) -> None:
    svc, _store, _cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    _stage(svc, b"payload-12")
    backup_dir = tmp_path / "backup"
    create_consistent_backup(
        db_path=db_path, cas_root=tmp_path / "cas", backup_dir=backup_dir, now_utc=NOW
    )
    sentinel = tmp_path / "evil.txt"
    sentinel.write_text("sentinel", encoding="utf-8")

    manifest_path = backup_dir / "backup_manifest.json"
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw["cas_blobs"] = {"../../evil.txt": hashlib.sha256(b"sentinel").hexdigest()}
    raw["bundle_sha256"] = canonical_sha256_hex(
        {
            "manifest_version": raw["manifest_version"],
            "snapshot_position": raw["snapshot_position"],
            "sqlite_sha256": raw["sqlite_sha256"],
            "cas_blobs": raw["cas_blobs"],
            "erased_ref_ids": sorted(raw["erased_ref_ids"]),
        }
    )
    manifest_path.write_text(json.dumps(raw, indent=2, sort_keys=True), encoding="utf-8")

    with pytest.raises(DomainError) as exc:
        restore_backup_with_erasure_barrier(
            backup_dir=backup_dir,
            target_db_path=tmp_path / "restored" / "authority.db",
            target_cas_root=tmp_path / "restored" / "cas",
            now_utc=NOW,
        )
    assert exc.value.code == "CORRUPT_BACKUP"
    assert sentinel.read_text(encoding="utf-8") == "sentinel"


@pytest.mark.integration
def test_p1_11_erasure_barrier_survives_restore_rebuild(tmp_path: Path) -> None:
    svc, _store, _cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    staged = _stage(svc, b"to-erase-later")
    backup_dir = tmp_path / "backup"
    create_consistent_backup(
        db_path=db_path, cas_root=tmp_path / "cas", backup_dir=backup_dir, now_utc=NOW
    )
    # Erase AFTER backup: barrier exists only on the live host DB.
    svc.erase_protected_ref(staged.protected_ref)

    # Restore over the same host DB (which holds the post-backup barrier):
    # rebuild must not wipe the barrier from the projection.
    restore_backup_with_erasure_barrier(
        backup_dir=backup_dir,
        target_db_path=db_path,
        target_cas_root=tmp_path / "cas",
        now_utc=NOW,
    )
    conn = sqlite3.connect(db_path)
    try:
        rows = {str(r[0]) for r in conn.execute("SELECT ref_id FROM proj_erased_refs")}
    finally:
        conn.close()
    assert staged.protected_ref.ref_id in rows
    cas_restored = CasProtectedStore(tmp_path / "cas", db_path)
    with pytest.raises(DomainError) as exc:
        cas_restored.read_bytes(staged.protected_ref)
    assert exc.value.code == "BLOB_ERASED"


@pytest.mark.integration
def test_p1_14_projection_verification_detects_tampering(tmp_path: Path) -> None:
    svc, store, _cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    _stage(svc, b"verify-bytes")
    assert store.verify_projections_match_replay() is True

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO proj_gaps (gap_id, report_id, severity, reason, "
            "impacted_task_ids_json, status, waivable) "
            "VALUES ('gap_bogus', 'r1', 'hard_blocker', 'tampered', '[]', 'open', 0)"
        )
        conn.commit()
    finally:
        conn.close()
    assert store.verify_projections_match_replay() is False


@pytest.mark.integration
def test_p1_15_cas_permissions_are_owner_only(tmp_path: Path) -> None:
    svc, _store, cas, _db_path = _make(tmp_path)
    staged = _stage(svc, b"secret-bytes")
    for directory in (tmp_path / "cas", tmp_path / "cas" / "staging", tmp_path / "cas" / "blobs"):
        mode = stat.S_IMODE(directory.stat().st_mode)
        assert mode & 0o077 == 0, (directory, oct(mode))
    blob = cas.blob_path_for(ProtectionDomain.SENSITIVE, staged.sha256_hex)
    assert stat.S_IMODE(blob.stat().st_mode) & 0o077 == 0


@pytest.mark.integration
def test_p1_04_quarantine_keeps_shared_blob_for_other_refs(tmp_path: Path) -> None:
    svc, _store, cas, _db_path = _make(tmp_path)
    a = _stage(svc, b"shared-corrupt-me")
    _b = _stage(svc, b"shared-corrupt-me")
    blob = cas.blob_path_for(ProtectionDomain.SENSITIVE, a.sha256_hex)
    blob.chmod(0o600)
    blob.write_bytes(b"bitrot")
    with pytest.raises(DomainError) as exc:
        cas.read_bytes(a.protected_ref)
    assert exc.value.code == "BLOB_CORRUPTED"
    # The only physical copy must not be moved away from the surviving ref.
    assert blob.is_file()


@pytest.mark.integration
def test_p1_10_failed_restore_preserves_live_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc, _store, cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    staged = _stage(svc, b"live-marker-bytes")
    backup_dir = tmp_path / "backup"
    create_consistent_backup(
        db_path=db_path, cas_root=tmp_path / "cas", backup_dir=backup_dir, now_utc=NOW
    )
    # Live state advances after backup.
    res = svc.submit_command(
        CommandRequest(
            command_id="c_sem2",
            correlation_id="c",
            scope_ref="ws/ws1",
            command_kind=CommandKind.CREATE_SEMESTER,
            payload={"workspace_id": "ws1", "semester_id": "sem2", "label": "2026-2"},
        ),
        authenticated_actor_ref="human_1",
    )
    assert res.status == ResultStatus.ACCEPTED

    calls = {"n": 0}

    def _boom_copy2(src: str | Path, dst: str | Path, *a: object, **k: object) -> object:
        calls["n"] += 1
        if calls["n"] >= 2:
            raise OSError("injected copy failure")
        return shutil.copy2(src, dst, *a, **k) if False else _orig_copy2(src, dst, *a, **k)

    _orig_copy2 = shutil.copy2
    monkeypatch.setattr(shutil, "copy2", _boom_copy2)
    with pytest.raises(OSError, match="injected copy failure"):
        restore_backup_with_erasure_barrier(
            backup_dir=backup_dir,
            target_db_path=db_path,
            target_cas_root=tmp_path / "cas",
            now_utc=NOW,
        )
    monkeypatch.undo()
    # Live DB still has sem2 and live blob still readable.
    conn = sqlite3.connect(db_path)
    try:
        sems = {str(r[0]) for r in conn.execute("SELECT semester_id FROM proj_semesters")}
    finally:
        conn.close()
    assert "sem2" in sems
    assert cas.read_bytes(staged.protected_ref) == b"live-marker-bytes"


@pytest.mark.integration
def test_p1_01_cas_lock_blocks_cross_process_stage(tmp_path: Path) -> None:
    _svc, _store, cas, db_path = _make(tmp_path)
    cas_root = tmp_path / "cas"
    script = textwrap.dedent(
        """
        import sys
        sys.path.insert(0, "src")
        from pathlib import Path
        from itera_lab_report.adapters.persistence import CasProtectedStore
        from itera_lab_report.domain.ids import ProtectionDomain
        cas = CasProtectedStore(Path(sys.argv[1]), Path(sys.argv[2]))
        result = cas.stage_bytes(
            b"cross-process-blob",
            domain=ProtectionDomain.WORKSPACE,
            content_type="text/plain",
            now_utc="2026-12-02T03:00:00+00:00",
        )
        print(result.protected_ref.ref_id)
        """
    )
    script_path = tmp_path / "stage_child.py"
    script_path.write_text(script, encoding="utf-8")

    proc: subprocess.Popen[str] | None = None
    completed_while_locked = False
    out_early = ""
    err_early = ""
    with cas.storage_lock():
        proc = subprocess.Popen(
            [sys.executable, str(script_path), str(cas_root), str(db_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            out_early, err_early = proc.communicate(timeout=3)
            completed_while_locked = proc.returncode == 0
        except subprocess.TimeoutExpired:
            completed_while_locked = False
            out_early, err_early = "", ""
    if not completed_while_locked:
        assert proc is not None
        out, err = proc.communicate(timeout=15)
        assert proc.returncode == 0, err
        assert out.strip()
    else:
        # Lock not honored cross-process: child finished while parent held it.
        pytest.fail(f"child staged while CAS lock held: out={out_early!r} err={err_early!r}")


@pytest.mark.integration
def test_p1_05_unified_erasure_and_crash_reconciliation(tmp_path: Path) -> None:
    svc, _store, cas, _db_path = _make(tmp_path)
    _bootstrap(svc)
    rep_rev = int(svc.get_report("r1")["revision"])  # type: ignore[arg-type]
    res = svc.submit_command(
        CommandRequest(
            command_id="c_task_e5",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            expected_revisions={"report:r1": rep_rev},
            command_kind=CommandKind.ADD_TASK,
            payload={
                "report_id": "r1",
                "task_id": "t1",
                "kind": "step",
                "risk": "low",
                "dimensions": ["semantic"],
                "input_fingerprint": "fp1",
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert res.status == ResultStatus.ACCEPTED
    staged = _stage(svc, b"erase-me-unified")
    att = svc.submit_command(
        CommandRequest(
            command_id="ev_e5",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            command_kind=CommandKind.ATTACH_EVIDENCE,
            payload={
                "report_id": "r1",
                "task_id": "t1",
                "evidence_id": "ev1",
                "evidence_kind": "cli-transcript",
                "capture_origin": "host",
                "protected_ref": {"ref_id": staged.protected_ref.ref_id, "domain": "sensitive"},
                "verified": True,
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert att.status == ResultStatus.ACCEPTED, att

    # Crash drill: commit only the domain erasure event, skip CAS deletion.
    state = svc.replay_canonical_state()
    ev_res = svc.submit_command(
        CommandRequest(
            command_id="erase_ev_only",
            correlation_id="c",
            scope_ref="ws/ws1",
            expected_revisions={"privacy:ws1": state.stream_revisions.get("privacy:ws1", 0)},
            command_kind=CommandKind.ERASE_PROTECTED_PAYLOAD,
            payload={"ref_id": staged.protected_ref.ref_id, "workspace_id": "ws1"},
        ),
        authenticated_actor_ref="human_1",
    )
    assert ev_res.status == ResultStatus.ACCEPTED, ev_res
    # CAS still physically present pre-reconciliation (event-only window):
    # read_bytes checks CAS status, so reconcile must close the gap.
    completed = svc.reconcile_erasure_barriers()
    assert completed >= 1
    with pytest.raises(DomainError) as exc:
        cas.read_bytes(staged.protected_ref)
    assert exc.value.code == "BLOB_ERASED"

    # Unified API on a second referenced ref completes both sides at once.
    staged2 = _stage(svc, b"erase-me-fully")
    att2 = svc.submit_command(
        CommandRequest(
            command_id="ev_e5b",
            correlation_id="c",
            scope_ref="ws/ws1/sem/sem1/course/c1/report/r1",
            command_kind=CommandKind.ATTACH_EVIDENCE,
            payload={
                "report_id": "r1",
                "task_id": "t1",
                "evidence_id": "ev2",
                "evidence_kind": "cli-transcript",
                "capture_origin": "host",
                "protected_ref": {"ref_id": staged2.protected_ref.ref_id, "domain": "sensitive"},
                "verified": True,
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert att2.status == ResultStatus.ACCEPTED, att2
    svc.erase_ref_fully(staged2.protected_ref, actor_ref="human_1", workspace_id="ws1")
    assert staged2.protected_ref.ref_id in svc.replay_canonical_state().erased_ref_ids
    with pytest.raises(DomainError) as exc2:
        cas.read_bytes(staged2.protected_ref)
    assert exc2.value.code == "BLOB_ERASED"


@pytest.mark.integration
def test_p1_13_replay_covers_beyond_legacy_limit(tmp_path: Path) -> None:
    """Replay must paginate to the true end of the log, never truncate silently.

    The production page size is 10000; shrinking it here proves multi-page
    coverage logic with a handful of rows instead of a million-event fixture
    (whose reducer cost would be quadratic in erased-set size).
    """
    svc, store, _cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    conn = sqlite3.connect(db_path, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        rows = [
            (
                f"evt_big_{i}",
                "tx_big",
                f"privacy:ws{i}",
                1,
                f"cmd_big_{i}",
                "corr_big",
                "human_1",
                NOW,
                "1.0.0",
                "ProtectedPayloadErased",
                json.dumps({"ref_id": f"pref_big_{i}", "workspace_id": "ws1"}),
            )
            for i in range(7)
        ]
        conn.executemany(
            "INSERT INTO events (event_id, transaction_id, stream_id, stream_revision, "
            "causation_id, correlation_id, actor_ref, occurred_at_utc, schema_version, "
            "event_kind, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        total = int(conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()[0])
        conn.execute("COMMIT")
    finally:
        conn.close()

    store.replay_page_size = 2
    state = store.replay_state()
    assert state.last_commit_position == total
    assert "pref_big_6" in state.erased_ref_ids
