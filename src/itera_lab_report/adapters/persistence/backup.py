"""Consistent online SQLite+CAS backup & restore enforcing privacy erasure barriers."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import ProtectionDomain
from itera_lab_report.domain.values import canonical_sha256_hex

if TYPE_CHECKING:
    from pathlib import Path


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


def create_consistent_backup(
    *,
    db_path: Path,
    cas_root: Path,
    backup_dir: Path,
    now_utc: str,
) -> BackupManifest:
    """Create atomic online SQLite backup and verified CAS snapshot excluding erased payloads."""
    if not db_path.is_file():
        raise DomainError("NOT_FOUND", f"Source database missing: {db_path}")

    backup_dir.mkdir(parents=True, exist_ok=True)
    dst_db = backup_dir / "authority.sqlite3"
    dst_cas = backup_dir / "cas_blobs"
    if dst_db.exists():
        dst_db.unlink()
    if dst_cas.exists():
        shutil.rmtree(dst_cas)
    dst_cas.mkdir(parents=True, exist_ok=True)

    src_conn = sqlite3.connect(db_path, timeout=10.0)
    dst_conn = sqlite3.connect(dst_db, timeout=10.0)
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()

    # Inspect committed snapshot state & active erased refs inside backup SQLite
    snap_conn = sqlite3.connect(dst_db, timeout=5.0)
    snap_conn.row_factory = sqlite3.Row
    erased_sha_by_domain: set[tuple[str, str]] = set()
    try:
        wm_row = snap_conn.execute(
            "SELECT COALESCE(MAX(commit_position), 0) AS pos FROM events"
        ).fetchone()
        snap_pos = int(wm_row["pos"]) if wm_row is not None else 0
        erased_map = _collect_erased_refs_from_db(dst_db)
        if erased_map:
            for row in snap_conn.execute(
                "SELECT ref_id, domain, sha256_hex, status FROM protected_refs"
            ):
                rid = str(row["ref_id"])
                if rid in erased_map or str(row["status"]) == "erased":
                    erased_sha_by_domain.add((str(row["domain"]), str(row["sha256_hex"])))
    finally:
        snap_conn.close()

    cas_blobs_index: dict[str, str] = {}
    blobs_root = cas_root / "blobs"
    for dom in ProtectionDomain:
        dom_dir = blobs_root / dom.value
        if not dom_dir.is_dir():
            continue
        for file_path in sorted(dom_dir.rglob("*")):
            if not file_path.is_file():
                continue
            digest = _sha256_file(file_path)
            if digest != file_path.name:
                raise DomainError(
                    "CORRUPT_BLOB",
                    f"CAS corruption detected during backup at {file_path}",
                )
            if (dom.value, digest) in erased_sha_by_domain:
                continue
            rel_key = f"{dom.value}/{digest[:2]}/{digest}"
            dest_file = dst_cas / rel_key
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file_path, dest_file)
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
    manifest_file = backup_dir / "backup_manifest.json"
    manifest_file.write_text(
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
    return manifest


def restore_backup_with_erasure_barrier(
    *,
    backup_dir: Path,
    target_db_path: Path,
    target_cas_root: Path,
    now_utc: str,
) -> RestoreResult:
    """Verify backup digests and restore SQLite+CAS while blocking erased payload resurrection."""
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

    # Verify every backed-up CAS blob before touching live state.
    src_cas = backup_dir / "cas_blobs"
    for rel_key, expected_blob_sha in cas_blobs.items():
        blob_file = src_cas / rel_key
        if not blob_file.is_file():
            raise DomainError("CORRUPT_BACKUP", f"Missing backup CAS blob: {rel_key}")
        if _sha256_file(blob_file) != expected_blob_sha:
            raise DomainError("CORRUPT_BACKUP", f"Corrupt backup CAS blob: {rel_key}")

    # Collect host erasure barriers so older backups cannot resurrect deleted payloads
    host_erased = _collect_erased_refs_from_db(target_db_path)
    all_erased_refs: dict[str, str] = {
        rid: raw_ts or now_utc for rid, raw_ts in host_erased.items()
    }
    for rid in erased_list:
        all_erased_refs.setdefault(rid, now_utc)

    target_db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = target_db_path.with_suffix(".restore.tmp")
    shutil.copy2(src_db, tmp_db)
    os.replace(tmp_db, target_db_path)

    # Identify any blob SHA linked to suppressed erased refs inside the restored DB
    suppressed_shas: set[tuple[str, str]] = set()
    suppressed_rids: list[str] = []
    if all_erased_refs:
        rconn = sqlite3.connect(target_db_path, isolation_level=None, timeout=10.0)
        rconn.row_factory = sqlite3.Row
        try:
            rconn.execute("BEGIN IMMEDIATE")
            for row in rconn.execute("SELECT ref_id, domain, sha256_hex FROM protected_refs"):
                rid = str(row["ref_id"])
                if rid in all_erased_refs:
                    suppressed_shas.add((str(row["domain"]), str(row["sha256_hex"])))
                    suppressed_rids.append(rid)
                    rconn.execute(
                        "UPDATE protected_refs SET status = 'erased' WHERE ref_id = ?",
                        (rid,),
                    )
            for rid, erased_at in sorted(all_erased_refs.items()):
                existing_barrier = rconn.execute(
                    "SELECT 1 FROM erasure_barriers WHERE ref_id = ?", (rid,)
                ).fetchone()
                if existing_barrier is None:
                    rconn.execute(
                        "INSERT INTO erasure_barriers "
                        "(ref_id, erased_at_utc, restore_barrier_position) VALUES (?, ?, ?)",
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

    # Rebuild target CAS without suppressed erased blobs.
    blobs_dest_root = target_cas_root / "blobs"
    if blobs_dest_root.exists():
        shutil.rmtree(blobs_dest_root)
    for dom in ProtectionDomain:
        (blobs_dest_root / dom.value).mkdir(parents=True, exist_ok=True)
    (target_cas_root / "staging").mkdir(parents=True, exist_ok=True)
    (target_cas_root / "quarantine").mkdir(parents=True, exist_ok=True)

    restored_count = 0
    for rel_key, digest in sorted(cas_blobs.items()):
        dom_str = rel_key.split("/", 1)[0]
        if (dom_str, digest) in suppressed_shas:
            continue
        dest_file = blobs_dest_root / rel_key
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_cas / rel_key, dest_file)
        restored_count += 1

    from itera_lab_report.adapters.persistence.sqlite_store import SQLiteEventStore

    store = SQLiteEventStore(target_db_path)
    store.rebuild_projections()
    projections_ok = store.verify_projections_match_replay()
    return RestoreResult(
        restored_position=store.get_projection_watermark(),
        blobs_restored=restored_count,
        suppressed_erased_refs=tuple(sorted(set(suppressed_rids))),
        projections_verified=projections_ok,
    )
