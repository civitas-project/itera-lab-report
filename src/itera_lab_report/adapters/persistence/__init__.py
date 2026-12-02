"""SQLite transactional event store, backup/restore, and durable CAS adapters."""

from __future__ import annotations

from itera_lab_report.adapters.persistence.backup import (
    BackupManifest,
    RestoreResult,
    create_consistent_backup,
    restore_backup_with_erasure_barrier,
)
from itera_lab_report.adapters.persistence.cas_store import CasProtectedStore
from itera_lab_report.adapters.persistence.sqlite_store import SQLiteEventStore

__all__ = [
    "BackupManifest",
    "CasProtectedStore",
    "RestoreResult",
    "SQLiteEventStore",
    "create_consistent_backup",
    "restore_backup_with_erasure_barrier",
]
