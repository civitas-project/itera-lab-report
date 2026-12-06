"""Content-addressed protected blob storage with domain separation, pins, and erasure."""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
from itera_lab_report.domain.values import parse_utc_timestamp
from itera_lab_report.ports.store import ErasureRecord, GcReport, StagedBlobResult

if TYPE_CHECKING:
    from pathlib import Path

_MAX_BLOB_BYTES = 128 * 1024 * 1024


def cas_lock_path(cas_root: Path) -> Path:
    """Path of the cross-process CAS storage lock file."""
    return cas_root / ".cas.lock"


class _CasStorageLock:
    """Context manager holding the exclusive cross-process CAS flock."""

    def __init__(self, cas_root: Path) -> None:
        self._cas_root = cas_root
        self._fd: int | None = None

    def __enter__(self) -> None:
        import fcntl

        self._cas_root.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(cas_lock_path(self._cas_root), os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(self._fd, fcntl.LOCK_EX)

    def __exit__(self, *exc: object) -> Literal[False]:
        import fcntl

        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
                self._fd = None
        return False


def cas_storage_lock(cas_root: Path) -> _CasStorageLock:
    """Exclusive cross-process lock serializing CAS file lifecycle operations.

    The SQLite store's thread lock + BEGIN IMMEDIATE only serialize database
    decisions; blob publish/sweep/erase filesystem phases additionally hold
    this flock so GC can never unlink a blob another process is publishing
    or has just committed.
    """
    return _CasStorageLock(cas_root)


def restore_journal_path(target_db_path: Path) -> Path:
    """Journal marking an in-flight restore publication (closure C3)."""
    return target_db_path.parent / f".{target_db_path.name}.restore-journal.json"


def write_restore_journal(journal_path: Path, payload: dict[str, object]) -> None:
    import json

    tmp = journal_path.with_name(journal_path.name + f".tmp-{uuid.uuid4().hex}")
    tmp.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    # Fsync file content BEFORE rename (IMP-04): power loss must never leave
    # a renamed-but-empty/corrupt journal behind.
    fd = os.open(tmp, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, journal_path)
    _fsync_dir(journal_path.parent)


def recover_pending_restore(*, target_db_path: Path, target_cas_root: Path) -> bool:
    """Deterministically finish or roll back an interrupted restore publication.

    The journal phase is the commit point: ``prepared`` rolls every swapped
    component back to its previous generation (or removes the new component
    when there was no previous one); ``committed`` rolls forward by deleting
    previous generations. Runs under the CAS lock; safe to call repeatedly.
    """
    import json

    journal_path = restore_journal_path(target_db_path)
    if not journal_path.is_file():
        return False
    with cas_storage_lock(target_cas_root):
        if not journal_path.is_file():
            return False
        try:
            data = json.loads(journal_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            # IMP-04: corrupt journal after journaled publication fails
            # closed; never silently serve a possibly mixed generation.
            raise DomainError(
                "CORRUPT_RECOVERY", "Restore journal is corrupt; refusing to open generation"
            ) from exc
        if not isinstance(data, dict):
            raise DomainError(
                "CORRUPT_RECOVERY", "Restore journal is malformed; refusing to open generation"
            )
        # IMP-04: semantically incomplete journals fail closed too — missing
        # fields must never resolve to parent-directory paths.
        _required = (
            "phase",
            "prev_db",
            "prev_blobs_name",
            "prev_quarantine_name",
            "had_db",
            "had_blobs",
            "had_quarantine",
        )
        if any(k not in data for k in _required) or data.get("phase") not in (
            "prepared",
            "committed",
        ):
            raise DomainError(
                "CORRUPT_RECOVERY", "Restore journal fields incomplete; refusing to open"
            )
        for _name_key in ("prev_db", "prev_blobs_name", "prev_quarantine_name"):
            _val = str(data.get(_name_key, ""))
            if not _val or "/" in _val or "\\" in _val or _val in (".", ".."):
                raise DomainError("CORRUPT_RECOVERY", "Restore journal contains unsafe path names")
        db_parent = target_db_path.parent

        def _resolve(key: str) -> Path:
            return db_parent / str(data.get(key, ""))

        prev_db = _resolve("prev_db")
        prev_blobs = target_cas_root / str(data.get("prev_blobs_name", ""))
        prev_quarantine = target_cas_root / str(data.get("prev_quarantine_name", ""))
        blobs_dest = target_cas_root / "blobs"
        quarantine_dest = target_cas_root / "quarantine"
        if data.get("phase") == "committed":
            for prev in (prev_db, prev_blobs, prev_quarantine):
                if prev.is_dir():
                    shutil.rmtree(prev, ignore_errors=True)
                elif prev.exists():
                    prev.unlink(missing_ok=True)
            for suffix in ("-wal", "-shm"):
                prev_db.with_name(prev_db.name + suffix).unlink(missing_ok=True)
        else:
            # Roll back DB (with WAL sidecars moved alongside prev_db).
            if prev_db.exists():
                target_db_path.unlink(missing_ok=True)
                for suffix in ("-wal", "-shm"):
                    target_db_path.with_name(target_db_path.name + suffix).unlink(missing_ok=True)
                os.replace(prev_db, target_db_path)
                for suffix in ("-wal", "-shm"):
                    sidecar = prev_db.with_name(prev_db.name + suffix)
                    if sidecar.exists():
                        os.replace(sidecar, target_db_path.with_name(target_db_path.name + suffix))
            elif (
                prev_db.with_name(prev_db.name + "-wal").exists()
                or prev_db.with_name(prev_db.name + "-shm").exists()
            ):
                # IMP-05: crash after sidecars moved aside but before DB swap:
                # put the orphaned WAL sidecars back next to the live DB.
                for suffix in ("-wal", "-shm"):
                    _prev_side = prev_db.with_name(prev_db.name + suffix)
                    if _prev_side.exists():
                        os.replace(
                            _prev_side, target_db_path.with_name(target_db_path.name + suffix)
                        )
            elif not data.get("had_db") and target_db_path.exists():
                target_db_path.unlink(missing_ok=True)
                for suffix in ("-wal", "-shm"):
                    target_db_path.with_name(target_db_path.name + suffix).unlink(missing_ok=True)
            if prev_blobs.exists():
                shutil.rmtree(blobs_dest, ignore_errors=True)
                os.replace(prev_blobs, blobs_dest)
            elif not data.get("had_blobs") and blobs_dest.exists():
                shutil.rmtree(blobs_dest, ignore_errors=True)
            if prev_quarantine.exists():
                shutil.rmtree(quarantine_dest, ignore_errors=True)
                os.replace(prev_quarantine, quarantine_dest)
            elif not data.get("had_quarantine") and quarantine_dest.exists():
                shutil.rmtree(quarantine_dest, ignore_errors=True)
        journal_path.unlink(missing_ok=True)
        _fsync_dir(db_parent)
        _fsync_dir(target_cas_root)
        return True


def _fsync_dir(directory: Path) -> None:
    """Best-effort directory fsync for atomic rename durability where supported."""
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


class CasProtectedStore:
    """Authority-owned CAS storage implementing ``ProtectedStorePort``."""

    def __init__(
        self, cas_root: Path, db_path: Path, *, max_blob_bytes: int = _MAX_BLOB_BYTES
    ) -> None:
        # A previous process may have died mid-restore-publication: finish or
        # roll back its journal before exposing this generation (closure C3).
        recover_pending_restore(target_db_path=db_path, target_cas_root=cas_root)
        self._cas_root = cas_root
        self._db_path = db_path
        self._max_blob_bytes = max_blob_bytes
        self._staging_dir = cas_root / "staging"
        self._blobs_dir = cas_root / "blobs"
        self._quarantine_dir = cas_root / "quarantine"
        self._staging_dir.mkdir(parents=True, exist_ok=True)
        self._blobs_dir.mkdir(parents=True, exist_ok=True)
        self._quarantine_dir.mkdir(parents=True, exist_ok=True)
        for domain in ProtectionDomain:
            (self._blobs_dir / domain.value).mkdir(parents=True, exist_ok=True)
        # Owner-only storage directories regardless of process umask (P1-15).
        for directory in (
            self._cas_root,
            self._staging_dir,
            self._blobs_dir,
            self._quarantine_dir,
            *(self._blobs_dir / d.value for d in ProtectionDomain),
        ):
            with contextlib.suppress(OSError):
                os.chmod(directory, 0o700)
        # Legacy blob files created world-readable (pre-P1-15) are normalized
        # to owner-only on open (B42); new blobs are written 0o400 directly.
        for domain_dir in (self._blobs_dir / d.value for d in ProtectionDomain):
            if not domain_dir.is_dir():
                continue
            for shard in domain_dir.iterdir():
                if not shard.is_dir():
                    continue
                for blob_file in shard.iterdir():
                    if blob_file.is_file():
                        with contextlib.suppress(OSError):
                            os.chmod(blob_file, 0o400)

    def _locked(self) -> _CasStorageLock:
        """Hold the cross-process CAS lock (see ``cas_storage_lock``)."""
        return cas_storage_lock(self._cas_root)

    def storage_lock(self) -> _CasStorageLock:
        """Public cross-process CAS lock context for cooperating writers."""
        return cas_storage_lock(self._cas_root)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, isolation_level=None, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA synchronous = FULL")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    def blob_path_for(self, domain: ProtectionDomain, sha256_hex: str) -> Path:
        """Internal path for a domain-partitioned CAS object."""
        return self._blobs_dir / domain.value / sha256_hex[:2] / sha256_hex

    def stage_bytes(
        self,
        data: bytes,
        *,
        domain: ProtectionDomain,
        content_type: str,
        now_utc: str,
        pin_ttl_seconds: int = 300,
        staged_by_actor: str = "",
        staged_scope_ref: str = "",
    ) -> StagedBlobResult:
        with self._locked():
            result = self._stage_bytes_locked(
                data,
                domain=domain,
                content_type=content_type,
                now_utc=now_utc,
                pin_ttl_seconds=pin_ttl_seconds,
                staged_by_actor=staged_by_actor,
                staged_scope_ref=staged_scope_ref,
            )
        return result

    def _stage_bytes_locked(
        self,
        data: bytes,
        *,
        domain: ProtectionDomain,
        content_type: str,
        now_utc: str,
        pin_ttl_seconds: int = 300,
        staged_by_actor: str = "",
        staged_scope_ref: str = "",
    ) -> StagedBlobResult:
        """Persist bytes durably before committing any event reference (blob-before-reference)."""
        if len(data) > self._max_blob_bytes:
            raise DomainError(
                "VALIDATION_ERROR",
                f"Blob size {len(data)} exceeds limit {self._max_blob_bytes}",
            )
        if not content_type.strip():
            raise DomainError("VALIDATION_ERROR", "content_type must be non-empty")
        now_dt = parse_utc_timestamp(now_utc)
        expires_iso = (now_dt + timedelta(seconds=max(1, pin_ttl_seconds))).isoformat()

        sha256_hex = hashlib.sha256(data).hexdigest()
        ref_id = f"pref_{uuid.uuid4().hex}"
        pin_id = f"pin_{uuid.uuid4().hex}"

        staging_file = self._staging_dir / f"{ref_id}.tmp"
        staging_fd = os.open(staging_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(staging_fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())

        target_path = self.blob_path_for(domain, sha256_hex)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if target_path.exists():
            existing_hash = hashlib.sha256(target_path.read_bytes()).hexdigest()
            if existing_hash != sha256_hex:
                self._quarantine_file(target_path, domain, f"corrupt_{ref_id}", sha256_hex)
                os.replace(staging_file, target_path)
                os.chmod(target_path, 0o400)
                _fsync_dir(target_path.parent)
            else:
                staging_file.unlink(missing_ok=True)
        else:
            os.replace(staging_file, target_path)
            os.chmod(target_path, 0o400)
            _fsync_dir(target_path.parent)

        # Verify on-disk readback integrity prior to registering metadata reference.
        readback_hash = hashlib.sha256(target_path.read_bytes()).hexdigest()
        if readback_hash != sha256_hex:
            raise DomainError("EXECUTION_FAILURE", "CAS readback digest mismatch after write")

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(protected_refs)")}
            if "staged_by_actor" not in cols:
                conn.execute(
                    "ALTER TABLE protected_refs ADD COLUMN staged_by_actor TEXT NOT NULL DEFAULT ''"
                )
            if "staged_scope_ref" not in cols:
                conn.execute(
                    "ALTER TABLE protected_refs "
                    "ADD COLUMN staged_scope_ref TEXT NOT NULL DEFAULT ''"
                )
            conn.execute(
                """
                INSERT INTO protected_refs
                (ref_id, domain, sha256_hex, size_bytes, content_type, status,
                 created_at_utc, staged_by_actor, staged_scope_ref)
                VALUES (?, ?, ?, ?, ?, 'staged', ?, ?, ?)
                """,
                (
                    ref_id,
                    domain.value,
                    sha256_hex,
                    len(data),
                    content_type,
                    now_utc,
                    staged_by_actor,
                    staged_scope_ref,
                ),
            )
            conn.execute(
                """
                INSERT INTO cas_pins (pin_id, ref_id, expires_at_utc)
                VALUES (?, ?, ?)
                """,
                (pin_id, ref_id, expires_iso),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        return StagedBlobResult(
            protected_ref=ProtectedRef(ref_id=ref_id, domain=domain),
            pin_id=pin_id,
            size_bytes=len(data),
            sha256_hex=sha256_hex,
        )

    def read_bytes(self, ref: ProtectedRef) -> bytes:
        """Read and verify SHA-256 of protected bytes; quarantine and fail on corruption."""
        with self._locked():
            result = self._read_bytes_locked(ref)
        return result

    def _read_bytes_locked(self, ref: ProtectedRef) -> bytes:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT domain, sha256_hex, status FROM protected_refs WHERE ref_id = ?",
                (ref.ref_id,),
            ).fetchone()
        finally:
            conn.close()

        if row is None or str(row["domain"]) != ref.domain.value:
            raise DomainError("NOT_FOUND", f"Unknown ProtectedRef {ref.ref_id!r}")
        status = str(row["status"])
        if status == "erased":
            raise DomainError("BLOB_ERASED", f"ProtectedRef {ref.ref_id!r} has been erased")
        if status == "quarantined":
            raise DomainError("BLOB_CORRUPTED", f"ProtectedRef {ref.ref_id!r} is quarantined")

        expected_sha = str(row["sha256_hex"])
        blob_path = self.blob_path_for(ref.domain, expected_sha)
        if not blob_path.is_file():
            self._mark_quarantined(ref.ref_id)
            raise DomainError(
                "BLOB_CORRUPTED",
                f"CAS blob missing on disk for {ref.ref_id!r}; quarantined",
            )

        payload = blob_path.read_bytes()
        actual_sha = hashlib.sha256(payload).hexdigest()
        if actual_sha != expected_sha:
            self._quarantine_file(blob_path, ref.domain, ref.ref_id, expected_sha)
            self._mark_quarantined(ref.ref_id)
            raise DomainError(
                "BLOB_CORRUPTED",
                f"CAS digest mismatch for {ref.ref_id!r}; quarantined",
            )
        return payload

    def check_disk_integrity_no_lock(self, ref: ProtectedRef, expected_sha: str) -> bool:
        """Verify physical CAS file matches expected digest without opening a SQLite write."""
        blob_path = self.blob_path_for(ref.domain, expected_sha)
        if not blob_path.is_file():
            return False
        actual_sha = hashlib.sha256(blob_path.read_bytes()).hexdigest()
        return actual_sha == expected_sha

    def quarantine_corrupted_ref(self, ref: ProtectedRef) -> None:
        """Move any corrupted disk file to quarantine and mark ProtectedRef quarantined."""
        with self._locked():
            self._quarantine_corrupted_ref_locked(ref)

    def _quarantine_corrupted_ref_locked(self, ref: ProtectedRef) -> None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT sha256_hex FROM protected_refs WHERE ref_id = ?",
                (ref.ref_id,),
            ).fetchone()
        finally:
            conn.close()
        if row is not None:
            sha = str(row["sha256_hex"])
            blob_path = self.blob_path_for(ref.domain, sha)
            self._quarantine_file(blob_path, ref.domain, ref.ref_id, sha)
        self._mark_quarantined(ref.ref_id)

    def verify_ref_integrity(self, ref: ProtectedRef) -> bool:
        """Verify stored bytes match expected digest without returning bytes."""
        try:
            _ = self.read_bytes(ref)
        except DomainError as exc:
            if exc.code in ("BLOB_CORRUPTED", "BLOB_ERASED", "NOT_FOUND"):
                return False
            raise
        return True

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        if pid == os.getpid():
            return True
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        return True

    def _reconcile_snapshot_pins(self, conn: sqlite3.Connection, now_dt: datetime) -> None:
        """Delete snapshot pins owned by dead backup processes (closure C3)."""
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(snapshot_pinned_refs)")}
        if "owner_pid" not in cols:
            return
        rows = conn.execute(
            "SELECT snapshot_id, created_at_utc, owner_pid FROM snapshot_pinned_refs"
        ).fetchall()
        for row in rows:
            snapshot_id = str(row["snapshot_id"])
            owner_pid = int(row["owner_pid"] or 0)
            created = str(row["created_at_utc"] or "")
            abandoned = False
            if owner_pid > 0:
                abandoned = not self._pid_alive(owner_pid)
            elif not created:
                # Legacy pin without owner/timestamp: orphaned by definition
                # for any current-version backup (which always writes both).
                abandoned = True
            else:
                try:
                    age = now_dt - parse_utc_timestamp(created)
                    abandoned = age.total_seconds() > 3600
                except ValueError, TypeError:
                    abandoned = True
            if abandoned:
                conn.execute(
                    "DELETE FROM snapshot_pinned_refs WHERE snapshot_id = ?", (snapshot_id,)
                )

    def garbage_collect(self, *, now_utc: str, dry_run: bool = True) -> GcReport:
        """Mark-and-sweep unreferenced blobs and expired staged pins."""
        with self._locked():
            result = self._garbage_collect_locked(now_utc=now_utc, dry_run=dry_run)
        return result

    def _garbage_collect_locked(self, *, now_utc: str, dry_run: bool = True) -> GcReport:
        now_dt = parse_utc_timestamp(now_utc)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                "SELECT ref_id, domain, sha256_hex, status FROM protected_refs"
            ).fetchall()
            pin_rows = conn.execute(
                "SELECT pin_id, ref_id, expires_at_utc FROM cas_pins"
            ).fetchall()
            # Recover pins orphaned by a dead backup process (closure C3):
            # a pin whose owner pid no longer exists, or a legacy pin older
            # than one hour with no owner, stops blocking GC. Pins belonging
            # to a live process are never touched (no time-only expiry).
            if not dry_run:
                self._reconcile_snapshot_pins(conn, now_dt)
            barrier_pins = conn.execute("SELECT ref_id FROM snapshot_pinned_refs").fetchall()

            active_pin_refs: set[str] = set()
            expired_pin_ids: list[str] = []
            for pr in pin_rows:
                exp = parse_utc_timestamp(str(pr["expires_at_utc"]))
                if exp > now_dt:
                    active_pin_refs.add(str(pr["ref_id"]))
                else:
                    expired_pin_ids.append(str(pr["pin_id"]))

            snapshot_refs = {str(r["ref_id"]) for r in barrier_pins}

            live_keys: set[tuple[str, str]] = set()
            pinned_count = 0
            quarantined_count = 0
            expired_staged_ref_ids: list[str] = []

            for r in rows:
                ref_id = str(r["ref_id"])
                domain = str(r["domain"])
                sha = str(r["sha256_hex"])
                status = str(r["status"])
                if status == "committed" or ref_id in snapshot_refs:
                    live_keys.add((domain, sha))
                elif status == "staged":
                    if ref_id in active_pin_refs:
                        live_keys.add((domain, sha))
                        pinned_count += 1
                    else:
                        expired_staged_ref_ids.append(ref_id)
                elif status == "quarantined":
                    quarantined_count += 1

            if not dry_run:
                for pid in expired_pin_ids:
                    conn.execute("DELETE FROM cas_pins WHERE pin_id = ?", (pid,))
                for rid in expired_staged_ref_ids:
                    conn.execute("DELETE FROM protected_refs WHERE ref_id = ?", (rid,))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        kept = 0
        deleted_blobs = 0
        for domain in ProtectionDomain:
            dom_dir = self._blobs_dir / domain.value
            if not dom_dir.is_dir():
                continue
            for path in sorted(dom_dir.rglob("*")):
                if not path.is_file():
                    continue
                sha = path.name
                if (domain.value, sha) in live_keys:
                    kept += 1
                else:
                    deleted_blobs += 1
                    if not dry_run:
                        os.chmod(path, 0o600)
                        path.unlink()
                        _fsync_dir(path.parent)

        deleted_staging = 0
        for spath in sorted(self._staging_dir.glob("*")):
            if spath.is_file():
                if spath.stem in active_pin_refs:
                    continue
                deleted_staging += 1
                if not dry_run:
                    spath.unlink(missing_ok=True)

        return GcReport(
            dry_run=dry_run,
            kept_blobs=kept,
            pinned_blobs=pinned_count,
            deleted_blobs=deleted_blobs,
            deleted_staging_files=deleted_staging,
            quarantined_blobs=quarantined_count,
        )

    def erase_payload(self, ref: ProtectedRef, *, now_utc: str) -> ErasureRecord:
        """Erase protected bytes, remove staging copies, and record restore barrier."""
        with self._locked():
            result = self._erase_payload_locked(ref, now_utc=now_utc)
        return result

    def _erase_payload_locked(self, ref: ProtectedRef, *, now_utc: str) -> ErasureRecord:
        parse_utc_timestamp(now_utc)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT domain, sha256_hex, status FROM protected_refs WHERE ref_id = ?",
                (ref.ref_id,),
            ).fetchone()
            sha, barrier_pos, still_referenced = self._apply_erase_tx(conn, row, ref, now_utc)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        removed = 0
        if still_referenced is None:
            blob_path = self.blob_path_for(ref.domain, sha)
            if blob_path.exists():
                os.chmod(blob_path, 0o600)
                blob_path.unlink()
                _fsync_dir(blob_path.parent)
                removed += 1
        staging_tmp = self._staging_dir / f"{ref.ref_id}.tmp"
        if staging_tmp.exists():
            staging_tmp.unlink()
            removed += 1

        return ErasureRecord(
            ref_id=ref.ref_id,
            erased_at_utc=now_utc,
            restore_barrier_position=barrier_pos,
            removed_files=removed,
        )

    def _apply_erase_tx(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row | None,
        ref: ProtectedRef,
        now_utc: str,
    ) -> tuple[str, int, sqlite3.Row | None]:
        if row is None or str(row["domain"]) != ref.domain.value:
            raise DomainError("NOT_FOUND", f"Unknown ProtectedRef {ref.ref_id!r}")
        sha = str(row["sha256_hex"])
        conn.execute("DELETE FROM cas_pins WHERE ref_id = ?", (ref.ref_id,))
        conn.execute(
            "UPDATE protected_refs SET status = 'erased' WHERE ref_id = ?",
            (ref.ref_id,),
        )
        max_pos_row = conn.execute(
            "SELECT COALESCE(MAX(commit_position), 0) AS m FROM events"
        ).fetchone()
        barrier_pos = int(max_pos_row["m"]) if max_pos_row is not None else 0
        conn.execute(
            """
            INSERT INTO erasure_barriers (ref_id, erased_at_utc, restore_barrier_position)
            VALUES (?, ?, ?)
            """,
            (ref.ref_id, now_utc, barrier_pos),
        )
        still_referenced = conn.execute(
            """
            SELECT 1 FROM protected_refs
            WHERE domain = ? AND sha256_hex = ? AND status IN ('staged', 'committed')
            LIMIT 1
            """,
            (ref.domain.value, sha),
        ).fetchone()
        return sha, barrier_pos, still_referenced

    def _mark_quarantined(self, ref_id: str) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "UPDATE protected_refs SET status = 'quarantined' WHERE ref_id = ?",
                (ref_id,),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def _quarantine_file(
        self, blob_path: Path, domain: ProtectionDomain, ref_id: str, expected_sha: str
    ) -> None:
        q_dir = self._quarantine_dir / domain.value
        q_dir.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            os.chmod(q_dir, 0o700)
        dest = q_dir / f"{ref_id}_{expected_sha}"
        if blob_path.exists():
            os.chmod(blob_path, 0o600)
            if self._other_live_refs_exist(domain, expected_sha, exclude_ref_id=ref_id):
                # Shared digest: never move the only physical copy away from
                # other live refs — quarantine a copy for forensics instead.
                shutil.copy2(blob_path, dest)
            else:
                os.replace(blob_path, dest)
            _fsync_dir(blob_path.parent)
            _fsync_dir(dest.parent)

    def _other_live_refs_exist(
        self, domain: ProtectionDomain, sha256_hex: str, *, exclude_ref_id: str
    ) -> bool:
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT 1 FROM protected_refs
                WHERE domain = ? AND sha256_hex = ? AND ref_id != ?
                  AND status IN ('staged', 'committed')
                LIMIT 1
                """,
                (domain.value, sha256_hex, exclude_ref_id),
            ).fetchone()
        finally:
            conn.close()
        return row is not None

    def reconcile_erased_refs(self, erased_ref_ids: frozenset[str], *, now_utc: str) -> int:
        """Complete CAS erasure for refs the event log already marks erased.

        Crash recovery for the unified erasure lifecycle: whatever crashed
        between the erasure event commit and CAS deletion is finished here,
        idempotently. Returns how many refs were completed.
        """
        completed = 0
        with self._locked():
            for ref_id in sorted(erased_ref_ids):
                conn = self._connect()
                try:
                    row = conn.execute(
                        "SELECT domain, status FROM protected_refs WHERE ref_id = ?",
                        (ref_id,),
                    ).fetchone()
                finally:
                    conn.close()
                if row is None or str(row["status"]) == "erased":
                    continue
                ref = ProtectedRef(ref_id=ref_id, domain=ProtectionDomain(str(row["domain"])))
                self._erase_payload_locked(ref, now_utc=now_utc)
                completed += 1
        return completed
