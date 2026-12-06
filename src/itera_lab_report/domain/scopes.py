"""Workspace hierarchy, actor capability grants, and fail-closed authorization policies."""

from __future__ import annotations

from dataclasses import dataclass

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import (
    ActorRef,
    CourseInstanceId,
    ReportId,
    ScopeRef,
    SemesterId,
    WorkspaceId,
    validate_opaque_id,
)
from itera_lab_report.domain.values import (
    AcademicPolicyStatus,
    ActorRole,
    CapabilityOperation,
    ReportState,
    RiskTier,
    parse_utc_timestamp,
)


@dataclass(frozen=True, slots=True)
class Workspace:
    """Top-level student or maintainer workspace."""

    workspace_id: WorkspaceId
    owner_actor: ActorRef
    revision: int
    active_profile_id: str

    def __post_init__(self) -> None:
        validate_opaque_id(self.workspace_id, field_name="workspace_id")
        validate_opaque_id(self.owner_actor, field_name="owner_actor")


@dataclass(frozen=True, slots=True)
class Semester:
    """Academic term scoped strictly inside one workspace."""

    semester_id: SemesterId
    workspace_id: WorkspaceId
    label: str
    revision: int


@dataclass(frozen=True, slots=True)
class CourseInstance:
    """Bound course instance scoped inside one semester."""

    course_instance_id: CourseInstanceId
    semester_id: SemesterId
    workspace_id: WorkspaceId
    course_key: str
    plugin_pin: str
    academic_policy: AcademicPolicyStatus
    revision: int


@dataclass(frozen=True, slots=True)
class Report:
    """Versioned lab report aggregate scoped inside one course instance."""

    report_id: ReportId
    course_instance_id: CourseInstanceId
    semester_id: SemesterId
    workspace_id: WorkspaceId
    module_id: str
    state: ReportState
    template_version: str
    policy_status: AcademicPolicyStatus
    revision: int
    superseded_by: ReportId | None = None
    finalized_manifest_ref: str | None = None


@dataclass(frozen=True, slots=True)
class CapabilityGrant:
    """Explicit actor capability grant bounded by scope, operations, risk, and expiry."""

    grant_id: str
    actor_ref: ActorRef
    role: ActorRole
    scope_ref: ScopeRef
    operations: frozenset[CapabilityOperation]
    max_risk: RiskTier
    expires_at_utc: str
    revoked: bool = False
    approval_ref: str | None = None


_RISK_ORDER: dict[RiskTier, int] = {
    RiskTier.LOW: 0,
    RiskTier.MEDIUM: 1,
    RiskTier.HIGH: 2,
    RiskTier.CRITICAL: 3,
}


def risk_level(risk: RiskTier) -> int:
    """Return the comparable ordinal level of a risk tier (higher is stricter)."""
    return _RISK_ORDER[risk]


def authorize_report_read(
    grants: tuple[CapabilityGrant, ...],
    *,
    actor_ref: ActorRef,
    report_scope: str,
    now_utc: str,
) -> CapabilityGrant:
    """Authorize a report-scoped read. Authentication alone never suffices."""
    now_dt = parse_utc_timestamp(now_utc)
    for grant in grants:
        if grant.revoked or grant.actor_ref != actor_ref:
            continue
        if not scope_matches(grant.scope_ref, report_scope):
            continue
        if CapabilityOperation.REPORT_READ not in grant.operations:
            continue
        if now_dt >= parse_utc_timestamp(grant.expires_at_utc):
            continue
        return grant
    raise DomainError(
        "UNAUTHORIZED",
        f"Actor {actor_ref!r} lacks active report_read grant on scope {report_scope!r}",
    )


def scope_matches(grant_scope: str, target_scope: str) -> bool:
    """Check hierarchical prefix scope ownership (exact or child path)."""
    if grant_scope == target_scope:
        return True
    return target_scope.startswith(f"{grant_scope}/")


def authorize_operation(
    grants: tuple[CapabilityGrant, ...],
    *,
    actor_ref: ActorRef,
    scope_ref: ScopeRef,
    operation: CapabilityOperation,
    risk: RiskTier,
    now_utc: str,
    academic_policy: AcademicPolicyStatus | None = None,
    actor_role_override: ActorRole | None = None,
) -> CapabilityGrant:
    """Enforce fail-closed authorization and policy-governed AI autonomy."""
    now_dt = parse_utc_timestamp(now_utc)
    if academic_policy is not None and academic_policy in (
        AcademicPolicyStatus.UNKNOWN,
        AcademicPolicyStatus.PROHIBITED,
    ):
        role = actor_role_override
        if role is None:
            # Deterministic, scope-aware resolution over *active* grants only:
            # an agent-role grant matching this scope/operation fails closed,
            # expired or foreign-scope grants never taint the decision.
            matching_roles: set[ActorRole] = set()
            for g in grants:
                if g.revoked or g.actor_ref != actor_ref:
                    continue
                if not scope_matches(g.scope_ref, scope_ref):
                    continue
                if operation not in g.operations:
                    continue
                if now_dt >= parse_utc_timestamp(g.expires_at_utc):
                    continue
                matching_roles.add(g.role)
            if matching_roles & {ActorRole.EXTERNAL_AGENT, ActorRole.EMBEDDED_AGENT}:
                role = ActorRole.EXTERNAL_AGENT
            elif matching_roles:
                precedence = (
                    ActorRole.SYSTEM_AUTHORITY,
                    ActorRole.HUMAN_OPERATOR,
                    ActorRole.VERIFIER_ACTOR,
                    ActorRole.WORKER_NODE,
                )
                role = next((r for r in precedence if r in matching_roles), None)
        if role in (ActorRole.EXTERNAL_AGENT, ActorRole.EMBEDDED_AGENT) and operation in (
            CapabilityOperation.REPORT_PLAN,
            CapabilityOperation.TASK_EXECUTE,
            CapabilityOperation.TASK_MUTATE,
            CapabilityOperation.EVIDENCE_ATTACH,
            CapabilityOperation.DECISION_RESOLVE,
            CapabilityOperation.REPORT_FINALIZE,
            CapabilityOperation.GATE_VERDICT_RECORD,
        ):
            raise DomainError(
                "POLICY_BLOCKER",
                f"Academic policy is {academic_policy.value}; AI execution/mutation blocked",
            )

    for grant in grants:
        if grant.revoked or grant.actor_ref != actor_ref:
            continue
        if not scope_matches(grant.scope_ref, scope_ref):
            continue
        if operation not in grant.operations:
            continue
        if _RISK_ORDER[risk] > _RISK_ORDER[grant.max_risk]:
            continue
        exp_dt = parse_utc_timestamp(grant.expires_at_utc)
        if now_dt >= exp_dt:
            continue
        return grant

    raise DomainError(
        "UNAUTHORIZED",
        f"Actor {actor_ref!r} lacks active grant for {operation.value} on scope {scope_ref!r} "
        f"at risk {risk.value}",
    )
