"""Adaptive multi-stage verification gates (G0-G6) producing auditable verdicts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ir import validate_semantic_document
from itera_lab_report.domain.knowledge import evaluate_claim_grounding
from itera_lab_report.domain.scopes import authorize_operation
from itera_lab_report.domain.values import (
    AcademicPolicyStatus,
    GapSeverity,
    GapStatus,
    RiskTier,
    TaskState,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from itera_lab_report.domain.ir import ComposedTemplate, SemanticDocument
    from itera_lab_report.domain.knowledge import ClaimRecord, SourceFragment, VariableDerivation
    from itera_lab_report.domain.state import CanonicalState
    from itera_lab_report.domain.values import CapabilityOperation
    from itera_lab_report.ports.pipeline import DocumentVerificationReport, PackagedSubmissionResult


class GateKind(StrEnum):
    """Multi-stage admission, semantic, document, and release quality gates."""

    G0_ADMISSION = "G0"
    G1_READINESS = "G1"
    G2_ACCEPTANCE = "G2"
    G3_SEMANTIC = "G3"
    G4_DOCUMENT = "G4"
    G5_FINAL_PACKAGE = "G5"
    G6_RELEASE = "G6"


class GateVerdictStatus(StrEnum):
    """Permitted gate verdict outcomes."""

    PASS = "pass"  # noqa: S105 - verdict status literal, not a credential
    FAIL = "fail"
    BLOCKED = "blocked"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True, slots=True)
class VerificationVerdict:
    """Auditable verification verdict record."""

    gate: GateKind
    target_id: str
    target_revision: int
    scope: str
    method: str
    risk: RiskTier
    verifier_identity: str
    verifier_type: str
    sources: tuple[str, ...]
    evidences: tuple[str, ...]
    result: GateVerdictStatus
    diagnostics: tuple[str, ...] = ()
    artifact_digest: str = ""


def evaluate_semantic_gate(
    *,
    state: CanonicalState,
    report_id: str,
    claims: tuple[ClaimRecord, ...],
    fragments: Mapping[str, SourceFragment],
    derivations: Mapping[str, VariableDerivation],
    verifier_identity: str,
    resolved_contradictions: frozenset[str] = frozenset(),
) -> VerificationVerdict:
    """Evaluate G3 academic & semantic grounding gate."""
    rep = state.reports.get(report_id)
    if rep is None:
        return VerificationVerdict(
            gate=GateKind.G3_SEMANTIC,
            target_id=report_id,
            target_revision=0,
            scope=report_id,
            method="claim-evidence-source-graph",
            risk=RiskTier.HIGH,
            verifier_identity=verifier_identity,
            verifier_type="deterministic",
            sources=(),
            evidences=(),
            result=GateVerdictStatus.FAIL,
            diagnostics=(f"Unknown report {report_id!r}",),
        )

    if rep.policy_status in (AcademicPolicyStatus.UNKNOWN, AcademicPolicyStatus.PROHIBITED):
        return VerificationVerdict(
            gate=GateKind.G3_SEMANTIC,
            target_id=report_id,
            target_revision=rep.revision,
            scope=f"report:{report_id}",
            method="academic-policy-guard",
            risk=RiskTier.CRITICAL,
            verifier_identity=verifier_identity,
            verifier_type="deterministic",
            sources=tuple(sorted(fragments.keys())),
            evidences=(),
            result=GateVerdictStatus.BLOCKED,
            diagnostics=(f"Academic policy is {rep.policy_status.value}",),
        )

    res = evaluate_claim_grounding(
        claims,
        fragments,
        derivations,
        state.evidences,
        resolved_contradiction_ids=resolved_contradictions,
    )
    max_risk = RiskTier.LOW
    for c in claims:
        if c.risk == RiskTier.CRITICAL:
            max_risk = RiskTier.CRITICAL
        elif c.risk == RiskTier.HIGH and max_risk != RiskTier.CRITICAL:
            max_risk = RiskTier.HIGH
        elif c.risk == RiskTier.MEDIUM and max_risk == RiskTier.LOW:
            max_risk = RiskTier.MEDIUM

    ev_ids = tuple(sorted({eid for c in claims for eid in c.evidence_ids}))
    frag_ids = tuple(sorted({fid for c in claims for fid in c.source_fragment_ids}))

    return VerificationVerdict(
        gate=GateKind.G3_SEMANTIC,
        target_id=report_id,
        target_revision=rep.revision,
        scope=f"report:{report_id}",
        method="claim-evidence-source-graph",
        risk=max_risk,
        verifier_identity=verifier_identity,
        verifier_type="deterministic",
        sources=frag_ids,
        evidences=ev_ids,
        result=GateVerdictStatus.PASS if res.passed else GateVerdictStatus.BLOCKED,
        diagnostics=(*res.blockers, *res.warnings),
    )


def evaluate_document_gate(
    *,
    doc: SemanticDocument,
    template: ComposedTemplate,
    render_report: DocumentVerificationReport,
    state: CanonicalState,
    verifier_identity: str,
    registered_extensions: frozenset[tuple[str, str]] = frozenset(),
    known_claim_ids: frozenset[str] = frozenset(),
) -> VerificationVerdict:
    """Evaluate G4 Semantic IR + Typst layout/geometry/font/placeholder conformance."""
    ir_errors = validate_semantic_document(
        doc,
        template,
        known_evidences=state.evidences,
        known_claim_ids=known_claim_ids,
        registered_extensions=registered_extensions,
    )
    all_diags = list(ir_errors)
    all_diags.extend(render_report.overflow_violations)
    all_diags.extend(render_report.placeholder_violations)
    all_diags.extend(f"Missing font: {f}" for f in render_report.missing_fonts)
    all_diags.extend(render_report.errors)

    passed = render_report.passed and not ir_errors
    return VerificationVerdict(
        gate=GateKind.G4_DOCUMENT,
        target_id=doc.document_id,
        target_revision=doc.revision,
        scope=f"document:{doc.document_id}",
        method="semantic-ir+svg-pdf-verification",
        risk=RiskTier.MEDIUM,
        verifier_identity=verifier_identity,
        verifier_type="deterministic",
        sources=(template.composition_digest,),
        evidences=(),
        result=GateVerdictStatus.PASS if passed else GateVerdictStatus.FAIL,
        diagnostics=tuple(all_diags),
    )


def evaluate_final_package_gate(
    *,
    state: CanonicalState,
    report_id: str,
    g3_verdict: VerificationVerdict,
    g4_verdict: VerificationVerdict,
    pkg_result: PackagedSubmissionResult,
    verifier_identity: str,
    expected_document_id: str,
    expected_document_revision: int,
) -> VerificationVerdict:
    """Evaluate G5 final acceptance gate before calling FinalizeReport."""
    rep = state.reports.get(report_id)
    if rep is None:
        return VerificationVerdict(
            gate=GateKind.G5_FINAL_PACKAGE,
            target_id=report_id,
            target_revision=0,
            scope=report_id,
            method="final-package-guard",
            risk=RiskTier.HIGH,
            verifier_identity=verifier_identity,
            verifier_type="deterministic",
            sources=(),
            evidences=(),
            result=GateVerdictStatus.FAIL,
            diagnostics=(f"Unknown report {report_id!r}",),
        )

    blockers: list[str] = []
    if g3_verdict.result != GateVerdictStatus.PASS:
        blockers.append(f"G3 semantic gate did not pass ({g3_verdict.result.value})")
    if g3_verdict.gate != GateKind.G3_SEMANTIC or g3_verdict.target_id != report_id:
        blockers.append("G3 semantic verdict is not bound to this report")
    elif g3_verdict.target_revision != rep.revision:
        blockers.append(
            f"G3 semantic verdict revision {g3_verdict.target_revision} != "
            f"report revision {rep.revision}"
        )
    if g4_verdict.result != GateVerdictStatus.PASS:
        blockers.append(f"G4 document gate did not pass ({g4_verdict.result.value})")
    if g4_verdict.gate != GateKind.G4_DOCUMENT:
        blockers.append("G4 document verdict has wrong gate kind")
    if g4_verdict.target_id != expected_document_id:
        blockers.append("G4 document verdict is not bound to the expected document")
    if g4_verdict.target_revision != expected_document_revision:
        blockers.append(
            f"G4 document verdict revision {g4_verdict.target_revision} != "
            f"expected document revision {expected_document_revision}"
        )
    if not pkg_result.pdf_digest_verified:
        blockers.append("ZIP PDF digest parity verification failed")
    if not pkg_result.privacy_exclusion_verified:
        blockers.append("ZIP privacy exclusion check failed")

    for gap in state.gaps.values():
        if (
            gap.report_id == report_id
            and gap.status == GapStatus.OPEN
            and gap.severity in (GapSeverity.HARD_BLOCKER, GapSeverity.REVIEW_NEEDED)
        ):
            blockers.append(f"Open gap {gap.gap_id!r} ({gap.severity.value})")

    for t in state.tasks.values():
        if t.report_id == report_id and t.state not in (TaskState.VERIFIED, TaskState.CANCELLED):
            blockers.append(f"Task {t.task_id!r} is {t.state.value}")

    return VerificationVerdict(
        gate=GateKind.G5_FINAL_PACKAGE,
        target_id=report_id,
        target_revision=rep.revision,
        scope=f"report:{report_id}",
        method="final-package-guard",
        risk=RiskTier.HIGH,
        verifier_identity=verifier_identity,
        verifier_type="deterministic",
        sources=(*g3_verdict.sources, *g4_verdict.sources),
        evidences=g3_verdict.evidences,
        result=GateVerdictStatus.PASS if not blockers else GateVerdictStatus.BLOCKED,
        diagnostics=tuple(blockers),
    )


def _verdict(
    gate: GateKind,
    *,
    target_id: str,
    target_revision: int,
    scope: str,
    method: str,
    risk: RiskTier,
    verifier_identity: str,
    result: GateVerdictStatus,
    diagnostics: tuple[str, ...] = (),
    sources: tuple[str, ...] = (),
    evidences: tuple[str, ...] = (),
    artifact_digest: str = "",
) -> VerificationVerdict:
    return VerificationVerdict(
        gate=gate,
        target_id=target_id,
        target_revision=target_revision,
        scope=scope,
        method=method,
        risk=risk,
        verifier_identity=verifier_identity,
        verifier_type="deterministic",
        sources=sources,
        evidences=evidences,
        result=result,
        diagnostics=diagnostics,
        artifact_digest=artifact_digest,
    )


def evaluate_admission_gate(
    *,
    state: CanonicalState,
    actor_ref: str,
    scope_ref: str,
    operation: CapabilityOperation,
    risk: RiskTier,
    now_utc: str,
    platform_supported: bool,
    plugin_id: str = "",
    plugin_hash: str = "",
    expected_plugin_hash: str = "",
    verifier_identity: str,
) -> VerificationVerdict:
    """Evaluate G0 admission: grant, platform support, and plugin pin."""
    blockers: list[str] = []
    try:
        authorize_operation(
            state.grants,
            actor_ref=actor_ref,
            scope_ref=scope_ref,
            operation=operation,
            risk=risk,
            now_utc=now_utc,
        )
    except DomainError as exc:
        blockers.append(f"Admission authorization denied: {exc.message}")
    if not platform_supported:
        blockers.append("Platform is not in the supported/qualified target set")
    if expected_plugin_hash and plugin_hash != expected_plugin_hash:
        blockers.append("Plugin hash does not match the pinned expected hash")
    if plugin_id and not plugin_hash:
        blockers.append("Plugin is named but not hash-pinned")
    return _verdict(
        GateKind.G0_ADMISSION,
        target_id=plugin_id or actor_ref,
        target_revision=0,
        scope=scope_ref,
        method="admission-grant-platform-pin",
        risk=risk,
        verifier_identity=verifier_identity,
        result=GateVerdictStatus.PASS if not blockers else GateVerdictStatus.BLOCKED,
        diagnostics=tuple(blockers),
        sources=(plugin_hash,) if plugin_hash else (),
        evidences=(plugin_id,) if plugin_id else (),
        artifact_digest=plugin_hash,
    )


def evaluate_readiness_gate(
    *,
    state: CanonicalState,
    report_id: str,
    task_id: str,
    verifier_identity: str,
) -> VerificationVerdict:
    """Evaluate G1 readiness: exact-revision acyclic DAG with satisfied upstreams."""
    rep = state.reports.get(report_id)
    task = state.tasks.get(task_id)
    if rep is None or task is None or task.report_id != report_id:
        return _verdict(
            GateKind.G1_READINESS,
            target_id=task_id,
            target_revision=0,
            scope=report_id,
            method="dag-readiness",
            risk=RiskTier.HIGH,
            verifier_identity=verifier_identity,
            result=GateVerdictStatus.FAIL,
            diagnostics=("Unknown report/task for readiness",),
        )
    blockers: list[str] = []
    nodes = {tid: n for tid, n in state.tasks.items() if n.report_id == report_id}
    # Cycle check over the report subgraph (Kahn topological elimination).
    indegree = dict.fromkeys(nodes, 0)
    adjacency: dict[str, list[str]] = {tid: [] for tid in nodes}
    for edge in state.edges:
        if edge.predecessor_id in nodes and edge.dependent_id in nodes:
            adjacency[edge.predecessor_id].append(edge.dependent_id)
            indegree[edge.dependent_id] = indegree.get(edge.dependent_id, 0) + 1
    queue = [tid for tid, deg in indegree.items() if deg == 0]
    seen = 0
    while queue:
        cur = queue.pop()
        seen += 1
        for nxt in adjacency.get(cur, []):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if seen != len(nodes):
        blockers.append("Task DAG contains a cycle")
    for edge in state.edges:
        if edge.dependent_id == task_id and edge.required:
            pred = state.tasks.get(edge.predecessor_id)
            if pred is None or pred.state not in (TaskState.VERIFIED, TaskState.CANCELLED):
                blockers.append(
                    f"Required predecessor {edge.predecessor_id!r} is not satisfied "
                    f"({pred.state.value if pred else 'missing'})"
                )
    if task.blocking_gap_ids:
        blockers.append(f"Task has blocking gaps: {', '.join(task.blocking_gap_ids)}")
    return _verdict(
        GateKind.G1_READINESS,
        target_id=task_id,
        target_revision=task.revision,
        scope=f"report:{report_id}",
        method="dag-readiness",
        risk=task.risk,
        verifier_identity=verifier_identity,
        result=GateVerdictStatus.PASS if not blockers else GateVerdictStatus.BLOCKED,
        diagnostics=tuple(blockers),
        evidences=tuple(
            sorted({e.predecessor_id for e in state.edges if e.dependent_id == task_id})
        ),
    )


def evaluate_acceptance_gate(
    *,
    state: CanonicalState,
    attempt_id: str,
    actor_ref: str,
    now_utc: str,
    verifier_identity: str,
) -> VerificationVerdict:
    """Evaluate G2 acceptance: actor/fence/lease/fingerprint/evidence binding."""
    from itera_lab_report.domain.values import parse_utc_timestamp

    att = state.attempts.get(attempt_id)
    if att is None:
        return _verdict(
            GateKind.G2_ACCEPTANCE,
            target_id=attempt_id,
            target_revision=0,
            scope=attempt_id,
            method="attempt-acceptance",
            risk=RiskTier.HIGH,
            verifier_identity=verifier_identity,
            result=GateVerdictStatus.FAIL,
            diagnostics=("Unknown attempt",),
        )
    op = state.operations.get(att.operation_id)
    task = state.tasks.get(att.task_id)
    blockers: list[str] = []
    if not att.actor_ref:
        blockers.append("Legacy attempt has no bound actor; reissue required")
    elif att.actor_ref != actor_ref:
        blockers.append(f"Attempt is leased to {att.actor_ref!r}, not {actor_ref!r}")
    # active_attempt_id is cleared on terminal outcome; ACCEPTED attempts
    # are judged by their recorded artifacts instead.
    if (
        task is None or task.active_attempt_id not in (attempt_id, None)
    ) and att.state.value != "accepted":
        blockers.append("Attempt is not the active attempt for its task")
    if (
        task is not None
        and att.input_fingerprint != task.input_fingerprint
        and att.state.value != "accepted"
    ):
        blockers.append("Attempt fingerprint is stale against the current task")
    if (
        att.lease_expires_at_utc
        and att.state.value in ("leased", "running")
        and parse_utc_timestamp(now_utc) >= parse_utc_timestamp(att.lease_expires_at_utc)
    ):
        blockers.append("Lease has expired")
    if op is not None and op.spec_ref is not None and not op.plugin_id:
        blockers.append("Spec-bearing operation has no pinned plugin")
    if att.state.value == "accepted" and not att.artifact_ref_ids:
        blockers.append("Accepted attempt has no bound artifact evidence")
    return _verdict(
        GateKind.G2_ACCEPTANCE,
        target_id=attempt_id,
        target_revision=task.revision if task else 0,
        scope=f"report:{task.report_id}" if task else attempt_id,
        method="attempt-acceptance",
        risk=task.risk if task else RiskTier.HIGH,
        verifier_identity=verifier_identity,
        result=GateVerdictStatus.PASS if not blockers else GateVerdictStatus.BLOCKED,
        diagnostics=tuple(blockers),
        evidences=tuple(att.artifact_ref_ids),
        sources=(op.plugin_hash,) if op and op.plugin_hash else (),
        artifact_digest=op.plugin_hash if op else "",
    )


def evaluate_release_gate(
    *,
    target_id: str,
    target_revision: int,
    qualified: bool | None,
    verifier_identity: str,
    artifact_digest: str = "",
    scope: str = "",
) -> VerificationVerdict:
    """Evaluate G6 release qualification for a specific target.

    ``qualified=None`` (untested/unavailable) can never pass by declaration.
    """
    if qualified is True:
        result, diags = GateVerdictStatus.PASS, ()
    elif qualified is False:
        result, diags = GateVerdictStatus.BLOCKED, ("Target is known-unqualified",)
    else:
        result, diags = (
            GateVerdictStatus.BLOCKED,
            ("Target qualification is absent or unknown; declaration is not evidence",),
        )
    return _verdict(
        GateKind.G6_RELEASE,
        target_id=target_id,
        target_revision=target_revision,
        scope=scope or target_id,
        method="target-release-qualification",
        risk=RiskTier.HIGH,
        verifier_identity=verifier_identity,
        result=result,
        diagnostics=diags,
        artifact_digest=artifact_digest,
    )
