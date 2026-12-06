"""Consistent online SQLite+CAS backup & restore enforcing privacy erasure barriers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path

from itera_lab_report.adapters.persistence.cas_store import (
    cas_storage_lock,
    recover_pending_restore,
    restore_journal_path,
    write_restore_journal,
)
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import ProtectionDomain
from itera_lab_report.domain.values import canonical_sha256_hex

_BLOB_REL_RE = re.compile(r"^([a-z]+)/([0-9a-f]{2})/([0-9a-f]{64})$")
_DOMAIN_VALUES = frozenset(d.value for d in ProtectionDomain)


@dataclass(frozen=True, slots=True)
class BackupManifest:
    """Verified backup manifest linking SQLite snapshot position, CAS digests, and barriers."""

    manifest_version: str
    created_at_utc: str
    snapshot_position: int
    sqlite_sha256: str
    cas_blobs: dict[str, str]
    erased_ref_ids: tuple[str, ...]
    bundle_sha256: str


@dataclass(frozen=True, slots=True)
class RestoreResult:
    """Verified recovery report showing restored watermark and enforced erasure barriers."""

    restored_position: int
    blobs_restored: int
    suppressed_erased_refs: tuple[str, ...]
    projections_verified: bool


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _fsync_file(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _collect_erased_refs_from_db(db_path: Path) -> dict[str, str]:
    """Return mapping ``ref_id -> erased_at_utc`` from erasure_barriers & proj_erased_refs."""
    if not db_path.is_file():
        return {}
    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    out: dict[str, str] = {}
    try:
        for row in conn.execute("SELECT ref_id, erased_at_utc FROM erasure_barriers"):
            out[str(row["ref_id"])] = str(row["erased_at_utc"])
        for row in conn.execute("SELECT ref_id FROM proj_erased_refs"):
            out.setdefault(str(row["ref_id"]), "")
    except sqlite3.OperationalError:
        return {}
    finally:
        conn.close()
    return out


def _validate_blob_rel_key(rel_key: str, expected_digest: str) -> None:
    """Canonical CAS rel_key validation: domain/xx/64hex with digest agreement (P1-12)."""
    match = _BLOB_REL_RE.match(rel_key)
    if match is None:
        raise DomainError("CORRUPT_BACKUP", f"Non-canonical CAS blob key in manifest: {rel_key!r}")
    domain_value, prefix, digest = match.groups()
    if domain_value not in _DOMAIN_VALUES:
        raise DomainError("CORRUPT_BACKUP", f"Unknown CAS domain in manifest: {rel_key!r}")
    if digest != expected_digest or prefix != digest[:2]:
        raise DomainError(
            "CORRUPT_BACKUP", f"CAS blob key/digest mismatch in manifest: {rel_key!r}"
        )


def backup_journal_path(backup_dir: Path) -> Path:
    return backup_dir.parent / f".{backup_dir.name}.backup-journal.json"


def recover_pending_backup_publish(backup_dir: Path, staging_dir: Path) -> None:
    """Recover an interrupted backup publication deterministically (IMP-06).

    Called under the CAS lock at backup creation. If the destination is
    missing and the trashed previous generation exists, restore it; if a
    complete destination exists, the new generation won and leftovers go.
    """
    journal = backup_journal_path(backup_dir)
    if not journal.is_file():
        return
    try:
        data = json.loads(journal.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DomainError("CORRUPT_RECOVERY", "Backup publication journal is corrupt") from exc
    if not isinstance(data, dict):
        raise DomainError("CORRUPT_RECOVERY", "Backup publication journal is malformed")
    parent = backup_dir.parent
    # NEW-01: an empty/malformed trash_name must never resolve to the parent
    # directory itself (the first journal write precedes trash naming).
    trash_name = str(data.get("trash_name", ""))
    trash_dir: Path | None = None
    if (
        trash_name
        and Path(trash_name).name == trash_name
        and trash_name.startswith(f".{backup_dir.name}.old-")
    ):
        trash_dir = parent / trash_name
    if backup_dir.is_dir():
        # A complete destination exists (old not yet moved, or new moved in):
        # it is the surviving generation either way.
        if trash_dir is not None and trash_dir.is_dir():
            shutil.rmtree(trash_dir, ignore_errors=True)
        if staging_dir.is_dir():
            shutil.rmtree(staging_dir, ignore_errors=True)
    elif trash_dir is not None and trash_dir.is_dir():
        os.replace(trash_dir, backup_dir)
        if staging_dir.is_dir():
            shutil.rmtree(staging_dir, ignore_errors=True)
    journal.unlink(missing_ok=True)
    _fsync_dir(parent)


def create_consistent_backup(
    *,
    db_path: Path,
    cas_root: Path,
    backup_dir: Path,
    now_utc: str,
) -> BackupManifest:
    """Create a failure-atomic, reference-closed SQLite+CAS snapshot.

    The snapshot pins live refs in the source DB and holds the cross-process
    CAS lock while copying, so concurrent GC/stage/commit cannot tear the
    snapshot. Publication swaps a fully-built sibling staging directory into
    place — a failed backup never destroys the previous one.
    """
    if not db_path.is_file():
        raise DomainError("NOT_FOUND", f"Source database missing: {db_path}")
    backup_resolved = backup_dir.resolve()
    cas_resolved = cas_root.resolve()
    data_resolved = db_path.resolve().parent
    if (
        backup_resolved in (cas_resolved, data_resolved)
        or backup_resolved.is_relative_to(cas_resolved)
        or cas_resolved.is_relative_to(backup_resolved)
        or db_path.resolve().is_relative_to(backup_resolved)
    ):
        raise DomainError(
            "SECURITY_ERROR",
            f"Backup destination {backup_resolved} collides with live storage",
        )

    backup_dir.parent.mkdir(parents=True, exist_ok=True)
    snapshot_id = f"snap_{uuid.uuid4().hex}"
    staging_dir = backup_dir.parent / f".{backup_dir.name}.staging-{uuid.uuid4().hex}"
    pins_inserted = False
    created_manifest: BackupManifest | None = None
    with cas_storage_lock(cas_root):
        try:
            recover_pending_backup_publish(backup_dir, staging_dir)
            # Staging dirs for this destination can only be orphans of a dead
            # backup process: creation is serialized by the CAS lock above.
            for stale in backup_dir.parent.glob(f".{backup_dir.name}.staging-*"):
                shutil.rmtree(stale, ignore_errors=True)
            # Pin live refs so GC honors this snapshot even beyond the lock.
            pin_conn = sqlite3.connect(db_path, isolation_level=None, timeout=10.0)
            try:
                pin_conn.execute("BEGIN IMMEDIATE")
                pin_conn.execute(
                    "INSERT INTO snapshot_pinned_refs "
                    "(snapshot_id, ref_id, created_at_utc, owner_pid) "
                    "SELECT ?, ref_id, ?, ? FROM protected_refs "
                    "WHERE status IN ('staged', 'committed')",
                    (snapshot_id, now_utc, os.getpid()),
                )
                pins_inserted = True
                pin_conn.execute("COMMIT")
            except Exception:
                pin_conn.execute("ROLLBACK")
                raise
            finally:
                pin_conn.close()

            dst_db = staging_dir / "authority.sqlite3"
            dst_cas = staging_dir / "cas_blobs"
            dst_db.parent.mkdir(parents=True, exist_ok=True)
            dst_cas.mkdir(parents=True, exist_ok=True)

            src_conn = sqlite3.connect(db_path, timeout=10.0)
            dst_conn = sqlite3.connect(dst_db, timeout=10.0)
            try:
                src_conn.backup(dst_conn)
                dst_conn.commit()
            finally:
                dst_conn.close()
                src_conn.close()

            snap_conn = sqlite3.connect(dst_db, timeout=5.0)
            snap_conn.row_factory = sqlite3.Row
            erased_map = _collect_erased_refs_from_db(dst_db)
            try:
                wm_row = snap_conn.execute(
                    "SELECT COALESCE(MAX(commit_position), 0) AS pos FROM events"
                ).fetchone()
                snap_pos = int(wm_row["pos"]) if wm_row is not None else 0
                # Reference closure: exactly the digests live refs need.
                # Erased-only digests stay out; a digest shared with a live
                # ref is always included (P1-07).
                closure: set[tuple[str, str]] = set()
                for row in snap_conn.execute(
                    "SELECT domain, sha256_hex FROM protected_refs "
                    "WHERE status IN ('staged', 'committed')"
                ):
                    closure.add((str(row["domain"]), str(row["sha256_hex"])))
            finally:
                snap_conn.close()

            cas_blobs_index: dict[str, str] = {}
            blobs_root = cas_root / "blobs"
            for dom_value, digest in sorted(closure):
                src_file = blobs_root / dom_value / digest[:2] / digest
                if not src_file.is_file():
                    raise DomainError(
                        "CORRUPT_BLOB",
                        f"Live CAS blob missing during backup: {dom_value}/{digest}",
                    )
                if _sha256_file(src_file) != digest:
                    raise DomainError(
                        "CORRUPT_BLOB",
                        f"CAS corruption detected during backup at {src_file}",
                    )
                rel_key = f"{dom_value}/{digest[:2]}/{digest}"
                dest_file = dst_cas / rel_key
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dest_file)
                os.chmod(dest_file, 0o400)
                cas_blobs_index[rel_key] = digest

            sqlite_digest = _sha256_file(dst_db)
            erased_tuple = tuple(sorted(erased_map.keys()))
            bundle_digest = canonical_sha256_hex(
                {
                    "manifest_version": "1.0.0",
                    "snapshot_position": snap_pos,
                    "sqlite_sha256": sqlite_digest,
                    "cas_blobs": cas_blobs_index,
                    "erased_ref_ids": list(erased_tuple),
                }
            )
            manifest = BackupManifest(
                manifest_version="1.0.0",
                created_at_utc=now_utc,
                snapshot_position=snap_pos,
                sqlite_sha256=sqlite_digest,
                cas_blobs=cas_blobs_index,
                erased_ref_ids=erased_tuple,
                bundle_sha256=bundle_digest,
            )
            _fsync_file(dst_db)
            _fsync_dir(dst_db.parent)
            (staging_dir / "backup_manifest.json").write_text(
                json.dumps(
                    {
                        "manifest_version": manifest.manifest_version,
                        "created_at_utc": manifest.created_at_utc,
                        "snapshot_position": manifest.snapshot_position,
                        "sqlite_sha256": manifest.sqlite_sha256,
                        "cas_blobs": manifest.cas_blobs,
                        "erased_ref_ids": list(manifest.erased_ref_ids),
                        "bundle_sha256": manifest.bundle_sha256,
                    },
                    indent=2,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
            _fsync_dir(staging_dir)

            # Failure-atomic publish: swap previous generation aside, move the
            # new one in, then delete the old. Journaled (IMP-06) so process
            # death between renames is recovered at next backup creation.
            trash_dir: Path | None = None
            journal = backup_journal_path(backup_dir)
            payload: dict[str, object] = {
                "phase": "prepared",
                "trash_name": "",
                "staging_name": staging_dir.name,
            }
            write_restore_journal(journal, payload)
            if backup_dir.exists():
                trash_dir = backup_dir.parent / f".{backup_dir.name}.old-{uuid.uuid4().hex}"
                payload["trash_name"] = trash_dir.name
                write_restore_journal(journal, payload)
                os.replace(backup_dir, trash_dir)
            try:
                os.replace(staging_dir, backup_dir)
            except BaseException:
                if trash_dir is not None and trash_dir.exists():
                    os.replace(trash_dir, backup_dir)
                journal.unlink(missing_ok=True)
                raise
            write_restore_journal(journal, {**payload, "phase": "committed"})
            _fsync_dir(backup_dir.parent)
            if trash_dir is not None:
                shutil.rmtree(trash_dir, ignore_errors=True)
            journal.unlink(missing_ok=True)
            created_manifest = manifest
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)
            if pins_inserted:
                try:
                    clean = sqlite3.connect(db_path, isolation_level=None, timeout=10.0)
                    try:
                        clean.execute("BEGIN IMMEDIATE")
                        clean.execute(
                            "DELETE FROM snapshot_pinned_refs WHERE snapshot_id = ?",
                            (snapshot_id,),
                        )
                        clean.execute("COMMIT")
                    finally:
                        clean.close()
                except sqlite3.Error:
                    pass
    assert created_manifest is not None  # noqa: S101 - narrowed by construction above
    return created_manifest


def restore_backup_with_erasure_barrier(
    *,
    backup_dir: Path,
    target_db_path: Path,
    target_cas_root: Path,
    now_utc: str,
    trusted_erasure_horizon_path: Path | None = None,
    fresh_target_erasure_ack: bool = False,
) -> RestoreResult:
    """Verify backup, build an isolated restored generation, then swap it live.

    Live state is untouched until the restored generation (DB + barriers +
    CAS + rebuilt projections) verifies inside staging; publication is two
    directory renames under the CAS lock. Previous generations are kept
    aside until the swap completes.
    """
    manifest_file = backup_dir / "backup_manifest.json"
    src_db = backup_dir / "authority.sqlite3"
    if not manifest_file.is_file() or not src_db.is_file():
        raise DomainError("NOT_FOUND", f"Incomplete backup archive in {backup_dir}")

    raw_manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if not isinstance(raw_manifest, dict):
        raise DomainError("CORRUPT_BACKUP", "Malformed backup manifest JSON")

    expected_sqlite_sha = str(raw_manifest.get("sqlite_sha256", ""))
    actual_sqlite_sha = _sha256_file(src_db)
    if expected_sqlite_sha != actual_sqlite_sha:
        raise DomainError("CORRUPT_BACKUP", "Backup SQLite SHA-256 mismatch")

    raw_blobs = raw_manifest.get("cas_blobs", {})
    if not isinstance(raw_blobs, dict):
        raise DomainError("CORRUPT_BACKUP", "Malformed backup cas_blobs index")
    cas_blobs: dict[str, str] = {str(k): str(v) for k, v in raw_blobs.items()}
    erased_list = [str(x) for x in raw_manifest.get("erased_ref_ids", [])]

    expected_bundle = canonical_sha256_hex(
        {
            "manifest_version": str(raw_manifest.get("manifest_version", "")),
            "snapshot_position": int(raw_manifest.get("snapshot_position", -1)),
            "sqlite_sha256": expected_sqlite_sha,
            "cas_blobs": cas_blobs,
            "erased_ref_ids": sorted(erased_list),
        }
    )
    if expected_bundle != str(raw_manifest.get("bundle_sha256", "")):
        raise DomainError("CORRUPT_BACKUP", "Backup bundle checksum tampered or invalid")

    src_cas = backup_dir / "cas_blobs"
    src_cas_resolved = src_cas.resolve()
    for rel_key, expected_blob_sha in cas_blobs.items():
        _validate_blob_rel_key(rel_key, expected_blob_sha)
        blob_file = src_cas / rel_key
        if not blob_file.resolve().is_relative_to(src_cas_resolved):
            raise DomainError("CORRUPT_BACKUP", f"CAS blob key escapes backup: {rel_key}")
        if not blob_file.is_file():
            raise DomainError("CORRUPT_BACKUP", f"Missing backup CAS blob: {rel_key}")
        if _sha256_file(blob_file) != expected_blob_sha:
            raise DomainError("CORRUPT_BACKUP", f"Corrupt backup CAS blob: {rel_key}")

    # Finish/roll back any interrupted earlier publication first (closure C3).
    recover_pending_restore(target_db_path=target_db_path, target_cas_root=target_cas_root)

    # U2 erasure horizon: a backup cannot know erasures that happened after
    # it was taken. Fresh-target restores must supply a trusted horizon
    # (unioned into suppression) or explicitly acknowledge the risk.
    horizon_erased: list[str] = []
    if trusted_erasure_horizon_path is not None:
        if not trusted_erasure_horizon_path.is_file():
            raise DomainError(
                "SECURITY_ERROR",
                f"Trusted erasure horizon missing: {trusted_erasure_horizon_path}",
            )
        try:
            horizon_data = json.loads(trusted_erasure_horizon_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise DomainError("SECURITY_ERROR", "Trusted erasure horizon is unreadable") from exc
        if not isinstance(horizon_data, dict):
            raise DomainError("SECURITY_ERROR", "Trusted erasure horizon malformed")
        horizon_position = horizon_data.get("horizon_position")
        if (
            isinstance(horizon_position, bool)
            or not isinstance(horizon_position, int)
            or horizon_position < int(raw_manifest.get("snapshot_position", 0))
        ):
            raise DomainError(
                "SECURITY_ERROR",
                "Trusted erasure horizon is stale relative to backup snapshot",
            )
        raw_horizon_erased = horizon_data.get("erased_ref_ids", [])
        if not isinstance(raw_horizon_erased, list) or not all(
            isinstance(x, str) for x in raw_horizon_erased
        ):
            raise DomainError("SECURITY_ERROR", "Trusted erasure horizon malformed")
        horizon_erased = [str(x) for x in raw_horizon_erased]
    fresh_target = not target_db_path.exists()
    if fresh_target and trusted_erasure_horizon_path is None and not fresh_target_erasure_ack:
        raise DomainError(
            "SECURITY_ERROR",
            "Fresh-target restore requires a trusted erasure horizon or explicit "
            "fresh_target_erasure_ack: post-backup erasures cannot be proven absent",
        )

    host_erased = _collect_erased_refs_from_db(target_db_path)
    all_erased_refs: dict[str, str] = {
        rid: raw_ts or now_utc for rid, raw_ts in host_erased.items()
    }
    for rid in erased_list:
        all_erased_refs.setdefault(rid, now_utc)
    for rid in horizon_erased:
        all_erased_refs.setdefault(rid, now_utc)

    target_db_path.parent.mkdir(parents=True, exist_ok=True)
    target_cas_root.mkdir(parents=True, exist_ok=True)
    staging_root = target_db_path.parent / f".{target_db_path.name}.restore-{uuid.uuid4().hex}"
    staging_db = staging_root / "authority.sqlite3"
    staging_cas = staging_root / "cas"
    staging_blobs = staging_cas / "blobs"

    restored_position = 0
    restored_count = 0
    suppressed_rids: list[str] = []
    projections_ok = False
    with cas_storage_lock(target_cas_root):
        try:
            staging_db.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_db, staging_db)
            # Snapshot pins in the copied DB belonged to the completed backup
            # snapshot; they must not block GC in the restored generation.
            pin_conn = sqlite3.connect(staging_db, isolation_level=None, timeout=10.0)
            try:
                pin_conn.execute("BEGIN IMMEDIATE")
                pin_conn.execute(
                    "CREATE TABLE IF NOT EXISTS storage_meta "
                    "(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
                )
                pin_conn.execute("DELETE FROM snapshot_pinned_refs")
                # IMP-07: rotate storage identity so the restored generation
                # is distinguishable from the source history it was cloned
                # from (same-watermark divergent caches must invalidate).
                pin_conn.execute(
                    "INSERT INTO storage_meta (key, value) VALUES ('storage_identity', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (uuid.uuid4().hex,),
                )
                pin_conn.execute("COMMIT")
            finally:
                pin_conn.close()

            suppressed_shas: set[tuple[str, str]] = set()
            suppressed_rids = []
            if all_erased_refs:
                rconn = sqlite3.connect(staging_db, isolation_level=None, timeout=10.0)
                rconn.row_factory = sqlite3.Row
                try:
                    rconn.execute("BEGIN IMMEDIATE")
                    for row in rconn.execute(
                        "SELECT ref_id, domain, sha256_hex FROM protected_refs"
                    ):
                        rid = str(row["ref_id"])
                        if rid in all_erased_refs:
                            suppressed_shas.add((str(row["domain"]), str(row["sha256_hex"])))
                            suppressed_rids.append(rid)
                            rconn.execute(
                                "UPDATE protected_refs SET status = 'erased' WHERE ref_id = ?",
                                (rid,),
                            )
                    # Shared digest with a still-live ref must survive (P1-07).
                    live_shas = {
                        (str(r["domain"]), str(r["sha256_hex"]))
                        for r in rconn.execute(
                            "SELECT domain, sha256_hex FROM protected_refs "
                            "WHERE status IN ('staged', 'committed')"
                        )
                    }
                    suppressed_shas -= live_shas
                    for rid, erased_at in sorted(all_erased_refs.items()):
                        existing_barrier = rconn.execute(
                            "SELECT 1 FROM erasure_barriers WHERE ref_id = ?", (rid,)
                        ).fetchone()
                        if existing_barrier is None:
                            rconn.execute(
                                "INSERT INTO erasure_barriers "
                                "(ref_id, erased_at_utc, restore_barrier_position) "
                                "VALUES (?, ?, ?)",
                                (rid, erased_at, int(raw_manifest.get("snapshot_position", 0))),
                            )
                        rconn.execute(
                            "INSERT OR IGNORE INTO proj_erased_refs (ref_id) VALUES (?)",
                            (rid,),
                        )
                    rconn.execute("COMMIT")
                except Exception:
                    rconn.execute("ROLLBACK")
                    raise
                finally:
                    rconn.close()

            for dom in ProtectionDomain:
                (staging_blobs / dom.value).mkdir(parents=True, exist_ok=True)
            (staging_cas / "staging").mkdir(parents=True, exist_ok=True)
            (staging_cas / "quarantine").mkdir(parents=True, exist_ok=True)

            restored_count = 0
            for rel_key, digest in sorted(cas_blobs.items()):
                dom_str = rel_key.split("/", 1)[0]
                if (dom_str, digest) in suppressed_shas:
                    continue
                dest_file = staging_blobs / rel_key
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_cas / rel_key, dest_file)
                os.chmod(dest_file, 0o400)
                restored_count += 1

            from itera_lab_report.adapters.persistence.sqlite_store import SQLiteEventStore

            store = SQLiteEventStore(staging_db)
            store.rebuild_projections()
            projections_ok = store.verify_projections_match_replay()
            restored_position = store.get_projection_watermark()

            # Checkpoint staging DB so the main file is self-contained, then
            # drop WAL sidecars before publication.
            ckpt = sqlite3.connect(staging_db, timeout=10.0)
            try:
                ckpt.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                ckpt.commit()
            finally:
                ckpt.close()
            for suffix in ("-wal", "-shm"):
                sidecar = staging_db.with_name(staging_db.name + suffix)
                sidecar.unlink(missing_ok=True)
            _fsync_file(staging_db)
            _fsync_dir(staging_db.parent)

            # --- Publish: swap DB, then CAS generations under the CAS lock. ---
            token = uuid.uuid4().hex
            prev_db = target_db_path.parent / f".{target_db_path.name}.prev-{token}"
            blobs_dest_root = target_cas_root / "blobs"
            prev_blobs = target_cas_root / f".blobs.prev-{token}"
            quarantine_dest_root = target_cas_root / "quarantine"
            prev_quarantine = target_cas_root / f".quarantine.prev-{token}"
            had_db = target_db_path.exists()
            had_blobs = blobs_dest_root.exists()
            had_quarantine = quarantine_dest_root.exists()
            swapped_db = False
            swapped_blobs = False
            swapped_quarantine = False
            journal_path = restore_journal_path(target_db_path)
            journal_payload: dict[str, object] = {
                "phase": "prepared",
                "prev_db": prev_db.name,
                "prev_blobs_name": prev_blobs.name,
                "prev_quarantine_name": prev_quarantine.name,
                "had_db": had_db,
                "had_blobs": had_blobs,
                "had_quarantine": had_quarantine,
            }
            write_restore_journal(journal_path, journal_payload)
            try:
                if had_db:
                    # IMP-05: move WAL sidecars aside BEFORE the DB rename so
                    # a crash in between can never orphan committed WAL data.
                    for suffix in ("-wal", "-shm"):
                        sidecar = target_db_path.with_name(target_db_path.name + suffix)
                        if sidecar.exists():
                            os.replace(sidecar, prev_db.with_name(prev_db.name + suffix))
                    os.replace(target_db_path, prev_db)
                os.replace(staging_db, target_db_path)
                swapped_db = True
                if had_blobs:
                    os.replace(blobs_dest_root, prev_blobs)
                os.replace(staging_blobs, blobs_dest_root)
                swapped_blobs = True
                if had_quarantine:
                    os.replace(quarantine_dest_root, prev_quarantine)
                os.replace(staging_cas / "quarantine", quarantine_dest_root)
                swapped_quarantine = True
            except BaseException:
                # Best-effort rollback to the previous generation.
                if swapped_quarantine and prev_quarantine.exists():
                    shutil.rmtree(quarantine_dest_root, ignore_errors=True)
                    os.replace(prev_quarantine, quarantine_dest_root)
                if swapped_blobs and prev_blobs.exists():
                    shutil.rmtree(blobs_dest_root, ignore_errors=True)
                    os.replace(prev_blobs, blobs_dest_root)
                if swapped_db and prev_db.exists():
                    target_db_path.unlink(missing_ok=True)
                    os.replace(prev_db, target_db_path)
                    for suffix in ("-wal", "-shm"):
                        prev_sidecar = prev_db.with_name(prev_db.name + suffix)
                        if prev_sidecar.exists():
                            os.replace(
                                prev_sidecar,
                                target_db_path.with_name(target_db_path.name + suffix),
                            )
                journal_path.unlink(missing_ok=True)
                raise
            # Commit point: after this journal flip, recovery rolls forward.
            write_restore_journal(journal_path, {**journal_payload, "phase": "committed"})
            for prev in (prev_db, prev_blobs, prev_quarantine):
                if prev.is_dir():
                    shutil.rmtree(prev, ignore_errors=True)
                elif prev.exists():
                    prev.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                stale = prev_db.with_name(prev_db.name + suffix)
                stale.unlink(missing_ok=True)
            _fsync_dir(target_db_path.parent)
            _fsync_dir(target_cas_root)
            journal_path.unlink(missing_ok=True)
        finally:
            shutil.rmtree(staging_root, ignore_errors=True)

    return RestoreResult(
        restored_position=restored_position,
        blobs_restored=restored_count,
        suppressed_erased_refs=tuple(sorted(set(suppressed_rids))),
        projections_verified=projections_ok,
    )
