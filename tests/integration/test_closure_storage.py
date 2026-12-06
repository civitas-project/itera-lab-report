"""Closure C3: storage generation identity (U1), erasure horizon (U2),
orphaned snapshot pins, and process-death restore recovery (B01-B07, B22)."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from itera_lab_report.adapters.persistence import (
    CasProtectedStore,
    SQLiteEventStore,
    create_consistent_backup,
    restore_backup_with_erasure_barrier,
)
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.domain import CommandKind, DomainError, ProtectionDomain
from itera_lab_report.infrastructure.clock import UuidIdGenerator

NOW = "2026-12-02T03:00:00+00:00"


class _Clock:
    def now_utc_iso(self) -> str:
        return NOW


def _make(tmp_path: Path, name: str = "a"):
    db_path = tmp_path / name / "authority.db"
    cas = CasProtectedStore(tmp_path / name / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas, wal_mode=False)
    svc = AuthorityService(store, cas, _Clock(), UuidIdGenerator())
    return svc, store, cas, db_path


def _bootstrap(svc: AuthorityService, ws: str = "ws1") -> None:
    for cid, kind, scope, payload in [
        (
            "c_ws",
            CommandKind.CREATE_WORKSPACE,
            f"ws/{ws}",
            {
                "workspace_id": ws,
                "owner_actor": "human_1",
                "active_profile_id": "linux-x86_64",
                "grant_expires_at_utc": "2028-01-01T00:00:00+00:00",
                "owner_grant_id": "grant_owner",
            },
        ),
        (
            "c_sem",
            CommandKind.CREATE_SEMESTER,
            f"ws/{ws}",
            {
                "workspace_id": ws,
                "semester_id": "sem1",
                "label": "2026-1",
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


def _stage(svc: AuthorityService, data: bytes):
    return svc.stage_protected_bytes(
        data, domain=ProtectionDomain.SENSITIVE, content_type="text/plain"
    )


@pytest.mark.integration
def test_u1_same_watermark_generation_replacement_is_detected(tmp_path: Path) -> None:
    svc_a, _store_a, _cas_a, db_a = _make(tmp_path, "a")
    _bootstrap(svc_a, "ws_alpha")
    # Warm the instance cache at watermark 2 (workspace + semester).
    assert svc_a.replay_canonical_state().workspaces["ws_alpha"].workspace_id == "ws_alpha"

    # A second, unrelated history with the same watermark (2 events).
    svc_b, _store_b, _cas_b, db_b = _make(tmp_path, "b")
    _bootstrap(svc_b, "ws_beta")

    # External replacement of the DB file under the live store instance.
    db_a.write_bytes(db_b.read_bytes())

    # The live instance must not serve ws_alpha state from its cache: a
    # semester for ws_beta (only present in the replacement) must succeed.
    res = svc_a.submit_command(
        CommandRequest(
            command_id="c_sem_beta",
            correlation_id="corr",
            scope_ref="ws/ws_beta",
            command_kind=CommandKind.CREATE_SEMESTER,
            payload={
                "workspace_id": "ws_beta",
                "semester_id": "sem_beta",
                "label": "B",
            },
        ),
        authenticated_actor_ref="human_1",
    )
    assert res.status == ResultStatus.ACCEPTED, res
    state = svc_a.replay_canonical_state()
    assert "ws_beta" in state.workspaces
    assert "ws_alpha" not in state.workspaces


@pytest.mark.integration
def test_orphaned_snapshot_pins_recovered_by_gc_live_pins_kept(tmp_path: Path) -> None:
    svc, _store, cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    dead_blob = _stage(svc, b"dead-pin-blob")
    live_blob = _stage(svc, b"live-pin-blob")

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO snapshot_pinned_refs (snapshot_id, ref_id) VALUES (?, ?)",
            ("snap_dead", dead_blob.protected_ref.ref_id),
        )
        conn.execute(
            "INSERT INTO snapshot_pinned_refs (snapshot_id, ref_id) VALUES (?, ?)",
            ("snap_live", live_blob.protected_ref.ref_id),
        )
        conn.commit()
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(snapshot_pinned_refs)")}
        if "owner_pid" in cols:
            conn.execute(
                "UPDATE snapshot_pinned_refs SET owner_pid = 4194303 "
                "WHERE snapshot_id = 'snap_dead'"
            )
            conn.execute(
                "UPDATE snapshot_pinned_refs SET owner_pid = ?, "
                "created_at_utc = '2020-01-01T00:00:00+00:00' WHERE snapshot_id = 'snap_live'",
                (os.getpid(),),
            )
            conn.commit()
    finally:
        conn.close()

    later = "2027-01-01T00:00:00+00:00"
    cas.garbage_collect(now_utc=later, dry_run=False)

    with pytest.raises(DomainError):
        cas.read_bytes(dead_blob.protected_ref)
    assert cas.read_bytes(live_blob.protected_ref) == b"live-pin-blob"


def _backup_with_staged(tmp_path: Path):
    svc, _store, cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    staged = _stage(svc, b"horizon-secret")
    backup_dir = tmp_path / "backup"
    create_consistent_backup(
        db_path=db_path, cas_root=tmp_path / "a" / "cas", backup_dir=backup_dir, now_utc=NOW
    )
    return svc, cas, db_path, staged, backup_dir


@pytest.mark.integration
def test_u2_fresh_target_restore_requires_horizon_or_ack(tmp_path: Path) -> None:
    _svc, _cas, _db, _staged, backup_dir = _backup_with_staged(tmp_path)
    target_db = tmp_path / "fresh" / "authority.db"
    target_cas = tmp_path / "fresh" / "cas"
    with pytest.raises(DomainError) as exc:
        restore_backup_with_erasure_barrier(
            backup_dir=backup_dir,
            target_db_path=target_db,
            target_cas_root=target_cas,
            now_utc=NOW,
        )
    assert exc.value.code == "SECURITY_ERROR"


@pytest.mark.integration
def test_u2_trusted_horizon_suppresses_post_backup_erasure_on_fresh_target(
    tmp_path: Path,
) -> None:
    svc, _cas, _db_path, staged, backup_dir = _backup_with_staged(tmp_path)
    # Erasure happens AFTER the backup was taken (host-side barrier only).
    svc.erase_protected_ref(staged.protected_ref)
    horizon = tmp_path / "horizon.json"
    horizon.write_text(
        json.dumps(
            {
                "erased_ref_ids": [staged.protected_ref.ref_id],
                "horizon_position": 99,
                "generated_at_utc": NOW,
            }
        ),
        encoding="utf-8",
    )
    target_db = tmp_path / "fresh" / "authority.db"
    target_cas = tmp_path / "fresh" / "cas"
    result = restore_backup_with_erasure_barrier(
        backup_dir=backup_dir,
        target_db_path=target_db,
        target_cas_root=target_cas,
        now_utc=NOW,
        trusted_erasure_horizon_path=horizon,
    )
    assert staged.protected_ref.ref_id in result.suppressed_erased_refs
    cas2 = CasProtectedStore(target_cas, target_db)
    with pytest.raises(DomainError) as exc:
        cas2.read_bytes(staged.protected_ref)
    assert exc.value.code == "BLOB_ERASED"


@pytest.mark.integration
def test_restore_process_death_recovers_previous_generation(tmp_path: Path) -> None:
    svc, _store, _cas, db_path = _make(tmp_path)
    _bootstrap(svc)
    staged = _stage(svc, b"survivor-bytes")
    backup_dir = tmp_path / "backup"
    create_consistent_backup(
        db_path=db_path, cas_root=tmp_path / "a" / "cas", backup_dir=backup_dir, now_utc=NOW
    )

    child = tmp_path / "child_restore.py"
    child.write_text(
        "import os, sys\n"
        "sys.path.insert(0, 'src')\n"
        "from pathlib import Path\n"
        "import itera_lab_report.adapters.persistence.backup as bk\n"
        "real_replace = os.replace\n"
        "calls = [0]\n"
        "def dying_replace(src, dst):\n"
        "    calls[0] += 1\n"
        "    if calls[0] == int(sys.argv[5]):\n"
        "        os._exit(7)\n"
        "    return real_replace(src, dst)\n"
        "os.replace = dying_replace\n"
        "bk.restore_backup_with_erasure_barrier(\n"
        "    backup_dir=Path(sys.argv[1]), target_db_path=Path(sys.argv[2]),\n"
        "    target_cas_root=Path(sys.argv[3]), now_utc=sy"
        "s.argv[4], fresh_target_erasure_ack=True,\n"
        ")\n",
        encoding="utf-8",
    )
    # Enable WAL on the live target so sidecar handling is exercised (IMP-15).
    _wconn = sqlite3.connect(db_path)
    try:
        _wconn.execute("PRAGMA journal_mode = WAL")
    finally:
        _wconn.close()
    # Die AFTER the DB swap (replace #4 is the blobs move-aside), deeper
    # into publication than the original boundary test.
    proc = subprocess.run(
        [
            sys.executable,
            str(child),
            str(backup_dir),
            str(db_path),
            str(tmp_path / "a" / "cas"),
            NOW,
            "4",
        ],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 7, (proc.returncode, proc.stdout, proc.stderr)

    # Opening the store must recover: previous generation intact and verified.
    store2 = SQLiteEventStore(db_path, wal_mode=False)
    state = store2.replay_state()
    assert "ws1" in state.workspaces
    assert store2.verify_projections_match_replay() is True
    cas2 = CasProtectedStore(tmp_path / "a" / "cas", db_path)
    assert cas2.read_bytes(staged.protected_ref) == b"survivor-bytes"
    leftovers = [p.name for p in db_path.parent.iterdir() if "restore-journal" in p.name]
    assert leftovers == []


@pytest.mark.integration
def test_backup_journal_empty_trash_name_never_touches_parent(tmp_path: Path) -> None:
    """NEW-01: journal with empty trash_name must not resolve to parent dir."""
    from itera_lab_report.adapters.persistence.backup import (
        backup_journal_path,
        recover_pending_backup_publish,
    )

    parent = tmp_path / "backups"
    parent.mkdir()
    backup_dir = parent / "snap"
    backup_dir.mkdir()
    sentinel = parent / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")
    journal = backup_journal_path(backup_dir)
    journal.write_text(json.dumps({"phase": "prepared", "trash_name": "", "staging_name": "x"}))
    recover_pending_backup_publish(backup_dir, parent / ".snap.staging-x")
    assert sentinel.read_text(encoding="utf-8") == "keep"
    assert backup_dir.is_dir()
    assert not journal.exists()
