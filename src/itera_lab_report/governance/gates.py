"""Adaptive multi-stage verification gates (G0-G6) producing auditable verdicts."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from itera_lab_report.domain.ir import validate_semantic_document
from itera_lab_report.domain.knowledge import evaluate_claim_grounding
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
) -> VerificationVerdict:
    """Evaluate G4 Semantic IR + Typst layout/geometry/font/placeholder conformance."""
    ir_errors = validate_semantic_document(
        doc,
        template,
        known_evidences=state.evidences,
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
    if g4_verdict.result != GateVerdictStatus.PASS:
        blockers.append(f"G4 document gate did not pass ({g4_verdict.result.value})")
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
