"""Pure deterministic command decision functions enforcing domain invariants."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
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
from itera_lab_report.domain.scopes import (
    CapabilityGrant,
    Report,
    authorize_operation,
    risk_level,
    scope_matches,
)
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


def _artifact_refs(payload: Mapping[str, JsonValue]) -> tuple[dict[str, JsonValue], ...]:
    """Parse optional bound artifact ProtectedRefs from an outcome payload."""
    raw = payload.get("artifact_refs")
    if raw is None:
        return ()
    if not isinstance(raw, tuple):
        raise DomainError("VALIDATION_ERROR", "artifact_refs must be an array of ProtectedRefs")
    out: list[dict[str, JsonValue]] = []
    for item in raw:
        if not isinstance(item, Mapping):
            raise DomainError("VALIDATION_ERROR", "artifact_refs entries must be ProtectedRefs")
        ref = ProtectedRef(
            ref_id=_req_str(item, "ref_id"),
            domain=ProtectionDomain(_req_str(item, "domain")),
        )
        out.append({"ref_id": ref.ref_id, "domain": ref.domain.value})
    return tuple(out)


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
            if (
                owner_actor == cmd.actor_ref
                and cmd.actor_role is not None
                and cmd.actor_role
                not in (
                    ActorRole.HUMAN_OPERATOR,
                    ActorRole.SYSTEM_AUTHORITY,
                )
            ):
                # Self-bootstrap ownership is a human/system authority act only;
                # worker/agent credentials can never mint themselves a workspace.
                raise DomainError(
                    "UNAUTHORIZED",
                    f"Actor role {cmd.actor_role.value!r} cannot bootstrap workspace ownership",
                )
            if owner_actor != cmd.actor_ref:
                authorize_operation(
                    state.grants,
                    actor_ref=cmd.actor_ref,
                    actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
            issuer = authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                actor_role_override=cmd.actor_role,
                scope_ref=target_scope,
                operation=CapabilityOperation.WORKSPACE_ADMIN,
                risk=RiskTier.HIGH,
                now_utc=occurred_at_utc,
            )
            # Delegation can never widen the issuer's own authority.
            if not scope_matches(f"ws/{ws_id}", target_scope):
                raise DomainError(
                    "UNAUTHORIZED",
                    f"Target scope {target_scope!r} is outside workspace {ws_id!r}",
                )
            if not scope_matches(issuer.scope_ref, target_scope):
                raise DomainError(
                    "UNAUTHORIZED",
                    "Issued grant scope exceeds issuer grant scope",
                )
            grant_id = validate_opaque_id(_req_str(p, "grant_id"), field_name="grant_id")
            if any(g.grant_id == grant_id for g in state.grants):
                raise DomainError("ALREADY_EXISTS", f"Grant {grant_id!r} already exists")
            exp = _req_str(p, "expires_at_utc")
            if parse_utc_timestamp(exp) > parse_utc_timestamp(issuer.expires_at_utc):
                raise DomainError("UNAUTHORIZED", "Issued grant expiry exceeds issuer grant expiry")
            ops = [CapabilityOperation(op).value for op in _req_str_tuple(p, "ops")]
            if not {CapabilityOperation(op) for op in ops} <= issuer.operations:
                raise DomainError(
                    "UNAUTHORIZED", "Issued grant operations exceed issuer grant operations"
                )
            issued_risk = RiskTier(_req_str(p, "max_risk"))
            if risk_level(issued_risk) > risk_level(issuer.max_risk):
                raise DomainError(
                    "UNAUTHORIZED", "Issued grant max_risk exceeds issuer grant max_risk"
                )
            issued_role = ActorRole(_req_str(p, "role"))
            role_privilege = {
                ActorRole.SYSTEM_AUTHORITY: 5,
                ActorRole.HUMAN_OPERATOR: 4,
                ActorRole.VERIFIER_ACTOR: 3,
                ActorRole.WORKER_NODE: 2,
                ActorRole.EMBEDDED_AGENT: 1,
                ActorRole.EXTERNAL_AGENT: 0,
            }
            if role_privilege[issued_role] > role_privilege[issuer.role]:
                raise DomainError("UNAUTHORIZED", "Issued grant role exceeds issuer grant role")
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
                actor_role_override=cmd.actor_role,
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
            if spec_ref is not None:
                # New executable operations are plugin-pinned at issuance (B40/G0);
                # unbound legacy intents must be reissued, never silently claimed.
                if not (_opt_str(p, "plugin_id") or ""):
                    raise DomainError(
                        "VALIDATION_ERROR",
                        "Spec-bearing operation intent requires plugin_id pin",
                    )
                if not _is_sha256_hex(_opt_str(p, "plugin_hash") or ""):
                    raise DomainError(
                        "VALIDATION_ERROR",
                        "Spec-bearing operation intent requires 64-hex plugin_hash pin",
                    )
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
                    "spec_sha256": _opt_str(p, "spec_sha256") or "",
                    "plugin_id": _opt_str(p, "plugin_id") or "",
                    "plugin_hash": _opt_str(p, "plugin_hash") or "",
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
                actor_role_override=cmd.actor_role,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.TASK_EXECUTE,
                risk=node.risk,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            if op.input_fingerprint != node.input_fingerprint:
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Operation {oid!r} intent fingerprint {op.input_fingerprint!r} is "
                    f"superseded by current task fingerprint {node.input_fingerprint!r}",
                )
            if op.spec_ref is not None and not op.plugin_id:
                raise DomainError(
                    "POLICY_BLOCKER",
                    "Legacy operation intent has no plugin pin; reissue pinned before claiming",
                )
            claim_plugin = _opt_str(p, "plugin_id") or ""
            if claim_plugin and op.plugin_id and claim_plugin != op.plugin_id:
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Claimed plugin {claim_plugin!r} != pinned plugin {op.plugin_id!r}",
                )
            claim_hash = _opt_str(p, "plugin_hash") or ""
            if claim_hash and op.plugin_hash and claim_hash != op.plugin_hash:
                raise DomainError(
                    "REVISION_CONFLICT",
                    "Claimed plugin_hash does not match the pinned plugin_hash",
                )
            aid = validate_opaque_id(_req_str(p, "attempt_id"), field_name="attempt_id")
            if aid in state.attempts:
                raise DomainError("ALREADY_EXISTS", f"Attempt {aid!r} already exists")
            fence = op.next_fence_token
            ttl_seconds = p.get("lease_ttl_seconds")
            lease_expires = ""
            if (
                isinstance(ttl_seconds, int)
                and not isinstance(ttl_seconds, bool)
                and ttl_seconds > 0
            ):
                lease_expires = (
                    parse_utc_timestamp(occurred_at_utc) + timedelta(seconds=ttl_seconds)
                ).isoformat()
            emit(
                f"operation:{oid}",
                EventKind.ATTEMPT_CLAIMED,
                {
                    "attempt_id": aid,
                    "operation_id": oid,
                    "task_id": op.task_id,
                    "fence_token": fence,
                    "input_fingerprint": node.input_fingerprint,
                    "actor_ref": cmd.actor_ref,
                    "worker_id": _opt_str(p, "worker_id") or "",
                    "lease_expires_at_utc": lease_expires,
                    "spec_sha256": op.spec_sha256,
                },
            )
            result_data = {"attempt_id": aid, "fence_token": fence}

        case CommandKind.HEARTBEAT_ATTEMPT:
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
                actor_role_override=cmd.actor_role,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.TASK_EXECUTE,
                risk=node.risk,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            if att.state != AttemptState.LEASED:
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Attempt {aid!r} lease is no longer active (state={att.state.value})",
                )
            if att.actor_ref != cmd.actor_ref:
                raise DomainError(
                    "UNAUTHORIZED",
                    f"Attempt {aid!r} is leased to {att.actor_ref!r}, not {cmd.actor_ref!r}",
                )
            fence_hb = _req_int(p, "fence_token")
            if fence_hb != att.fence_token:
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Stale fence for attempt {aid!r}",
                )
            now_dt = parse_utc_timestamp(occurred_at_utc)
            if att.lease_expires_at_utc and now_dt >= parse_utc_timestamp(att.lease_expires_at_utc):
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Lease for attempt {aid!r} expired at {att.lease_expires_at_utc}",
                )
            ttl_hb = p.get("lease_ttl_seconds")
            ttl_seconds_hb = (
                ttl_hb
                if isinstance(ttl_hb, int) and not isinstance(ttl_hb, bool) and ttl_hb > 0
                else 30
            )
            new_expiry = (now_dt + timedelta(seconds=ttl_seconds_hb)).isoformat()
            emit(
                f"operation:{op.operation_id}",
                EventKind.ATTEMPT_HEARTBEAT,
                {
                    "attempt_id": aid,
                    "operation_id": op.operation_id,
                    "lease_expires_at_utc": new_expiry,
                },
            )
            result_data = {
                "attempt_id": aid,
                "lease_expires_at_utc": new_expiry,
            }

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
                actor_role_override=cmd.actor_role,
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
            submitted_plugin = _opt_str(p, "plugin_id") or ""
            if submitted_plugin and op.plugin_id and submitted_plugin != op.plugin_id:
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Submitted plugin {submitted_plugin!r} != pinned plugin {op.plugin_id!r}",
                )
            submitted_hash = _opt_str(p, "plugin_hash") or ""
            if submitted_hash and op.plugin_hash and submitted_hash != op.plugin_hash:
                raise DomainError(
                    "REVISION_CONFLICT",
                    "Submitted plugin_hash does not match the pinned plugin_hash",
                )
            if att.actor_ref != cmd.actor_ref:
                raise DomainError(
                    "UNAUTHORIZED",
                    f"Attempt {aid!r} is leased to {att.actor_ref!r}, not {cmd.actor_ref!r}",
                )
            if att.lease_expires_at_utc and parse_utc_timestamp(
                occurred_at_utc
            ) >= parse_utc_timestamp(att.lease_expires_at_utc):
                raise DomainError(
                    "REVISION_CONFLICT",
                    f"Lease for attempt {aid!r} expired at {att.lease_expires_at_utc}",
                )
            artifacts = _artifact_refs(p)
            for artifact in artifacts:
                if str(artifact["ref_id"]) in state.erased_ref_ids:
                    raise DomainError(
                        "VALIDATION_ERROR",
                        f"Artifact ref {artifact['ref_id']!r} has been erased",
                    )
            outcome = _req_str(p, "outcome")
            downgraded = False
            pin_eligible = op.spec_ref is None or bool(op.plugin_id)
            if outcome == "verified" and artifacts and pin_eligible:
                att_state = AttemptState.ACCEPTED
                task_state = TaskState.VERIFIED
            elif outcome == "verified":
                # A worker's word alone is never verification: without bound
                # artifact evidence (and a pinned plugin for spec-bearing ops)
                # the result is capped at candidate.
                att_state = AttemptState.RESULT_CANDIDATE
                task_state = TaskState.RESULT_CANDIDATE
                downgraded = True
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
                    "artifact_ref_ids": [str(a["ref_id"]) for a in artifacts],
                    "diagnostics": list(_req_str_tuple(p, "diagnostics"))
                    if isinstance(p.get("diagnostics"), tuple)
                    else [],
                },
            )
            result_data = {"attempt_id": aid, "task_state": task_state.value}
            if downgraded:
                result_data["evidence_downgrade"] = "verified_requires_bound_artifacts"

        case CommandKind.RECONCILE_ATTEMPT:
            aid = _req_str(p, "attempt_id")
            if aid not in state.attempts:
                raise DomainError("NOT_FOUND", f"Unknown attempt {aid!r}")
            att = state.attempts[aid]
            op = state.operations[att.operation_id]
            node = state.tasks[att.task_id]
            rep = state.reports[op.report_id]
            _require_stream_revision(cmd, f"operation:{op.operation_id}")
            if att.state not in (AttemptState.OUTCOME_UNKNOWN, AttemptState.RECONCILING) and not (
                # Lease-expiry sweep: a supervisor may declare a still-LEASED
                # attempt outcome-unknown (never verified) via reconciliation.
                att.state == AttemptState.LEASED and _opt_str(p, "resolution") == "unknown"
            ):
                raise DomainError(
                    "INVALID_TRANSITION",
                    f"Attempt {aid!r} is {att.state.value}, not reconcilable",
                )
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                actor_role_override=cmd.actor_role,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.DECISION_RESOLVE,
                risk=node.risk,
                now_utc=occurred_at_utc,
            )
            resolution = _req_str(p, "resolution")
            reconcile_artifacts = _artifact_refs(p)
            if resolution == "verified":
                if node.input_fingerprint != att.input_fingerprint:
                    raise DomainError(
                        "REVISION_CONFLICT",
                        "Cannot accept stale reconciled attempt after input fingerprint change",
                    )
                for artifact in reconcile_artifacts:
                    if str(artifact["ref_id"]) in state.erased_ref_ids:
                        raise DomainError(
                            "VALIDATION_ERROR",
                            f"Artifact ref {artifact['ref_id']!r} has been erased",
                        )
                # Task-level verified evidence is not attempt evidence: only
                # artifacts presented for this exact attempt (recorded on the
                # reconciliation event) can verify it.
                if reconcile_artifacts:
                    att_state = AttemptState.ACCEPTED
                    task_state = TaskState.VERIFIED
                else:
                    att_state = AttemptState.RESULT_CANDIDATE
                    task_state = TaskState.RESULT_CANDIDATE
            elif resolution == "unknown":
                att_state = AttemptState.OUTCOME_UNKNOWN
                task_state = TaskState.OUTCOME_UNKNOWN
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
                    "artifact_ref_ids": [str(a["ref_id"]) for a in reconcile_artifacts],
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
            attach_grant = authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                actor_role_override=cmd.actor_role,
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
                    # Caller-supplied verified is a claim, not a fact: it is
                    # honored only for an authority verifier role *and* a
                    # deterministic or independent-human-review verifier_type.
                    # Manual attestation (or a missing type) never verifies.
                    # CRIT-05: deterministic verification is reserved to
                    # verifier/system roles; humans attest via review type.
                    "verified": _req_bool(p, "verified")
                    and (
                        (
                            (_opt_str(p, "verifier_type") or "manual_attestation")
                            == "deterministic"
                            and attach_grant.role
                            in (ActorRole.SYSTEM_AUTHORITY, ActorRole.VERIFIER_ACTOR)
                        )
                        or (
                            (_opt_str(p, "verifier_type") or "manual_attestation")
                            == "independent_human_review"
                            and attach_grant.role
                            in (
                                ActorRole.HUMAN_OPERATOR,
                                ActorRole.SYSTEM_AUTHORITY,
                                ActorRole.VERIFIER_ACTOR,
                            )
                        )
                    ),
                    "verifier_type": _opt_str(p, "verifier_type") or "manual_attestation",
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
                actor_role_override=cmd.actor_role,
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

        case CommandKind.RECORD_GATE_VERDICT:
            rid = _req_str(p, "report_id")
            if rid not in state.reports:
                raise DomainError("NOT_FOUND", f"Unknown report {rid!r}")
            rep = state.reports[rid]
            _require_stream_revision(cmd, f"gate:{rid}")
            grant = authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                actor_role_override=cmd.actor_role,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.GATE_VERDICT_RECORD,
                risk=RiskTier.HIGH,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            if grant.role not in (
                ActorRole.HUMAN_OPERATOR,
                ActorRole.SYSTEM_AUTHORITY,
                ActorRole.VERIFIER_ACTOR,
            ):
                raise DomainError(
                    "UNAUTHORIZED",
                    "Only authority verifier roles may record gate verdicts",
                )
            gate = _req_str(p, "gate")
            if gate not in ("G0", "G1", "G2", "G3", "G4", "G5", "G6"):
                raise DomainError("VALIDATION_ERROR", f"Unsupported gate kind {gate!r}")
            result = _req_str(p, "result")
            if result not in ("pass", "fail", "blocked", "not_applicable"):
                raise DomainError("VALIDATION_ERROR", f"Unsupported verdict result {result!r}")
            if result == "not_applicable" and gate != "G6":
                raise DomainError(
                    "VALIDATION_ERROR",
                    "not_applicable verdicts are only permitted for G6 release qualification",
                )
            verifier_type = _opt_str(p, "verifier_type") or "manual_attestation"
            if verifier_type not in (
                "deterministic",
                "independent_human_review",
                "manual_attestation",
            ):
                raise DomainError(
                    "VALIDATION_ERROR", f"Unsupported verifier_type {verifier_type!r}"
                )
            # CRIT-01: a deterministic PASS is an authority evaluation claim.
            # Raw-command callers may mint it only with a verifier/system
            # grant role; the in-process authority issuance path asserts
            # SYSTEM_AUTHORITY via the service layer after actually running
            # the evaluator. Human operators recording by hand can only
            # attest (manual / independent human review).
            if (
                result == "pass"
                and verifier_type == "deterministic"
                and grant.role
                not in (
                    ActorRole.VERIFIER_ACTOR,
                    ActorRole.SYSTEM_AUTHORITY,
                )
                and cmd.actor_role != ActorRole.SYSTEM_AUTHORITY
            ):
                raise DomainError(
                    "UNAUTHORIZED",
                    "Deterministic PASS verdicts require a verifier/system "
                    "role or the authority issuance path",
                )
            artifact_digest = _opt_str(p, "artifact_digest") or ""
            if result == "pass" and not _is_sha256_hex(artifact_digest):
                raise DomainError(
                    "VALIDATION_ERROR",
                    "A PASS verdict must bind a 64-hex artifact_digest",
                )
            verdict_id = validate_opaque_id(_req_str(p, "verdict_id"), field_name="verdict_id")
            if verdict_id in state.gate_verdicts:
                raise DomainError("ALREADY_EXISTS", f"Gate verdict {verdict_id!r} already exists")
            target_revision = _req_int(p, "target_revision")
            if target_revision < 0:
                raise DomainError("VALIDATION_ERROR", "target_revision must be >= 0")
            emit(
                f"gate:{rid}",
                EventKind.GATE_VERDICT_RECORDED,
                {
                    "verdict_id": verdict_id,
                    "report_id": rid,
                    "gate": gate,
                    "target_id": _req_str(p, "target_id"),
                    "target_revision": target_revision,
                    "method": _req_str(p, "method"),
                    # Verifier identity is the authenticated actor, never payload-claimed.
                    "verifier_identity": cmd.actor_ref,
                    "verifier_type": verifier_type,
                    "artifact_digest": artifact_digest,
                    "result": result,
                    "diagnostics": list(_req_str_tuple(p, "diagnostics"))
                    if isinstance(p.get("diagnostics"), tuple)
                    else [],
                },
            )
            result_data = {"verdict_id": verdict_id, "gate": gate, "result": result}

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
                actor_role_override=cmd.actor_role,
                scope_ref=_report_scope(rep),
                operation=CapabilityOperation.REPORT_FINALIZE,
                risk=RiskTier.HIGH,
                now_utc=occurred_at_utc,
                academic_policy=rep.policy_status,
            )
            _verify_finalization_guards(state, rep)
            package_sha256 = _req_str(p, "package_sha256")
            if not _is_sha256_hex(package_sha256):
                raise DomainError(
                    "VALIDATION_ERROR",
                    "package_sha256 must be a 64-hex SHA-256 digest",
                )
            _require_finalization_verdicts(state, rep, package_sha256, cmd.actor_ref)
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
            referencing_workspaces: set[str] = set()
            for ev_rec in state.evidences.values():
                if ev_rec.protected_ref.ref_id == ref_id and ev_rec.report_id in state.reports:
                    referencing_workspaces.add(state.reports[ev_rec.report_id].workspace_id)
            for op_rec in state.operations.values():
                if op_rec.spec_ref is not None and op_rec.spec_ref.ref_id == ref_id:
                    referencing_workspaces.add(state.reports[op_rec.report_id].workspace_id)
            for rel_rec in state.releases.values():
                if ref_id in (rel_rec.manifest_ref.ref_id, rel_rec.package_ref.ref_id):
                    referencing_workspaces.add(state.reports[rel_rec.report_id].workspace_id)
            if not referencing_workspaces:
                raise DomainError(
                    "NOT_FOUND",
                    f"ProtectedRef {ref_id!r} is not referenced by any workspace resource",
                )
            if ws_id not in referencing_workspaces:
                raise DomainError(
                    "UNAUTHORIZED",
                    f"ProtectedRef {ref_id!r} does not belong to workspace {ws_id!r}",
                )
            authorize_operation(
                state.grants,
                actor_ref=cmd.actor_ref,
                actor_role_override=cmd.actor_role,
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
        if task.state == TaskState.VERIFIED and not _task_has_bound_evidence(state, task.task_id):
            # Legacy VERIFIED tasks recorded without bound artifact/verdict
            # evidence are historical assertions only; they cannot satisfy
            # current finalization (closure C2). Reverification is required.
            raise DomainError(
                "FINALIZATION_BLOCKED",
                f"Task {task.task_id!r} is VERIFIED without bound artifact/verdict evidence; "
                "reverification required before finalization",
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


def _is_sha256_hex(value: str) -> bool:
    return len(value) == 64 and all(c in "0123456789abcdef" for c in value.lower())


_ELIGIBLE_VERIFIER_TYPES = ("deterministic", "independent_human_review")


def _task_has_bound_evidence(state: CanonicalState, task_id: str) -> bool:
    """True when a VERIFIED task is backed by bound artifacts or verified evidence."""
    for att in state.attempts.values():
        if (
            att.task_id == task_id
            and att.state == AttemptState.ACCEPTED
            and att.artifact_ref_ids
            and not any(r in state.erased_ref_ids for r in att.artifact_ref_ids)
        ):
            return True
    return any(
        ev.task_id == task_id
        and ev.verified
        and ev.protected_ref.ref_id not in state.erased_ref_ids
        for ev in state.evidences.values()
    )


def _require_finalization_verdicts(
    state: CanonicalState,
    rep: Report,
    package_sha256: str,
    finalizer_actor: str,
    expected_revision: int | None = None,
) -> None:
    """Require durable G3+G4 PASS verdicts bound to this revision and package digest.

    Separation of duties (CRIT-01): neither verdict may have been recorded
    by the finalizing actor itself.
    """

    def _bound(gate: str, *, require_target: bool) -> bool:
        for v in state.gate_verdicts.values():
            if (
                v.report_id == rep.report_id
                and v.gate == gate
                and v.result == "pass"
                and v.verifier_type in _ELIGIBLE_VERIFIER_TYPES
                and v.verifier_identity != finalizer_actor
                and v.target_revision
                == (rep.revision if expected_revision is None else expected_revision)
                and v.artifact_digest == package_sha256
                and (v.target_id == rep.report_id if require_target else bool(v.target_id))
            ):
                return True
        return False

    if not _bound("G3", require_target=True):
        raise DomainError(
            "FINALIZATION_BLOCKED",
            "Missing durable G3 PASS verdict bound to this revision and package digest",
        )
    if not _bound("G4", require_target=False):
        raise DomainError(
            "FINALIZATION_BLOCKED",
            "Missing durable G4 PASS verdict bound to this revision and package digest",
        )


def authorize_dedup_replay(
    state: CanonicalState, command: CommandEnvelope, *, occurred_at_utc: str
) -> None:
    """Reauthorize a dedup-cache replay for the exact original action (closure C4).

    Mirrors the authorization scope/operation/risk of each command case
    without re-running state-mutating preconditions, so a legitimate retry
    stays idempotent while a surviving unrelated grant never authorizes the
    cached result. Raises DomainError on any mismatch (fail-closed).
    """
    p = command.payload
    actor = command.actor_ref
    role_override = command.actor_role

    def _rep(report_id: str) -> Report:
        rep = state.reports.get(report_id)
        if rep is None:
            raise DomainError("UNAUTHORIZED", f"Unknown report {report_id!r} for dedup replay")
        return rep

    def _task(task_id: str) -> object:
        node = state.tasks.get(task_id)
        if node is None:
            raise DomainError("UNAUTHORIZED", f"Unknown task {task_id!r} for dedup replay")
        return node

    def _auth(
        scope: str, operation: CapabilityOperation, risk: RiskTier, policy: object = None
    ) -> CapabilityGrant:
        return authorize_operation(
            state.grants,
            actor_ref=actor,
            actor_role_override=role_override,
            scope_ref=scope,
            operation=operation,
            risk=risk,
            now_utc=occurred_at_utc,
            academic_policy=policy,  # type: ignore[arg-type]
        )

    kind = command.command_kind
    if kind == CommandKind.CREATE_WORKSPACE:
        _auth(command.scope_ref, CapabilityOperation.WORKSPACE_ADMIN, RiskTier.MEDIUM)
    elif kind == CommandKind.CREATE_SEMESTER:
        _auth(
            f"ws/{_req_str(p, 'workspace_id')}", CapabilityOperation.WORKSPACE_ADMIN, RiskTier.LOW
        )
    elif kind == CommandKind.CREATE_COURSE_INSTANCE:
        sem_id = _req_str(p, "semester_id")
        sem = state.semesters.get(sem_id)
        if sem is None:
            raise DomainError("UNAUTHORIZED", "Unknown semester for dedup replay")
        _auth(
            f"ws/{sem.workspace_id}/sem/{sem_id}",
            CapabilityOperation.WORKSPACE_ADMIN,
            RiskTier.MEDIUM,
        )
    elif kind == CommandKind.CREATE_REPORT:
        course = state.courses.get(_req_str(p, "course_instance_id"))
        if course is None:
            raise DomainError("UNAUTHORIZED", "Unknown course for dedup replay")
        scope = (
            f"ws/{course.workspace_id}/sem/{course.semester_id}/course/{course.course_instance_id}"
        )
        _auth(scope, CapabilityOperation.REPORT_PLAN, RiskTier.LOW, course.academic_policy)
    elif kind == CommandKind.ISSUE_GRANT:
        issuer = _auth(_req_str(p, "scope_ref"), CapabilityOperation.WORKSPACE_ADMIN, RiskTier.HIGH)
        # Replay must re-prove the delegation subset against the issuer's
        # CURRENT grant (IMP-02): ops/risk/expiry/role may not have widened.
        issued_ops = {CapabilityOperation(op) for op in _req_str_tuple(p, "ops")}
        if not issued_ops <= issuer.operations:
            raise DomainError("UNAUTHORIZED", "Issued grant ops exceed issuer grant ops")
        if parse_utc_timestamp(_req_str(p, "expires_at_utc")) > parse_utc_timestamp(
            issuer.expires_at_utc
        ):
            raise DomainError("UNAUTHORIZED", "Issued grant expiry exceeds issuer expiry")
        if risk_level(RiskTier(_req_str(p, "max_risk"))) > risk_level(issuer.max_risk):
            raise DomainError("UNAUTHORIZED", "Issued grant risk exceeds issuer risk")
        _role_privilege = {
            ActorRole.SYSTEM_AUTHORITY: 5,
            ActorRole.HUMAN_OPERATOR: 4,
            ActorRole.VERIFIER_ACTOR: 3,
            ActorRole.WORKER_NODE: 2,
            ActorRole.EMBEDDED_AGENT: 1,
            ActorRole.EXTERNAL_AGENT: 0,
        }
        if _role_privilege[ActorRole(_req_str(p, "role"))] > _role_privilege[issuer.role]:
            raise DomainError("UNAUTHORIZED", "Issued grant role exceeds issuer role")
    elif kind == CommandKind.REVOKE_GRANT:
        gid = _req_str(p, "grant_id")
        grant = next((g for g in state.grants if g.grant_id == gid), None)
        scope = grant.scope_ref if grant is not None else command.scope_ref
        _auth(scope, CapabilityOperation.WORKSPACE_ADMIN, RiskTier.HIGH)
    elif kind == CommandKind.ADD_TASK:
        rep = _rep(_req_str(p, "report_id"))
        _auth(_report_scope(rep), CapabilityOperation.REPORT_PLAN, RiskTier(_req_str(p, "risk")))
    elif kind == CommandKind.ADD_DEPENDENCY:
        rep = _rep(_req_str(p, "report_id"))
        _auth(_report_scope(rep), CapabilityOperation.REPORT_PLAN, RiskTier.LOW)
    elif kind == CommandKind.REFRESH_TASK_READINESS or kind == CommandKind.RECORD_GAP:
        rep = _rep(_req_str(p, "report_id"))
        _auth(_report_scope(rep), CapabilityOperation.TASK_MUTATE, RiskTier.LOW)
    elif kind == CommandKind.RESOLVE_GAP:
        gap = state.gaps.get(_req_str(p, "gap_id"))
        if gap is None:
            raise DomainError("UNAUTHORIZED", "Unknown gap for dedup replay")
        rep = _rep(gap.report_id)
        _auth(_report_scope(rep), CapabilityOperation.DECISION_RESOLVE, RiskTier.MEDIUM)
    elif kind == CommandKind.OPEN_DECISION:
        rep = _rep(_req_str(p, "report_id"))
        _auth(_report_scope(rep), CapabilityOperation.REPORT_PLAN, RiskTier.LOW)
    elif kind == CommandKind.RESOLVE_DECISION:
        dec = state.decisions.get(_req_str(p, "decision_id"))
        if dec is None:
            raise DomainError("UNAUTHORIZED", "Unknown decision for dedup replay")
        rep = _rep(dec.report_id)
        _auth(_report_scope(rep), CapabilityOperation.DECISION_RESOLVE, dec.required_risk)
    elif kind == CommandKind.TRIGGER_INVALIDATION:
        rep = _rep(_req_str(p, "report_id"))
        _auth(_report_scope(rep), CapabilityOperation.TASK_MUTATE, RiskTier.MEDIUM)
    elif kind == CommandKind.ISSUE_OPERATION_INTENT:
        node = _task(_req_str(p, "task_id"))
        rep = _rep(node.report_id)  # type: ignore[attr-defined]
        _auth(_report_scope(rep), CapabilityOperation.TASK_EXECUTE, node.risk)  # type: ignore[attr-defined]
    elif kind == CommandKind.CLAIM_ATTEMPT:
        op = state.operations.get(_req_str(p, "operation_id"))
        if op is None:
            raise DomainError("UNAUTHORIZED", "Unknown operation for dedup replay")
        node = _task(op.task_id)
        rep = _rep(op.report_id)
        _auth(_report_scope(rep), CapabilityOperation.TASK_EXECUTE, node.risk)  # type: ignore[attr-defined]
    elif kind in (
        CommandKind.HEARTBEAT_ATTEMPT,
        CommandKind.SUBMIT_ATTEMPT_OUTCOME,
        CommandKind.RECONCILE_ATTEMPT,
    ):
        att = state.attempts.get(_req_str(p, "attempt_id"))
        if att is None:
            raise DomainError("UNAUTHORIZED", "Unknown attempt for dedup replay")
        node = _task(att.task_id)
        rep = _rep(state.operations[att.operation_id].report_id)
        operation = (
            CapabilityOperation.DECISION_RESOLVE
            if kind == CommandKind.RECONCILE_ATTEMPT
            else CapabilityOperation.TASK_EXECUTE
        )
        _auth(_report_scope(rep), operation, node.risk)  # type: ignore[attr-defined]
    elif kind == CommandKind.ATTACH_EVIDENCE:
        node = _task(_req_str(p, "task_id"))
        rep = _rep(_req_str(p, "report_id"))
        attach_grant = _auth(
            _report_scope(rep),
            CapabilityOperation.EVIDENCE_ATTACH,
            node.risk,  # type: ignore[attr-defined]
        )
        if _req_bool(p, "verified"):
            vtype = _opt_str(p, "verifier_type") or "manual_attestation"
            eligible = (
                vtype == "deterministic"
                and attach_grant.role in (ActorRole.SYSTEM_AUTHORITY, ActorRole.VERIFIER_ACTOR)
            ) or (
                vtype == "independent_human_review"
                and attach_grant.role
                in (
                    ActorRole.HUMAN_OPERATOR,
                    ActorRole.SYSTEM_AUTHORITY,
                    ActorRole.VERIFIER_ACTOR,
                )
            )
            if not eligible:
                raise DomainError(
                    "UNAUTHORIZED",
                    "Cached evidence attestation no longer meets verified eligibility",
                )
    elif kind == CommandKind.TRANSITION_REPORT:
        rep = _rep(_req_str(p, "report_id"))
        _auth(
            _report_scope(rep), CapabilityOperation.REPORT_PLAN, RiskTier.MEDIUM, rep.policy_status
        )
    elif kind == CommandKind.RECORD_GATE_VERDICT:
        rep = _rep(_req_str(p, "report_id"))
        grant = authorize_operation(
            state.grants,
            actor_ref=actor,
            actor_role_override=role_override,
            scope_ref=_report_scope(rep),
            operation=CapabilityOperation.GATE_VERDICT_RECORD,
            risk=RiskTier.HIGH,
            now_utc=occurred_at_utc,
            academic_policy=rep.policy_status,
        )
        if grant.role not in (
            ActorRole.HUMAN_OPERATOR,
            ActorRole.SYSTEM_AUTHORITY,
            ActorRole.VERIFIER_ACTOR,
        ):
            raise DomainError("UNAUTHORIZED", "Gate verdict replay lacks verifier role")
        # Replay must still meet deterministic-issuance eligibility (IMP-02).
        if (
            _req_str(p, "result") == "pass"
            and (_opt_str(p, "verifier_type") or "") == "deterministic"
            and grant.role
            not in (
                ActorRole.VERIFIER_ACTOR,
                ActorRole.SYSTEM_AUTHORITY,
            )
            and role_override != ActorRole.SYSTEM_AUTHORITY
        ):
            raise DomainError("UNAUTHORIZED", "Gate verdict replay lacks deterministic eligibility")
    elif kind == CommandKind.FINALIZE_REPORT:
        rep = _rep(_req_str(p, "report_id"))
        _auth(
            _report_scope(rep),
            CapabilityOperation.REPORT_FINALIZE,
            RiskTier.HIGH,
            rep.policy_status,
        )
        # Replay must still satisfy verdict binding + separation (IMP-02).
        _pkg_sha = _req_str(p, "package_sha256")
        if not _is_sha256_hex(_pkg_sha):
            raise DomainError("UNAUTHORIZED", "Finalize replay lacks valid package digest")
        # NEW-A: after a successful finalize the report revision advanced by
        # the finalization event; verdicts bind the pre-finalize revision.
        _expected_rev = (
            rep.revision - 1 if rep.state == ReportState.ACCEPTED_FINALIZED else rep.revision
        )
        _require_finalization_verdicts(state, rep, _pkg_sha, actor, _expected_rev)
    elif kind == CommandKind.ERASE_PROTECTED_PAYLOAD:
        _auth(
            f"ws/{_req_str(p, 'workspace_id')}",
            CapabilityOperation.PROTECTED_ERASE,
            RiskTier.CRITICAL,
        )
        _erase_ref = _req_str(p, "ref_id")
        _ref_ws: set[str] = set()
        for _ev in state.evidences.values():
            if _ev.protected_ref.ref_id == _erase_ref and _ev.report_id in state.reports:
                _ref_ws.add(state.reports[_ev.report_id].workspace_id)
        for _op in state.operations.values():
            if _op.spec_ref is not None and _op.spec_ref.ref_id == _erase_ref:
                _ref_ws.add(state.reports[_op.report_id].workspace_id)
        for _rel in state.releases.values():
            if _erase_ref in (_rel.manifest_ref.ref_id, _rel.package_ref.ref_id):
                _ref_ws.add(state.reports[_rel.report_id].workspace_id)
        if _req_str(p, "workspace_id") not in _ref_ws:
            raise DomainError(
                "UNAUTHORIZED", "Erasure replay workspace no longer references the ref"
            )
    else:  # pragma: no cover - exhaustive match guard
        raise DomainError("UNAUTHORIZED", f"No dedup replay authorization for {kind.value}")
