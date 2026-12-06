"""M1 unit tests for pure domain core, authorization, DAG, invalidation, and guards."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from itera_lab_report.domain import (
    CURRENT_COMMAND_SCHEMA_VERSION,
    AcademicPolicyStatus,
    ActorRole,
    CanonicalState,
    CapabilityOperation,
    CommandEnvelope,
    CommandKind,
    DecisionStatus,
    DomainError,
    EventEnvelope,
    InvalidationDimension,
    ProtectedRef,
    ProtectionDomain,
    ReportState,
    RiskTier,
    TaskState,
    canonical_json_bytes,
    decide,
    replay_events,
)


class _CounterGen:
    def __init__(self) -> None:
        self.idx = 0

    def next(self) -> str:
        self.idx += 1
        return f"id_{self.idx}"


def _cmd(
    gen: _CounterGen,
    kind: CommandKind,
    *,
    actor: str = "human_1",
    scope: str = "ws/ws1",
    revs: dict[str, int] | None = None,
    payload: dict[str, Any] | None = None,
) -> CommandEnvelope:
    return CommandEnvelope(
        schema_version=CURRENT_COMMAND_SCHEMA_VERSION,
        command_id=gen.next(),
        correlation_id="corr_1",
        actor_ref=actor,
        scope_ref=scope,
        expected_revisions=revs or {},
        command_kind=kind,
        payload=payload or {},  # type: ignore[arg-type]
    )


def _setup_report_state(
    *, policy: AcademicPolicyStatus = AcademicPolicyStatus.ALLOWED
) -> tuple[CanonicalState, _CounterGen]:
    gen = _CounterGen()
    now = "2026-12-02T01:00:00+00:00"
    state = CanonicalState()
    steps = [
        _cmd(
            gen,
            CommandKind.CREATE_WORKSPACE,
            payload={
                "workspace_id": "ws1",
                "owner_actor": "human_1",
                "active_profile_id": "linux-x86_64",
                "grant_expires_at_utc": "2027-12-02T01:00:00+00:00",
                "owner_grant_id": "grant_owner",
            },
        ),
        _cmd(
            gen,
            CommandKind.CREATE_SEMESTER,
            payload={"workspace_id": "ws1", "semester_id": "sem1", "label": "2026-1"},
        ),
        _cmd(
            gen,
            CommandKind.CREATE_COURSE_INSTANCE,
            payload={
                "semester_id": "sem1",
                "course_instance_id": "course1",
                "course_key": "database",
                "plugin_pin": "db@1.0.0",
                "academic_policy": policy.value,
            },
        ),
        _cmd(
            gen,
            CommandKind.CREATE_REPORT,
            payload={
                "course_instance_id": "course1",
                "report_id": "rep1",
                "module_id": "mod5",
                "template_version": "b5@1.0.0",
            },
        ),
    ]
    for c in steps:
        state = decide(state, c, occurred_at_utc=now, id_gen=gen.next).new_state
    return state, gen


@pytest.mark.unit
def test_domain_values_are_deeply_immutable_and_reject_nan() -> None:
    state, _ = _setup_report_state()
    with pytest.raises(FrozenInstanceError):
        state.reports = {}  # type: ignore[misc]
    with pytest.raises(TypeError):
        state.reports["rep1"] = state.reports["rep1"]  # type: ignore[index]
    with pytest.raises(DomainError) as exc_info:
        canonical_json_bytes({"bad": float("nan")})
    assert exc_info.value.code == "VALIDATION_ERROR"


@pytest.mark.unit
def test_dag_cycle_detection_returns_diagnostic_path() -> None:
    state, gen = _setup_report_state()
    now = "2026-12-02T01:05:00+00:00"
    for tid in ("t1", "t2", "t3"):
        rev = state.stream_revisions["report:rep1"]
        state = decide(
            state,
            _cmd(
                gen,
                CommandKind.ADD_TASK,
                revs={"report:rep1": rev},
                payload={
                    "report_id": "rep1",
                    "task_id": tid,
                    "kind": "step",
                    "risk": RiskTier.LOW.value,
                    "dimensions": [InvalidationDimension.SEMANTIC.value],
                    "input_fingerprint": "fp1",
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        ).new_state

    for pred, dep in (("t1", "t2"), ("t2", "t3")):
        rev = state.stream_revisions["report:rep1"]
        state = decide(
            state,
            _cmd(
                gen,
                CommandKind.ADD_DEPENDENCY,
                revs={"report:rep1": rev},
                payload={
                    "report_id": "rep1",
                    "predecessor_id": pred,
                    "dependent_id": dep,
                    "required": True,
                    "dimensions": [InvalidationDimension.SEMANTIC.value],
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        ).new_state

    bad_edge_cmd = _cmd(
        gen,
        CommandKind.ADD_DEPENDENCY,
        revs={"report:rep1": state.stream_revisions["report:rep1"]},
        payload={
            "report_id": "rep1",
            "predecessor_id": "t3",
            "dependent_id": "t1",
            "required": True,
            "dimensions": [InvalidationDimension.SEMANTIC.value],
        },
    )
    with pytest.raises(DomainError) as exc_info:
        decide(state, bad_edge_cmd, occurred_at_utc=now, id_gen=gen.next)
    assert exc_info.value.code == "DAG_CYCLE"
    assert "t3 -> t1 -> t2 -> t3" in exc_info.value.message


@pytest.mark.unit
def test_typed_render_invalidation_keeps_sql_and_invalidates_render_attempt() -> None:
    state, gen = _setup_report_state()
    now = "2026-12-02T01:10:00+00:00"
    tasks_spec = [
        ("t_src", [InvalidationDimension.SEMANTIC.value, InvalidationDimension.RENDER.value]),
        ("t_sql", [InvalidationDimension.SEMANTIC.value, InvalidationDimension.EVIDENCE.value]),
        (
            "t_render",
            [
                InvalidationDimension.SEMANTIC.value,
                InvalidationDimension.EVIDENCE.value,
                InvalidationDimension.RENDER.value,
            ],
        ),
        (
            "t_pack",
            [
                InvalidationDimension.SEMANTIC.value,
                InvalidationDimension.RENDER.value,
                InvalidationDimension.PACKAGE.value,
            ],
        ),
    ]
    for tid, dims in tasks_spec:
        state = decide(
            state,
            _cmd(
                gen,
                CommandKind.ADD_TASK,
                revs={"report:rep1": state.stream_revisions["report:rep1"]},
                payload={
                    "report_id": "rep1",
                    "task_id": tid,
                    "kind": tid,
                    "risk": RiskTier.LOW.value,
                    "dimensions": dims,
                    "input_fingerprint": "fp_v1",
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        ).new_state

    # t_src -> t_sql (semantic only); t_src -> t_render -> t_pack (semantic + render)
    edges_spec = [
        ("t_src", "t_sql", [InvalidationDimension.SEMANTIC.value]),
        (
            "t_src",
            "t_render",
            [InvalidationDimension.SEMANTIC.value, InvalidationDimension.RENDER.value],
        ),
        (
            "t_render",
            "t_pack",
            [InvalidationDimension.RENDER.value, InvalidationDimension.PACKAGE.value],
        ),
    ]
    for pred, dep, dims in edges_spec:
        state = decide(
            state,
            _cmd(
                gen,
                CommandKind.ADD_DEPENDENCY,
                revs={"report:rep1": state.stream_revisions["report:rep1"]},
                payload={
                    "report_id": "rep1",
                    "predecessor_id": pred,
                    "dependent_id": dep,
                    "required": True,
                    "dimensions": dims,
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        ).new_state

    # Complete t_src, then t_sql, and leave t_render in LEASED active attempt.
    state = decide(
        state,
        _cmd(gen, CommandKind.REFRESH_TASK_READINESS, payload={"report_id": "rep1"}),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state
    assert state.tasks["t_src"].state == TaskState.READY

    for tid, oid, aid in (("t_src", "op_src", "att_src"),):
        state = decide(
            state,
            _cmd(
                gen,
                CommandKind.ISSUE_OPERATION_INTENT,
                revs={"report:rep1": state.stream_revisions["report:rep1"]},
                payload={
                    "task_id": tid,
                    "operation_id": oid,
                    "capability_name": "exec",
                    "idempotent": True,
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        ).new_state
        state = decide(
            state,
            _cmd(
                gen,
                CommandKind.CLAIM_ATTEMPT,
                revs={"operation:op_src": state.stream_revisions["operation:op_src"]},
                payload={"operation_id": oid, "attempt_id": aid},
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        ).new_state
        state = decide(
            state,
            _cmd(
                gen,
                CommandKind.SUBMIT_ATTEMPT_OUTCOME,
                revs={"operation:op_src": state.stream_revisions["operation:op_src"]},
                payload={
                    "attempt_id": aid,
                    "fence_token": 1,
                    "outcome": "verified",
                    "artifact_refs": [{"ref_id": f"pref_{aid}", "domain": "workspace"}],
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        ).new_state

    state = decide(
        state,
        _cmd(gen, CommandKind.REFRESH_TASK_READINESS, payload={"report_id": "rep1"}),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state
    assert state.tasks["t_sql"].state == TaskState.READY
    assert state.tasks["t_render"].state == TaskState.READY

    # Complete t_sql and start active leased attempt on t_render
    for tid, oid, aid, finish in (
        ("t_sql", "op_sql", "att_sql", True),
        ("t_render", "op_ren", "att_ren", False),
    ):
        state = decide(
            state,
            _cmd(
                gen,
                CommandKind.ISSUE_OPERATION_INTENT,
                revs={"report:rep1": state.stream_revisions["report:rep1"]},
                payload={
                    "task_id": tid,
                    "operation_id": oid,
                    "capability_name": "exec",
                    "idempotent": True,
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        ).new_state
        state = decide(
            state,
            _cmd(
                gen,
                CommandKind.CLAIM_ATTEMPT,
                revs={f"operation:{oid}": state.stream_revisions[f"operation:{oid}"]},
                payload={"operation_id": oid, "attempt_id": aid},
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        ).new_state
        if finish:
            state = decide(
                state,
                _cmd(
                    gen,
                    CommandKind.SUBMIT_ATTEMPT_OUTCOME,
                    revs={f"operation:{oid}": state.stream_revisions[f"operation:{oid}"]},
                    payload={
                        "attempt_id": aid,
                        "fence_token": 1,
                        "outcome": "verified",
                        "artifact_refs": [{"ref_id": f"pref_{aid}", "domain": "workspace"}],
                    },
                ),
                occurred_at_utc=now,
                id_gen=gen.next,
            ).new_state

    assert state.tasks["t_sql"].state == TaskState.VERIFIED
    assert state.tasks["t_render"].state == TaskState.LEASED

    # Render invalidation on t_src must invalidate att_ren while keeping verified t_sql intact.
    state = decide(
        state,
        _cmd(
            gen,
            CommandKind.TRIGGER_INVALIDATION,
            revs={"report:rep1": state.stream_revisions["report:rep1"]},
            payload={
                "report_id": "rep1",
                "root_task_id": "t_src",
                "dimension": InvalidationDimension.RENDER.value,
                "new_fingerprint": "fp_margin_v2",
            },
        ),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state

    assert state.tasks["t_sql"].state == TaskState.VERIFIED
    assert state.tasks["t_render"].state == TaskState.STALE
    assert state.attempts["att_ren"].state.value == "invalidated"

    # Superseded attempt att_ren cannot commit late results.
    with pytest.raises(DomainError) as exc_info:
        decide(
            state,
            _cmd(
                gen,
                CommandKind.SUBMIT_ATTEMPT_OUTCOME,
                revs={"operation:op_ren": state.stream_revisions["operation:op_ren"]},
                payload={
                    "attempt_id": "att_ren",
                    "fence_token": 1,
                    "outcome": "verified",
                    "artifact_refs": [{"ref_id": "pref_att_ren", "domain": "workspace"}],
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        )
    assert exc_info.value.code == "REVISION_CONFLICT"


@pytest.mark.unit
def test_unknown_academic_policy_blocks_ai_agent_and_human_cannot_override() -> None:
    state, gen = _setup_report_state(policy=AcademicPolicyStatus.UNKNOWN)
    now = "2026-12-02T01:20:00+00:00"
    state = decide(
        state,
        _cmd(
            gen,
            CommandKind.ISSUE_GRANT,
            payload={
                "workspace_id": "ws1",
                "grant_id": "g_agent",
                "target_actor_ref": "agent_1",
                "role": ActorRole.EXTERNAL_AGENT.value,
                "scope_ref": "ws/ws1",
                "ops": [
                    CapabilityOperation.REPORT_PLAN.value,
                    CapabilityOperation.TASK_MUTATE.value,
                ],
                "max_risk": RiskTier.HIGH.value,
                "expires_at_utc": "2027-12-02T01:00:00+00:00",
            },
        ),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state

    with pytest.raises(DomainError) as exc_info:
        decide(
            state,
            _cmd(
                gen,
                CommandKind.ADD_TASK,
                actor="agent_1",
                revs={"report:rep1": state.stream_revisions["report:rep1"]},
                payload={
                    "report_id": "rep1",
                    "task_id": "t_ai",
                    "kind": "draft",
                    "risk": RiskTier.LOW.value,
                    "dimensions": [InvalidationDimension.SEMANTIC.value],
                    "input_fingerprint": "fp1",
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        )
    assert exc_info.value.code == "POLICY_BLOCKER"

    # Even human operator cannot force finalize when policy is UNKNOWN or override flag is set.
    with pytest.raises(DomainError) as fin_exc:
        decide(
            state,
            _cmd(
                gen,
                CommandKind.FINALIZE_REPORT,
                revs={"report:rep1": state.stream_revisions["report:rep1"]},
                payload={
                    "report_id": "rep1",
                    "release_id": "rel1",
                    "manifest_ref": {
                        "ref_id": "pref_1",
                        "domain": ProtectionDomain.WORKSPACE.value,
                    },
                    "package_ref": {"ref_id": "pref_2", "domain": ProtectionDomain.PUBLIC.value},
                    "override_academic_invariant": True,
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        )
    assert fin_exc.value.code == "POLICY_BLOCKER"


@pytest.mark.unit
def test_raw_sensitive_field_rejected_and_replay_deterministic() -> None:
    state, gen = _setup_report_state()
    now = "2026-12-02T01:25:00+00:00"
    events: list[EventEnvelope] = []

    def run_and_collect(cmd: CommandEnvelope) -> CanonicalState:
        out = decide(state, cmd, occurred_at_utc=now, id_gen=gen.next)
        events.extend(out.events)
        return out.new_state

    with pytest.raises(DomainError) as exc_info:
        decide(
            state,
            _cmd(
                gen,
                CommandKind.ADD_TASK,
                revs={"report:rep1": state.stream_revisions["report:rep1"]},
                payload={
                    "report_id": "rep1",
                    "task_id": "t1",
                    "kind": "meta",
                    "risk": RiskTier.LOW.value,
                    "dimensions": ["semantic"],
                    "input_fingerprint": "fp1",
                    "nim": "000000000",
                },
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        )
    assert exc_info.value.code == "PROTECTED_PAYLOAD_REQUIRED"

    state = run_and_collect(
        _cmd(
            gen,
            CommandKind.ADD_TASK,
            revs={"report:rep1": state.stream_revisions["report:rep1"]},
            payload={
                "report_id": "rep1",
                "task_id": "t1",
                "kind": "step",
                "risk": RiskTier.LOW.value,
                "dimensions": ["semantic"],
                "input_fingerprint": "fp1",
            },
        )
    )
    state = run_and_collect(
        _cmd(
            gen,
            CommandKind.OPEN_DECISION,
            payload={
                "report_id": "rep1",
                "decision_id": "dec1",
                "prompt": "Choose mode",
                "options": ["manual", "auto"],
                "impacted_task_ids": ["t1"],
                "required_risk": RiskTier.LOW.value,
                "expires_at_utc": "2027-12-02T01:00:00+00:00",
            },
        )
    )
    assert state.decisions["dec1"].status == DecisionStatus.PENDING
    assert len(events) == 2

    # Replay from empty state matches live state for added events
    base_state, _ = _setup_report_state()
    replayed = base_state
    from itera_lab_report.domain import apply_event

    for ev in events:
        replayed = apply_event(replayed, ev)
    assert replayed == state
    assert isinstance(ProtectedRef("pref_1", ProtectionDomain.SENSITIVE), ProtectedRef)
    assert replay_events([]) == CanonicalState()


@pytest.mark.unit
def test_non_idempotent_outcome_unknown_cannot_blind_retry_until_reconciled() -> None:
    state, gen = _setup_report_state()
    now = "2026-12-02T01:30:00+00:00"
    state = decide(
        state,
        _cmd(
            gen,
            CommandKind.ADD_TASK,
            revs={"report:rep1": state.stream_revisions["report:rep1"]},
            payload={
                "report_id": "rep1",
                "task_id": "t_sql",
                "kind": "dbms-ddl",
                "risk": RiskTier.MEDIUM.value,
                "dimensions": ["semantic", "evidence"],
                "input_fingerprint": "fp1",
            },
        ),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state
    state = decide(
        state,
        _cmd(gen, CommandKind.REFRESH_TASK_READINESS, payload={"report_id": "rep1"}),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state
    state = decide(
        state,
        _cmd(
            gen,
            CommandKind.ISSUE_OPERATION_INTENT,
            revs={"report:rep1": state.stream_revisions["report:rep1"]},
            payload={
                "task_id": "t_sql",
                "operation_id": "op1",
                "capability_name": "run_sql",
                "idempotent": False,
            },
        ),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state
    state = decide(
        state,
        _cmd(
            gen,
            CommandKind.CLAIM_ATTEMPT,
            revs={"operation:op1": state.stream_revisions["operation:op1"]},
            payload={"operation_id": "op1", "attempt_id": "att1"},
        ),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state
    state = decide(
        state,
        _cmd(
            gen,
            CommandKind.SUBMIT_ATTEMPT_OUTCOME,
            revs={"operation:op1": state.stream_revisions["operation:op1"]},
            payload={"attempt_id": "att1", "fence_token": 1, "outcome": "unknown"},
        ),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state

    assert state.tasks["t_sql"].state == TaskState.OUTCOME_UNKNOWN

    # Blind re-claim fails closed until reconciled.
    with pytest.raises(DomainError) as exc_info:
        decide(
            state,
            _cmd(
                gen,
                CommandKind.CLAIM_ATTEMPT,
                revs={"operation:op1": state.stream_revisions["operation:op1"]},
                payload={"operation_id": "op1", "attempt_id": "att2"},
            ),
            occurred_at_utc=now,
            id_gen=gen.next,
        )
    assert exc_info.value.code == "POLICY_BLOCKER"

    # Reconciling with observed evidence transitions cleanly to VERIFIED.
    state = decide(
        state,
        _cmd(
            gen,
            CommandKind.RECONCILE_ATTEMPT,
            revs={"operation:op1": state.stream_revisions["operation:op1"]},
            payload={
                "attempt_id": "att1",
                "resolution": "verified",
                "artifact_refs": [{"ref_id": "pref_reconciled1", "domain": "workspace"}],
            },
        ),
        occurred_at_utc=now,
        id_gen=gen.next,
    ).new_state
    assert state.tasks["t_sql"].state == TaskState.VERIFIED
    assert state.reports["rep1"].state == ReportState.DRAFT
