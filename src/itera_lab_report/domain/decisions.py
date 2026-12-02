"""Pure deterministic command decision functions enforcing domain invariants."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from itera_lab_report.domain.commands import CommandEnvelope, CommandKind
from itera_lab_report.domain.dag import (
    DependencyEdge,
    compute_ready_task_ids,
    compute_typed_invalidation,
    validate_edge_addition,
)
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.events import (
    CURRENT_EVENT_SCHEMA_VERSION,
    EventEnvelope,
    EventKind,
)
from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain, validate_opaque_id
from itera_lab_report.domain.reducers import apply_event
from itera_lab_report.domain.scopes import Report, authorize_operation
from itera_lab_report.domain.values import (
    AcademicPolicyStatus,
    ActorRole,
    AttemptState,
    CapabilityOperation,
    DecisionStatus,
    GapSeverity,
    GapStatus,
    InvalidationDimension,
    JsonValue,
    ReportState,
    RiskTier,
    TaskState,
    freeze_value,
    parse_utc_timestamp,
)

if TYPE_CHECKING:
    from itera_lab_report.domain.state import CanonicalState

_FORBIDDEN_RAW_SENSITIVE_KEYS = frozenset(
    {
        "nim",
        "student_name",
        "personal_data",
        "secret",
        "token",
        "password",
        "raw_bytes",
        "private_key",
    }
)

_ALLOWED_REPORT_TRANSITIONS: dict[ReportState, frozenset[ReportState]] = {
    ReportState.DRAFT: frozenset({ReportState.ACTIVE, ReportState.WITHDRAWN}),
    ReportState.ACTIVE: frozenset(
        {ReportState.CANDIDATE, ReportState.STALE, ReportState.WITHDRAWN}
    ),
    ReportState.CANDIDATE: frozenset(
        {ReportState.VERIFICATION_PENDING, ReportState.ACTIVE, ReportState.STALE}
    ),
    ReportState.VERIFICATION_PENDING: frozenset({ReportState.CANDIDATE, ReportState.STALE}),
    ReportState.STALE: frozenset({ReportState.ACTIVE, ReportState.CANDIDATE}),
    ReportState.ACCEPTED_FINALIZED: frozenset({ReportState.SUPERSEDED, ReportState.WITHDRAWN}),
    ReportState.SUPERSEDED: frozenset(),
    ReportState.WITHDRAWN: frozenset(),
}


@dataclass(frozen=True, slots=True)
class DecisionOutcome:
    """Pure output of evaluating one command against CanonicalState."""

    events: tuple[EventEnvelope, ...]
    new_state: CanonicalState
    result_data: Mapping[str, JsonValue]


def _req_str(payload: Mapping[str, JsonValue], key: str) -> str:
    val = payload.get(key)
    if not isinstance(val, str) or not val.strip():
        raise DomainError("VALIDATION_ERROR", f"Missing or empty string field {key!r}")
    return val


def _opt_str(payload: Mapping[str, JsonValue], key: str) -> str | None:
    val = payload.get(key)
    if val is None:
        return None
    if not isinstance(val, str):
        raise DomainError("VALIDATION_ERROR", f"Field {key!r} must be str|None")
    return val


def _req_bool(payload: Mapping[str, JsonValue], key: str) -> bool:
    val = payload.get(key)
    if not isinstance(val, bool):
        raise DomainError("VALIDATION_ERROR", f"Field {key!r} must be bool")
    return val


def _req_int(payload: Mapping[str, JsonValue], key: str) -> int:
    val = payload.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        raise DomainError("VALIDATION_ERROR", f"Field {key!r} must be int")
    return val


def _req_str_tuple(payload: Mapping[str, JsonValue], key: str) -> tuple[str, ...]:
    val = payload.get(key)
    if not isinstance(val, tuple):
        raise DomainError("VALIDATION_ERROR", f"Field {key!r} must be array of strings")
    for item in val:
        if not isinstance(item, str):
            raise DomainError("VALIDATION_ERROR", f"Field {key!r} items must be str")
    return tuple(val)  # type: ignore[arg-type]


def _req_protected_ref(payload: Mapping[str, JsonValue], key: str) -> dict[str, JsonValue]:
    val = payload.get(key)
    if not isinstance(val, Mapping):
        raise DomainError(
            "PROTECTED_PAYLOAD_REQUIRED",
            f"Field {key!r} must be a ProtectedRef mapping, never raw payload",
        )
    ref = ProtectedRef(
        ref_id=_req_str(val, "ref_id"),
        domain=ProtectionDomain(_req_str(val, "domain")),
    )
    return {"ref_id": ref.ref_id, "domain": ref.domain.value}


def _reject_raw_sensitive_fields(payload: Mapping[str, JsonValue]) -> None:
    for key in payload:
        if key.lower() in _FORBIDDEN_RAW_SENSITIVE_KEYS:
            raise DomainError(
                "PROTECTED_PAYLOAD_REQUIRED",
                f"Raw sensitive field {key!r} cannot enter event payload; use ProtectedRef",
            )


def _check_expected_revisions(state: CanonicalState, cmd: CommandEnvelope) -> None:
    for stream_id, expected in cmd.expected_revisions.items():
        actual = state.stream_revisions.get(stream_id, 0)
        if actual != expected:
            raise DomainError(
                "REVISION_CONFLICT",
                f"Expected stream {stream_id!r} at revision {expected}, actual is {actual}",
            )


def _require_stream_revision(cmd: CommandEnvelope, stream_id: str) -> None:
    if stream_id not in cmd.expected_revisions:
        raise DomainError(
            "REVISION_CONFLICT",
            f"Mutation requires expected_revisions entry for {stream_id!r}",
        )


def _make_event(
    state: CanonicalState,
    cmd: CommandEnvelope,
    *,
    tx_id: str,
    stream_id: str,
    event_kind: EventKind,
    payload: Mapping[str, object],
    occurred_at_utc: str,
    id_gen: Callable[[], str],
    stream_offsets: dict[str, int],
) -> EventEnvelope:
    base_rev = state.stream_revisions.get(stream_id, 0)
    offset = stream_offsets.get(stream_id, 0) + 1
    stream_offsets[stream_id] = offset
    return EventEnvelope(
        schema_version=CURRENT_EVENT_SCHEMA_VERSION,
        event_id=id_gen(),
        transaction_id=tx_id,
        stream_id=stream_id,
        stream_revision=base_rev + offset,
        commit_position=0,
        causation_id=cmd.command_id,
        correlation_id=cmd.correlation_id,
        actor_ref=cmd.actor_ref,
        occurred_at_utc=occurred_at_utc,
        event_kind=event_kind,
        payload=freeze_value(payload),  # type: ignore[arg-type]
    )


def decide(
    state: CanonicalState,
    cmd: CommandEnvelope,
    *,
    occurred_at_utc: str,
    id_gen: Callable[[], str],
) -> DecisionOutcome:
    """Validate authorization, revisions, and domain invariants; emit atomic events."""
    parse_utc_timestamp(occurred_at_utc)
    _check_expected_revisions(state, cmd)
    p = cmd.payload
    _reject_raw_sensitive_fields(p)
    tx_id = id_gen()
    stream_offsets: dict[str, int] = {}
    emitted: list[EventEnvelope] = []

    def emit(stream_id: str, kind: EventKind, payload: Mapping[str, object]) -> None:
        ev = _make_event(
            state,
            cmd,
            tx_id=tx_id,
            stream_id=stream_id,
            event_kind=kind,
            payload=payload,
            occurred_at_utc=occurred_at_utc,
            id_gen=id_gen,
            stream_offsets=stream_offsets,
        )
        emitted.append(ev)

    result_data: dict[str, object] = {}

    match cmd.command_kind:
        case CommandKind.CREATE_WORKSPACE:
            ws_id = validate_opaque_id(_req_str(p, "workspace_id"), field_name="workspace_id")
            if ws_id in state.workspaces:
                raise DomainError("ALREADY_EXISTS", f"Workspace {ws_id!r} already exists")
            owner_actor = validate_opaque_id(_req_str(p, "owner_actor"), field_name="owner_actor")
            if owner_actor != cmd.actor_ref:
                authorize_operation(
                    state.grants,
                    actor_ref=cmd.actor_ref,
                    scope_ref=cmd.scope_ref,
                    operation=CapabilityOperation.WORKSPACE_ADMIN,
                    risk=RiskTier.MEDIUM,
                    now_utc=occurred_at_utc,
                )
            ws_stream = f"workspace:{ws_id}"
            emit(
                ws_stream,
                EventKind.WORKSPACE_CREATED,
                {
                    "workspace_id": ws_id,
                    "owner_actor": owner_actor,
                    "active_profile_id": _req_str(p, "active_profile_id"),
                },
            )
            grant_expires = _req_str(p, "grant_expires_at_utc")
            parse_utc_timestamp(grant_expires)
            grant_id = _opt_str(p, "owner_grant_id") or id_gen()
            emit(
                f"grants:{ws_id}",
                EventKind.GRANT_ISSUED,
                {
                    "grant_id": grant_id,
                    "target_actor_ref": owner_actor,
                    "role": ActorRole.HUMAN_OPERATOR.value,
                    "scope_ref": f"ws/{ws_id}",
                    "ops": [op.value for op in CapabilityOperation],
                    "max_risk": RiskTier.CRITICAL.value,
                    "expires_at_utc": grant_expires,
                    "approval_ref": "bootstrap-owner",
                },
            )
            result_data = {"workspace_id": ws_id, "owner_grant_id": grant_id}

        case CommandKind.CREATE_SEMESTER:
            ws_id = _req_str(p, "workspace_id")
            sem_id = validate_opaque_id(_req_str(p, "semester_id"), field_name="semester_id")
            if ws_id not in state.workspaces:
                raise DomainError("NOT_FOUND", f"Unknown workspace {ws_id!r}")
            if sem_id in state.semesters:
                raise DomainError("ALREADY_EXISTS", f"Semester {sem_id!r} already exists")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=f"ws/{ws_id}",
                operation=CapabilityOperation.WORKSPACE_ADMIN,
                risk=RiskTier.LOW,
                now_utc=occurred_at_utc,
            )
            emit(
                f"workspace:{ws_id}",
                EventKind.SEMESTER_CREATED,
                {
                    "semester_id": sem_id,
                    "workspace_id": ws_id,
                    "label": _req_str(p, "label"),
                },
            )
            result_data = {"semester_id": sem_id}

        case CommandKind.CREATE_COURSE_INSTANCE:
            sem_id = _req_str(p, "semester_id")
            if sem_id not in state.semesters:
                raise DomainError("NOT_FOUND", f"Unknown semester {sem_id!r}")
            sem = state.semesters[sem_id]
            cid = validate_opaque_id(
                _req_str(p, "course_instance_id"), field_name="course_instance_id"
            )
            if cid in state.courses:
                raise DomainError("ALREADY_EXISTS", f"CourseInstance {cid!r} already exists")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=f"ws/{sem.workspace_id}/sem/{sem_id}",
                operation=CapabilityOperation.WORKSPACE_ADMIN,
                risk=RiskTier.MEDIUM,
                now_utc=occurred_at_utc,
            )
            policy = AcademicPolicyStatus(_req_str(p, "academic_policy"))
            emit(
                f"course:{cid}",
                EventKind.COURSE_INSTANCE_CREATED,
                {
                    "course_instance_id": cid,
                    "semester_id": sem_id,
                    "workspace_id": sem.workspace_id,
                    "course_key": _req_str(p, "course_key"),
                    "plugin_pin": _req_str(p, "plugin_pin"),
                    "academic_policy": policy.value,
                },
            )
            result_data = {"course_instance_id": cid}

        case CommandKind.CREATE_REPORT:
            cid = _req_str(p, "course_instance_id")
            if cid not in state.courses:
                raise DomainError("NOT_FOUND", f"Unknown course_instance {cid!r}")
            course = state.courses[cid]
            rid = validate_opaque_id(_req_str(p, "report_id"), field_name="report_id")
            if rid in state.reports:
                raise DomainError("ALREADY_EXISTS", f"Report {rid!r} already exists")
            scope = f"ws/{course.workspace_id}/sem/{course.semester_id}/course/{cid}"
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=scope,
                operation=CapabilityOperation.REPORT_PLAN,
                risk=RiskTier.LOW,
                now_utc=occurred_at_utc,
                academic_policy=course.academic_policy,
            )
            emit(
                f"report:{rid}",
                EventKind.REPORT_CREATED,
                {
                    "report_id": rid,
                    "course_instance_id": cid,
                    "semester_id": course.semester_id,
                    "workspace_id": course.workspace_id,
                    "module_id": _req_str(p, "module_id"),
                    "template_version": _req_str(p, "template_version"),
                    "policy_status": course.academic_policy.value,
                },
            )
            result_data = {"report_id": rid}

        case CommandKind.ISSUE_GRANT:
            ws_id = _req_str(p, "workspace_id")
            if ws_id not in state.workspaces:
                raise DomainError("NOT_FOUND", f"Unknown workspace {ws_id!r}")
            target_scope = _req_str(p, "scope_ref")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=target_scope,
                operation=CapabilityOperation.WORKSPACE_ADMIN,
                risk=RiskTier.HIGH,
                now_utc=occurred_at_utc,
            )
            grant_id = validate_opaque_id(_req_str(p, "grant_id"), field_name="grant_id")
            if any(g.grant_id == grant_id for g in state.grants):
                raise DomainError("ALREADY_EXISTS", f"Grant {grant_id!r} already exists")
            exp = _req_str(p, "expires_at_utc")
            parse_utc_timestamp(exp)
            ops = [CapabilityOperation(op).value for op in _req_str_tuple(p, "ops")]
            emit(
                f"grants:{ws_id}",
                EventKind.GRANT_ISSUED,
                {
                    "grant_id": grant_id,
                    "target_actor_ref": validate_opaque_id(
                        _req_str(p, "target_actor_ref"), field_name="target_actor_ref"
                    ),
                    "role": ActorRole(_req_str(p, "role")).value,
                    "scope_ref": target_scope,
                    "ops": ops,
                    "max_risk": RiskTier(_req_str(p, "max_risk")).value,
                    "expires_at_utc": exp,
                    "approval_ref": _opt_str(p, "approval_ref"),
                },
            )
            result_data = {"grant_id": grant_id}

        case CommandKind.REVOKE_GRANT:
            ws_id = _req_str(p, "workspace_id")
            gid = _req_str(p, "grant_id")
            grant = next((g for g in state.grants if g.grant_id == gid), None)
            if grant is None:
                raise DomainError("NOT_FOUND", f"Unknown grant {gid!r}")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=grant.scope_ref,
                operation=CapabilityOperation.WORKSPACE_ADMIN,
                risk=RiskTier.HIGH,
                now_utc=occurred_at_utc,
            )
            emit(f"grants:{ws_id}", EventKind.GRANT_REVOKED, {"grant_id": gid})
            result_data = {"revoked_grant_id": gid}

        case CommandKind.ADD_TASK:
            rid = _req_str(p, "report_id")
            if rid not in state.reports:
                raise DomainError("NOT_FOUND", f"Unknown report {rid!r}")
            rep = state.reports[rid]
            _require_stream_revision(cmd, f"report:{rid}")
            tid = validate_opaque_id(_req_str(p, "task_id"), field_name="task_id")
            if tid in state.tasks:
                raise DomainError("ALREADY_EXISTS", f"Task {tid!r} already exists")
            risk = RiskTier(_req_str(p, "risk"))
            scope = _report_scope(rep)
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=scope,
                operation=CapabilityOperation.REPORT_PLAN,
                risk=risk,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            dims = [InvalidationDimension(d).value for d in _req_str_tuple(p, "dimensions")]
            emit(
                f"report:{rid}",
                EventKind.TASK_ADDED,
                {
                    "task_id": tid,
                    "report_id": rid,
                    "kind": _req_str(p, "kind"),
                    "risk": risk.value,
                    "dimensions": dims,
                    "input_fingerprint": _req_str(p, "input_fingerprint"),
                },
            )
            result_data = {"task_id": tid}

        case CommandKind.ADD_DEPENDENCY:
            rid = _req_str(p, "report_id")
            if rid not in state.reports:
                raise DomainError("NOT_FOUND", f"Unknown report {rid!r}")
            rep = state.reports[rid]
            _require_stream_revision(cmd, f"report:{rid}")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.REPORT_PLAN,
                risk=RiskTier.LOW,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            dims = frozenset(InvalidationDimension(d) for d in _req_str_tuple(p, "dimensions"))
            edge = DependencyEdge(
                predecessor_id=_req_str(p, "predecessor_id"),
                dependent_id=_req_str(p, "dependent_id"),
                required=_req_bool(p, "required"),
                propagates_dimensions=dims,
            )
            report_tasks = {k: v for k, v in state.tasks.items() if v.report_id == rid}
            validate_edge_addition(report_tasks, state.edges, edge)
            emit(
                f"report:{rid}",
                EventKind.DEPENDENCY_ADDED,
                {
                    "predecessor_id": edge.predecessor_id,
                    "dependent_id": edge.dependent_id,
                    "required": edge.required,
                    "dimensions": [d.value for d in sorted(dims, key=lambda x: x.value)],
                },
            )
            result_data = {"predecessor_id": edge.predecessor_id, "dependent_id": edge.dependent_id}

        case CommandKind.REFRESH_TASK_READINESS:
            rid = _req_str(p, "report_id")
            if rid not in state.reports:
                raise DomainError("NOT_FOUND", f"Unknown report {rid!r}")
            rep = state.reports[rid]
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.TASK_MUTATE,
                risk=RiskTier.LOW,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            rep_tasks = {k: v for k, v in state.tasks.items() if v.report_id == rid}
            ready_ids = compute_ready_task_ids(rep_tasks, state.edges, dict(state.gaps))
            if ready_ids:
                emit(
                    f"report:{rid}",
                    EventKind.TASK_READY_MARKED,
                    {"task_ids": list(ready_ids)},
                )
            result_data = {"ready_task_ids": list(ready_ids)}

        case CommandKind.RECORD_GAP:
            rid = _req_str(p, "report_id")
            if rid not in state.reports:
                raise DomainError("NOT_FOUND", f"Unknown report {rid!r}")
            rep = state.reports[rid]
            gid = validate_opaque_id(_req_str(p, "gap_id"), field_name="gap_id")
            if gid in state.gaps:
                raise DomainError("ALREADY_EXISTS", f"Gap {gid!r} already exists")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.TASK_MUTATE,
                risk=RiskTier.LOW,
                now_utc=occurred_at_utc,
            )
            sev = GapSeverity(_req_str(p, "severity"))
            waivable = _req_bool(p, "waivable")
            if sev == GapSeverity.HARD_BLOCKER and waivable:
                raise DomainError(
                    "POLICY_BLOCKER",
                    "Hard academic/integrity/security blockers cannot be marked waivable",
                )
            emit(
                f"report:{rid}",
                EventKind.GAP_RECORDED,
                {
                    "gap_id": gid,
                    "report_id": rid,
                    "severity": sev.value,
                    "reason": _req_str(p, "reason"),
                    "impacted_task_ids": list(_req_str_tuple(p, "impacted_task_ids")),
                    "waivable": waivable,
                },
            )
            result_data = {"gap_id": gid}

        case CommandKind.RESOLVE_GAP:
            gid = _req_str(p, "gap_id")
            if gid not in state.gaps:
                raise DomainError("NOT_FOUND", f"Unknown gap {gid!r}")
            gap = state.gaps[gid]
            rep = state.reports[gap.report_id]
            _require_stream_revision(cmd, f"report:{rep.report_id}")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.DECISION_RESOLVE,
                risk=RiskTier.MEDIUM,
                now_utc=occurred_at_utc,
            )
            emit(
                f"report:{rep.report_id}",
                EventKind.GAP_RESOLVED,
                {"gap_id": gid},
            )
            result_data = {"resolved_gap_id": gid}

        case CommandKind.OPEN_DECISION:
            rid = _req_str(p, "report_id")
            if rid not in state.reports:
                raise DomainError("NOT_FOUND", f"Unknown report {rid!r}")
            rep = state.reports[rid]
            did = validate_opaque_id(_req_str(p, "decision_id"), field_name="decision_id")
            if did in state.decisions:
                raise DomainError("ALREADY_EXISTS", f"Decision {did!r} already exists")
            exp = _req_str(p, "expires_at_utc")
            parse_utc_timestamp(exp)
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.REPORT_PLAN,
                risk=RiskTier.LOW,
                now_utc=occurred_at_utc,
            )
            base_revs = {f"report:{rid}": state.stream_revisions.get(f"report:{rid}", 0)}
            emit(
                f"decision:{did}",
                EventKind.DECISION_OPENED,
                {
                    "decision_id": did,
                    "report_id": rid,
                    "prompt": _req_str(p, "prompt"),
                    "options": list(_req_str_tuple(p, "options")),
                    "impacted_task_ids": list(_req_str_tuple(p, "impacted_task_ids")),
                    "base_revisions": base_revs,
                    "required_risk": RiskTier(_req_str(p, "required_risk")).value,
                    "expires_at_utc": exp,
                },
            )
            result_data = {"decision_id": did}

        case CommandKind.RESOLVE_DECISION:
            did = _req_str(p, "decision_id")
            if did not in state.decisions:
                raise DomainError("NOT_FOUND", f"Unknown decision {did!r}")
            dec = state.decisions[did]
            rep = state.reports[dec.report_id]
            _require_stream_revision(cmd, f"decision:{did}")
            _require_stream_revision(cmd, f"report:{rep.report_id}")
            if dec.status != DecisionStatus.PENDING:
                raise DomainError(
                    "INVALID_TRANSITION",
                    f"Decision {did!r} is in state {dec.status.value} and cannot be resolved",
                )
            if parse_utc_timestamp(occurred_at_utc) >= parse_utc_timestamp(dec.expires_at_utc):
                raise DomainError("REVISION_CONFLICT", f"Decision {did!r} has expired")
            for b_stream, b_rev in dec.base_revisions.items():
                if state.stream_revisions.get(b_stream, 0) != b_rev:
                    raise DomainError(
                        "REVISION_CONFLICT",
                        f"Decision {did!r} stale: base stream {b_stream!r} advanced",
                    )
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.DECISION_RESOLVE,
                risk=dec.required_risk,
                now_utc=occurred_at_utc,
            )
            opt = _req_str(p, "selected_option")
            if opt not in dec.options:
                raise DomainError("VALIDATION_ERROR", f"Invalid decision option {opt!r}")
            emit(
                f"decision:{did}",
                EventKind.DECISION_RESOLVED,
                {"decision_id": did, "selected_option": opt},
            )
            result_data = {"decision_id": did, "selected_option": opt}

        case CommandKind.TRIGGER_INVALIDATION:
            rid = _req_str(p, "report_id")
            if rid not in state.reports:
                raise DomainError("NOT_FOUND", f"Unknown report {rid!r}")
            rep = state.reports[rid]
            _require_stream_revision(cmd, f"report:{rid}")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.TASK_MUTATE,
                risk=RiskTier.MEDIUM,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            root_task_id = _req_str(p, "root_task_id")
            dim = InvalidationDimension(_req_str(p, "dimension"))
            new_fp = _req_str(p, "new_fingerprint")
            rep_tasks = {k: v for k, v in state.tasks.items() if v.report_id == rid}
            inv = compute_typed_invalidation(
                rep_tasks,
                state.edges,
                dict(state.attempts),
                root_task_id=root_task_id,
                dimension=dim,
            )
            emit(
                f"report:{rid}",
                EventKind.NODES_INVALIDATED,
                {
                    "root_task_id": root_task_id,
                    "dimension": dim.value,
                    "new_fingerprint": new_fp,
                    "stale_task_ids": list(inv.stale_task_ids),
                    "invalidated_attempt_ids": list(inv.invalidated_attempt_ids),
                },
            )
            if rep.state in (ReportState.CANDIDATE, ReportState.VERIFICATION_PENDING):
                emit(
                    f"report:{rid}",
                    EventKind.REPORT_TRANSITIONED,
                    {"report_id": rid, "new_state": ReportState.STALE.value},
                )
            result_data = {
                "stale_task_ids": list(inv.stale_task_ids),
                "invalidated_attempt_ids": list(inv.invalidated_attempt_ids),
            }

        case CommandKind.ISSUE_OPERATION_INTENT:
            tid = _req_str(p, "task_id")
            if tid not in state.tasks:
                raise DomainError("NOT_FOUND", f"Unknown task {tid!r}")
            node = state.tasks[tid]
            rep = state.reports[node.report_id]
            _require_stream_revision(cmd, f"report:{rep.report_id}")
            if node.state != TaskState.READY:
                raise DomainError(
                    "INVALID_TRANSITION",
                    f"Task {tid!r} must be READY before issuing intent (got {node.state.value})",
                )
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.TASK_EXECUTE,
                risk=node.risk,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            oid = validate_opaque_id(_req_str(p, "operation_id"), field_name="operation_id")
            if oid in state.operations:
                raise DomainError("ALREADY_EXISTS", f"Operation {oid!r} already exists")
            spec_ref = _req_protected_ref(p, "spec_ref") if p.get("spec_ref") is not None else None
            emit(
                f"operation:{oid}",
                EventKind.OPERATION_INTENT_CREATED,
                {
                    "operation_id": oid,
                    "report_id": rep.report_id,
                    "task_id": tid,
                    "capability_name": _req_str(p, "capability_name"),
                    "spec_ref": spec_ref,
                    "input_fingerprint": node.input_fingerprint,
                    "idempotent": _req_bool(p, "idempotent"),
                },
            )
            result_data = {"operation_id": oid, "task_id": tid}

        case CommandKind.CLAIM_ATTEMPT:
            oid = _req_str(p, "operation_id")
            if oid not in state.operations:
                raise DomainError("NOT_FOUND", f"Unknown operation {oid!r}")
            op = state.operations[oid]
            node = state.tasks[op.task_id]
            rep = state.reports[op.report_id]
            _require_stream_revision(cmd, f"operation:{oid}")
            if op.completed:
                raise DomainError("INVALID_TRANSITION", f"Operation {oid!r} already completed")
            if node.state not in (TaskState.READY, TaskState.OUTCOME_UNKNOWN, TaskState.STALE):
                raise DomainError(
                    "INVALID_TRANSITION",
                    f"Task {node.task_id!r} cannot be claimed in state {node.state.value}",
                )
            if node.state == TaskState.OUTCOME_UNKNOWN and not op.idempotent:
                raise DomainError(
                    "POLICY_BLOCKER",
                    "Non-idempotent operation in outcome_unknown cannot be blindly re-claimed; "
                    "reconcile first",
                )
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.TASK_EXECUTE,
                risk=node.risk,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            aid = validate_opaque_id(_req_str(p, "attempt_id"), field_name="attempt_id")
            if aid in state.attempts:
                raise DomainError("ALREADY_EXISTS", f"Attempt {aid!r} already exists")
            fence = op.next_fence_token
            emit(
                f"operation:{oid}",
                EventKind.ATTEMPT_CLAIMED,
                {
                    "attempt_id": aid,
                    "operation_id": oid,
                    "task_id": op.task_id,
                    "fence_token": fence,
                    "input_fingerprint": node.input_fingerprint,
                },
            )
            result_data = {"attempt_id": aid, "fence_token": fence}

        case CommandKind.SUBMIT_ATTEMPT_OUTCOME:
            aid = _req_str(p, "attempt_id")
            if aid not in state.attempts:
                raise DomainError("NOT_FOUND", f"Unknown attempt {aid!r}")
            att = state.attempts[aid]
            op = state.operations[att.operation_id]
            node = state.tasks[att.task_id]
            rep = state.reports[op.report_id]
            _require_stream_revision(cmd, f"operation:{op.operation_id}")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.TASK_EXECUTE,
                risk=node.risk,
                now_utc=occurred_at_utc,
            )
            fence = _req_int(p, "fence_token")
            if att.state == AttemptState.INVALIDATED:
                raise DomainError("REVISION_CONFLICT", f"Attempt {aid!r} was invalidated")
            if att.state not in (AttemptState.LEASED, AttemptState.RUNNING):
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Attempt {aid!r} lease is no longer active (state={att.state.value})",
                )
            if fence != att.fence_token or node.active_attempt_id != aid:
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Stale fence/attempt {aid!r} (fence={fence}, expected={att.fence_token})",
                )
            if node.input_fingerprint != att.input_fingerprint:
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Task input fingerprint changed since attempt {aid!r} started",
                )
            outcome = _req_str(p, "outcome")
            if outcome == "verified":
                att_state = AttemptState.ACCEPTED
                task_state = TaskState.VERIFIED
            elif outcome == "candidate":
                att_state = AttemptState.RESULT_CANDIDATE
                task_state = TaskState.RESULT_CANDIDATE
            elif outcome == "unknown":
                att_state = AttemptState.OUTCOME_UNKNOWN
                task_state = TaskState.OUTCOME_UNKNOWN
            elif outcome == "failed":
                att_state = AttemptState.REJECTED
                task_state = TaskState.FAILED
            else:
                raise DomainError("VALIDATION_ERROR", f"Unsupported attempt outcome {outcome!r}")
            emit(
                f"operation:{op.operation_id}",
                EventKind.ATTEMPT_OUTCOME_RECORDED,
                {
                    "attempt_id": aid,
                    "operation_id": op.operation_id,
                    "task_id": att.task_id,
                    "attempt_state": att_state.value,
                    "task_state": task_state.value,
                },
            )
            result_data = {"attempt_id": aid, "task_state": task_state.value}

        case CommandKind.RECONCILE_ATTEMPT:
            aid = _req_str(p, "attempt_id")
            if aid not in state.attempts:
                raise DomainError("NOT_FOUND", f"Unknown attempt {aid!r}")
            att = state.attempts[aid]
            op = state.operations[att.operation_id]
            node = state.tasks[att.task_id]
            rep = state.reports[op.report_id]
            _require_stream_revision(cmd, f"operation:{op.operation_id}")
            if att.state not in (AttemptState.OUTCOME_UNKNOWN, AttemptState.RECONCILING):
                raise DomainError(
                    "INVALID_TRANSITION",
                    f"Attempt {aid!r} is {att.state.value}, not reconcilable",
                )
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.DECISION_RESOLVE,
                risk=node.risk,
                now_utc=occurred_at_utc,
            )
            resolution = _req_str(p, "resolution")
            if resolution == "verified":
                if node.input_fingerprint != att.input_fingerprint:
                    raise DomainError(
                        "REVISION_CONFLICT",
                        "Cannot accept stale reconciled attempt after input fingerprint change",
                    )
                att_state = AttemptState.ACCEPTED
                task_state = TaskState.VERIFIED
            elif resolution == "retryable":
                att_state = AttemptState.REJECTED
                task_state = TaskState.PENDING
            elif resolution == "blocked":
                att_state = AttemptState.REJECTED
                task_state = TaskState.BLOCKED
            else:
                raise DomainError("VALIDATION_ERROR", f"Unsupported reconciliation {resolution!r}")
            emit(
                f"operation:{op.operation_id}",
                EventKind.ATTEMPT_RECONCILED,
                {
                    "attempt_id": aid,
                    "operation_id": op.operation_id,
                    "task_id": att.task_id,
                    "attempt_state": att_state.value,
                    "task_state": task_state.value,
                },
            )
            result_data = {"attempt_id": aid, "task_state": task_state.value}

        case CommandKind.ATTACH_EVIDENCE:
            rid = _req_str(p, "report_id")
            tid = _req_str(p, "task_id")
            if rid not in state.reports or tid not in state.tasks:
                raise DomainError("NOT_FOUND", "Unknown report_id or task_id for evidence")
            rep = state.reports[rid]
            node = state.tasks[tid]
            if node.report_id != rid:
                raise DomainError("VALIDATION_ERROR", "Task does not belong to report")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.EVIDENCE_ATTACH,
                risk=node.risk,
                now_utc=occurred_at_utc,
            )
            eid = validate_opaque_id(_req_str(p, "evidence_id"), field_name="evidence_id")
            if eid in state.evidences:
                raise DomainError("ALREADY_EXISTS", f"Evidence {eid!r} already exists")
            pref = _req_protected_ref(p, "protected_ref")
            if pref["ref_id"] in state.erased_ref_ids:
                raise DomainError("VALIDATION_ERROR", "Cannot attach erased ProtectedRef")
            emit(
                f"report:{rid}",
                EventKind.EVIDENCE_ATTACHED,
                {
                    "evidence_id": eid,
                    "report_id": rid,
                    "task_id": tid,
                    "evidence_kind": _req_str(p, "evidence_kind"),
                    "capture_origin": _req_str(p, "capture_origin"),
                    "protected_ref": pref,
                    "verified": _req_bool(p, "verified"),
                    "lineage_parent_id": _opt_str(p, "lineage_parent_id"),
                },
            )
            result_data = {"evidence_id": eid, "protected_ref_id": pref["ref_id"]}

        case CommandKind.TRANSITION_REPORT:
            rid = _req_str(p, "report_id")
            if rid not in state.reports:
                raise DomainError("NOT_FOUND", f"Unknown report {rid!r}")
            rep = state.reports[rid]
            _require_stream_revision(cmd, f"report:{rid}")
            target_state = ReportState(_req_str(p, "new_state"))
            if target_state == ReportState.ACCEPTED_FINALIZED:
                raise DomainError(
                    "INVALID_TRANSITION",
                    "Use FinalizeReport command for accepted_finalized transition",
                )
            if target_state not in _ALLOWED_REPORT_TRANSITIONS[rep.state]:
                raise DomainError(
                    "INVALID_TRANSITION",
                    f"Illegal report transition {rep.state.value} -> {target_state.value}",
                )
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.REPORT_PLAN,
                risk=RiskTier.MEDIUM,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            emit(
                f"report:{rid}",
                EventKind.REPORT_TRANSITIONED,
                {"report_id": rid, "new_state": target_state.value},
            )
            result_data = {"report_id": rid, "state": target_state.value}

        case CommandKind.FINALIZE_REPORT:
            rid = _req_str(p, "report_id")
            if rid not in state.reports:
                raise DomainError("NOT_FOUND", f"Unknown report {rid!r}")
            rep = state.reports[rid]
            _require_stream_revision(cmd, f"report:{rid}")
            if p.get("override_academic_invariant") is True:
                raise DomainError(
                    "POLICY_BLOCKER",
                    "Academic correctness invariants cannot be overridden by human authority",
                )
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.REPORT_FINALIZE,
                risk=RiskTier.HIGH,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            _verify_finalization_guards(state, rep)
            manifest_ref = _req_protected_ref(p, "manifest_ref")
            package_ref = _req_protected_ref(p, "package_ref")
            if (
                manifest_ref["ref_id"] in state.erased_ref_ids
                or package_ref["ref_id"] in state.erased_ref_ids
            ):
                raise DomainError("FINALIZATION_BLOCKED", "Cannot finalize with erased artifacts")
            rel_id = validate_opaque_id(_req_str(p, "release_id"), field_name="release_id")
            if rel_id in state.releases:
                raise DomainError("ALREADY_EXISTS", f"Release {rel_id!r} already exists")
            emit(
                f"report:{rid}",
                EventKind.REPORT_FINALIZED,
                {
                    "report_id": rid,
                    "release_id": rel_id,
                    "manifest_ref": manifest_ref,
                    "package_ref": package_ref,
                },
            )
            result_data = {"release_id": rel_id, "report_id": rid}

        case CommandKind.ERASE_PROTECTED_PAYLOAD:
            ref_id = validate_opaque_id(_req_str(p, "ref_id"), field_name="ref_id")
            ws_id = _req_str(p, "workspace_id")
            if ws_id not in state.workspaces:
                raise DomainError("NOT_FOUND", f"Unknown workspace {ws_id!r}")
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                scope_ref=f"ws/{ws_id}",
                operation=CapabilityOperation.PROTECTED_ERASE,
                risk=RiskTier.CRITICAL,
                now_utc=occurred_at_utc,
            )
            emit(
                f"privacy:{ws_id}",
                EventKind.PROTECTED_PAYLOAD_ERASED,
                {"ref_id": ref_id, "workspace_id": ws_id},
            )
            result_data = {"erased_ref_id": ref_id}

    next_state = state
    for ev in emitted:
        next_state = apply_event(next_state, ev)
    return DecisionOutcome(
        events=tuple(emitted),
        new_state=next_state,
        result_data=freeze_value(result_data),  # type: ignore[arg-type]
    )


def _report_scope(rep: Report) -> str:
    return (
        f"ws/{rep.workspace_id}/sem/{rep.semester_id}/"
        f"course/{rep.course_instance_id}/report/{rep.report_id}"
    )


def _verify_finalization_guards(state: CanonicalState, rep: Report) -> None:

    if rep.state != ReportState.VERIFICATION_PENDING:
        raise DomainError(
            "FINALIZATION_BLOCKED",
            f"Report {rep.report_id!r} must be in verification_pending (got {rep.state.value})",
        )
    if rep.policy_status in (AcademicPolicyStatus.UNKNOWN, AcademicPolicyStatus.PROHIBITED):
        raise DomainError(
            "POLICY_BLOCKER",
            f"Finalization blocked because academic policy is {rep.policy_status.value}",
        )
    for gap in state.gaps.values():
        if (
            gap.report_id == rep.report_id
            and gap.status == GapStatus.OPEN
            and gap.severity in (GapSeverity.HARD_BLOCKER, GapSeverity.REVIEW_NEEDED)
        ):
            raise DomainError(
                "FINALIZATION_BLOCKED",
                f"Open {gap.severity.value} gap {gap.gap_id!r} blocks finalization",
            )
    rep_tasks = [t for t in state.tasks.values() if t.report_id == rep.report_id]
    if not rep_tasks:
        raise DomainError("FINALIZATION_BLOCKED", "Report has zero tasks; cannot finalize")
    for task in rep_tasks:
        if task.state not in (TaskState.VERIFIED, TaskState.CANCELLED):
            raise DomainError(
                "FINALIZATION_BLOCKED",
                f"Task {task.task_id!r} is in state {task.state.value}, not verified",
            )
    for dec in state.decisions.values():
        if dec.report_id == rep.report_id and dec.status in (
            DecisionStatus.PENDING,
            DecisionStatus.INVALIDATED,
            DecisionStatus.EXPIRED,
        ):
            raise DomainError(
                "FINALIZATION_BLOCKED",
                f"Decision {dec.decision_id!r} is {dec.status.value} and blocks finalization",
            )
