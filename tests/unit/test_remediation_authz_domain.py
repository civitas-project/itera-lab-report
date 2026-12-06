"""Remediation regression tests for temp.md §6/§7 domain authorization & outcome binding."""

from __future__ import annotations

from datetime import UTC, datetime
from types import MappingProxyType
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Mapping

import pytest

from itera_lab_report.domain.commands import CommandEnvelope, CommandKind
from itera_lab_report.domain.dag import AttemptRecord, TaskNode
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.events import CURRENT_EVENT_SCHEMA_VERSION
from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
from itera_lab_report.domain.scopes import (
    CapabilityGrant,
    Report,
    Workspace,
    authorize_operation,
)
from itera_lab_report.domain.state import CanonicalState, EvidenceRecord, OperationIntent
from itera_lab_report.domain.values import (
    AcademicPolicyStatus,
    ActorRole,
    AttemptState,
    CapabilityOperation,
    JsonValue,
    ReportState,
    RiskTier,
    TaskState,
    freeze_value,
)

NOW = "2026-12-02T00:00:00+00:00"
FUTURE = "2028-01-01T00:00:00+00:00"


def _grant(
    *,
    gid: str = "g1",
    actor: str = "human_1",
    role: ActorRole = ActorRole.HUMAN_OPERATOR,
    scope: str = "ws/ws1",
    ops: frozenset[CapabilityOperation] = frozenset({CapabilityOperation.WORKSPACE_ADMIN}),
    risk: RiskTier = RiskTier.HIGH,
    exp: str = FUTURE,
    revoked: bool = False,
) -> CapabilityGrant:
    return CapabilityGrant(
        grant_id=gid,
        actor_ref=actor,
        role=role,
        scope_ref=scope,
        operations=ops,
        max_risk=risk,
        expires_at_utc=exp,
        revoked=revoked,
    )


def _ids():
    counter = [0]

    def gen() -> str:
        counter[0] += 1
        return f"evt_{counter[0]}"

    return gen


def _cmd(
    kind: CommandKind,
    *,
    actor: str = "human_1",
    role: ActorRole | None = None,
    payload: Mapping[str, object] | None = None,
    expected: dict[str, int] | None = None,
    scope_ref: str = "ws/ws1",
) -> CommandEnvelope:
    return CommandEnvelope(
        schema_version=CURRENT_EVENT_SCHEMA_VERSION,
        command_id=f"cmd_{kind.value}",
        correlation_id="corr_1",
        actor_ref=actor,
        scope_ref=scope_ref,
        expected_revisions=expected or {},
        command_kind=kind,
        payload=cast("dict[str, JsonValue]", freeze_value(payload or {})),
        actor_role=role,
    )


def _report(rid: str = "rep1", ws: str = "ws1") -> Report:
    return Report(
        report_id=rid,
        course_instance_id="crs1",
        semester_id="sem1",
        workspace_id=ws,
        module_id="mod1",
        state=ReportState.ACTIVE,
        template_version="1.0.0",
        policy_status=AcademicPolicyStatus.ALLOWED,
        revision=1,
    )


def _report_scope(rid: str = "rep1", ws: str = "ws1") -> str:
    return f"ws/{ws}/sem/sem1/course/crs1/report/{rid}"


def _task(
    rid: str = "rep1",
    tid: str = "t1",
    fp: str = "fp1",
    *,
    state: TaskState = TaskState.READY,
    risk: RiskTier = RiskTier.LOW,
    active_attempt_id: str | None = None,
) -> TaskNode:
    return TaskNode(
        task_id=tid,
        report_id=rid,
        kind="verify",
        state=state,
        risk=risk,
        affected_by_dimensions=frozenset(),
        input_fingerprint=fp,
        revision=1,
        active_attempt_id=active_attempt_id,
    )


@pytest.mark.unit
def test_a5_grant_issuance_cannot_escalate_beyond_issuer() -> None:
    from itera_lab_report.domain.decisions import decide

    state = CanonicalState(
        workspaces=MappingProxyType({"ws1": Workspace("ws1", "human_1", 1, "prof1")}),
        grants=(_grant(),),
    )
    escalating = _cmd(
        CommandKind.ISSUE_GRANT,
        payload={
            "workspace_id": "ws1",
            "scope_ref": "ws/ws1/sem/sem1",
            "grant_id": "g_escal",
            "target_actor_ref": "agent_1",
            "role": "human_operator",
            "ops": ["protected_erase"],
            "max_risk": "critical",
            "expires_at_utc": "2035-01-01T00:00:00+00:00",
        },
    )
    with pytest.raises(DomainError):
        decide(state, escalating, occurred_at_utc=NOW, id_gen=_ids())

    legitimate = _cmd(
        CommandKind.ISSUE_GRANT,
        payload={
            "workspace_id": "ws1",
            "scope_ref": "ws/ws1/sem/sem1",
            "grant_id": "g_ok",
            "target_actor_ref": "agent_1",
            "role": "external_agent",
            "ops": ["workspace_admin"],
            "max_risk": "low",
            "expires_at_utc": "2027-01-01T00:00:00+00:00",
        },
    )
    outcome = decide(state, legitimate, occurred_at_utc=NOW, id_gen=_ids())
    assert any(g.grant_id == "g_ok" for g in outcome.new_state.grants)


@pytest.mark.unit
def test_a7_role_resolution_deterministic_and_scope_aware() -> None:
    agent_grant = _grant(
        gid="g_agent",
        role=ActorRole.EXTERNAL_AGENT,
        ops=frozenset({CapabilityOperation.REPORT_PLAN}),
        risk=RiskTier.CRITICAL,
    )
    human_grant = _grant(
        gid="g_human",
        ops=frozenset({CapabilityOperation.REPORT_PLAN}),
        risk=RiskTier.CRITICAL,
    )
    for grants in ((agent_grant, human_grant), (human_grant, agent_grant)):
        with pytest.raises(DomainError) as exc:
            authorize_operation(
                grants,
                actor_ref="human_1",
                scope_ref="ws/ws1",
                operation=CapabilityOperation.REPORT_PLAN,
                risk=RiskTier.LOW,
                now_utc=NOW,
                academic_policy=AcademicPolicyStatus.UNKNOWN,
            )
        assert exc.value.code == "POLICY_BLOCKER"

    # Expired agent grant must not taint a valid human grant.
    expired_agent = _grant(
        gid="g_exp",
        role=ActorRole.EXTERNAL_AGENT,
        ops=frozenset({CapabilityOperation.REPORT_PLAN}),
        risk=RiskTier.CRITICAL,
        exp="2026-01-01T00:00:00+00:00",
    )
    grant = authorize_operation(
        (expired_agent, human_grant),
        actor_ref="human_1",
        scope_ref="ws/ws1",
        operation=CapabilityOperation.REPORT_PLAN,
        risk=RiskTier.LOW,
        now_utc=NOW,
        academic_policy=AcademicPolicyStatus.UNKNOWN,
    )
    assert grant.grant_id == "g_human"


@pytest.mark.unit
def test_a8_erasure_bound_to_referencing_workspace() -> None:
    from itera_lab_report.domain.decisions import decide

    ref = ProtectedRef(ref_id="pref_secret1", domain=ProtectionDomain.SENSITIVE)
    ev = EvidenceRecord(
        evidence_id="ev_b",
        report_id="repB",
        task_id="tB",
        evidence_kind="screenshot",
        capture_origin="operator",
        protected_ref=ref,
        verified=False,
    )
    state = CanonicalState(
        workspaces=MappingProxyType(
            {
                "wsA": Workspace("wsA", "admin_a", 1, "p1"),
                "wsB": Workspace("wsB", "admin_b", 1, "p1"),
            }
        ),
        reports=MappingProxyType({"repB": _report("repB", "wsB")}),
        evidences=MappingProxyType({"ev_b": ev}),
        grants=(
            _grant(
                gid="g_erase_a",
                actor="admin_a",
                scope="ws/wsA",
                ops=frozenset({CapabilityOperation.PROTECTED_ERASE}),
                risk=RiskTier.CRITICAL,
            ),
            _grant(
                gid="g_erase_b",
                actor="admin_b",
                scope="ws/wsB",
                ops=frozenset({CapabilityOperation.PROTECTED_ERASE}),
                risk=RiskTier.CRITICAL,
            ),
        ),
    )
    foreign = _cmd(
        CommandKind.ERASE_PROTECTED_PAYLOAD,
        actor="admin_a",
        payload={"ref_id": "pref_secret1", "workspace_id": "wsA"},
    )
    with pytest.raises(DomainError):
        decide(state, foreign, occurred_at_utc=NOW, id_gen=_ids())

    own = _cmd(
        CommandKind.ERASE_PROTECTED_PAYLOAD,
        actor="admin_b",
        payload={"ref_id": "pref_secret1", "workspace_id": "wsB"},
    )
    outcome = decide(state, own, occurred_at_utc=NOW, id_gen=_ids())
    assert "pref_secret1" in outcome.new_state.erased_ref_ids

    unbound = _cmd(
        CommandKind.ERASE_PROTECTED_PAYLOAD,
        actor="admin_a",
        payload={"ref_id": "pref_nowhere", "workspace_id": "wsA"},
    )
    with pytest.raises(DomainError):
        decide(state, unbound, occurred_at_utc=NOW, id_gen=_ids())


def _lease_state(*, op_fp: str = "fp1", node_fp: str = "fp1") -> CanonicalState:
    grants = (
        _grant(
            gid="g_w1",
            actor="worker_1",
            role=ActorRole.WORKER_NODE,
            scope=_report_scope(),
            ops=frozenset({CapabilityOperation.TASK_EXECUTE}),
            risk=RiskTier.CRITICAL,
        ),
        _grant(
            gid="g_w2",
            actor="worker_2",
            role=ActorRole.WORKER_NODE,
            scope=_report_scope(),
            ops=frozenset({CapabilityOperation.TASK_EXECUTE}),
            risk=RiskTier.CRITICAL,
        ),
    )
    op = OperationIntent(
        operation_id="op1",
        report_id="rep1",
        task_id="t1",
        capability_name="verify",
        spec_ref=None,
        input_fingerprint=op_fp,
        idempotent=True,
    )
    node = _task(fp=node_fp, state=TaskState.READY)
    return CanonicalState(
        reports=MappingProxyType({"rep1": _report()}),
        grants=grants,
        tasks=MappingProxyType({"t1": node}),
        operations=MappingProxyType({"op1": op}),
        stream_revisions=MappingProxyType({"operation:op1": 1}),
    )


@pytest.mark.unit
def test_b5_claim_rejects_stale_operation_fingerprint() -> None:
    from itera_lab_report.domain.decisions import decide

    state = _lease_state(op_fp="fp_old", node_fp="fp_new")
    cmd = _cmd(
        CommandKind.CLAIM_ATTEMPT,
        actor="worker_1",
        payload={"operation_id": "op1", "attempt_id": "att1", "worker_id": "w1"},
        expected={"operation:op1": 1},
        scope_ref=_report_scope(),
    )
    with pytest.raises(DomainError) as exc:
        decide(state, cmd, occurred_at_utc=NOW, id_gen=_ids())
    assert exc.value.code == "REVISION_CONFLICT"

    ok_state = _lease_state()
    cmd_ok = _cmd(
        CommandKind.CLAIM_ATTEMPT,
        actor="worker_1",
        payload={
            "operation_id": "op1",
            "attempt_id": "att1",
            "worker_id": "w1",
            "lease_ttl_seconds": 600,
        },
        expected={"operation:op1": 1},
        scope_ref=_report_scope(),
    )
    outcome = decide(ok_state, cmd_ok, occurred_at_utc=NOW, id_gen=_ids())
    att = outcome.new_state.attempts["att1"]
    assert att.actor_ref == "worker_1"
    assert att.lease_expires_at_utc == "2026-12-02T00:10:00+00:00"


@pytest.mark.unit
def test_b7_verified_requires_actor_binding_and_artifacts() -> None:
    from itera_lab_report.domain.decisions import decide

    def leased_state() -> CanonicalState:
        base = _lease_state()
        att = AttemptRecord(
            attempt_id="att1",
            operation_id="op1",
            task_id="t1",
            fence_token=1,
            input_fingerprint="fp1",
            state=AttemptState.LEASED,
            actor_ref="worker_1",
            worker_id="w1",
        )
        node = _task(fp="fp1", state=TaskState.LEASED, active_attempt_id="att1")
        return CanonicalState(
            reports=base.reports,
            grants=base.grants,
            tasks=MappingProxyType({"t1": node}),
            operations=base.operations,
            attempts=MappingProxyType({"att1": att}),
            stream_revisions=base.stream_revisions,
        )

    def submit(actor: str, **extra: object) -> CommandEnvelope:
        return _cmd(
            CommandKind.SUBMIT_ATTEMPT_OUTCOME,
            actor=actor,
            payload={
                "attempt_id": "att1",
                "fence_token": 1,
                "outcome": "verified",
                **extra,
            },
            expected={"operation:op1": 1},
            scope_ref=_report_scope(),
        )

    # Another grant-holder who knows the fence cannot submit for worker_1's lease.
    with pytest.raises(DomainError):
        decide(leased_state(), submit("worker_2"), occurred_at_utc=NOW, id_gen=_ids())

    # Verified without bound artifacts is capped at candidate, never VERIFIED.
    outcome = decide(leased_state(), submit("worker_1"), occurred_at_utc=NOW, id_gen=_ids())
    assert outcome.new_state.tasks["t1"].state == TaskState.RESULT_CANDIDATE

    with_artifacts = submit(
        "worker_1",
        artifact_refs=[{"ref_id": "pref_out1", "domain": "workspace"}],
    )
    outcome2 = decide(leased_state(), with_artifacts, occurred_at_utc=NOW, id_gen=_ids())
    assert outcome2.new_state.tasks["t1"].state == TaskState.VERIFIED
    assert outcome2.new_state.attempts["att1"].artifact_ref_ids == ("pref_out1",)


@pytest.mark.unit
def test_b8_caller_verified_flag_only_honored_for_authority_roles() -> None:
    from itera_lab_report.domain.decisions import decide

    def state_with(role: ActorRole, actor: str) -> CanonicalState:
        grant = _grant(
            gid="g_attach",
            actor=actor,
            role=role,
            scope=_report_scope(),
            ops=frozenset({CapabilityOperation.EVIDENCE_ATTACH}),
            risk=RiskTier.CRITICAL,
        )
        return CanonicalState(
            reports=MappingProxyType({"rep1": _report()}),
            tasks=MappingProxyType({"t1": _task()}),
            grants=(grant,),
        )

    payload = {
        "report_id": "rep1",
        "task_id": "t1",
        "evidence_id": "ev1",
        "evidence_kind": "screenshot",
        "capture_origin": "operator",
        "protected_ref": {"ref_id": "pref_ev1", "domain": "workspace"},
        "verified": True,
    }
    agent_state = state_with(ActorRole.EXTERNAL_AGENT, "agent_1")
    outcome = decide(
        agent_state,
        _cmd(
            CommandKind.ATTACH_EVIDENCE, actor="agent_1", payload=payload, scope_ref=_report_scope()
        ),
        occurred_at_utc=NOW,
        id_gen=_ids(),
    )
    assert outcome.new_state.evidences["ev1"].verified is False

    human_state = state_with(ActorRole.HUMAN_OPERATOR, "human_1")
    # Role alone is not proof of review: without a deterministic /
    # independent-review verifier_type the claim stays unverified.
    outcome_manual = decide(
        human_state,
        _cmd(
            CommandKind.ATTACH_EVIDENCE, actor="human_1", payload=payload, scope_ref=_report_scope()
        ),
        occurred_at_utc=NOW,
        id_gen=_ids(),
    )
    assert outcome_manual.new_state.evidences["ev1"].verified is False

    outcome2 = decide(
        human_state,
        _cmd(
            CommandKind.ATTACH_EVIDENCE,
            actor="human_1",
            payload={**payload, "verifier_type": "independent_human_review"},
            scope_ref=_report_scope(),
        ),
        occurred_at_utc=NOW,
        id_gen=_ids(),
    )
    assert outcome2.new_state.evidences["ev1"].verified is True


@pytest.mark.unit
def test_a6_worker_credential_cannot_bootstrap_workspace() -> None:
    from itera_lab_report.domain.decisions import decide

    payload = {
        "workspace_id": "ws_new",
        "owner_actor": "worker_1",
        "active_profile_id": "prof1",
        "grant_expires_at_utc": FUTURE,
    }
    worker_cmd = _cmd(
        CommandKind.CREATE_WORKSPACE,
        actor="worker_1",
        role=ActorRole.WORKER_NODE,
        payload=payload,
    )
    with pytest.raises(DomainError) as exc:
        decide(CanonicalState(), worker_cmd, occurred_at_utc=NOW, id_gen=_ids())
    assert exc.value.code == "UNAUTHORIZED"

    human_cmd = _cmd(
        CommandKind.CREATE_WORKSPACE,
        actor="worker_1",
        role=ActorRole.HUMAN_OPERATOR,
        payload=payload,
    )
    outcome = decide(CanonicalState(), human_cmd, occurred_at_utc=NOW, id_gen=_ids())
    assert "ws_new" in outcome.new_state.workspaces


@pytest.mark.unit
def test_now_is_utc_sanity() -> None:
    assert datetime.now(UTC).tzinfo is not None


@pytest.mark.unit
def test_g0_admission_gate_blocks_expired_and_unpinned() -> None:
    from itera_lab_report.governance import (
        GateVerdictStatus,
        evaluate_admission_gate,
    )

    grants = (
        _grant(
            gid="g0",
            actor="agent_1",
            role=ActorRole.EXTERNAL_AGENT,
            scope=_report_scope(),
            ops=frozenset({CapabilityOperation.TASK_EXECUTE}),
            risk=RiskTier.LOW,
            exp="2020-01-01T00:00:00+00:00",
        ),
    )
    state = CanonicalState(grants=grants)
    verdict = evaluate_admission_gate(
        state=state,
        actor_ref="agent_1",
        scope_ref=_report_scope(),
        operation=CapabilityOperation.TASK_EXECUTE,
        risk=RiskTier.LOW,
        now_utc=NOW,
        platform_supported=True,
        plugin_id="p",
        plugin_hash="a" * 64,
        verifier_identity="vfy",
    )
    assert verdict.result == GateVerdictStatus.BLOCKED
    assert any("authorization" in d for d in verdict.diagnostics)


@pytest.mark.unit
def test_g1_readiness_gate_detects_cycle_and_unsatisfied() -> None:
    from itera_lab_report.domain.dag import DependencyEdge
    from itera_lab_report.governance import GateVerdictStatus, evaluate_readiness_gate

    t1 = _task(tid="t1", state=TaskState.READY)
    t2 = _task(tid="t2", state=TaskState.PENDING)
    edge12 = DependencyEdge("t1", "t2", required=True, propagates_dimensions=frozenset())
    edge21 = DependencyEdge("t2", "t1", required=True, propagates_dimensions=frozenset())
    state = CanonicalState(
        reports=MappingProxyType({"rep1": _report()}),
        tasks=MappingProxyType({"t1": t1, "t2": t2}),
        edges=(edge12, edge21),
    )
    verdict = evaluate_readiness_gate(
        state=state, report_id="rep1", task_id="t2", verifier_identity="vfy"
    )
    assert verdict.result == GateVerdictStatus.BLOCKED
    assert any("cycle" in d.lower() for d in verdict.diagnostics)


@pytest.mark.unit
def test_g2_acceptance_gate_rejects_unbound_legacy_attempt() -> None:
    from itera_lab_report.governance import GateVerdictStatus, evaluate_acceptance_gate

    att = AttemptRecord(
        attempt_id="att_legacy",
        operation_id="op1",
        task_id="t1",
        fence_token=1,
        input_fingerprint="fp1",
        state=AttemptState.LEASED,
        actor_ref="",
        worker_id="w1",
    )
    state = CanonicalState(
        reports=MappingProxyType({"rep1": _report()}),
        tasks=MappingProxyType(
            {"t1": _task(state=TaskState.LEASED, active_attempt_id="att_legacy")}
        ),
        operations=MappingProxyType(
            {
                "op1": OperationIntent(
                    operation_id="op1",
                    report_id="rep1",
                    task_id="t1",
                    capability_name="verify",
                    spec_ref=None,
                    input_fingerprint="fp1",
                    idempotent=True,
                )
            }
        ),
        attempts=MappingProxyType({"att_legacy": att}),
    )
    verdict = evaluate_acceptance_gate(
        state=state,
        attempt_id="att_legacy",
        actor_ref="worker_1",
        now_utc=NOW,
        verifier_identity="vfy",
    )
    assert verdict.result == GateVerdictStatus.BLOCKED
    assert any("no bound actor" in d for d in verdict.diagnostics)


@pytest.mark.unit
def test_g6_release_gate_unknown_never_passes() -> None:
    from itera_lab_report.governance import GateVerdictStatus, evaluate_release_gate

    unknown = evaluate_release_gate(
        target_id="linux-x86_64", target_revision=1, qualified=None, verifier_identity="vfy"
    )
    assert unknown.result == GateVerdictStatus.BLOCKED
    qualified = evaluate_release_gate(
        target_id="linux-x86_64", target_revision=1, qualified=True, verifier_identity="vfy"
    )
    assert qualified.result == GateVerdictStatus.PASS
