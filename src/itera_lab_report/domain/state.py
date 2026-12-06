"""Immutable aggregate state rebuilt solely by replaying domain events."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING

from itera_lab_report.domain.values import DecisionStatus, RiskTier

if TYPE_CHECKING:
    from collections.abc import Mapping

    from itera_lab_report.domain.dag import AttemptRecord, DependencyEdge, GapRecord, TaskNode
    from itera_lab_report.domain.ids import (
        AttemptId,
        CourseInstanceId,
        DecisionId,
        EvidenceId,
        GapId,
        OperationId,
        ProtectedRef,
        ReportId,
        SemesterId,
        StreamId,
        TaskId,
        WorkspaceId,
    )
    from itera_lab_report.domain.scopes import (
        CapabilityGrant,
        CourseInstance,
        Report,
        Semester,
        Workspace,
    )


@dataclass(frozen=True, slots=True)
class DecisionRecord:
    """Governed decision inbox entry bound to explicit base revisions."""

    decision_id: DecisionId
    report_id: ReportId
    prompt: str
    options: tuple[str, ...]
    impacted_task_ids: tuple[TaskId, ...]
    base_revisions: Mapping[str, int]
    required_risk: RiskTier
    expires_at_utc: str
    status: DecisionStatus = DecisionStatus.PENDING
    selected_option: str | None = None
    resolved_by: str | None = None


@dataclass(frozen=True, slots=True)
class GateVerdictRecord:
    """Durable, revision/artifact-bound gate verdict (G0-G6).

    Recorded only through the authority-controlled RECORD_GATE_VERDICT command;
    the verifier identity is the authenticated command actor, never a
    caller-supplied claim. ``verifier_type`` distinguishes deterministic
    evaluation and independent human review from mere manual attestation.
    """

    verdict_id: str
    report_id: str
    gate: str
    target_id: str
    target_revision: int
    method: str
    verifier_identity: str
    verifier_type: str
    artifact_digest: str
    result: str
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    """Typed provenance-linked evidence record pointing to protected CAS storage."""

    evidence_id: EvidenceId
    report_id: ReportId
    task_id: TaskId
    evidence_kind: str
    capture_origin: str
    protected_ref: ProtectedRef
    verified: bool
    lineage_parent_id: EvidenceId | None = None
    verifier_type: str = "manual_attestation"


@dataclass(frozen=True, slots=True)
class OperationIntent:
    """Durable operation intent issued by authority for worker execution."""

    operation_id: OperationId
    report_id: ReportId
    task_id: TaskId
    capability_name: str
    spec_ref: ProtectedRef | None
    input_fingerprint: str
    idempotent: bool
    next_fence_token: int = 1
    completed_attempt_id: AttemptId | None = None
    completed: bool = False
    spec_sha256: str = ""
    plugin_id: str = ""
    plugin_hash: str = ""


@dataclass(frozen=True, slots=True)
class ReleaseRecord:
    """Immutable acceptance record produced on report finalization."""

    release_id: str
    report_id: ReportId
    accepted_revision: int
    manifest_ref: ProtectedRef
    package_ref: ProtectedRef
    finalized_at_utc: str
    reproducibility_intact: bool = True


_EMPTY_MAP: Mapping[str, object] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class CanonicalState:
    """Complete deterministic state projection reconstructed from domain events."""

    stream_revisions: Mapping[StreamId, int] = field(default_factory=lambda: MappingProxyType({}))
    workspaces: Mapping[WorkspaceId, Workspace] = field(
        default_factory=lambda: MappingProxyType({})
    )
    semesters: Mapping[SemesterId, Semester] = field(default_factory=lambda: MappingProxyType({}))
    courses: Mapping[CourseInstanceId, CourseInstance] = field(
        default_factory=lambda: MappingProxyType({})
    )
    reports: Mapping[ReportId, Report] = field(default_factory=lambda: MappingProxyType({}))
    grants: tuple[CapabilityGrant, ...] = ()
    tasks: Mapping[TaskId, TaskNode] = field(default_factory=lambda: MappingProxyType({}))
    edges: tuple[DependencyEdge, ...] = ()
    gaps: Mapping[GapId, GapRecord] = field(default_factory=lambda: MappingProxyType({}))
    decisions: Mapping[DecisionId, DecisionRecord] = field(
        default_factory=lambda: MappingProxyType({})
    )
    operations: Mapping[OperationId, OperationIntent] = field(
        default_factory=lambda: MappingProxyType({})
    )
    attempts: Mapping[AttemptId, AttemptRecord] = field(
        default_factory=lambda: MappingProxyType({})
    )
    evidences: Mapping[EvidenceId, EvidenceRecord] = field(
        default_factory=lambda: MappingProxyType({})
    )
    releases: Mapping[str, ReleaseRecord] = field(default_factory=lambda: MappingProxyType({}))
    gate_verdicts: Mapping[str, GateVerdictRecord] = field(
        default_factory=lambda: MappingProxyType({})
    )
    erased_ref_ids: frozenset[str] = frozenset()
    last_commit_position: int = 0
