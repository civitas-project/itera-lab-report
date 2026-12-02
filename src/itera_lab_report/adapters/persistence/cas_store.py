"""Content-addressed protected blob storage with domain separation, pins, and erasure."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import uuid
from datetime import timedelta
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
from itera_lab_report.domain.values import parse_utc_timestamp
from itera_lab_report.ports.store import ErasureRecord, GcReport, StagedBlobResult

if TYPE_CHECKING:
    from pathlib import Path

_MAX_BLOB_BYTES = 128 * 1024 * 1024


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
        with staging_file.open("wb") as handle:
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
                os.chmod(target_path, 0o444)
                _fsync_dir(target_path.parent)
            else:
                staging_file.unlink(missing_ok=True)
        else:
            os.replace(staging_file, target_path)
            os.chmod(target_path, 0o444)
            _fsync_dir(target_path.parent)

        # Verify on-disk readback integrity prior to registering metadata reference.
        readback_hash = hashlib.sha256(target_path.read_bytes()).hexdigest()
        if readback_hash != sha256_hex:
            raise DomainError("EXECUTION_FAILURE", "CAS readback digest mismatch after write")

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO protected_refs
                (ref_id, domain, sha256_hex, size_bytes, content_type, status, created_at_utc)
                VALUES (?, ?, ?, ?, ?, 'staged', ?)
                """,
                (ref_id, domain.value, sha256_hex, len(data), content_type, now_utc),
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

    def garbage_collect(self, *, now_utc: str, dry_run: bool = True) -> GcReport:
        """Mark-and-sweep unreferenced blobs and expired staged pins."""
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
        dest = q_dir / f"{ref_id}_{expected_sha}"
        if blob_path.exists():
            os.chmod(blob_path, 0o600)
            os.replace(blob_path, dest)
            _fsync_dir(blob_path.parent)
