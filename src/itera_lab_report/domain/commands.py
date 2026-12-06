"""Immutable domain commands and command envelope."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from itera_lab_report.domain.ids import (
    ActorRef,
    CommandId,
    CorrelationId,
    SchemaVersion,
    ScopeRef,
    validate_opaque_id,
)
from itera_lab_report.domain.values import ActorRole, JsonValue, freeze_value

CURRENT_COMMAND_SCHEMA_VERSION = SchemaVersion(1, 0, 0)


class CommandKind(StrEnum):
    """Supported authoritative state mutation commands."""

    CREATE_WORKSPACE = "CreateWorkspace"
    CREATE_SEMESTER = "CreateSemester"
    CREATE_COURSE_INSTANCE = "CreateCourseInstance"
    CREATE_REPORT = "CreateReport"
    ISSUE_GRANT = "IssueGrant"
    REVOKE_GRANT = "RevokeGrant"
    ADD_TASK = "AddTask"
    ADD_DEPENDENCY = "AddDependency"
    REFRESH_TASK_READINESS = "RefreshTaskReadiness"
    RECORD_GAP = "RecordGap"
    RESOLVE_GAP = "ResolveGap"
    OPEN_DECISION = "OpenDecision"
    RESOLVE_DECISION = "ResolveDecision"
    TRIGGER_INVALIDATION = "TriggerInvalidation"
    ISSUE_OPERATION_INTENT = "IssueOperationIntent"
    CLAIM_ATTEMPT = "ClaimAttempt"
    HEARTBEAT_ATTEMPT = "HeartbeatAttempt"
    SUBMIT_ATTEMPT_OUTCOME = "SubmitAttemptOutcome"
    RECONCILE_ATTEMPT = "ReconcileAttempt"
    ATTACH_EVIDENCE = "AttachEvidence"
    TRANSITION_REPORT = "TransitionReport"
    FINALIZE_REPORT = "FinalizeReport"
    ERASE_PROTECTED_PAYLOAD = "EraseProtectedPayload"
    RECORD_GATE_VERDICT = "RecordGateVerdict"


@dataclass(frozen=True, slots=True)
class CommandEnvelope:
    """Validated command passed to the pure decision engine."""

    schema_version: SchemaVersion
    command_id: CommandId
    correlation_id: CorrelationId
    actor_ref: ActorRef
    scope_ref: ScopeRef
    expected_revisions: Mapping[str, int]
    command_kind: CommandKind
    payload: Mapping[str, JsonValue] = field(default_factory=lambda: freeze_value({}))  # type: ignore[assignment]
    actor_role: ActorRole | None = None

    def __post_init__(self) -> None:
        validate_opaque_id(self.command_id, field_name="command_id")
        validate_opaque_id(self.correlation_id, field_name="correlation_id")
        validate_opaque_id(self.actor_ref, field_name="actor_ref")
        if not self.scope_ref or ".." in self.scope_ref:
            raise ValueError(f"Invalid scope_ref: {self.scope_ref!r}")
        frozen_revs = freeze_value(self.expected_revisions)
        if not isinstance(frozen_revs, Mapping):
            raise TypeError("expected_revisions must be a mapping")
        object.__setattr__(self, "expected_revisions", frozen_revs)
        frozen_payload = freeze_value(self.payload)
        if not isinstance(frozen_payload, Mapping):
            raise TypeError("payload must be a mapping")
        object.__setattr__(self, "payload", frozen_payload)
