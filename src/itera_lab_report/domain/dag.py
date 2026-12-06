"""Pure dependency graph, cycle detection, readiness, and typed invalidation."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.values import (
    AttemptState,
    GapSeverity,
    GapStatus,
    InvalidationDimension,
    RiskTier,
    TaskState,
)

if TYPE_CHECKING:
    from itera_lab_report.domain.ids import AttemptId, GapId, ReportId, TaskId


@dataclass(frozen=True, slots=True)
class TaskNode:
    """Pure task node in a report execution DAG."""

    task_id: TaskId
    report_id: ReportId
    kind: str
    state: TaskState
    risk: RiskTier
    affected_by_dimensions: frozenset[InvalidationDimension]
    input_fingerprint: str
    revision: int
    blocking_gap_ids: tuple[GapId, ...] = ()
    active_attempt_id: AttemptId | None = None


@dataclass(frozen=True, slots=True)
class DependencyEdge:
    """Directed edge ``predecessor_id -> dependent_id`` with typed invalidation propagation."""

    predecessor_id: TaskId
    dependent_id: TaskId
    required: bool
    propagates_dimensions: frozenset[InvalidationDimension]


@dataclass(frozen=True, slots=True)
class GapRecord:
    """Tracked academic/source/execution gap."""

    gap_id: GapId
    report_id: ReportId
    severity: GapSeverity
    reason: str
    impacted_task_ids: tuple[TaskId, ...]
    status: GapStatus
    waivable: bool = False


@dataclass(frozen=True, slots=True)
class AttemptRecord:
    """Execution attempt snapshot bound to input fingerprint and fence token."""

    attempt_id: AttemptId
    operation_id: str
    task_id: TaskId
    fence_token: int
    input_fingerprint: str
    state: AttemptState
    invalidated_reason: str | None = None
    actor_ref: str = ""
    worker_id: str = ""
    lease_expires_at_utc: str = ""
    spec_sha256: str = ""
    artifact_ref_ids: tuple[str, ...] = ()


def find_cycle_path(
    nodes: dict[TaskId, TaskNode],
    edges: tuple[DependencyEdge, ...],
    candidate_edge: DependencyEdge,
) -> tuple[TaskId, ...] | None:
    """Check if adding ``candidate_edge`` creates a directed cycle; return path if found."""
    if candidate_edge.predecessor_id == candidate_edge.dependent_id:
        return (candidate_edge.predecessor_id, candidate_edge.dependent_id)

    adj: dict[TaskId, list[TaskId]] = {tid: [] for tid in nodes}
    for edge in edges:
        adj.setdefault(edge.predecessor_id, []).append(edge.dependent_id)
    adj.setdefault(candidate_edge.predecessor_id, []).append(candidate_edge.dependent_id)

    # A cycle exists iff predecessor_id is reachable from dependent_id.
    queue: deque[tuple[TaskId, tuple[TaskId, ...]]] = deque(
        [
            (
                candidate_edge.dependent_id,
                (candidate_edge.predecessor_id, candidate_edge.dependent_id),
            )
        ]
    )
    visited: set[TaskId] = set()
    while queue:
        current, path = queue.popleft()
        if current == candidate_edge.predecessor_id:
            return path
        if current in visited:
            continue
        visited.add(current)
        for nxt in adj.get(current, ()):
            queue.append((nxt, (*path, nxt)))
    return None


def validate_edge_addition(
    nodes: dict[TaskId, TaskNode],
    edges: tuple[DependencyEdge, ...],
    candidate: DependencyEdge,
) -> None:
    """Validate nodes belong to the same report and edge forms no cycle."""
    if candidate.predecessor_id not in nodes or candidate.dependent_id not in nodes:
        raise DomainError("NOT_FOUND", "Dependency edge references unknown task ID")
    pred_report = nodes[candidate.predecessor_id].report_id
    dep_report = nodes[candidate.dependent_id].report_id
    if pred_report != dep_report:
        raise DomainError("VALIDATION_ERROR", "Cross-report task dependency edges are forbidden")
    for existing in edges:
        if (
            existing.predecessor_id == candidate.predecessor_id
            and existing.dependent_id == candidate.dependent_id
        ):
            raise DomainError("ALREADY_EXISTS", "Duplicate dependency edge")
    cycle = find_cycle_path(nodes, edges, candidate)
    if cycle is not None:
        raise DomainError("DAG_CYCLE", f"Dependency cycle detected: {' -> '.join(cycle)}")


def compute_ready_task_ids(
    nodes: dict[TaskId, TaskNode],
    edges: tuple[DependencyEdge, ...],
    gaps: dict[GapId, GapRecord],
) -> tuple[TaskId, ...]:
    """Return task IDs eligible to transition from PENDING/STALE to READY."""
    preds_by_dep: dict[TaskId, list[DependencyEdge]] = {}
    for edge in edges:
        preds_by_dep.setdefault(edge.dependent_id, []).append(edge)

    # O04: precompute the blocked set once instead of scanning every gap
    # per task (was O(tasks x gaps) via _has_open_hard_blocker).
    blocked_task_ids: set[TaskId] = set()
    hard_open_gap_ids: set[GapId] = set()
    for gap in gaps.values():
        if gap.status == GapStatus.OPEN and gap.severity == GapSeverity.HARD_BLOCKER:
            hard_open_gap_ids.add(gap.gap_id)
            blocked_task_ids.update(gap.impacted_task_ids)
    if hard_open_gap_ids:
        for node in nodes.values():
            if hard_open_gap_ids.intersection(node.blocking_gap_ids):
                blocked_task_ids.add(node.task_id)

    ready: list[TaskId] = []
    for task_id in sorted(nodes):
        node = nodes[task_id]
        if node.state not in (TaskState.PENDING, TaskState.STALE):
            continue
        if task_id in blocked_task_ids:
            continue
        required_edges = [e for e in preds_by_dep.get(task_id, ()) if e.required]
        if all(nodes[e.predecessor_id].state == TaskState.VERIFIED for e in required_edges):
            ready.append(task_id)
    return tuple(ready)


@dataclass(frozen=True, slots=True)
class InvalidationResult:
    """Result of dimension-typed reverse graph invalidation."""

    stale_task_ids: tuple[TaskId, ...]
    invalidated_attempt_ids: tuple[AttemptId, ...]


def compute_typed_invalidation(
    nodes: dict[TaskId, TaskNode],
    edges: tuple[DependencyEdge, ...],
    attempts: dict[AttemptId, AttemptRecord],
    *,
    root_task_id: TaskId,
    dimension: InvalidationDimension,
) -> InvalidationResult:
    """Compute affected downstream tasks and in-flight attempts for a typed change."""
    if root_task_id not in nodes:
        raise DomainError("NOT_FOUND", f"Unknown root task {root_task_id!r} for invalidation")

    downstream_by_pred: dict[TaskId, list[DependencyEdge]] = {}
    for edge in edges:
        downstream_by_pred.setdefault(edge.predecessor_id, []).append(edge)

    stale_ids: list[TaskId] = []
    visited: set[TaskId] = set()
    queue: deque[TaskId] = deque([root_task_id])

    while queue:
        tid = queue.popleft()
        if tid in visited:
            continue
        visited.add(tid)
        node = nodes[tid]
        if dimension in node.affected_by_dimensions or tid == root_task_id:
            if node.state in (
                TaskState.READY,
                TaskState.LEASED,
                TaskState.RUNNING,
                TaskState.RESULT_CANDIDATE,
                TaskState.VERIFIED,
                TaskState.RECONCILING,
                TaskState.OUTCOME_UNKNOWN,
            ):
                stale_ids.append(tid)
            for edge in downstream_by_pred.get(tid, ()):
                if dimension in edge.propagates_dimensions:
                    queue.append(edge.dependent_id)

    invalidated_attempts: list[AttemptId] = []
    stale_set = set(stale_ids)
    for aid in sorted(attempts):
        att = attempts[aid]
        if att.task_id in stale_set and att.state in (
            AttemptState.ISSUED,
            AttemptState.LEASED,
            AttemptState.RUNNING,
            AttemptState.OUTCOME_UNKNOWN,
            AttemptState.RECONCILING,
            AttemptState.RESULT_CANDIDATE,
        ):
            invalidated_attempts.append(aid)

    return InvalidationResult(
        stale_task_ids=tuple(sorted(stale_ids)),
        invalidated_attempt_ids=tuple(invalidated_attempts),
    )


def apply_invalidation_to_node(node: TaskNode, new_fingerprint: str) -> TaskNode:
    """Mark a node stale and update its input fingerprint."""
    return replace(
        node,
        state=TaskState.STALE,
        input_fingerprint=new_fingerprint,
        active_attempt_id=None,
        revision=node.revision + 1,
    )
