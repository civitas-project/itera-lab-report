"""Immutable domain events and event envelope."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from itera_lab_report.domain.ids import (
    ActorRef,
    CausationId,
    CorrelationId,
    EventId,
    SchemaVersion,
    StreamId,
    TransactionId,
    validate_opaque_id,
)
from itera_lab_report.domain.values import JsonValue, freeze_value, parse_utc_timestamp

CURRENT_EVENT_SCHEMA_VERSION = SchemaVersion(1, 0, 0)


class EventKind(StrEnum):
    """Canonical domain event kinds stored in the SQLite event log."""

    WORKSPACE_CREATED = "WorkspaceCreated"
    SEMESTER_CREATED = "SemesterCreated"
    COURSE_INSTANCE_CREATED = "CourseInstanceCreated"
    REPORT_CREATED = "ReportCreated"
    GRANT_ISSUED = "GrantIssued"
    GRANT_REVOKED = "GrantRevoked"
    TASK_ADDED = "TaskAdded"
    DEPENDENCY_ADDED = "DependencyAdded"
    TASK_READY_MARKED = "TaskReadyMarked"
    GAP_RECORDED = "GapRecorded"
    GAP_RESOLVED = "GapResolved"
    DECISION_OPENED = "DecisionOpened"
    DECISION_RESOLVED = "DecisionResolved"
    NODES_INVALIDATED = "NodesInvalidated"
    OPERATION_INTENT_CREATED = "OperationIntentCreated"
    ATTEMPT_CLAIMED = "AttemptClaimed"
    ATTEMPT_HEARTBEAT = "AttemptHeartbeat"
    ATTEMPT_OUTCOME_RECORDED = "AttemptOutcomeRecorded"
    ATTEMPT_RECONCILED = "AttemptReconciled"
    EVIDENCE_ATTACHED = "EvidenceAttached"
    REPORT_TRANSITIONED = "ReportTransitioned"
    REPORT_FINALIZED = "ReportFinalized"
    PROTECTED_PAYLOAD_ERASED = "ProtectedPayloadErased"
    GATE_VERDICT_RECORDED = "GateVerdictRecorded"


@dataclass(frozen=True, slots=True)
class EventEnvelope:
    """Immutable event log entry with no raw sensitive payload."""

    schema_version: SchemaVersion
    event_id: EventId
    transaction_id: TransactionId
    stream_id: StreamId
    stream_revision: int
    commit_position: int
    causation_id: CausationId
    correlation_id: CorrelationId
    actor_ref: ActorRef
    occurred_at_utc: str
    event_kind: EventKind
    payload: Mapping[str, JsonValue] = field(default_factory=lambda: freeze_value({}))  # type: ignore[assignment]

    def __post_init__(self) -> None:
        validate_opaque_id(self.event_id, field_name="event_id")
        validate_opaque_id(self.transaction_id, field_name="transaction_id")
        validate_opaque_id(self.stream_id, field_name="stream_id")
        validate_opaque_id(self.causation_id, field_name="causation_id")
        validate_opaque_id(self.correlation_id, field_name="correlation_id")
        validate_opaque_id(self.actor_ref, field_name="actor_ref")
        parse_utc_timestamp(self.occurred_at_utc)
        if self.stream_revision < 1:
            raise ValueError("stream_revision must be >= 1")
        frozen = freeze_value(self.payload)
        if not isinstance(frozen, Mapping):
            raise TypeError("EventEnvelope.payload must be a mapping")
        object.__setattr__(self, "payload", frozen)
