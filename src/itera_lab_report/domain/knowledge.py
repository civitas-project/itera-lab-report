"""Pure academic knowledge graph: source fragments, derivations, claims, and support checks."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import EvidenceId, ReportId, SourceId, validate_opaque_id
from itera_lab_report.domain.values import GapSeverity, JsonValue, RiskTier, freeze_value

if TYPE_CHECKING:
    from itera_lab_report.domain.state import EvidenceRecord


@dataclass(frozen=True, slots=True)
class SourceFragment:
    """Page-linked immutable source anchor extracted from module PDF or official policy.

    Marked untrusted data-only so embedded text never executes as agent instructions.
    """

    fragment_id: str
    source_id: SourceId
    version: str
    page: int
    bbox: tuple[float, float, float, float]
    section: str
    extraction_method: str
    coverage_ratio: float
    confidence: float
    ocr_used: bool
    text_excerpt: str
    is_instruction_image: bool = False
    untrusted_data_only: bool = True

    def __post_init__(self) -> None:
        validate_opaque_id(self.fragment_id, field_name="fragment_id")
        validate_opaque_id(self.source_id, field_name="source_id")
        if self.page < 1:
            raise DomainError("VALIDATION_ERROR", f"Source page must be >= 1, got {self.page}")
        if not (0.0 <= self.coverage_ratio <= 1.0) or not (0.0 <= self.confidence <= 1.0):
            raise DomainError("VALIDATION_ERROR", "coverage_ratio and confidence must be in [0, 1]")


@dataclass(frozen=True, slots=True)
class RequirementRule:
    """Normalized obligation extracted from an authoritative SourceFragment."""

    requirement_id: str
    source_fragment_id: str
    obligation: str
    severity: GapSeverity
    normalized_rule: str
    applicable: bool = True


@dataclass(frozen=True, slots=True)
class VariableDerivation:
    """Deterministic derived variable with explicit source rule, units, and precision."""

    variable_id: str
    source_fragment_id: str
    rule_description: str
    inputs: Mapping[str, JsonValue]
    output_value: str
    unit: str
    precision: int | None
    status: str  # "go" | "ragu"
    derivation_trace: str

    def __post_init__(self) -> None:
        if self.status not in ("go", "ragu"):
            raise DomainError("VALIDATION_ERROR", f"Invalid variable status {self.status!r}")
        frozen = freeze_value(self.inputs)
        if not isinstance(frozen, Mapping):
            raise DomainError("VALIDATION_ERROR", "Variable inputs must be a mapping")
        object.__setattr__(self, "inputs", frozen)


@dataclass(frozen=True, slots=True)
class ClaimRecord:
    """Substantive report claim traced to sources, derivations, and empirical evidence."""

    claim_id: str
    report_id: ReportId
    revision: int
    risk: RiskTier
    statement: str
    author_actor: str
    source_fragment_ids: tuple[str, ...]
    evidence_ids: tuple[EvidenceId, ...]
    derivation_ids: tuple[str, ...]
    contradicts_ids: tuple[str, ...] = ()
    requires_empirical_evidence: bool = True
    verifier_actor: str | None = None
    # One of deterministic, separated_context, independent_actor, or human
    verifier_kind: str | None = None
    verified: bool = False


@dataclass(frozen=True, slots=True)
class KnowledgeGraphResult:
    """Deterministic academic grounding verdict for a set of report claims."""

    passed: bool
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]


def evaluate_decimal_formula(
    numerator: str,
    denominator: str,
    *,
    precision: int = 4,
) -> Decimal:
    """Deterministic Decimal division without binary float drift or NaN/Inf."""
    num = Decimal(numerator)
    den = Decimal(denominator)
    if den == Decimal(0):
        raise DomainError("VALIDATION_ERROR", "Division by zero in deterministic derivation")
    if not (num.is_finite() and den.is_finite()):
        raise DomainError("VALIDATION_ERROR", "Non-finite Decimal in derivation")
    quant = Decimal(10) ** (-precision)
    return (num / den).quantize(quant)


def evaluate_claim_grounding(
    claims: tuple[ClaimRecord, ...],
    fragments: Mapping[str, SourceFragment],
    derivations: Mapping[str, VariableDerivation],
    evidences: Mapping[EvidenceId, EvidenceRecord],
    *,
    resolved_contradiction_ids: frozenset[str] = frozenset(),
) -> KnowledgeGraphResult:
    """Verify source grounding, empirical proof authenticity, and verifier independence."""
    blockers: list[str] = []
    warnings: list[str] = []

    if not claims:
        blockers.append("No substantive claims registered for academic verification")
        return KnowledgeGraphResult(passed=False, blockers=tuple(blockers), warnings=())

    for claim in claims:
        if not claim.source_fragment_ids and not claim.derivation_ids:
            blockers.append(
                f"Claim {claim.claim_id!r} lacks any source fragment or variable derivation link"
            )
            continue

        for fid in claim.source_fragment_ids:
            frag = fragments.get(fid)
            if frag is None:
                blockers.append(f"Claim {claim.claim_id!r} references missing fragment {fid!r}")
            elif frag.coverage_ratio < 0.25 or frag.confidence < 0.5:
                warnings.append(
                    f"Claim {claim.claim_id!r} relies on low-coverage/confidence fragment {fid!r}"
                )

        for did in claim.derivation_ids:
            deriv = derivations.get(did)
            if deriv is None:
                blockers.append(f"Claim {claim.claim_id!r} references missing derivation {did!r}")
            elif deriv.status != "go":
                blockers.append(
                    f"Claim {claim.claim_id!r} depends on unresolved 'ragu' derivation {did!r}"
                )

        for cid in claim.contradicts_ids:
            if cid not in resolved_contradiction_ids:
                blockers.append(
                    f"Claim {claim.claim_id!r} has unresolved source contradiction with {cid!r}"
                )

        if claim.requires_empirical_evidence:
            _check_claim_evidences(claim, evidences, blockers)

        _check_verifier_independence(claim, blockers)

    return KnowledgeGraphResult(
        passed=not blockers,
        blockers=tuple(blockers),
        warnings=tuple(warnings),
    )


def _check_claim_evidences(
    claim: ClaimRecord,
    evidences: Mapping[EvidenceId, EvidenceRecord],
    blockers: list[str],
) -> None:
    if not claim.evidence_ids:
        blockers.append(f"Empirical claim {claim.claim_id!r} has zero attached evidence records")
        return

    found_ev: list[EvidenceRecord] = []
    for eid in claim.evidence_ids:
        ev = evidences.get(eid)
        if ev is None:
            blockers.append(f"Claim {claim.claim_id!r} references missing evidence {eid!r}")
            continue
        if ev.capture_origin in ("instruction_pdf", "unrelated_report", "example_asset"):
            blockers.append(
                f"Evidence {eid!r} has forbidden capture_origin={ev.capture_origin!r} "
                f"and cannot support claim {claim.claim_id!r}"
            )
            continue
        if not ev.verified:
            blockers.append(f"Evidence {eid!r} for claim {claim.claim_id!r} is unverified")
            continue
        found_ev.append(ev)

    if not found_ev:
        return

    kinds = {ev.evidence_kind for ev in found_ev}
    if kinds == {"gui-state"}:
        blockers.append(
            f"Claim {claim.claim_id!r} uses standalone gui-state evidence; "
            "must pair with cli-transcript, dbms-result, or program-console"
        )


def _check_verifier_independence(claim: ClaimRecord, blockers: list[str]) -> None:
    if not claim.verified:
        blockers.append(f"Claim {claim.claim_id!r} is not marked verified")
        return
    if claim.risk in (RiskTier.HIGH, RiskTier.CRITICAL):
        if claim.verifier_kind not in ("deterministic", "independent_actor", "human"):
            blockers.append(
                f"High/Critical risk claim {claim.claim_id!r} requires deterministic, "
                f"independent_actor, or human verification (got {claim.verifier_kind!r})"
            )
        if (
            claim.verifier_kind in ("independent_actor", "human")
            and claim.verifier_actor == claim.author_actor
        ):
            blockers.append(
                f"High/Critical risk claim {claim.claim_id!r} cannot be self-verified by author "
                f"{claim.author_actor!r}"
            )


def empty_fragment_map() -> Mapping[str, SourceFragment]:
    """Return empty immutable fragment mapping."""
    return MappingProxyType({})
