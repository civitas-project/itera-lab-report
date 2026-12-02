"""Public typed Python SDK supporting identical Authority validation locally and remotely."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from itera_lab_report.contracts import CommandRequest, ResultEnvelope, ResultStatus
from itera_lab_report.domain.commands import CommandKind
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ir import (
    ComposedTemplate,
    SemanticDocument,
    export_editable_projection,
    import_candidate_projection,
)
from itera_lab_report.domain.values import AcademicPolicyStatus, RiskTier, thaw_value
from itera_lab_report.governance import (
    GateVerdictStatus,
    VerificationVerdict,
    evaluate_document_gate,
    evaluate_final_package_gate,
    evaluate_semantic_gate,
)
from itera_lab_report.infrastructure.bootstrap import LocalAuthorityBundle, open_local_authority
from itera_lab_report.infrastructure.observability import correlated_span, get_logger

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from itera_lab_report.domain.knowledge import ClaimRecord, SourceFragment, VariableDerivation
    from itera_lab_report.domain.state import CanonicalState
    from itera_lab_report.ports.pipeline import (
        DocumentVerificationReport,
        IngestedPdfResult,
        PackagedSubmissionResult,
        TypstRenderArtifact,
    )
    from itera_lab_report.ports.transport import AuthorityTransportPort


@dataclass(frozen=True, slots=True)
class AdaptiveReportOverview:
    """Budget-bounded adaptive projection summarizing readiness, blockers, and event deltas."""

    report_id: str
    report_state: str
    projection_watermark: int
    total_tasks: int
    verified_tasks: int
    coverage_ratio: float
    open_gaps: tuple[Mapping[str, object], ...]
    pending_decisions: tuple[Mapping[str, object], ...]
    tasks: tuple[Mapping[str, object], ...]
    changes_since_events: tuple[dict[str, object], ...]
    truncated: bool


class IteraLabReportClient:
    """Typed public SDK routing every mutation through the single-authority contract."""

    def __init__(
        self,
        *,
        bundle: LocalAuthorityBundle | None = None,
        remote_transport: AuthorityTransportPort | None = None,
        actor_ref: str = "human_operator",
    ) -> None:
        if bundle is None and remote_transport is None:
            bundle = open_local_authority()
        self._bundle = bundle
        self._remote = remote_transport
        self._actor_ref = actor_ref
        self._log = get_logger("itera_lab_report.sdk")

    @classmethod
    def from_data_dir(
        cls,
        data_dir: Path | None = None,
        *,
        actor_ref: str = "human_operator",
    ) -> IteraLabReportClient:
        """Open a local SQLite/CAS-backed SDK client."""
        return cls(
            bundle=open_local_authority(data_dir, supervisor_actor_ref=actor_ref),
            actor_ref=actor_ref,
        )

    @classmethod
    def from_remote(
        cls,
        *,
        transport: AuthorityTransportPort,
        actor_ref: str = "remote_actor",
    ) -> IteraLabReportClient:
        """Create an authenticated remote SDK client backed by Authority HTTP transport."""
        return cls(remote_transport=transport, actor_ref=actor_ref)

    @property
    def bundle(self) -> LocalAuthorityBundle:
        if self._bundle is None:
            raise DomainError(
                "POLICY_BLOCKER",
                "Direct local store bundle is unavailable in remote transport mode",
            )
        return self._bundle

    def _next_ids(self) -> tuple[str, str]:
        if self._bundle is not None:
            return (
                self._bundle.id_gen.next_id("cmd"),
                self._bundle.id_gen.next_id("corr"),
            )
        import uuid

        return f"cmd_{uuid.uuid4().hex}", f"corr_{uuid.uuid4().hex}"

    def submit_command(self, request: CommandRequest) -> ResultEnvelope:
        """Route one strict CommandRequest through local or remote Authority."""
        with correlated_span(
            f"sdk.{request.command_kind.value}",
            correlation_id=request.correlation_id,
            command_id=request.command_id,
            actor_ref=self._actor_ref,
        ):
            self._log.info(
                "command.submit",
                command_kind=request.command_kind.value,
                scope_ref=request.scope_ref,
            )
            if self._remote is not None:
                return self._remote.submit_command(request)
            if self._bundle is None:
                raise DomainError("EXECUTION_FAILURE", "Missing Authority runtime bundle")
            return self._bundle.runtime.submit_command(
                request,
                authenticated_actor_ref=self._actor_ref,
            )

    def create_workspace(
        self,
        *,
        workspace_id: str,
        grant_expires_at_utc: str = "2030-01-01T00:00:00+00:00",
        active_profile_id: str = "linux-x86_64",
        owner_grant_id: str | None = None,
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        payload: dict[str, object] = {
            "workspace_id": workspace_id,
            "owner_actor": self._actor_ref,
            "grant_expires_at_utc": grant_expires_at_utc,
            "active_profile_id": active_profile_id,
        }
        if owner_grant_id is not None:
            payload["owner_grant_id"] = owner_grant_id
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"ws/{workspace_id}",
                expected_revisions={},
                command_kind=CommandKind.CREATE_WORKSPACE,
                payload=payload,
            )
        )

    def create_semester(
        self,
        *,
        workspace_id: str,
        semester_id: str,
        label: str,
        expected_workspace_revision: int = 1,
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"ws/{workspace_id}",
                expected_revisions={f"workspace:{workspace_id}": expected_workspace_revision},
                command_kind=CommandKind.CREATE_SEMESTER,
                payload={"workspace_id": workspace_id, "semester_id": semester_id, "label": label},
            )
        )

    def create_course(
        self,
        *,
        semester_id: str,
        course_instance_id: str,
        course_key: str,
        plugin_pin: str = "1.0.0",
        academic_policy: AcademicPolicyStatus = AcademicPolicyStatus.ALLOWED,
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"sem/{semester_id}",
                expected_revisions={},
                command_kind=CommandKind.CREATE_COURSE_INSTANCE,
                payload={
                    "semester_id": semester_id,
                    "course_instance_id": course_instance_id,
                    "course_key": course_key,
                    "plugin_pin": plugin_pin,
                    "academic_policy": academic_policy.value,
                },
            )
        )

    def create_report(
        self,
        *,
        course_instance_id: str,
        report_id: str,
        module_id: str,
        template_version: str = "1.0.0",
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"course/{course_instance_id}",
                expected_revisions={},
                command_kind=CommandKind.CREATE_REPORT,
                payload={
                    "course_instance_id": course_instance_id,
                    "report_id": report_id,
                    "module_id": module_id,
                    "template_version": template_version,
                },
            )
        )

    def issue_grant(
        self,
        *,
        workspace_id: str,
        grant_id: str,
        target_actor_ref: str,
        role: str,
        scope_ref: str,
        ops: list[str],
        max_risk: RiskTier = RiskTier.HIGH,
        expires_at_utc: str = "2030-01-01T00:00:00+00:00",
        expected_grants_revision: int = 1,
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=scope_ref,
                expected_revisions={f"grants:{workspace_id}": expected_grants_revision},
                command_kind=CommandKind.ISSUE_GRANT,
                payload={
                    "workspace_id": workspace_id,
                    "grant_id": grant_id,
                    "target_actor_ref": target_actor_ref,
                    "role": role,
                    "scope_ref": scope_ref,
                    "ops": ops,
                    "max_risk": max_risk.value,
                    "expires_at_utc": expires_at_utc,
                },
            )
        )

    def add_task(
        self,
        *,
        report_id: str,
        task_id: str,
        kind: str,
        expected_report_revision: int,
        risk: RiskTier = RiskTier.LOW,
        dimensions: list[str] | None = None,
        input_fingerprint: str = "fp_default",
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"report/{report_id}",
                expected_revisions={f"report:{report_id}": expected_report_revision},
                command_kind=CommandKind.ADD_TASK,
                payload={
                    "report_id": report_id,
                    "task_id": task_id,
                    "kind": kind,
                    "risk": risk.value,
                    "dimensions": dimensions or ["semantic", "render"],
                    "input_fingerprint": input_fingerprint,
                },
            )
        )

    def refresh_task_readiness(self, *, report_id: str) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"report/{report_id}",
                expected_revisions={},
                command_kind=CommandKind.REFRESH_TASK_READINESS,
                payload={"report_id": report_id},
            )
        )

    def record_gap(
        self,
        *,
        report_id: str,
        gap_id: str,
        severity: str,
        reason: str,
        impacted_task_ids: list[str] | None = None,
        waivable: bool = False,
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"report/{report_id}",
                expected_revisions={},
                command_kind=CommandKind.RECORD_GAP,
                payload={
                    "report_id": report_id,
                    "gap_id": gap_id,
                    "severity": severity,
                    "reason": reason,
                    "impacted_task_ids": impacted_task_ids or [],
                    "waivable": waivable,
                },
            )
        )

    def resolve_gap(self, *, gap_id: str) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref="gap",
                expected_revisions={},
                command_kind=CommandKind.RESOLVE_GAP,
                payload={"gap_id": gap_id},
            )
        )

    def open_decision(
        self,
        *,
        decision_id: str,
        report_id: str,
        prompt: str,
        options: list[str],
        impacted_task_ids: list[str],
        base_revisions: dict[str, int],
        required_risk: RiskTier = RiskTier.LOW,
        expires_at_utc: str = "2030-01-01T00:00:00+00:00",
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"report/{report_id}",
                expected_revisions=base_revisions,
                command_kind=CommandKind.OPEN_DECISION,
                payload={
                    "decision_id": decision_id,
                    "report_id": report_id,
                    "prompt": prompt,
                    "options": options,
                    "impacted_task_ids": impacted_task_ids,
                    "base_revisions": base_revisions,
                    "required_risk": required_risk.value,
                    "expires_at_utc": expires_at_utc,
                },
            )
        )

    def resolve_decision(
        self,
        *,
        decision_id: str,
        selected_option: str,
        expected_base_revisions: dict[str, int],
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"decision/{decision_id}",
                expected_revisions=expected_base_revisions,
                command_kind=CommandKind.RESOLVE_DECISION,
                payload={"decision_id": decision_id, "selected_option": selected_option},
            )
        )

    def transition_report(
        self,
        *,
        report_id: str,
        new_state: str,
        expected_report_revision: int,
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"report/{report_id}",
                expected_revisions={f"report:{report_id}": expected_report_revision},
                command_kind=CommandKind.TRANSITION_REPORT,
                payload={"report_id": report_id, "new_state": new_state},
            )
        )

    def finalize_report(
        self,
        *,
        report_id: str,
        release_id: str,
        manifest_ref: dict[str, str],
        package_ref: dict[str, str],
        expected_report_revision: int,
    ) -> ResultEnvelope:
        cmd_id, corr_id = self._next_ids()
        return self.submit_command(
            CommandRequest(
                command_id=cmd_id,
                correlation_id=corr_id,
                scope_ref=f"report/{report_id}",
                expected_revisions={f"report:{report_id}": expected_report_revision},
                command_kind=CommandKind.FINALIZE_REPORT,
                payload={
                    "report_id": report_id,
                    "release_id": release_id,
                    "manifest_ref": manifest_ref,
                    "package_ref": package_ref,
                },
            )
        )

    def get_report(self, report_id: str) -> Mapping[str, object] | None:
        return self.bundle.service.get_report(report_id)

    def get_tasks(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        return self.bundle.service.get_report_tasks(report_id)

    def get_gaps(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        return self.bundle.service.get_report_gaps(report_id)

    def get_decisions(self, report_id: str) -> tuple[Mapping[str, object], ...]:
        return self.bundle.service.get_report_decisions(report_id)

    def replay_state(self) -> CanonicalState:
        return self.bundle.service.replay_canonical_state()

    def get_report_overview(
        self,
        report_id: str,
        *,
        changes_since_position: int = 0,
        max_events: int = 25,
    ) -> AdaptiveReportOverview:
        """Return bounded report overview with coverage, blockers, and changes-since events."""
        rep = self.bundle.service.get_report(report_id)
        if rep is None:
            raise DomainError("NOT_FOUND", f"Unknown report {report_id!r}")
        tasks = self.bundle.service.get_report_tasks(report_id)
        gaps = self.bundle.service.get_report_gaps(report_id)
        decisions = self.bundle.service.get_report_decisions(report_id)
        events = self.bundle.event_store.list_events(
            after_position=changes_since_position,
            limit=max_events + 1,
        )
        truncated = len(events) > max_events
        sliced_events = events[:max_events]

        verified = sum(1 for t in tasks if str(t.get("state")) == "verified")
        coverage = (verified / len(tasks)) if tasks else 1.0
        open_gaps = tuple(g for g in gaps if str(g.get("status")) == "open")
        pending_decs = tuple(d for d in decisions if str(d.get("status")) == "pending")
        watermark = self.bundle.event_store.get_projection_watermark()

        delta_dicts: list[dict[str, object]] = [
            {
                "commit_position": ev.commit_position,
                "stream_id": ev.stream_id,
                "event_kind": ev.event_kind.value,
                "actor_ref": ev.actor_ref,
                "payload": thaw_value(ev.payload),
            }
            for ev in sliced_events
        ]

        return AdaptiveReportOverview(
            report_id=report_id,
            report_state=str(rep.get("state", "unknown")),
            projection_watermark=watermark,
            total_tasks=len(tasks),
            verified_tasks=verified,
            coverage_ratio=coverage,
            open_gaps=open_gaps,
            pending_decisions=pending_decs,
            tasks=tasks,
            changes_since_events=tuple(delta_dicts),
            truncated=truncated,
        )

    def ingest_source_pdf(
        self,
        pdf_path: Path,
        *,
        source_id: str = "src_1",
        version: str = "1.0.0",
    ) -> IngestedPdfResult:
        return self.bundle.pdf_ingestor.ingest_pdf(
            pdf_path,
            source_id=source_id,
            version=version,
        )

    def produce_verified_report(
        self,
        *,
        document: SemanticDocument,
        template: ComposedTemplate,
        claims: tuple[ClaimRecord, ...],
        fragments: Mapping[str, SourceFragment],
        derivations: Mapping[str, VariableDerivation],
        build_root: Path,
        output_pdf: Path,
        output_svg_dir: Path,
        output_zip: Path,
        pdf_archive_name: str,
        staged_assets: Mapping[str, bytes] | None = None,
        student_display_fields: Mapping[str, str] | None = None,
        strict_fonts: bool = False,
    ) -> tuple[
        TypstRenderArtifact,
        DocumentVerificationReport,
        PackagedSubmissionResult,
        VerificationVerdict,
    ]:
        """Execute deterministic render -> SVG/margin/font verification -> final gate & ZIP."""
        artifact = self.bundle.typst_renderer.render(
            document,
            template,
            build_root=build_root,
            output_pdf=output_pdf,
            output_svg_dir=output_svg_dir,
            staged_assets=staged_assets or {},
            student_display_fields=student_display_fields or {},
        )
        ver = self.bundle.doc_verifier.verify(
            artifact,
            template,
            required_font_families=("Liberation Serif",) if strict_fonts else (),
        )
        packaged = self.bundle.zip_packager.package(
            pdf_path=artifact.pdf_path,
            output_zip=output_zip,
            pdf_archive_name=pdf_archive_name,
        )
        state = self.replay_state()
        g3_verdict = evaluate_semantic_gate(
            state=state,
            report_id=document.metadata.report_id,
            claims=claims,
            fragments=fragments,
            derivations=derivations,
            verifier_identity=self._actor_ref,
        )
        g4_verdict = evaluate_document_gate(
            doc=document,
            template=template,
            render_report=ver,
            state=state,
            verifier_identity=self._actor_ref,
        )
        verdict = evaluate_final_package_gate(
            state=state,
            report_id=document.metadata.report_id,
            g3_verdict=g3_verdict,
            g4_verdict=g4_verdict,
            pkg_result=packaged,
            verifier_identity=self._actor_ref,
        )
        if verdict.result != GateVerdictStatus.PASS:
            raise DomainError("FINALIZATION_BLOCKED", "; ".join(verdict.diagnostics))
        return artifact, ver, packaged, verdict

    def export_projection(self, doc: SemanticDocument) -> str:
        return export_editable_projection(doc)

    def apply_candidate_projection(
        self, current: SemanticDocument, candidate_text: str
    ) -> SemanticDocument:
        return import_candidate_projection(current, candidate_text)


def command_result_or_raise(env: ResultEnvelope) -> ResultEnvelope:
    """Helper raising DomainError if a command did not end ACCEPTED."""
    if env.status != ResultStatus.ACCEPTED:
        code = env.diagnostics[0].code if env.diagnostics else "EXECUTION_FAILURE"
        reason = env.diagnostics[0].reason if env.diagnostics else str(env.blockers)
        raise DomainError(code, reason)
    return env
