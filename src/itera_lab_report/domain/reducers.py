"""Pure deterministic event reducers reconstructing CanonicalState from EventEnvelopes."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from types import MappingProxyType

from itera_lab_report.domain.dag import (
    AttemptRecord,
    DependencyEdge,
    GapRecord,
    TaskNode,
    apply_invalidation_to_node,
)
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.events import EventEnvelope, EventKind
from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
from itera_lab_report.domain.scopes import (
    CapabilityGrant,
    CourseInstance,
    Report,
    Semester,
    Workspace,
)
from itera_lab_report.domain.state import (
    CanonicalState,
    DecisionRecord,
    EvidenceRecord,
    GateVerdictRecord,
    OperationIntent,
    ReleaseRecord,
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
)


def _as_str(payload: Mapping[str, JsonValue], key: str) -> str:
    val = payload.get(key)
    if not isinstance(val, str):
        raise DomainError("CORRUPT_EVENT", f"Event field {key!r} must be str, got {type(val)}")
    return val


def _as_opt_str(payload: Mapping[str, JsonValue], key: str) -> str | None:
    val = payload.get(key)
    if val is None:
        return None
    if not isinstance(val, str):
        raise DomainError("CORRUPT_EVENT", f"Event field {key!r} must be str|None")
    return val


def _as_int(payload: Mapping[str, JsonValue], key: str) -> int:
    val = payload.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        raise DomainError("CORRUPT_EVENT", f"Event field {key!r} must be int")
    return val


def _as_bool(payload: Mapping[str, JsonValue], key: str) -> bool:
    val = payload.get(key)
    if not isinstance(val, bool):
        raise DomainError("CORRUPT_EVENT", f"Event field {key!r} must be bool")
    return val


def _as_str_tuple(payload: Mapping[str, JsonValue], key: str) -> tuple[str, ...]:
    val = payload.get(key)
    if not isinstance(val, tuple):
        raise DomainError("CORRUPT_EVENT", f"Event field {key!r} must be tuple")
    out: list[str] = []
    for item in val:
        if not isinstance(item, str):
            raise DomainError("CORRUPT_EVENT", f"Element of {key!r} must be str")
        out.append(item)
    return tuple(out)


def _as_protected_ref(payload: Mapping[str, JsonValue], key: str) -> ProtectedRef:
    val = payload.get(key)
    if not isinstance(val, Mapping):
        raise DomainError("CORRUPT_EVENT", f"Event field {key!r} must be ProtectedRef mapping")
    return ProtectedRef(
        ref_id=_as_str(val, "ref_id"),
        domain=ProtectionDomain(_as_str(val, "domain")),
    )


def _sync_aggregate_stream_revision(state: CanonicalState, event: EventEnvelope) -> CanonicalState:
    """Keep aggregate root revision synchronized with its owning event stream revision."""
    if event.stream_id.startswith("report:"):
        rid = event.stream_id.removeprefix("report:")
        rep = state.reports.get(rid)
        if rep is not None and rep.revision != event.stream_revision:
            reports = dict(state.reports)
            reports[rid] = replace(rep, revision=event.stream_revision)
            return replace(state, reports=MappingProxyType(reports))
    elif event.stream_id.startswith("workspace:"):
        ws_id = event.stream_id.removeprefix("workspace:")
        ws = state.workspaces.get(ws_id)
        if ws is not None and ws.revision != event.stream_revision:
            workspaces = dict(state.workspaces)
            workspaces[ws_id] = replace(ws, revision=event.stream_revision)
            return replace(state, workspaces=MappingProxyType(workspaces))
    return state


def apply_event(state: CanonicalState, event: EventEnvelope) -> CanonicalState:
    """Apply one persisted EventEnvelope to CanonicalState purely and deterministically."""
    next_state = _apply_event_inner(state, event)
    return _sync_aggregate_stream_revision(next_state, event)


def _apply_event_inner(state: CanonicalState, event: EventEnvelope) -> CanonicalState:
    revs = dict(state.stream_revisions)
    revs[event.stream_id] = event.stream_revision
    p = event.payload
    commit_pos = max(state.last_commit_position, event.commit_position)

    match event.event_kind:
        case EventKind.WORKSPACE_CREATED:
            ws_id = _as_str(p, "workspace_id")
            workspaces = dict(state.workspaces)
            workspaces[ws_id] = Workspace(
                workspace_id=ws_id,
                owner_actor=_as_str(p, "owner_actor"),
                revision=event.stream_revision,
                active_profile_id=_as_str(p, "active_profile_id"),
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                workspaces=MappingProxyType(workspaces),
                last_commit_position=commit_pos,
            )

        case EventKind.SEMESTER_CREATED:
            sem_id = _as_str(p, "semester_id")
            semesters = dict(state.semesters)
            semesters[sem_id] = Semester(
                semester_id=sem_id,
                workspace_id=_as_str(p, "workspace_id"),
                label=_as_str(p, "label"),
                revision=event.stream_revision,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                semesters=MappingProxyType(semesters),
                last_commit_position=commit_pos,
            )

        case EventKind.COURSE_INSTANCE_CREATED:
            cid = _as_str(p, "course_instance_id")
            courses = dict(state.courses)
            courses[cid] = CourseInstance(
                course_instance_id=cid,
                semester_id=_as_str(p, "semester_id"),
                workspace_id=_as_str(p, "workspace_id"),
                course_key=_as_str(p, "course_key"),
                plugin_pin=_as_str(p, "plugin_pin"),
                academic_policy=AcademicPolicyStatus(_as_str(p, "academic_policy")),
                revision=event.stream_revision,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                courses=MappingProxyType(courses),
                last_commit_position=commit_pos,
            )

        case EventKind.REPORT_CREATED:
            rid = _as_str(p, "report_id")
            reports = dict(state.reports)
            reports[rid] = Report(
                report_id=rid,
                course_instance_id=_as_str(p, "course_instance_id"),
                semester_id=_as_str(p, "semester_id"),
                workspace_id=_as_str(p, "workspace_id"),
                module_id=_as_str(p, "module_id"),
                state=ReportState.DRAFT,
                template_version=_as_str(p, "template_version"),
                policy_status=AcademicPolicyStatus(_as_str(p, "policy_status")),
                revision=event.stream_revision,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                reports=MappingProxyType(reports),
                last_commit_position=commit_pos,
            )

        case EventKind.GRANT_ISSUED:
            grant = CapabilityGrant(
                grant_id=_as_str(p, "grant_id"),
                actor_ref=_as_str(p, "target_actor_ref"),
                role=ActorRole(_as_str(p, "role")),
                scope_ref=_as_str(p, "scope_ref"),
                operations=frozenset(CapabilityOperation(op) for op in _as_str_tuple(p, "ops")),
                max_risk=RiskTier(_as_str(p, "max_risk")),
                expires_at_utc=_as_str(p, "expires_at_utc"),
                revoked=False,
                approval_ref=_as_opt_str(p, "approval_ref"),
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                grants=(*state.grants, grant),
                last_commit_position=commit_pos,
            )

        case EventKind.GRANT_REVOKED:
            gid = _as_str(p, "grant_id")
            updated_grants = tuple(
                replace(g, revoked=True) if g.grant_id == gid else g for g in state.grants
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                grants=updated_grants,
                last_commit_position=commit_pos,
            )

        case EventKind.TASK_ADDED:
            tid = _as_str(p, "task_id")
            tasks = dict(state.tasks)
            dims = frozenset(InvalidationDimension(d) for d in _as_str_tuple(p, "dimensions"))
            tasks[tid] = TaskNode(
                task_id=tid,
                report_id=_as_str(p, "report_id"),
                kind=_as_str(p, "kind"),
                state=TaskState.PENDING,
                risk=RiskTier(_as_str(p, "risk")),
                affected_by_dimensions=dims,
                input_fingerprint=_as_str(p, "input_fingerprint"),
                revision=1,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                tasks=MappingProxyType(tasks),
                last_commit_position=commit_pos,
            )

        case EventKind.DEPENDENCY_ADDED:
            dims = frozenset(InvalidationDimension(d) for d in _as_str_tuple(p, "dimensions"))
            edge = DependencyEdge(
                predecessor_id=_as_str(p, "predecessor_id"),
                dependent_id=_as_str(p, "dependent_id"),
                required=_as_bool(p, "required"),
                propagates_dimensions=dims,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                edges=(*state.edges, edge),
                last_commit_position=commit_pos,
            )

        case EventKind.TASK_READY_MARKED:
            tasks = dict(state.tasks)
            for tid in _as_str_tuple(p, "task_ids"):
                node = tasks[tid]
                tasks[tid] = replace(node, state=TaskState.READY, revision=node.revision + 1)
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                tasks=MappingProxyType(tasks),
                last_commit_position=commit_pos,
            )

        case EventKind.GAP_RECORDED:
            gid = _as_str(p, "gap_id")
            gaps = dict(state.gaps)
            impacted = _as_str_tuple(p, "impacted_task_ids")
            sev = GapSeverity(_as_str(p, "severity"))
            gaps[gid] = GapRecord(
                gap_id=gid,
                report_id=_as_str(p, "report_id"),
                severity=sev,
                reason=_as_str(p, "reason"),
                impacted_task_ids=impacted,
                status=GapStatus.OPEN,
                waivable=_as_bool(p, "waivable"),
            )
            tasks = dict(state.tasks)
            if sev == GapSeverity.HARD_BLOCKER:
                for tid in impacted:
                    if tid in tasks:
                        node = tasks[tid]
                        new_blockers = tuple(sorted({*node.blocking_gap_ids, gid}))
                        new_state = (
                            TaskState.BLOCKED
                            if node.state in (TaskState.PENDING, TaskState.READY)
                            else node.state
                        )
                        tasks[tid] = replace(
                            node,
                            blocking_gap_ids=new_blockers,
                            state=new_state,
                            revision=node.revision + 1,
                        )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                gaps=MappingProxyType(gaps),
                tasks=MappingProxyType(tasks),
                last_commit_position=commit_pos,
            )

        case EventKind.GAP_RESOLVED:
            gid = _as_str(p, "gap_id")
            gaps = dict(state.gaps)
            old_gap = gaps[gid]
            gaps[gid] = replace(old_gap, status=GapStatus.RESOLVED)
            tasks = dict(state.tasks)
            for tid in old_gap.impacted_task_ids:
                if tid in tasks:
                    node = tasks[tid]
                    rem = tuple(b for b in node.blocking_gap_ids if b != gid)
                    new_state = (
                        TaskState.PENDING
                        if node.state == TaskState.BLOCKED and not rem
                        else node.state
                    )
                    tasks[tid] = replace(
                        node,
                        blocking_gap_ids=rem,
                        state=new_state,
                        revision=node.revision + 1,
                    )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                gaps=MappingProxyType(gaps),
                tasks=MappingProxyType(tasks),
                last_commit_position=commit_pos,
            )

        case EventKind.DECISION_OPENED:
            did = _as_str(p, "decision_id")
            decisions = dict(state.decisions)
            raw_revs = p.get("base_revisions")
            if not isinstance(raw_revs, Mapping):
                raise DomainError("CORRUPT_EVENT", "base_revisions must be mapping")
            base_revs: dict[str, int] = {}
            for rk, rv in raw_revs.items():
                if isinstance(rv, bool) or not isinstance(rv, int):
                    raise DomainError("CORRUPT_EVENT", "base_revisions values must be int")
                base_revs[str(rk)] = rv
            decisions[did] = DecisionRecord(
                decision_id=did,
                report_id=_as_str(p, "report_id"),
                prompt=_as_str(p, "prompt"),
                options=_as_str_tuple(p, "options"),
                impacted_task_ids=_as_str_tuple(p, "impacted_task_ids"),
                base_revisions=MappingProxyType(base_revs),
                required_risk=RiskTier(_as_str(p, "required_risk")),
                expires_at_utc=_as_str(p, "expires_at_utc"),
                status=DecisionStatus.PENDING,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                decisions=MappingProxyType(decisions),
                last_commit_position=commit_pos,
            )

        case EventKind.DECISION_RESOLVED:
            did = _as_str(p, "decision_id")
            decisions = dict(state.decisions)
            decisions[did] = replace(
                decisions[did],
                status=DecisionStatus.RESOLVED,
                selected_option=_as_str(p, "selected_option"),
                resolved_by=event.actor_ref,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                decisions=MappingProxyType(decisions),
                last_commit_position=commit_pos,
            )

        case EventKind.NODES_INVALIDATED:
            stale_ids = _as_str_tuple(p, "stale_task_ids")
            inv_attempts = set(_as_str_tuple(p, "invalidated_attempt_ids"))
            new_fp = _as_str(p, "new_fingerprint")
            tasks = dict(state.tasks)
            for tid in stale_ids:
                tasks[tid] = apply_invalidation_to_node(tasks[tid], new_fp)
            attempts = dict(state.attempts)
            for aid in inv_attempts:
                attempts[aid] = replace(
                    attempts[aid],
                    state=AttemptState.INVALIDATED,
                    invalidated_reason=_as_str(p, "dimension"),
                )
            stale_set = set(stale_ids)
            decisions = dict(state.decisions)
            for did, dec in decisions.items():
                if any(tid in stale_set for tid in dec.impacted_task_ids):
                    decisions[did] = replace(dec, status=DecisionStatus.INVALIDATED)
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                tasks=MappingProxyType(tasks),
                attempts=MappingProxyType(attempts),
                decisions=MappingProxyType(decisions),
                last_commit_position=commit_pos,
            )

        case EventKind.OPERATION_INTENT_CREATED:
            oid = _as_str(p, "operation_id")
            ops = dict(state.operations)
            spec_raw = p.get("spec_ref")
            spec_ref = _as_protected_ref(p, "spec_ref") if isinstance(spec_raw, Mapping) else None
            ops[oid] = OperationIntent(
                operation_id=oid,
                report_id=_as_str(p, "report_id"),
                task_id=_as_str(p, "task_id"),
                capability_name=_as_str(p, "capability_name"),
                spec_ref=spec_ref,
                input_fingerprint=_as_str(p, "input_fingerprint"),
                idempotent=_as_bool(p, "idempotent"),
                spec_sha256=_as_opt_str(p, "spec_sha256") or "",
                plugin_id=_as_opt_str(p, "plugin_id") or "",
                plugin_hash=_as_opt_str(p, "plugin_hash") or "",
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                operations=MappingProxyType(ops),
                last_commit_position=commit_pos,
            )

        case EventKind.ATTEMPT_CLAIMED:
            aid = _as_str(p, "attempt_id")
            oid = _as_str(p, "operation_id")
            tid = _as_str(p, "task_id")
            fence = _as_int(p, "fence_token")
            ops = dict(state.operations)
            ops[oid] = replace(ops[oid], next_fence_token=fence + 1)
            attempts = dict(state.attempts)
            attempts[aid] = AttemptRecord(
                attempt_id=aid,
                operation_id=oid,
                task_id=tid,
                fence_token=fence,
                input_fingerprint=_as_str(p, "input_fingerprint"),
                state=AttemptState.LEASED,
                actor_ref=_as_opt_str(p, "actor_ref") or "",
                worker_id=_as_opt_str(p, "worker_id") or "",
                lease_expires_at_utc=_as_opt_str(p, "lease_expires_at_utc") or "",
                spec_sha256=_as_opt_str(p, "spec_sha256") or "",
            )
            tasks = dict(state.tasks)
            node = tasks[tid]
            tasks[tid] = replace(
                node,
                state=TaskState.LEASED,
                active_attempt_id=aid,
                revision=node.revision + 1,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                operations=MappingProxyType(ops),
                attempts=MappingProxyType(attempts),
                tasks=MappingProxyType(tasks),
                last_commit_position=commit_pos,
            )

        case EventKind.ATTEMPT_HEARTBEAT:
            aid = _as_str(p, "attempt_id")
            attempts = dict(state.attempts)
            if aid in attempts:
                attempts[aid] = replace(
                    attempts[aid],
                    lease_expires_at_utc=_as_str(p, "lease_expires_at_utc"),
                )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                attempts=MappingProxyType(attempts),
                last_commit_position=commit_pos,
            )

        case EventKind.ATTEMPT_OUTCOME_RECORDED:
            aid = _as_str(p, "attempt_id")
            oid = _as_str(p, "operation_id")
            tid = _as_str(p, "task_id")
            att_state = AttemptState(_as_str(p, "attempt_state"))
            task_state = TaskState(_as_str(p, "task_state"))
            attempts = dict(state.attempts)
            attempts[aid] = replace(
                attempts[aid],
                state=att_state,
                artifact_ref_ids=_as_str_tuple(p, "artifact_ref_ids")
                if isinstance(p.get("artifact_ref_ids"), tuple)
                else attempts[aid].artifact_ref_ids,
            )
            tasks = dict(state.tasks)
            node = tasks[tid]
            active_id = None if task_state in (TaskState.VERIFIED, TaskState.FAILED) else aid
            tasks[tid] = replace(
                node,
                state=task_state,
                active_attempt_id=active_id,
                revision=node.revision + 1,
            )
            ops = dict(state.operations)
            if att_state == AttemptState.ACCEPTED:
                ops[oid] = replace(ops[oid], completed_attempt_id=aid, completed=True)
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                operations=MappingProxyType(ops),
                attempts=MappingProxyType(attempts),
                tasks=MappingProxyType(tasks),
                last_commit_position=commit_pos,
            )

        case EventKind.ATTEMPT_RECONCILED:
            aid = _as_str(p, "attempt_id")
            oid = _as_str(p, "operation_id")
            tid = _as_str(p, "task_id")
            att_state = AttemptState(_as_str(p, "attempt_state"))
            task_state = TaskState(_as_str(p, "task_state"))
            attempts = dict(state.attempts)
            attempts[aid] = replace(
                attempts[aid],
                state=att_state,
                artifact_ref_ids=_as_str_tuple(p, "artifact_ref_ids")
                if isinstance(p.get("artifact_ref_ids"), tuple)
                else attempts[aid].artifact_ref_ids,
            )
            tasks = dict(state.tasks)
            node = tasks[tid]
            tasks[tid] = replace(
                node,
                state=task_state,
                active_attempt_id=None,
                revision=node.revision + 1,
            )
            ops = dict(state.operations)
            if att_state == AttemptState.ACCEPTED:
                ops[oid] = replace(ops[oid], completed_attempt_id=aid, completed=True)
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                operations=MappingProxyType(ops),
                attempts=MappingProxyType(attempts),
                tasks=MappingProxyType(tasks),
                last_commit_position=commit_pos,
            )

        case EventKind.EVIDENCE_ATTACHED:
            eid = _as_str(p, "evidence_id")
            evidences = dict(state.evidences)
            evidences[eid] = EvidenceRecord(
                evidence_id=eid,
                report_id=_as_str(p, "report_id"),
                task_id=_as_str(p, "task_id"),
                evidence_kind=_as_str(p, "evidence_kind"),
                capture_origin=_as_str(p, "capture_origin"),
                protected_ref=_as_protected_ref(p, "protected_ref"),
                verified=_as_bool(p, "verified"),
                lineage_parent_id=_as_opt_str(p, "lineage_parent_id"),
                verifier_type=_as_opt_str(p, "verifier_type") or "manual_attestation",
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                evidences=MappingProxyType(evidences),
                last_commit_position=commit_pos,
            )

        case EventKind.REPORT_TRANSITIONED:
            rid = _as_str(p, "report_id")
            reports = dict(state.reports)
            old_rep = reports[rid]
            reports[rid] = replace(
                old_rep,
                state=ReportState(_as_str(p, "new_state")),
                revision=event.stream_revision,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                reports=MappingProxyType(reports),
                last_commit_position=commit_pos,
            )

        case EventKind.REPORT_FINALIZED:
            rid = _as_str(p, "report_id")
            rel_id = _as_str(p, "release_id")
            manifest_ref = _as_protected_ref(p, "manifest_ref")
            package_ref = _as_protected_ref(p, "package_ref")
            reports = dict(state.reports)
            old_rep = reports[rid]
            reports[rid] = replace(
                old_rep,
                state=ReportState.ACCEPTED_FINALIZED,
                revision=event.stream_revision,
                finalized_manifest_ref=manifest_ref.ref_id,
            )
            releases = dict(state.releases)
            releases[rel_id] = ReleaseRecord(
                release_id=rel_id,
                report_id=rid,
                accepted_revision=event.stream_revision,
                manifest_ref=manifest_ref,
                package_ref=package_ref,
                finalized_at_utc=event.occurred_at_utc,
                reproducibility_intact=True,
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                reports=MappingProxyType(reports),
                releases=MappingProxyType(releases),
                last_commit_position=commit_pos,
            )

        case EventKind.GATE_VERDICT_RECORDED:
            vid = _as_str(p, "verdict_id")
            verdicts = dict(state.gate_verdicts)
            verdicts[vid] = GateVerdictRecord(
                verdict_id=vid,
                report_id=_as_str(p, "report_id"),
                gate=_as_str(p, "gate"),
                target_id=_as_str(p, "target_id"),
                target_revision=_as_int(p, "target_revision"),
                method=_as_str(p, "method"),
                verifier_identity=_as_str(p, "verifier_identity"),
                verifier_type=_as_str(p, "verifier_type"),
                artifact_digest=_as_opt_str(p, "artifact_digest") or "",
                result=_as_str(p, "result"),
                diagnostics=_as_str_tuple(p, "diagnostics")
                if isinstance(p.get("diagnostics"), tuple)
                else (),
            )
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                gate_verdicts=MappingProxyType(verdicts),
                last_commit_position=commit_pos,
            )

        case EventKind.PROTECTED_PAYLOAD_ERASED:
            ref_id = _as_str(p, "ref_id")
            new_erased = state.erased_ref_ids | {ref_id}
            releases = dict(state.releases)
            for rel_id, rel in releases.items():
                if rel.manifest_ref.ref_id == ref_id or rel.package_ref.ref_id == ref_id:
                    releases[rel_id] = replace(rel, reproducibility_intact=False)
            evidences = dict(state.evidences)
            for eid, ev in evidences.items():
                if ev.protected_ref.ref_id == ref_id:
                    evidences[eid] = replace(ev, verified=False)
            return replace(
                state,
                stream_revisions=MappingProxyType(revs),
                erased_ref_ids=new_erased,
                releases=MappingProxyType(releases),
                evidences=MappingProxyType(evidences),
                last_commit_position=commit_pos,
            )


def replay_events(events: Iterable[EventEnvelope]) -> CanonicalState:
    """Reconstruct complete CanonicalState solely by replaying ordered events."""
    state = CanonicalState()
    for event in events:
        state = apply_event(state, event)
    return state
