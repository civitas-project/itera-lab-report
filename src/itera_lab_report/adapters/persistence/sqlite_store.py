"""Single-authority SQLite transactional event store and relational projections."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import uuid
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from itera_lab_report.domain.decisions import authorize_dedup_replay, decide
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.events import EventEnvelope, EventKind
from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain, SchemaVersion
from itera_lab_report.domain.reducers import apply_event, replay_events
from itera_lab_report.domain.state import CanonicalState
from itera_lab_report.domain.upcasters import upcast_event
from itera_lab_report.domain.values import (
    JsonValue,
    canonical_json_bytes,
    canonical_sha256_hex,
    freeze_value,
    thaw_value,
)
from itera_lab_report.ports.store import CommandCommitResult

if TYPE_CHECKING:
    from pathlib import Path

    from itera_lab_report.adapters.persistence.cas_store import CasProtectedStore
    from itera_lab_report.domain.commands import CommandEnvelope
    from itera_lab_report.ports.clock import IdGeneratorPort

_SCHEMA_VERSION = 2

_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS schema_migrations (
        version INTEGER PRIMARY KEY,
        applied_at_utc TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS streams (
        stream_id TEXT PRIMARY KEY,
        revision INTEGER NOT NULL CHECK (revision >= 0)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS events (
        commit_position INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id TEXT NOT NULL UNIQUE,
        transaction_id TEXT NOT NULL,
        stream_id TEXT NOT NULL,
        stream_revision INTEGER NOT NULL CHECK (stream_revision >= 1),
        causation_id TEXT NOT NULL,
        correlation_id TEXT NOT NULL,
        actor_ref TEXT NOT NULL,
        occurred_at_utc TEXT NOT NULL,
        schema_version TEXT NOT NULL,
        event_kind TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        UNIQUE (stream_id, stream_revision)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_events_stream ON events(stream_id, stream_revision)",
    "CREATE INDEX IF NOT EXISTS idx_events_tx ON events(transaction_id)",
    """
    CREATE TABLE IF NOT EXISTS command_dedup (
        scope_ref TEXT NOT NULL,
        command_id TEXT NOT NULL,
        actor_ref TEXT NOT NULL DEFAULT '',
        payload_hash TEXT NOT NULL,
        committed_revisions_json TEXT NOT NULL,
        projection_watermark INTEGER NOT NULL,
        events_json TEXT NOT NULL,
        result_json TEXT NOT NULL,
        PRIMARY KEY (scope_ref, command_id, actor_ref)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS protected_refs (
        ref_id TEXT PRIMARY KEY,
        domain TEXT NOT NULL,
        sha256_hex TEXT NOT NULL,
        size_bytes INTEGER NOT NULL,
        content_type TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('staged', 'committed', 'quarantined', 'erased')),
        created_at_utc TEXT NOT NULL,
        staged_by_actor TEXT NOT NULL DEFAULT '',
        staged_scope_ref TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cas_pins (
        pin_id TEXT PRIMARY KEY,
        ref_id TEXT NOT NULL REFERENCES protected_refs(ref_id) ON DELETE CASCADE,
        expires_at_utc TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_cas_pins_ref ON cas_pins(ref_id)",
    """
    CREATE TABLE IF NOT EXISTS snapshot_pinned_refs (
        snapshot_id TEXT NOT NULL,
        ref_id TEXT NOT NULL,
        created_at_utc TEXT NOT NULL DEFAULT '',
        owner_pid INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (snapshot_id, ref_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS storage_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS erasure_barriers (
        barrier_id INTEGER PRIMARY KEY AUTOINCREMENT,
        ref_id TEXT NOT NULL,
        erased_at_utc TEXT NOT NULL,
        restore_barrier_position INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS projection_watermarks (
        name TEXT PRIMARY KEY,
        commit_position INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS proj_workspaces (
        workspace_id TEXT PRIMARY KEY,
        owner_actor TEXT NOT NULL,
        active_profile_id TEXT NOT NULL,
        revision INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS proj_semesters (
        semester_id TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES proj_workspaces(workspace_id),
        label TEXT NOT NULL,
        revision INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS proj_courses (
        course_instance_id TEXT PRIMARY KEY,
        semester_id TEXT NOT NULL REFERENCES proj_semesters(semester_id),
        workspace_id TEXT NOT NULL,
        course_key TEXT NOT NULL,
        plugin_pin TEXT NOT NULL,
        academic_policy TEXT NOT NULL,
        revision INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS proj_reports (
        report_id TEXT PRIMARY KEY,
        course_instance_id TEXT NOT NULL REFERENCES proj_courses(course_instance_id),
        semester_id TEXT NOT NULL,
        workspace_id TEXT NOT NULL,
        module_id TEXT NOT NULL,
        state TEXT NOT NULL,
        template_version TEXT NOT NULL,
        policy_status TEXT NOT NULL,
        revision INTEGER NOT NULL,
        finalized_manifest_ref TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS proj_tasks (
        task_id TEXT PRIMARY KEY,
        report_id TEXT NOT NULL REFERENCES proj_reports(report_id),
        kind TEXT NOT NULL,
        state TEXT NOT NULL,
        risk TEXT NOT NULL,
        dimensions_json TEXT NOT NULL,
        input_fingerprint TEXT NOT NULL,
        blocking_gap_ids_json TEXT NOT NULL,
        active_attempt_id TEXT,
        revision INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_proj_tasks_report_state ON proj_tasks(report_id, state)",
    """
    CREATE TABLE IF NOT EXISTS proj_dependencies (
        predecessor_id TEXT NOT NULL,
        dependent_id TEXT NOT NULL,
        required INTEGER NOT NULL,
        dimensions_json TEXT NOT NULL,
        PRIMARY KEY (predecessor_id, dependent_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_proj_dep_dependent ON proj_dependencies(dependent_id)",
    """
    CREATE TABLE IF NOT EXISTS proj_gaps (
        gap_id TEXT PRIMARY KEY,
        report_id TEXT NOT NULL REFERENCES proj_reports(report_id),
        severity TEXT NOT NULL,
        reason TEXT NOT NULL,
        impacted_task_ids_json TEXT NOT NULL,
        status TEXT NOT NULL,
        waivable INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_proj_gaps_report ON proj_gaps(report_id, status)",
    """
    CREATE TABLE IF NOT EXISTS proj_decisions (
        decision_id TEXT PRIMARY KEY,
        report_id TEXT NOT NULL REFERENCES proj_reports(report_id),
        prompt TEXT NOT NULL,
        options_json TEXT NOT NULL,
        impacted_task_ids_json TEXT NOT NULL,
        base_revisions_json TEXT NOT NULL,
        required_risk TEXT NOT NULL,
        expires_at_utc TEXT NOT NULL,
        status TEXT NOT NULL,
        selected_option TEXT,
        resolved_by TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_proj_decisions_report ON proj_decisions(report_id, status)",
    """
    CREATE TABLE IF NOT EXISTS proj_operations (
        operation_id TEXT PRIMARY KEY,
        report_id TEXT NOT NULL,
        task_id TEXT NOT NULL,
        capability_name TEXT NOT NULL,
        spec_ref_json TEXT,
        input_fingerprint TEXT NOT NULL,
        idempotent INTEGER NOT NULL,
        next_fence_token INTEGER NOT NULL,
        completed_attempt_id TEXT,
        completed INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_proj_ops_report ON proj_operations(report_id, completed)",
    """
    CREATE TABLE IF NOT EXISTS proj_attempts (
        attempt_id TEXT PRIMARY KEY,
        operation_id TEXT NOT NULL REFERENCES proj_operations(operation_id),
        task_id TEXT NOT NULL,
        fence_token INTEGER NOT NULL,
        input_fingerprint TEXT NOT NULL,
        state TEXT NOT NULL,
        invalidated_reason TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_proj_attempts_op ON proj_attempts(operation_id, state)",
    """
    CREATE TABLE IF NOT EXISTS proj_evidences (
        evidence_id TEXT PRIMARY KEY,
        report_id TEXT NOT NULL,
        task_id TEXT NOT NULL,
        evidence_kind TEXT NOT NULL,
        capture_origin TEXT NOT NULL,
        protected_ref_json TEXT NOT NULL,
        verified INTEGER NOT NULL,
        lineage_parent_id TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS proj_releases (
        release_id TEXT PRIMARY KEY,
        report_id TEXT NOT NULL,
        accepted_revision INTEGER NOT NULL,
        manifest_ref_json TEXT NOT NULL,
        package_ref_json TEXT NOT NULL,
        finalized_at_utc TEXT NOT NULL,
        reproducibility_intact INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS proj_erased_refs (
        ref_id TEXT PRIMARY KEY
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS proj_gate_verdicts (
        verdict_id TEXT PRIMARY KEY,
        report_id TEXT NOT NULL,
        gate TEXT NOT NULL,
        target_id TEXT NOT NULL,
        target_revision INTEGER NOT NULL,
        method TEXT NOT NULL,
        verifier_identity TEXT NOT NULL,
        verifier_type TEXT NOT NULL,
        artifact_digest TEXT NOT NULL,
        result TEXT NOT NULL,
        diagnostics_json TEXT NOT NULL
    )
    """,
)


def _extract_protected_refs(payload: Mapping[str, JsonValue]) -> list[ProtectedRef]:
    refs: list[ProtectedRef] = []
    for key in ("spec_ref", "protected_ref", "manifest_ref", "package_ref"):
        val = payload.get(key)
        if isinstance(val, Mapping):
            ref_id = val.get("ref_id")
            dom = val.get("domain")
            if isinstance(ref_id, str) and isinstance(dom, str):
                refs.append(ProtectedRef(ref_id=ref_id, domain=ProtectionDomain(dom)))
    # CRIT-02: attempt artifacts are real ProtectedRefs too — they must pass
    # the same staged/exists/integrity validation, never caller-invented ids.
    artifacts = payload.get("artifact_refs")
    if isinstance(artifacts, tuple):
        for val in artifacts:
            if isinstance(val, Mapping):
                ref_id = val.get("ref_id")
                dom = val.get("domain")
                if isinstance(ref_id, str) and isinstance(dom, str):
                    refs.append(ProtectedRef(ref_id=ref_id, domain=ProtectionDomain(dom)))
    return refs


def _row_to_event(row: sqlite3.Row) -> EventEnvelope:
    raw_payload = json.loads(str(row["payload_json"]))
    if not isinstance(raw_payload, dict):
        raise DomainError("CORRUPT_EVENT", "Persisted event payload_json must decode to object")
    frozen = freeze_value(raw_payload)
    if not isinstance(frozen, Mapping):
        raise DomainError("CORRUPT_EVENT", "Frozen event payload must be Mapping")
    env = EventEnvelope(
        schema_version=SchemaVersion.parse(str(row["schema_version"])),
        event_id=str(row["event_id"]),
        transaction_id=str(row["transaction_id"]),
        stream_id=str(row["stream_id"]),
        stream_revision=int(row["stream_revision"]),
        commit_position=int(row["commit_position"]),
        causation_id=str(row["causation_id"]),
        correlation_id=str(row["correlation_id"]),
        actor_ref=str(row["actor_ref"]),
        occurred_at_utc=str(row["occurred_at_utc"]),
        event_kind=EventKind(str(row["event_kind"])),
        payload=frozen,
    )
    return upcast_event(env)


def _serialize_events(events: tuple[EventEnvelope, ...]) -> str:
    items: list[dict[str, object]] = []
    for ev in events:
        items.append(
            {
                "schema_version": str(ev.schema_version),
                "event_id": ev.event_id,
                "transaction_id": ev.transaction_id,
                "stream_id": ev.stream_id,
                "stream_revision": ev.stream_revision,
                "commit_position": ev.commit_position,
                "causation_id": ev.causation_id,
                "correlation_id": ev.correlation_id,
                "actor_ref": ev.actor_ref,
                "occurred_at_utc": ev.occurred_at_utc,
                "event_kind": ev.event_kind.value,
                "payload": thaw_value(ev.payload),
            }
        )
    return canonical_json_bytes(items).decode("utf-8")


def _deserialize_events(raw_json: str) -> tuple[EventEnvelope, ...]:
    items = json.loads(raw_json)
    out: list[EventEnvelope] = []
    for item in items:
        frozen = freeze_value(item["payload"])
        if not isinstance(frozen, Mapping):
            raise DomainError("CORRUPT_EVENT", "Serialized dedup event payload invalid")
        out.append(
            EventEnvelope(
                schema_version=SchemaVersion.parse(str(item["schema_version"])),
                event_id=str(item["event_id"]),
                transaction_id=str(item["transaction_id"]),
                stream_id=str(item["stream_id"]),
                stream_revision=int(item["stream_revision"]),
                commit_position=int(item["commit_position"]),
                causation_id=str(item["causation_id"]),
                correlation_id=str(item["correlation_id"]),
                actor_ref=str(item["actor_ref"]),
                occurred_at_utc=str(item["occurred_at_utc"]),
                event_kind=EventKind(str(item["event_kind"])),
                payload=frozen,
            )
        )
    return tuple(out)


def _deserialize_dedup_result(
    command: CommandEnvelope, dedup_row: sqlite3.Row, incoming_hash: str
) -> CommandCommitResult:
    saved_hash = str(dedup_row["payload_hash"])
    if saved_hash != incoming_hash:
        raise DomainError(
            "DUPLICATE_CONFLICT",
            f"Command ID {command.command_id!r} already committed with different payload",
        )
    raw_res_obj = json.loads(str(dedup_row["result_json"]))
    if not isinstance(raw_res_obj, dict):
        raise DomainError("CORRUPT_EVENT", "Saved dedup result_json must be an object")
    raw_res_dict: dict[object, object] = raw_res_obj
    raw_res_map: dict[str, object] = {str(k): v for k, v in raw_res_dict.items()}
    frozen_res = freeze_value(raw_res_map)
    if not isinstance(frozen_res, Mapping):
        raise DomainError("CORRUPT_EVENT", "Frozen dedup result must be a Mapping")
    return CommandCommitResult(
        command_id=command.command_id,
        committed_revisions=json.loads(str(dedup_row["committed_revisions_json"])),
        projection_watermark=int(dedup_row["projection_watermark"]),
        events=_deserialize_events(str(dedup_row["events_json"])),
        result_data=frozen_res,
        deduplicated=True,
    )


class _CorruptedRefError(Exception):
    def __init__(self, ref: ProtectedRef) -> None:
        super().__init__(ref.ref_id)
        self.ref = ref


class SQLiteEventStore:
    """Authority-owned SQLite transactional event log & projection database."""

    def __init__(
        self,
        db_path: Path,
        *,
        cas_store: CasProtectedStore | None = None,
        wal_mode: bool = True,
    ) -> None:
        self._db_path = db_path
        self._cas_store = cas_store
        self._wal_mode = wal_mode
        # Page size for snapshot replay pagination (tests may shrink it to
        # prove multi-page coverage without inserting a million rows).
        self.replay_page_size = 10000
        self._lock = threading.Lock()
        self._cached_pos = 0
        self._cached_state = CanonicalState()
        self._cached_identity: str | None = None
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize_schema()

    def attach_cas_store(self, cas_store: CasProtectedStore) -> None:
        """Bind CAS store for atomic blob-before-reference validation."""
        self._cas_store = cas_store

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, isolation_level=None, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA synchronous = FULL")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    @staticmethod
    def _migrate_dedup_actor_binding(conn: sqlite3.Connection) -> None:
        """Rebuild command_dedup with actor binding (schema v2), preserving rows.

        Historical rows recover their actor from the committing event's
        causation link; rows whose actor cannot be recovered keep '' and can
        never be replayed (fail-closed).
        """
        cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(command_dedup)").fetchall()}
        if "actor_ref" in cols:
            return
        conn.execute(
            """
            CREATE TABLE command_dedup_v2 (
                scope_ref TEXT NOT NULL,
                command_id TEXT NOT NULL,
                actor_ref TEXT NOT NULL DEFAULT '',
                payload_hash TEXT NOT NULL,
                committed_revisions_json TEXT NOT NULL,
                projection_watermark INTEGER NOT NULL,
                events_json TEXT NOT NULL,
                result_json TEXT NOT NULL,
                PRIMARY KEY (scope_ref, command_id, actor_ref)
            )
            """
        )
        conn.execute(
            """
            INSERT INTO command_dedup_v2 (
                scope_ref, command_id, actor_ref, payload_hash,
                committed_revisions_json, projection_watermark, events_json, result_json
            )
            SELECT d.scope_ref, d.command_id,
                   COALESCE(
                       (SELECT e.actor_ref FROM events e
                        WHERE e.causation_id = d.command_id
                        ORDER BY e.commit_position ASC LIMIT 1),
                       ''
                   ),
                   d.payload_hash, d.committed_revisions_json, d.projection_watermark,
                   d.events_json, d.result_json
            FROM command_dedup d
            """
        )
        conn.execute("DROP TABLE command_dedup")
        conn.execute("ALTER TABLE command_dedup_v2 RENAME TO command_dedup")

    def _initialize_schema(self) -> None:
        conn = self._connect()
        try:
            if self._wal_mode:
                conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("BEGIN IMMEDIATE")
            for stmt in _DDL_STATEMENTS:
                conn.execute(stmt)
            self._migrate_dedup_actor_binding(conn)
            # Pin-owner columns for abandoned-snapshot-pin recovery (closure C3).
            pin_cols = {
                str(r["name"]) for r in conn.execute("PRAGMA table_info(snapshot_pinned_refs)")
            }
            if "created_at_utc" not in pin_cols:
                conn.execute(
                    "ALTER TABLE snapshot_pinned_refs "
                    "ADD COLUMN created_at_utc TEXT NOT NULL DEFAULT ''"
                )
            if "owner_pid" not in pin_cols:
                conn.execute(
                    "ALTER TABLE snapshot_pinned_refs "
                    "ADD COLUMN owner_pid INTEGER NOT NULL DEFAULT 0"
                )
            ref_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(protected_refs)")}
            if "staged_by_actor" not in ref_cols:
                conn.execute(
                    "ALTER TABLE protected_refs ADD COLUMN staged_by_actor TEXT NOT NULL DEFAULT ''"
                )
            if "staged_scope_ref" not in ref_cols:
                conn.execute(
                    "ALTER TABLE protected_refs "
                    "ADD COLUMN staged_scope_ref TEXT NOT NULL DEFAULT ''"
                )
            # Durable storage identity: distinguishes DB generations for the
            # incremental state cache (U1). Assigned once per database file.
            conn.execute(
                "INSERT OR IGNORE INTO storage_meta (key, value) VALUES ('storage_identity', ?)",
                (uuid.uuid4().hex,),
            )
            row = conn.execute(
                "SELECT version FROM schema_migrations WHERE version = ?",
                (_SCHEMA_VERSION,),
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at_utc) VALUES (?, ?)",
                    (_SCHEMA_VERSION, "1970-01-01T00:00:00+00:00"),
                )
            wm = conn.execute(
                "SELECT commit_position FROM projection_watermarks WHERE name = 'canonical'"
            ).fetchone()
            if wm is None:
                conn.execute(
                    "INSERT INTO projection_watermarks (name, commit_position) "
                    "VALUES ('canonical', 0)"
                )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def storage_identity(self) -> str:
        """Durable identity of this database generation (U1 cache key)."""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT value FROM storage_meta WHERE key = 'storage_identity'"
            ).fetchone()
            return str(row["value"]) if row is not None else ""
        finally:
            conn.close()

    def _load_state_locked(self, conn: sqlite3.Connection) -> CanonicalState:
        # U1: a different DB generation (restore/external replacement) must
        # never reuse cached state keyed only by commit position.
        id_row = conn.execute(
            "SELECT value FROM storage_meta WHERE key = 'storage_identity'"
        ).fetchone()
        identity = str(id_row["value"]) if id_row is not None else ""
        if self._cached_identity is not None and identity != self._cached_identity:
            self._cached_pos = 0
            self._cached_state = CanonicalState()
        self._cached_identity = identity
        max_row = conn.execute(
            "SELECT COALESCE(MAX(commit_position), 0) AS m FROM events"
        ).fetchone()
        db_pos = int(max_row["m"]) if max_row is not None else 0
        if db_pos < self._cached_pos:
            self._cached_pos = 0
            self._cached_state = CanonicalState()
        if db_pos == self._cached_pos:
            return self._cached_state
        rows = conn.execute(
            "SELECT * FROM events WHERE commit_position > ? ORDER BY commit_position ASC",
            (self._cached_pos,),
        ).fetchall()
        state = self._cached_state
        for r in rows:
            ev = _row_to_event(r)
            state = apply_event(state, ev)
            self._cached_pos = ev.commit_position
        self._cached_state = state
        return state

    def _validate_refs_locked(
        self,
        conn: sqlite3.Connection,
        referenced_refs: list[ProtectedRef],
        *,
        actor_ref: str = "",
        expected_scope: str = "",
    ) -> dict[str, str]:
        from itera_lab_report.domain.scopes import scope_matches

        ref_shas: dict[str, str] = {}
        for pref in referenced_refs:
            ref_row = conn.execute(
                "SELECT * FROM protected_refs WHERE ref_id = ?",
                (pref.ref_id,),
            ).fetchone()
            if ref_row is None or str(ref_row["domain"]) != pref.domain.value:
                raise DomainError(
                    "NOT_FOUND",
                    f"ProtectedRef {pref.ref_id!r} must be staged before referencing",
                )
            st = str(ref_row["status"])
            if st == "erased":
                raise DomainError(
                    "BLOB_ERASED",
                    f"ProtectedRef {pref.ref_id!r} has been erased",
                )
            if st == "quarantined":
                raise DomainError(
                    "BLOB_CORRUPTED",
                    f"ProtectedRef {pref.ref_id!r} is quarantined",
                )
            # Transport-staged refs are bound to the staging actor/scope;
            # trusted internal staging (empty binding) is unconstrained.
            keys = set(ref_row.keys())
            staged_by = str(ref_row["staged_by_actor"]) if "staged_by_actor" in keys else ""
            if staged_by and actor_ref and staged_by != actor_ref:
                raise DomainError(
                    "UNAUTHORIZED",
                    f"ProtectedRef {pref.ref_id!r} was staged by {staged_by!r}, not {actor_ref!r}",
                )
            staged_scope = str(ref_row["staged_scope_ref"]) if "staged_scope_ref" in keys else ""
            if staged_scope and expected_scope and not scope_matches(staged_scope, expected_scope):
                raise DomainError(
                    "UNAUTHORIZED",
                    f"ProtectedRef {pref.ref_id!r} was staged for scope "
                    f"{staged_scope!r}, not {expected_scope!r}",
                )
            ref_shas[pref.ref_id] = str(ref_row["sha256_hex"])
        return ref_shas

    def _insert_persisted_events_locked(
        self,
        conn: sqlite3.Connection,
        events: tuple[EventEnvelope, ...],
        initial_pos: int,
    ) -> tuple[list[EventEnvelope], dict[str, int], int]:
        committed_revs: dict[str, int] = {}
        persisted_events: list[EventEnvelope] = []
        last_pos = initial_pos
        for ev in events:
            payload_json = canonical_json_bytes(thaw_value(ev.payload)).decode("utf-8")
            cur = conn.execute(
                """
                INSERT INTO events (
                    event_id, transaction_id, stream_id, stream_revision,
                    causation_id, correlation_id, actor_ref, occurred_at_utc,
                    schema_version, event_kind, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev.event_id,
                    ev.transaction_id,
                    ev.stream_id,
                    ev.stream_revision,
                    ev.causation_id,
                    ev.correlation_id,
                    ev.actor_ref,
                    ev.occurred_at_utc,
                    str(ev.schema_version),
                    ev.event_kind.value,
                    payload_json,
                ),
            )
            pos = cur.lastrowid
            if pos is None:
                raise DomainError("EXECUTION_FAILURE", "Failed to capture commit_position")
            last_pos = int(pos)
            persisted_events.append(replace(ev, commit_position=last_pos))
            committed_revs[ev.stream_id] = ev.stream_revision
            conn.execute(
                """
                INSERT INTO streams (stream_id, revision) VALUES (?, ?)
                ON CONFLICT(stream_id) DO UPDATE SET revision = excluded.revision
                """,
                (ev.stream_id, ev.stream_revision),
            )
        return persisted_events, committed_revs, last_pos

    def _run_command_tx(
        self,
        conn: sqlite3.Connection,
        command: CommandEnvelope,
        *,
        incoming_hash: str,
        referenced_refs: list[ProtectedRef],
        occurred_at_utc: str,
        id_gen: IdGeneratorPort,
        pre_commit_hook: Callable[[], None] | None,
    ) -> tuple[CommandCommitResult, int, CanonicalState]:
        dedup_row = conn.execute(
            """
            SELECT payload_hash, committed_revisions_json, projection_watermark,
                   events_json, result_json
            FROM command_dedup
            WHERE scope_ref = ? AND command_id = ? AND actor_ref = ?
            """,
            (command.scope_ref, command.command_id, command.actor_ref),
        ).fetchone()
        current_state = self._load_state_locked(conn)
        if dedup_row is not None:
            # A cached result is never an authorization bypass: reauthorize
            # the exact original action (scope/operation/risk/principal/role)
            # against current policy (closure C4, B10). A surviving unrelated
            # grant does not authorize replay.
            authorize_dedup_replay(current_state, command, occurred_at_utc=occurred_at_utc)
            res = _deserialize_dedup_result(command, dedup_row, incoming_hash)
            conn.execute("COMMIT")
            return res, self._cached_pos, self._cached_state

        expected_scope = ""

        def _scope_of(rep_id: object) -> str:
            rep_rec = current_state.reports.get(str(rep_id)) if isinstance(rep_id, str) else None
            if rep_rec is None:
                return ""
            return (
                f"ws/{rep_rec.workspace_id}/sem/{rep_rec.semester_id}/"
                f"course/{rep_rec.course_instance_id}/report/{rep_rec.report_id}"
            )

        if command.command_kind.value in ("SubmitAttemptOutcome", "ReconcileAttempt"):
            att_id = command.payload.get("attempt_id")
            att = current_state.attempts.get(str(att_id)) if isinstance(att_id, str) else None
            if att is not None and att.operation_id in current_state.operations:
                expected_scope = _scope_of(current_state.operations[att.operation_id].report_id)
        elif command.command_kind.value in (
            "AttachEvidence",
            "FinalizeReport",
            "RecordGateVerdict",
        ):
            expected_scope = _scope_of(command.payload.get("report_id"))
        elif command.command_kind.value == "IssueOperationIntent":
            task_id_raw = command.payload.get("task_id")
            task_rec = (
                current_state.tasks.get(str(task_id_raw)) if isinstance(task_id_raw, str) else None
            )
            if task_rec is not None:
                expected_scope = _scope_of(task_rec.report_id)
        ref_shas = self._validate_refs_locked(
            conn,
            referenced_refs,
            actor_ref=command.actor_ref,
            expected_scope=expected_scope,
        )
        if command.command_kind.value == "FinalizeReport":
            # IMP-08: refs suppressed only via erasure barriers (no event)
            # are physically erased in protected_refs; finalization must not
            # count them as bound evidence even if domain state lacks them.
            _fin_report = command.payload.get("report_id")
            if isinstance(_fin_report, str):

                def _ref_physically_live(ref_id: str) -> bool:
                    _row = conn.execute(
                        "SELECT status FROM protected_refs WHERE ref_id = ?", (ref_id,)
                    ).fetchone()
                    return _row is not None and str(_row["status"]) not in (
                        "erased",
                        "quarantined",
                    )

                # NEW-03: per VERIFIED task, at least one bound ref must be
                # physically live (accepted-attempt artifact or verified
                # evidence). Unrelated erased refs elsewhere do not block.
                for _task in current_state.tasks.values():
                    if _task.report_id != _fin_report or _task.state.value != "verified":
                        continue
                    _candidates: set[str] = {
                        _ev.protected_ref.ref_id
                        for _ev in current_state.evidences.values()
                        if _ev.task_id == _task.task_id and _ev.verified
                    }
                    for _att in current_state.attempts.values():
                        if _att.task_id == _task.task_id and _att.state.value == "accepted":
                            _candidates.update(_att.artifact_ref_ids)
                    if not any(_ref_physically_live(_r) for _r in _candidates):
                        raise DomainError(
                            "FINALIZATION_BLOCKED",
                            f"Task {_task.task_id!r} bound evidence is barrier-erased; "
                            "reverification required",
                        )
            pkg_raw = command.payload.get("package_ref")
            pkg_ref_id = str(pkg_raw.get("ref_id")) if isinstance(pkg_raw, Mapping) else ""
            claimed_sha = command.payload.get("package_sha256")
            if (
                pkg_ref_id
                and isinstance(claimed_sha, str)
                and ref_shas.get(pkg_ref_id) is not None
                and claimed_sha != ref_shas[pkg_ref_id]
            ):
                raise DomainError(
                    "VALIDATION_ERROR",
                    "package_sha256 does not match the staged package_ref digest",
                )
        outcome = decide(
            current_state,
            command,
            occurred_at_utc=occurred_at_utc,
            id_gen=lambda: id_gen.next_id("evt"),
        )
        if self._cas_store is not None:
            for pref in referenced_refs:
                if not self._cas_store.check_disk_integrity_no_lock(pref, ref_shas[pref.ref_id]):
                    raise _CorruptedRefError(pref)

        persisted_events, committed_revs, last_pos = self._insert_persisted_events_locked(
            conn, outcome.events, current_state.last_commit_position
        )
        for pref in referenced_refs:
            conn.execute(
                "UPDATE protected_refs SET status = 'committed' WHERE ref_id = ?",
                (pref.ref_id,),
            )
            conn.execute("DELETE FROM cas_pins WHERE ref_id = ?", (pref.ref_id,))

        final_state = current_state
        for pev in persisted_events:
            final_state = apply_event(final_state, pev)
        self._sync_projections(conn, final_state, last_pos)

        events_tuple = tuple(persisted_events)
        res_json = canonical_json_bytes(thaw_value(outcome.result_data)).decode("utf-8")
        revs_json = canonical_json_bytes(committed_revs).decode("utf-8")
        conn.execute(
            """
            INSERT INTO command_dedup (
                scope_ref, command_id, actor_ref, payload_hash, committed_revisions_json,
                projection_watermark, events_json, result_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                command.scope_ref,
                command.command_id,
                command.actor_ref,
                incoming_hash,
                revs_json,
                last_pos,
                _serialize_events(events_tuple),
                res_json,
            ),
        )
        if pre_commit_hook is not None:
            pre_commit_hook()
        conn.execute("COMMIT")
        return (
            CommandCommitResult(
                command_id=command.command_id,
                committed_revisions=committed_revs,
                projection_watermark=last_pos,
                events=events_tuple,
                result_data=outcome.result_data,
                deduplicated=False,
            ),
            last_pos,
            final_state,
        )

    def execute_command(
        self,
        command: CommandEnvelope,
        *,
        occurred_at_utc: str,
        id_gen: IdGeneratorPort,
        pre_commit_hook: Callable[[], None] | None = None,
    ) -> CommandCommitResult:
        """Execute one command atomically using BEGIN IMMEDIATE, dedup, and multi-stream checks."""
        incoming_hash = canonical_sha256_hex(
            {
                "kind": command.command_kind.value,
                "expected_revisions": dict(command.expected_revisions),
                "payload": thaw_value(command.payload),
                "actor_ref": command.actor_ref,
                "actor_role": command.actor_role.value if command.actor_role is not None else None,
                "schema_version": str(command.schema_version),
            }
        )
        referenced_refs = _extract_protected_refs(command.payload)
        corrupted_ref: ProtectedRef | None = None

        with self._lock:
            conn = self._connect()
            # Hold the cross-process CAS lock across disk-integrity check +
            # commit so a concurrent GC sweep (another process) can never
            # unlink a blob this transaction is about to reference.
            cas_stack = contextlib.ExitStack()
            if self._cas_store is not None:
                cas_stack.enter_context(self._cas_store.storage_lock())
            try:
                conn.execute("BEGIN IMMEDIATE")
                result, last_pos, final_state = self._run_command_tx(
                    conn,
                    command,
                    incoming_hash=incoming_hash,
                    referenced_refs=referenced_refs,
                    occurred_at_utc=occurred_at_utc,
                    id_gen=id_gen,
                    pre_commit_hook=pre_commit_hook,
                )
            except _CorruptedRefError as sig:
                with contextlib.suppress(sqlite3.Error):
                    conn.execute("ROLLBACK")
                self._cached_pos = 0
                self._cached_state = CanonicalState()
                corrupted_ref = sig.ref
                raise DomainError(
                    "BLOB_CORRUPTED",
                    f"ProtectedRef {sig.ref.ref_id!r} failed physical CAS integrity check",
                ) from sig
            except Exception:
                with contextlib.suppress(sqlite3.Error):
                    conn.execute("ROLLBACK")
                self._cached_pos = 0
                self._cached_state = CanonicalState()
                raise
            else:
                self._cached_pos = last_pos
                self._cached_state = final_state
                return result
            finally:
                conn.close()
                cas_stack.close()
                if corrupted_ref is not None and self._cas_store is not None:
                    self._cas_store.quarantine_corrupted_ref(corrupted_ref)

    def _sync_projections(
        self, conn: sqlite3.Connection, state: CanonicalState, watermark: int
    ) -> None:
        # Clear and rewrite correctness-critical projections deterministically from CanonicalState
        # inside the same atomic write transaction so multi-stream projections never drift.
        for table in (
            "proj_gate_verdicts",
            "proj_erased_refs",
            "proj_releases",
            "proj_evidences",
            "proj_attempts",
            "proj_operations",
            "proj_decisions",
            "proj_gaps",
            "proj_dependencies",
            "proj_tasks",
            "proj_reports",
            "proj_courses",
            "proj_semesters",
            "proj_workspaces",
        ):
            conn.execute(f"DELETE FROM {table}")  # noqa: S608 - fixed internal table tuple

        for ws in state.workspaces.values():
            conn.execute(
                "INSERT INTO proj_workspaces "
                "(workspace_id, owner_actor, active_profile_id, revision) "
                "VALUES (?, ?, ?, ?)",
                (ws.workspace_id, ws.owner_actor, ws.active_profile_id, ws.revision),
            )
        for sem in state.semesters.values():
            conn.execute(
                "INSERT INTO proj_semesters (semester_id, workspace_id, label, revision) "
                "VALUES (?, ?, ?, ?)",
                (sem.semester_id, sem.workspace_id, sem.label, sem.revision),
            )
        for c in state.courses.values():
            conn.execute(
                "INSERT INTO proj_courses (course_instance_id, semester_id, workspace_id, "
                "course_key, plugin_pin, academic_policy, revision) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    c.course_instance_id,
                    c.semester_id,
                    c.workspace_id,
                    c.course_key,
                    c.plugin_pin,
                    c.academic_policy.value,
                    c.revision,
                ),
            )
        for rep in state.reports.values():
            conn.execute(
                "INSERT INTO proj_reports (report_id, course_instance_id, semester_id, "
                "workspace_id, module_id, state, template_version, policy_status, revision, "
                "finalized_manifest_ref) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    rep.report_id,
                    rep.course_instance_id,
                    rep.semester_id,
                    rep.workspace_id,
                    rep.module_id,
                    rep.state.value,
                    rep.template_version,
                    rep.policy_status.value,
                    rep.revision,
                    rep.finalized_manifest_ref,
                ),
            )
        for t in state.tasks.values():
            dims = sorted(d.value for d in t.affected_by_dimensions)
            conn.execute(
                "INSERT INTO proj_tasks (task_id, report_id, kind, state, risk, dimensions_json, "
                "input_fingerprint, blocking_gap_ids_json, active_attempt_id, revision) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    t.task_id,
                    t.report_id,
                    t.kind,
                    t.state.value,
                    t.risk.value,
                    json.dumps(dims),
                    t.input_fingerprint,
                    json.dumps(list(t.blocking_gap_ids)),
                    t.active_attempt_id,
                    t.revision,
                ),
            )
        for e in state.edges:
            dims = sorted(d.value for d in e.propagates_dimensions)
            conn.execute(
                "INSERT INTO proj_dependencies "
                "(predecessor_id, dependent_id, required, dimensions_json) "
                "VALUES (?, ?, ?, ?)",
                (e.predecessor_id, e.dependent_id, int(e.required), json.dumps(dims)),
            )
        for g in state.gaps.values():
            conn.execute(
                "INSERT INTO proj_gaps (gap_id, report_id, severity, reason, "
                "impacted_task_ids_json, status, waivable) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    g.gap_id,
                    g.report_id,
                    g.severity.value,
                    g.reason,
                    json.dumps(list(g.impacted_task_ids)),
                    g.status.value,
                    int(g.waivable),
                ),
            )
        for d in state.decisions.values():
            conn.execute(
                "INSERT INTO proj_decisions (decision_id, report_id, prompt, options_json, "
                "impacted_task_ids_json, base_revisions_json, required_risk, expires_at_utc, "
                "status, selected_option, resolved_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    d.decision_id,
                    d.report_id,
                    d.prompt,
                    json.dumps(list(d.options)),
                    json.dumps(list(d.impacted_task_ids)),
                    json.dumps(dict(d.base_revisions), sort_keys=True),
                    d.required_risk.value,
                    d.expires_at_utc,
                    d.status.value,
                    d.selected_option,
                    d.resolved_by,
                ),
            )
        for op in state.operations.values():
            spec_json = (
                json.dumps({"ref_id": op.spec_ref.ref_id, "domain": op.spec_ref.domain.value})
                if op.spec_ref is not None
                else None
            )
            conn.execute(
                "INSERT INTO proj_operations (operation_id, report_id, task_id, capability_name, "
                "spec_ref_json, input_fingerprint, idempotent, next_fence_token, "
                "completed_attempt_id, completed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    op.operation_id,
                    op.report_id,
                    op.task_id,
                    op.capability_name,
                    spec_json,
                    op.input_fingerprint,
                    int(op.idempotent),
                    op.next_fence_token,
                    op.completed_attempt_id,
                    int(op.completed),
                ),
            )
        for att in state.attempts.values():
            conn.execute(
                "INSERT INTO proj_attempts (attempt_id, operation_id, task_id, fence_token, "
                "input_fingerprint, state, invalidated_reason) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    att.attempt_id,
                    att.operation_id,
                    att.task_id,
                    att.fence_token,
                    att.input_fingerprint,
                    att.state.value,
                    att.invalidated_reason,
                ),
            )
        for ev in state.evidences.values():
            conn.execute(
                "INSERT INTO proj_evidences (evidence_id, report_id, task_id, evidence_kind, "
                "capture_origin, protected_ref_json, verified, lineage_parent_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    ev.evidence_id,
                    ev.report_id,
                    ev.task_id,
                    ev.evidence_kind,
                    ev.capture_origin,
                    json.dumps(
                        {"ref_id": ev.protected_ref.ref_id, "domain": ev.protected_ref.domain.value}
                    ),
                    int(ev.verified),
                    ev.lineage_parent_id,
                ),
            )
        for rel in state.releases.values():
            conn.execute(
                "INSERT INTO proj_releases (release_id, report_id, accepted_revision, "
                "manifest_ref_json, package_ref_json, finalized_at_utc, reproducibility_intact) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    rel.release_id,
                    rel.report_id,
                    rel.accepted_revision,
                    json.dumps(
                        {"ref_id": rel.manifest_ref.ref_id, "domain": rel.manifest_ref.domain.value}
                    ),
                    json.dumps(
                        {"ref_id": rel.package_ref.ref_id, "domain": rel.package_ref.domain.value}
                    ),
                    rel.finalized_at_utc,
                    int(rel.reproducibility_intact),
                ),
            )
        for v in state.gate_verdicts.values():
            conn.execute(
                "INSERT INTO proj_gate_verdicts (verdict_id, report_id, gate, target_id, "
                "target_revision, method, verifier_identity, verifier_type, artifact_digest, "
                "result, diagnostics_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    v.verdict_id,
                    v.report_id,
                    v.gate,
                    v.target_id,
                    v.target_revision,
                    v.method,
                    v.verifier_identity,
                    v.verifier_type,
                    v.artifact_digest,
                    v.result,
                    json.dumps(list(v.diagnostics)),
                ),
            )
        # Host erasure barriers (CAS-level, possibly post-backup) are unioned
        # into the projection so a rebuild can never resurrect erased refs.
        barrier_refs = {
            str(r[0]) for r in conn.execute("SELECT ref_id FROM erasure_barriers").fetchall()
        }
        for rid in sorted(state.erased_ref_ids | barrier_refs):
            conn.execute("INSERT INTO proj_erased_refs (ref_id) VALUES (?)", (rid,))
        conn.execute(
            "UPDATE projection_watermarks SET commit_position = ? WHERE name = 'canonical'",
            (watermark,),
        )

    def _iter_events_snapshot(self, conn: sqlite3.Connection) -> Iterator[EventEnvelope]:
        """Yield all events in commit order, paginated, inside caller's read tx."""
        cursor = 0
        page_size = self.replay_page_size
        while True:
            rows = conn.execute(
                "SELECT * FROM events WHERE commit_position > ? "
                "ORDER BY commit_position ASC LIMIT ?",
                (cursor, page_size),
            ).fetchall()
            if not rows:
                return
            for r in rows:
                yield _row_to_event(r)
                cursor = int(r["commit_position"])
            if len(rows) < page_size:
                return

    def replay_state(self) -> CanonicalState:
        """Reconstruct full CanonicalState solely from persisted events.

        Paginated replay inside one read snapshot: the event log is never
        silently truncated, and concurrent commits cannot mix generations
        into the result.
        """
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN")
                state = replay_events(self._iter_events_snapshot(conn))
                conn.execute("COMMIT")
            except Exception:
                with contextlib.suppress(sqlite3.Error):
                    conn.execute("ROLLBACK")
                raise
            else:
                return state
            finally:
                conn.close()

    def list_events(
        self, *, after_position: int = 0, limit: int = 1000, report_id: str | None = None
    ) -> tuple[EventEnvelope, ...]:
        """Return persisted events ordered by commit_position."""
        conn = self._connect()
        try:
            if report_id is None:
                rows = conn.execute(
                    "SELECT * FROM events WHERE commit_position > ? "
                    "ORDER BY commit_position ASC LIMIT ?",
                    (after_position, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM events WHERE commit_position > ? AND ("
                    "stream_id = ? "
                    "OR stream_id = ? "
                    "OR json_extract(payload_json, '$.report_id') = ? "
                    "OR (stream_id LIKE 'operation:%' "
                    "AND json_extract(payload_json, '$.operation_id') IN "
                    "(SELECT operation_id FROM proj_operations WHERE report_id = ?))"
                    ") ORDER BY commit_position ASC LIMIT ?",
                    (
                        after_position,
                        f"report:{report_id}",
                        f"gate:{report_id}",
                        report_id,
                        report_id,
                        limit,
                    ),
                ).fetchall()
            return tuple(_row_to_event(r) for r in rows)
        finally:
            conn.close()

    def get_projection_watermark(self) -> int:
        """Return current monotonic projection commit_position watermark."""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT commit_position FROM projection_watermarks WHERE name = 'canonical'"
            ).fetchone()
            return int(row["commit_position"]) if row is not None else 0
        finally:
            conn.close()

    def rebuild_projections(self) -> int:
        """Rebuild all projection tables strictly from the SQLite event log."""
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                rows = conn.execute("SELECT * FROM events ORDER BY commit_position ASC").fetchall()
                state = replay_events(_row_to_event(r) for r in rows)
                self._sync_projections(conn, state, state.last_commit_position)
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            else:
                self._cached_pos = state.last_commit_position
                self._cached_state = state
                return state.last_commit_position
            finally:
                conn.close()

    def verify_projections_match_replay(self) -> bool:
        """Verify *every* projection table against a consistent-snapshot replay.

        One read transaction covers both the replay and all projection reads,
        so concurrent commits cannot produce a mixed-generation verdict.
        Erased refs are compared against event state union host barriers.
        """
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN")
                replayed = replay_events(self._iter_events_snapshot(conn))
                wm_row = conn.execute(
                    "SELECT commit_position FROM projection_watermarks WHERE name = 'canonical'"
                ).fetchone()
                if (
                    wm_row is None
                    or int(wm_row["commit_position"]) != replayed.last_commit_position
                ):
                    conn.execute("ROLLBACK")
                    return False

                def _actual(table: str) -> list[tuple[object, ...]]:
                    rows = conn.execute(f"SELECT * FROM {table}").fetchall()  # noqa: S608
                    return sorted(
                        (tuple(r) for r in rows), key=lambda row: tuple(str(x) for x in row)
                    )

                def _expected(rows: list[tuple[object, ...]]) -> list[tuple[object, ...]]:
                    return sorted(rows, key=lambda row: tuple(str(x) for x in row))

                barrier_refs = {
                    str(r[0])
                    for r in conn.execute("SELECT ref_id FROM erasure_barriers").fetchall()
                }
                checks: list[tuple[str, list[tuple[object, ...]]]] = [
                    (
                        "proj_workspaces",
                        [
                            (ws.workspace_id, ws.owner_actor, ws.active_profile_id, ws.revision)
                            for ws in replayed.workspaces.values()
                        ],
                    ),
                    (
                        "proj_semesters",
                        [
                            (s.semester_id, s.workspace_id, s.label, s.revision)
                            for s in replayed.semesters.values()
                        ],
                    ),
                    (
                        "proj_courses",
                        [
                            (
                                c.course_instance_id,
                                c.semester_id,
                                c.workspace_id,
                                c.course_key,
                                c.plugin_pin,
                                c.academic_policy.value,
                                c.revision,
                            )
                            for c in replayed.courses.values()
                        ],
                    ),
                    (
                        "proj_reports",
                        [
                            (
                                r.report_id,
                                r.course_instance_id,
                                r.semester_id,
                                r.workspace_id,
                                r.module_id,
                                r.state.value,
                                r.template_version,
                                r.policy_status.value,
                                r.revision,
                                r.finalized_manifest_ref,
                            )
                            for r in replayed.reports.values()
                        ],
                    ),
                    (
                        "proj_tasks",
                        [
                            (
                                t.task_id,
                                t.report_id,
                                t.kind,
                                t.state.value,
                                t.risk.value,
                                json.dumps(sorted(d.value for d in t.affected_by_dimensions)),
                                t.input_fingerprint,
                                json.dumps(list(t.blocking_gap_ids)),
                                t.active_attempt_id,
                                t.revision,
                            )
                            for t in replayed.tasks.values()
                        ],
                    ),
                    (
                        "proj_dependencies",
                        [
                            (
                                e.predecessor_id,
                                e.dependent_id,
                                int(e.required),
                                json.dumps(sorted(d.value for d in e.propagates_dimensions)),
                            )
                            for e in replayed.edges
                        ],
                    ),
                    (
                        "proj_gaps",
                        [
                            (
                                g.gap_id,
                                g.report_id,
                                g.severity.value,
                                g.reason,
                                json.dumps(list(g.impacted_task_ids)),
                                g.status.value,
                                int(g.waivable),
                            )
                            for g in replayed.gaps.values()
                        ],
                    ),
                    (
                        "proj_decisions",
                        [
                            (
                                d.decision_id,
                                d.report_id,
                                d.prompt,
                                json.dumps(list(d.options)),
                                json.dumps(list(d.impacted_task_ids)),
                                json.dumps(dict(d.base_revisions), sort_keys=True),
                                d.required_risk.value,
                                d.expires_at_utc,
                                d.status.value,
                                d.selected_option,
                                d.resolved_by,
                            )
                            for d in replayed.decisions.values()
                        ],
                    ),
                    (
                        "proj_operations",
                        [
                            (
                                op.operation_id,
                                op.report_id,
                                op.task_id,
                                op.capability_name,
                                json.dumps(
                                    {
                                        "ref_id": op.spec_ref.ref_id,
                                        "domain": op.spec_ref.domain.value,
                                    }
                                )
                                if op.spec_ref is not None
                                else None,
                                op.input_fingerprint,
                                int(op.idempotent),
                                op.next_fence_token,
                                op.completed_attempt_id,
                                int(op.completed),
                            )
                            for op in replayed.operations.values()
                        ],
                    ),
                    (
                        "proj_attempts",
                        [
                            (
                                a.attempt_id,
                                a.operation_id,
                                a.task_id,
                                a.fence_token,
                                a.input_fingerprint,
                                a.state.value,
                                a.invalidated_reason,
                            )
                            for a in replayed.attempts.values()
                        ],
                    ),
                    (
                        "proj_evidences",
                        [
                            (
                                ev.evidence_id,
                                ev.report_id,
                                ev.task_id,
                                ev.evidence_kind,
                                ev.capture_origin,
                                json.dumps(
                                    {
                                        "ref_id": ev.protected_ref.ref_id,
                                        "domain": ev.protected_ref.domain.value,
                                    }
                                ),
                                int(ev.verified),
                                ev.lineage_parent_id,
                            )
                            for ev in replayed.evidences.values()
                        ],
                    ),
                    (
                        "proj_releases",
                        [
                            (
                                rel.release_id,
                                rel.report_id,
                                rel.accepted_revision,
                                json.dumps(
                                    {
                                        "ref_id": rel.manifest_ref.ref_id,
                                        "domain": rel.manifest_ref.domain.value,
                                    }
                                ),
                                json.dumps(
                                    {
                                        "ref_id": rel.package_ref.ref_id,
                                        "domain": rel.package_ref.domain.value,
                                    }
                                ),
                                rel.finalized_at_utc,
                                int(rel.reproducibility_intact),
                            )
                            for rel in replayed.releases.values()
                        ],
                    ),
                    (
                        "proj_gate_verdicts",
                        [
                            (
                                v.verdict_id,
                                v.report_id,
                                v.gate,
                                v.target_id,
                                v.target_revision,
                                v.method,
                                v.verifier_identity,
                                v.verifier_type,
                                v.artifact_digest,
                                v.result,
                                json.dumps(list(v.diagnostics)),
                            )
                            for v in replayed.gate_verdicts.values()
                        ],
                    ),
                    (
                        "proj_erased_refs",
                        [(rid,) for rid in sorted(replayed.erased_ref_ids | barrier_refs)],
                    ),
                ]
                ok = all(_actual(table) == _expected(rows) for table, rows in checks)
            except Exception:
                with contextlib.suppress(sqlite3.Error):
                    conn.execute("ROLLBACK")
                raise
            else:
                conn.execute("ROLLBACK")
                return ok
            finally:
                conn.close()

    def query_report_projection(self, report_id: str) -> Mapping[str, object] | None:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM proj_reports WHERE report_id = ?", (report_id,)
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def query_tasks_for_report(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM proj_tasks WHERE report_id = ? ORDER BY task_id", (report_id,)
            ).fetchall()
            return tuple(dict(r) for r in rows)
        finally:
            conn.close()

    def query_gaps_for_report(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM proj_gaps WHERE report_id = ? ORDER BY gap_id", (report_id,)
            ).fetchall()
            return tuple(dict(r) for r in rows)
        finally:
            conn.close()

    def query_decisions_for_report(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM proj_decisions WHERE report_id = ? ORDER BY decision_id",
                (report_id,),
            ).fetchall()
            return tuple(dict(r) for r in rows)
        finally:
            conn.close()
