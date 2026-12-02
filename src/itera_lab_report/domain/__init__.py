"""Pure domain layer for ITERA Lab Report.

This package must remain strictly independent of frameworks, persistence,
network I/O, LLMs, and rendering engines.
"""

from __future__ import annotations

from itera_lab_report.domain.commands import (
    CURRENT_COMMAND_SCHEMA_VERSION,
    CommandEnvelope,
    CommandKind,
)
from itera_lab_report.domain.dag import (
    AttemptRecord,
    DependencyEdge,
    GapRecord,
    InvalidationResult,
    TaskNode,
    compute_ready_task_ids,
    compute_typed_invalidation,
    find_cycle_path,
    validate_edge_addition,
)
from itera_lab_report.domain.decisions import DecisionOutcome, decide
from itera_lab_report.domain.errors import DomainError, ExitCode
from itera_lab_report.domain.events import CURRENT_EVENT_SCHEMA_VERSION, EventEnvelope, EventKind
from itera_lab_report.domain.ids import (
    ProtectedRef,
    ProtectionDomain,
    SchemaVersion,
    validate_opaque_id,
)
from itera_lab_report.domain.reducers import apply_event, replay_events
from itera_lab_report.domain.scopes import (
    CapabilityGrant,
    CourseInstance,
    Report,
    Semester,
    Workspace,
    authorize_operation,
    scope_matches,
)
from itera_lab_report.domain.state import (
    CanonicalState,
    DecisionRecord,
    EvidenceRecord,
    OperationIntent,
    ReleaseRecord,
)
from itera_lab_report.domain.upcasters import UpcasterRegistry, upcast_event
from itera_lab_report.domain.values import (
    AcademicPolicyStatus,
    ActorRole,
    AttemptState,
    CapabilityOperation,
    ContentDigest,
    DecisionStatus,
    GapSeverity,
    GapStatus,
    InvalidationDimension,
    ReportState,
    RiskTier,
    TaskState,
    canonical_json_bytes,
    canonical_sha256_hex,
    freeze_value,
    parse_utc_timestamp,
)

__all__ = [
    "CURRENT_COMMAND_SCHEMA_VERSION",
    "CURRENT_EVENT_SCHEMA_VERSION",
    "AcademicPolicyStatus",
    "ActorRole",
    "AttemptRecord",
    "AttemptState",
    "CanonicalState",
    "CapabilityGrant",
    "CapabilityOperation",
    "CommandEnvelope",
    "CommandKind",
    "ContentDigest",
    "CourseInstance",
    "DecisionOutcome",
    "DecisionRecord",
    "DecisionStatus",
    "DependencyEdge",
    "DomainError",
    "EventEnvelope",
    "EventKind",
    "EvidenceRecord",
    "ExitCode",
    "GapRecord",
    "GapSeverity",
    "GapStatus",
    "InvalidationDimension",
    "InvalidationResult",
    "OperationIntent",
    "ProtectedRef",
    "ProtectionDomain",
    "ReleaseRecord",
    "Report",
    "ReportState",
    "RiskTier",
    "SchemaVersion",
    "Semester",
    "TaskNode",
    "TaskState",
    "UpcasterRegistry",
    "Workspace",
    "apply_event",
    "authorize_operation",
    "canonical_json_bytes",
    "canonical_sha256_hex",
    "compute_ready_task_ids",
    "compute_typed_invalidation",
    "decide",
    "find_cycle_path",
    "freeze_value",
    "parse_utc_timestamp",
    "replay_events",
    "scope_matches",
    "upcast_event",
    "validate_edge_addition",
    "validate_opaque_id",
]
