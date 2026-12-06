"""Remediation regression tests for temp.md Phase 4 (academic correctness)."""

from __future__ import annotations

import json
from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest

from itera_lab_report.contracts.worker import PluginManifestContract, PluginTier
from itera_lab_report.domain.dag import TaskNode
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
from itera_lab_report.domain.ir import (
    DocumentMetadata,
    FigureNode,
    ParagraphNode,
    SectionNode,
    SemanticDocument,
    TextRun,
    validate_semantic_document,
)
from itera_lab_report.domain.scopes import Report
from itera_lab_report.domain.state import CanonicalState, EvidenceRecord
from itera_lab_report.domain.values import AcademicPolicyStatus, ReportState, RiskTier, TaskState
from itera_lab_report.governance.gates import (
    GateKind,
    GateVerdictStatus,
    VerificationVerdict,
    evaluate_final_package_gate,
)
from itera_lab_report.plugins.builtins.computer_networks import (
    CN_PLUGIN_ID,
    computer_networks_template_config,
    handle_cn_plugin,
    verify_vlsm_plan,
)
from itera_lab_report.plugins.builtins.database import (
    analyze_sql_static,
    verify_sql_in_sandbox,
)
from itera_lab_report.plugins.builtins.object_oriented_programming import handle_oop_plugin
from itera_lab_report.plugins.registry import (
    PluginExecutionResult,
    PluginInvocationContext,
    PluginRegistry,
)
from itera_lab_report.ports.isolation import SandboxExecutionResult, SandboxExecutionSpec
from itera_lab_report.ports.pipeline import PackagedSubmissionResult

if TYPE_CHECKING:
    from pathlib import Path


def _doc(*, evidence_id: str | None = "ev_missing", claim_ids: tuple[str, ...] = ()):
    tpl = computer_networks_template_config()
    ref = ProtectedRef(ref_id="pref_fig1", domain=ProtectionDomain.WORKSPACE)
    return tpl, SemanticDocument(
        ir_version="1.0.0",
        document_id="doc_remed",
        revision=1,
        template_pin=tpl.composition_digest,
        metadata=DocumentMetadata(
            report_id="rep1",
            course_key="computer-networks",
            module_number="1",
            title="Remediation Fixture",
            cover_title="Remediation Fixture",
            inner_title="Remediation Fixture",
            date_label="Desember 2026",
            session=1,
            student_protected_ref=ref,
            class_label="RA",
            assistants=("Asisten",),
        ),
        sections=(
            SectionNode(
                node_id="s_sum",
                section_key="summary",
                heading="Ringkasan",
                children=(
                    ParagraphNode(
                        node_id="p1",
                        runs=(TextRun(text="Fixture remediation."),),
                        claim_ids=claim_ids,
                    ),
                ),
            ),
            SectionNode(
                node_id="s_doc",
                section_key="documentation",
                heading="Dokumentasi",
                children=(
                    FigureNode(
                        node_id="fig1",
                        asset_ref=ref,
                        caption="Bukti fixture",
                        alt_text="Fixture",
                        width_pct=80,
                        is_empirical_proof=True,
                        evidence_id=evidence_id,
                    ),
                ),
            ),
            SectionNode(
                node_id="s_tools",
                section_key="tools",
                heading="Alat",
                children=(ParagraphNode(node_id="p2", runs=(TextRun(text="Alat fixture."),)),),
            ),
            SectionNode(
                node_id="s_tasks",
                section_key="tasks",
                heading="Tugas",
                children=(ParagraphNode(node_id="p3", runs=(TextRun(text="Tugas fixture."),)),),
            ),
            SectionNode(
                node_id="s_refs",
                section_key="references",
                heading="Referensi",
                children=(ParagraphNode(node_id="p4", runs=(TextRun(text="Referensi fixture."),)),),
            ),
        ),
    )


@pytest.mark.conformance
def test_ir_empirical_figure_unknown_evidence_fails_closed_with_empty_registry() -> None:
    tpl, doc = _doc(evidence_id="ev_missing")
    errors = validate_semantic_document(doc, tpl)
    assert any("ev_missing" in e and "evidence" in e.lower() for e in errors), errors

    # With a populated registry containing the evidence, the reference resolves.
    ref = ProtectedRef(ref_id="pref_fig1", domain=ProtectionDomain.WORKSPACE)
    ev = EvidenceRecord(
        evidence_id="ev_missing",
        report_id="rep1",
        task_id="t1",
        evidence_kind="screenshot",
        capture_origin="operator",
        protected_ref=ref,
        verified=True,
    )
    errors_ok = validate_semantic_document(doc, tpl, known_evidences={"ev_missing": ev})
    assert not any("ev_missing" in e for e in errors_ok), errors_ok


@pytest.mark.conformance
def test_ir_claim_reference_unknown_fails_closed_with_empty_registry() -> None:
    tpl, doc = _doc(evidence_id=None, claim_ids=("cl_ghost",))
    # empirical figure without evidence_id also errors; isolate claim error presence
    errors = validate_semantic_document(doc, tpl)
    assert any("cl_ghost" in e for e in errors), errors
    errors_ok = validate_semantic_document(doc, tpl, known_claim_ids=frozenset({"cl_ghost"}))
    assert not any("cl_ghost" in e for e in errors_ok), errors_ok


def _verdict(*, gate: GateKind, target: str, rev: int) -> VerificationVerdict:
    return VerificationVerdict(
        gate=gate,
        target_id=target,
        target_revision=rev,
        scope=f"report:{target}",
        method="fixture",
        risk=RiskTier.HIGH,
        verifier_identity="verifier1",
        verifier_type="deterministic",
        sources=(),
        evidences=(),
        result=GateVerdictStatus.PASS,
    )


@pytest.mark.unit
def test_g5_rejects_stale_or_foreign_gate_verdicts(tmp_path: Path) -> None:
    rep = Report(
        report_id="rep1",
        course_instance_id="c1",
        semester_id="s1",
        workspace_id="ws1",
        module_id="mod1",
        state=ReportState.DRAFT,
        template_version="1.0.0",
        policy_status=AcademicPolicyStatus.ALLOWED,
        revision=3,
    )
    task = TaskNode(
        task_id="t1",
        report_id="rep1",
        kind="verify",
        state=TaskState.VERIFIED,
        risk=RiskTier.LOW,
        affected_by_dimensions=frozenset(),
        input_fingerprint="fp1",
        revision=1,
    )
    state = CanonicalState(
        reports=MappingProxyType({"rep1": rep}),
        tasks=MappingProxyType({"t1": task}),
    )
    pkg = PackagedSubmissionResult(
        zip_path=tmp_path / "x.zip",
        zip_sha256="0" * 64,
        included_entries=("rep1.pdf",),
        pdf_digest_verified=True,
        privacy_exclusion_verified=True,
    )
    # Stale G3: bound to revision 2 while report is at revision 3.
    stale = evaluate_final_package_gate(
        state=state,
        report_id="rep1",
        g3_verdict=_verdict(gate=GateKind.G3_SEMANTIC, target="rep1", rev=2),
        g4_verdict=_verdict(gate=GateKind.G4_DOCUMENT, target="doc_rep1", rev=3),
        pkg_result=pkg,
        verifier_identity="verifier1",
        expected_document_id="doc_rep1",
        expected_document_revision=3,
    )
    assert stale.result != GateVerdictStatus.PASS, stale.diagnostics

    # Foreign G3: bound to another report.
    foreign = evaluate_final_package_gate(
        state=state,
        report_id="rep1",
        g3_verdict=_verdict(gate=GateKind.G3_SEMANTIC, target="rep_other", rev=3),
        g4_verdict=_verdict(gate=GateKind.G4_DOCUMENT, target="doc_rep1", rev=3),
        pkg_result=pkg,
        verifier_identity="verifier1",
        expected_document_id="doc_rep1",
        expected_document_revision=3,
    )
    assert foreign.result != GateVerdictStatus.PASS, foreign.diagnostics

    # Correctly bound verdicts pass.
    good = evaluate_final_package_gate(
        state=state,
        report_id="rep1",
        g3_verdict=_verdict(gate=GateKind.G3_SEMANTIC, target="rep1", rev=3),
        g4_verdict=_verdict(gate=GateKind.G4_DOCUMENT, target="doc_rep1", rev=3),
        pkg_result=pkg,
        verifier_identity="verifier1",
        expected_document_id="doc_rep1",
        expected_document_revision=3,
    )
    assert good.result == GateVerdictStatus.PASS, good.diagnostics


@pytest.mark.conformance
def test_cn_empty_vlsm_plan_never_passes() -> None:
    rep = verify_vlsm_plan("192.0.2.0/24", [], has_manual_simulator_evidence=True)
    assert rep.passed is False
    assert any("empty" in v.lower() for v in rep.violations), rep.violations


@pytest.mark.conformance
def test_cn_boolean_attestation_alone_is_not_simulator_evidence(tmp_path: Path) -> None:
    input_dir = tmp_path / "in"
    input_dir.mkdir()
    spec = {
        "parent_cidr": "192.0.2.0/24",
        "has_manual_simulator_evidence": True,
        "allocations": [{"name": "A", "cidr": "192.0.2.0/25", "expected_hosts": 10}],
    }
    (input_dir / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    ctx = PluginInvocationContext(
        attempt_id="a1",
        operation_id="o1",
        capability_name="verify_vlsm",
        tier=PluginTier.TIER_0_NATIVE,
        input_dir=input_dir,
        work_dir=tmp_path / "work",
        sandbox=None,
    )
    res = handle_cn_plugin(ctx)
    assert res.outcome == "failed", res.diagnostics

    # With concrete simulator evidence content staged, verification may pass.
    spec2 = {
        **spec,
        "simulator_evidence": {
            "tool": "cisco-packet-tracer",
            "config_digest": "a" * 64,
            "screenshot_ref": "pref_sim1",
        },
    }
    (input_dir / "spec.json").write_text(json.dumps(spec2), encoding="utf-8")
    res2 = handle_cn_plugin(ctx)
    assert res2.outcome == "verified", res2.diagnostics


class _FakeSandbox:
    def __init__(self, stdout: bytes = b"{}", returncode: int = 0) -> None:
        self._stdout = stdout
        self._returncode = returncode

    def run(self, spec: SandboxExecutionSpec) -> SandboxExecutionResult:
        _ = spec
        return SandboxExecutionResult(
            returncode=self._returncode,
            stdout=self._stdout,
            stderr=b"",
            timed_out=False,
            truncated=False,
            sandbox_kind="fake",
        )


@pytest.mark.conformance
def test_db_static_paren_check_ignores_strings_and_comments() -> None:
    _t, diags = analyze_sql_static("SELECT '((', 'x)'; -- (( comment\nSELECT 1;")
    assert not any("Unbalanced" in d for d in diags), diags
    _t2, diags2 = analyze_sql_static("CREATE TABLE t (id INT;")
    assert any("Unbalanced" in d for d in diags2), diags2


@pytest.mark.conformance
def test_db_empty_spec_rejected_and_cells_keep_types(tmp_path: Path) -> None:
    sandbox = _FakeSandbox(stdout=b'{"cols": ["id", "skor"], "rows": [[1, 95], [2, null]]}')
    empty = verify_sql_in_sandbox(
        ddl_and_seed_sql="", verification_query="", sandbox=sandbox, work_dir=tmp_path
    )
    assert empty.passed is False

    ok = verify_sql_in_sandbox(
        ddl_and_seed_sql="CREATE TABLE t (id INTEGER PRIMARY KEY, skor INTEGER);",
        verification_query="SELECT id, skor FROM t;",
        sandbox=sandbox,
        work_dir=tmp_path,
    )
    assert ok.passed is True, ok.diagnostics
    assert ok.query_rows == ((1, 95), (2, None)), ok.query_rows


@pytest.mark.conformance
def test_db_external_binary_presence_is_not_execution_proof(tmp_path: Path) -> None:
    sandbox = _FakeSandbox(stdout=b'{"cols": ["id"], "rows": [[1]]}')
    res = verify_sql_in_sandbox(
        ddl_and_seed_sql="CREATE TABLE t (id INTEGER PRIMARY KEY);",
        verification_query="SELECT id FROM t;",
        sandbox=sandbox,
        work_dir=tmp_path,
        require_external_dbms="python3",  # exists on host; proves nothing about MySQL/PG
    )
    assert res.passed is False
    assert res.external_dbms_notice is not None
    assert "BLK-TOOLS-EXTERNAL" in res.external_dbms_notice


@pytest.mark.conformance
def test_oop_empty_spec_is_failed_not_verified(tmp_path: Path) -> None:
    input_dir = tmp_path / "in"
    input_dir.mkdir()
    (input_dir / "spec.json").write_text("{}", encoding="utf-8")
    ctx = PluginInvocationContext(
        attempt_id="a1",
        operation_id="o1",
        capability_name="compile_run_java",
        tier=PluginTier.TIER_1_ISOLATED,
        input_dir=input_dir,
        work_dir=tmp_path / "work",
        sandbox=_FakeSandbox(),
    )
    res = handle_oop_plugin(ctx)
    assert res.outcome == "failed", res.diagnostics


@pytest.mark.conformance
def test_registry_converts_handler_domain_error_to_failed_result(tmp_path: Path) -> None:
    from itera_lab_report.domain.values import canonical_sha256_hex

    reg = PluginRegistry(host_platform="linux-x86_64")

    def _boom(ctx: PluginInvocationContext) -> object:
        _ = ctx
        raise DomainError("VALIDATION_ERROR", "bad spec")

    manifest = PluginManifestContract(
        plugin_id="p_boom",
        version="1.0.0",
        api_version="1.0.0",
        plugin_hash=canonical_sha256_hex({"p": "boom"}),
        course_keys=("database",),
        tier=PluginTier.TIER_0_NATIVE,
        requested_capabilities=("verify",),
        supported_platforms=("linux-x86_64",),
    )
    reg.register(manifest, _boom)  # type: ignore[arg-type]
    res = reg.invoke(
        "p_boom",
        "verify",
        attempt_id="a1",
        operation_id="o1",
        granted_capabilities=frozenset({"verify"}),
        input_bytes={"spec.json": b"{}"},
        attempt_root=tmp_path / "att_boom",
    )
    assert res.outcome == "failed"
    assert CN_PLUGIN_ID  # import sanity anchor


@pytest.mark.conformance
def test_b10_tier0_handler_wall_clock_enforced(tmp_path: Path) -> None:
    import time

    from itera_lab_report.contracts.worker import ResourceLimits
    from itera_lab_report.domain.values import canonical_sha256_hex as _csh

    def _slow(ctx: PluginInvocationContext) -> PluginExecutionResult:
        _ = ctx
        time.sleep(2.0)
        return PluginExecutionResult(
            plugin_id="p_slow0", capability_name="verify", outcome="verified"
        )

    reg = PluginRegistry(host_platform="linux-x86_64")
    manifest = PluginManifestContract(
        plugin_id="p_slow0",
        version="1.0.0",
        api_version="1.0.0",
        plugin_hash=_csh({"p": "slow0"}),
        course_keys=("database",),
        tier=PluginTier.TIER_0_NATIVE,
        requested_capabilities=("verify",),
        supported_platforms=("linux-x86_64",),
        resource_limits=ResourceLimits(max_wall_seconds=0.2),
    )
    reg.register(manifest, _slow)  # type: ignore[arg-type]
    res = reg.invoke(
        "p_slow0",
        "verify",
        attempt_id="a_slow",
        operation_id="o_slow",
        granted_capabilities=frozenset({"verify"}),
        input_bytes={},
        attempt_root=tmp_path / "att_slow0",
    )
    assert res.outcome == "failed"
    assert any("wall-clock" in d for d in res.diagnostics), res.diagnostics


@pytest.mark.conformance
def test_b10_missing_prlimit_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil as _shutil

    from itera_lab_report.plugins.isolation import validate_sandbox_prereqs

    real_which = _shutil.which

    def _which(cmd: str) -> str | None:
        if cmd == "prlimit":
            return None
        return real_which(cmd)

    monkeypatch.setattr("itera_lab_report.plugins.isolation.shutil.which", _which)
    with pytest.raises(DomainError) as exc:
        validate_sandbox_prereqs()
    assert exc.value.code == "TOOL_MISSING"
