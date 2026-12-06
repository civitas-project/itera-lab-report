"""Benchmark suite covering ingest, invalidation, isolation, recovery, and packaging workflows."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

import pytest

from itera_lab_report.adapters.packaging import DeterministicZipPackager
from itera_lab_report.adapters.pdf import PdfPlumberPyPdfiumIngestor
from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.adapters.rendering import TypstRendererAdapter
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.contracts import CommandRequest, ResultStatus
from itera_lab_report.domain import AcademicPolicyStatus, CommandKind, ProtectionDomain, RiskTier
from itera_lab_report.domain.ir import (
    DocumentMetadata,
    ParagraphNode,
    SectionNode,
    SemanticDocument,
    TemplateLayer,
    TextRun,
    compose_template_config,
)
from itera_lab_report.infrastructure.clock import ManualClock, UuidIdGenerator
from itera_lab_report.plugins import BubblewrapSandboxRunner, PluginRegistry
from itera_lab_report.plugins.builtins import (
    CN_PLUGIN_ID,
    DB_PLUGIN_ID,
    register_builtin_plugins,
)
from itera_lab_report.verification import PdfSvgDocumentVerifier

if TYPE_CHECKING:
    from pathlib import Path


def _b5_tpl() -> Any:
    base = TemplateLayer(
        layer_name="itera-b5-base",
        version="1.0.0",
        fields={
            "paper_format": "B5",
            "page_width_mm": 176.0,
            "page_height_mm": 250.0,
            "margin_top_pt": 72.0,
            "margin_bottom_pt": 72.0,
            "margin_left_pt": 72.0,
            "margin_right_pt": 72.0,
            "max_table_width_mm": 125.0,
            "min_body_font_pt": 12.0,
            "body_font_family": "Liberation Serif",
            "line_leading_em": 0.75,
            "paragraph_spacing_em": 0.75,
            "required_sections": ("summary",),
        },
        overridable_fields=frozenset(),
    )
    return compose_template_config(
        template_id="bench-b5",
        version="1.0.0",
        institution_base=base,
        course_layer=TemplateLayer("c", "1.0.0", {}, frozenset()),
    )


def _sample_doc(tpl: Any, student_ref: Any) -> SemanticDocument:
    return SemanticDocument(
        ir_version="1.0.0",
        document_id="doc_bench",
        revision=1,
        template_pin=tpl.composition_digest,
        metadata=DocumentMetadata(
            report_id="rep_bench",
            course_key="computer-networks",
            module_number="1",
            title="Benchmark Synthetic Fixture",
            cover_title="Benchmark Synthetic Fixture",
            inner_title="Benchmark Synthetic Fixture",
            date_label="2026-12-02",
            session=1,
            student_protected_ref=student_ref,
            class_label="RA",
            assistants=("Asisten",),
        ),
        sections=(
            SectionNode(
                node_id="s1",
                section_key="summary",
                heading="Ringkasan",
                children=(
                    ParagraphNode("p1", (TextRun("Workload benchmark sintetis test-only."),)),
                ),
            ),
        ),
    )


@pytest.mark.benchmark
def test_bench_produce_and_verify(benchmark: Any, tmp_path: Path) -> None:
    tpl = _b5_tpl()
    db_path = tmp_path / "b.sqlite3"
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    SQLiteEventStore(db_path, cas_store=cas)
    ref = cas.stage_bytes(
        b"{}",
        domain=ProtectionDomain.SENSITIVE,
        content_type="application/json",
        now_utc="2026-12-02T00:00:00+00:00",
    ).protected_ref
    doc = _sample_doc(tpl, ref)
    renderer = TypstRendererAdapter()
    verifier = PdfSvgDocumentVerifier()
    packager = DeterministicZipPackager()

    counter = [0]

    def _run_produce() -> bool:
        counter[0] += 1
        idx = counter[0]
        art = renderer.render(
            doc,
            tpl,
            build_root=tmp_path / f"b_{idx}",
            output_pdf=tmp_path / f"out_{idx}.pdf",
            output_svg_dir=tmp_path / f"svg_{idx}",
            staged_assets={},
            student_display_fields={"name": "Bench Student", "nim": "999999075"},
        )
        ver = verifier.verify(art, tpl)
        pkg = packager.package(
            pdf_path=art.pdf_path,
            output_zip=tmp_path / f"pkg_{idx}.zip",
            pdf_archive_name="bench.pdf",
        )
        return ver.passed and pkg.pdf_digest_verified

    assert benchmark.pedantic(_run_produce, rounds=3, iterations=1, warmup_rounds=1) is True


@pytest.mark.benchmark
def test_bench_pdf_ingest(benchmark: Any, tmp_path: Path) -> None:
    tpl = _b5_tpl()
    db_path = tmp_path / "bi.sqlite3"
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    SQLiteEventStore(db_path, cas_store=cas)
    ref = cas.stage_bytes(
        b"{}",
        domain=ProtectionDomain.SENSITIVE,
        content_type="application/json",
        now_utc="2026-12-02T00:00:00+00:00",
    ).protected_ref
    doc = _sample_doc(tpl, ref)
    art = TypstRendererAdapter().render(
        doc,
        tpl,
        build_root=tmp_path / "gen_b",
        output_pdf=tmp_path / "fixture.pdf",
        output_svg_dir=tmp_path / "gen_svg",
        staged_assets={},
        student_display_fields={"name": "Bench Student", "nim": "999999075"},
    )
    ingestor = PdfPlumberPyPdfiumIngestor()

    res = benchmark.pedantic(
        lambda: ingestor.ingest_pdf(art.pdf_path, source_id="src_bench", version="1.0.0"),
        rounds=5,
        iterations=1,
        warmup_rounds=1,
    )
    assert res.page_count >= 1


@pytest.mark.benchmark
def test_bench_selective_invalidation(benchmark: Any, tmp_path: Path) -> None:
    db_path = tmp_path / "inv.sqlite3"
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    svc = AuthorityService(store, cas, ManualClock(), UuidIdGenerator())

    for cid, kind, revs, payload in [
        (
            "cw",
            CommandKind.CREATE_WORKSPACE,
            {},
            {
                "workspace_id": "ws1",
                "owner_actor": "h1",
                "grant_expires_at_utc": "2030-01-01T00:00:00+00:00",
                "active_profile_id": "linux-x86_64",
            },
        ),
        (
            "cs",
            CommandKind.CREATE_SEMESTER,
            {"workspace:ws1": 1},
            {"workspace_id": "ws1", "semester_id": "s1", "label": "2026-1"},
        ),
        (
            "cc",
            CommandKind.CREATE_COURSE_INSTANCE,
            {},
            {
                "semester_id": "s1",
                "course_instance_id": "c1",
                "course_key": "database",
                "plugin_pin": "1.0.0",
                "academic_policy": AcademicPolicyStatus.ALLOWED.value,
            },
        ),
        (
            "cr",
            CommandKind.CREATE_REPORT,
            {},
            {
                "course_instance_id": "c1",
                "report_id": "r1",
                "module_id": "m1",
                "template_version": "1.0.0",
            },
        ),
        (
            "ct1",
            CommandKind.ADD_TASK,
            {"report:r1": 1},
            {
                "report_id": "r1",
                "task_id": "t_src",
                "kind": "ingest",
                "risk": RiskTier.LOW.value,
                "dimensions": ["semantic"],
                "input_fingerprint": "fp0",
            },
        ),
        (
            "ct2",
            CommandKind.ADD_TASK,
            {"report:r1": 2},
            {
                "report_id": "r1",
                "task_id": "t_render",
                "kind": "render",
                "risk": RiskTier.LOW.value,
                "dimensions": ["render"],
                "input_fingerprint": "fp0",
            },
        ),
        (
            "cedge",
            CommandKind.ADD_DEPENDENCY,
            {"report:r1": 3},
            {
                "report_id": "r1",
                "predecessor_id": "t_src",
                "dependent_id": "t_render",
                "required": True,
                "dimensions": ["semantic"],
            },
        ),
    ]:
        assert (
            svc.submit_command(
                CommandRequest(
                    command_id=cid,
                    correlation_id="cb",
                    scope_ref="ws/ws1",
                    expected_revisions=revs,
                    command_kind=kind,
                    payload=payload,
                ),
                authenticated_actor_ref="h1",
            ).status
            == ResultStatus.ACCEPTED
        )

    seq = [0]

    def _run_inv() -> int:
        seq[0] += 1
        rep_rev = int(str(svc.get_report("r1")["revision"]))  # type: ignore[index]
        r = svc.submit_command(
            CommandRequest(
                command_id=f"inv_{seq[0]}",
                correlation_id=f"ci_{seq[0]}",
                scope_ref="ws/ws1",
                expected_revisions={"report:r1": rep_rev},
                command_kind=CommandKind.TRIGGER_INVALIDATION,
                payload={
                    "report_id": "r1",
                    "root_task_id": "t_src",
                    "dimension": "semantic",
                    "new_fingerprint": f"fp_{seq[0]}",
                },
            ),
            authenticated_actor_ref="h1",
        )
        assert r.status == ResultStatus.ACCEPTED
        return r.projection_watermark

    wm = benchmark.pedantic(_run_inv, rounds=5, iterations=1, warmup_rounds=1)
    assert wm > 0


@pytest.mark.benchmark
def test_bench_parallel_isolated_plugins_and_offline_rebuild(
    benchmark: Any,
    tmp_path: Path,
) -> None:
    reg = PluginRegistry(host_platform="linux-x86_64")
    register_builtin_plugins(reg)
    sandbox = BubblewrapSandboxRunner()
    cnt = [0]

    def _run_pair() -> tuple[str, str]:
        cnt[0] += 1
        i = cnt[0]

        def _cn() -> str:
            res = reg.invoke(
                CN_PLUGIN_ID,
                "verify_vlsm",
                attempt_id=f"a_cn_{i}",
                operation_id=f"o_cn_{i}",
                granted_capabilities=frozenset({"verify_vlsm"}),
                input_bytes={
                    "spec.json": (
                        b'{"parent_cidr":"192.0.2.0/24",'
                        b'"simulator_evidence":{"tool":"packet-tracer","config_digest":"c0ffee",'
                        b'"screenshot_ref":"pref_bench"},'
                        b'"allocations":[{"name":"A","cidr":"192.0.2.0/25","expected_hosts":100}]}'
                    )
                },
                attempt_root=tmp_path / f"cn_{i}",
                sandbox=sandbox,
            )
            return res.outcome

        def _db() -> str:
            res = reg.invoke(
                DB_PLUGIN_ID,
                "verify_sql",
                attempt_id=f"a_db_{i}",
                operation_id=f"o_db_{i}",
                granted_capabilities=frozenset({"verify_sql"}),
                input_bytes={
                    "spec.json": (
                        b'{"ddl":"CREATE TABLE t (id INTEGER PRIMARY KEY); '
                        b'INSERT INTO t VALUES (1);","query":"SELECT COUNT(*) FROM t"}'
                    )
                },
                attempt_root=tmp_path / f"db_{i}",
                sandbox=sandbox,
            )
            return res.outcome

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_cn)
            f2 = pool.submit(_db)
            return f1.result(), f2.result()

    out = benchmark.pedantic(_run_pair, rounds=3, iterations=1, warmup_rounds=1)
    assert out == ("verified", "verified")


@pytest.mark.benchmark
def test_bench_worker_resume_reconcile(benchmark: Any, tmp_path: Path) -> None:
    run_idx = [0]

    def _run_cycle() -> str:
        run_idx[0] += 1
        i = run_idx[0]
        db_path = tmp_path / f"res_{i}.sqlite3"
        cas = CasProtectedStore(tmp_path / f"cas_{i}", db_path)
        store = SQLiteEventStore(db_path, cas_store=cas)
        svc = AuthorityService(store, cas, ManualClock(), UuidIdGenerator())
        bench_artifact = cas.stage_bytes(
            b"bench-reconcile-artifact",
            domain=ProtectionDomain.WORKSPACE,
            content_type="text/plain",
            now_utc="2026-06-01T12:00:00+00:00",
        )
        for cid, kind, revs, payload in [
            (
                "cw",
                CommandKind.CREATE_WORKSPACE,
                {},
                {
                    "workspace_id": "ws1",
                    "owner_actor": "h1",
                    "grant_expires_at_utc": "2030-01-01T00:00:00+00:00",
                    "active_profile_id": "linux-x86_64",
                },
            ),
            (
                "cs",
                CommandKind.CREATE_SEMESTER,
                {"workspace:ws1": 1},
                {"workspace_id": "ws1", "semester_id": "s1", "label": "2026-1"},
            ),
            (
                "cc",
                CommandKind.CREATE_COURSE_INSTANCE,
                {},
                {
                    "semester_id": "s1",
                    "course_instance_id": "c1",
                    "course_key": "database",
                    "plugin_pin": "1.0.0",
                    "academic_policy": AcademicPolicyStatus.ALLOWED.value,
                },
            ),
            (
                "cr",
                CommandKind.CREATE_REPORT,
                {},
                {
                    "course_instance_id": "c1",
                    "report_id": "r1",
                    "module_id": "m1",
                    "template_version": "1.0.0",
                },
            ),
            (
                "ct",
                CommandKind.ADD_TASK,
                {"report:r1": 1},
                {
                    "report_id": "r1",
                    "task_id": "t1",
                    "kind": "verify",
                    "risk": RiskTier.LOW.value,
                    "dimensions": ["semantic"],
                    "input_fingerprint": "fp0",
                },
            ),
            ("crdy", CommandKind.REFRESH_TASK_READINESS, {}, {"report_id": "r1"}),
            (
                "ci",
                CommandKind.ISSUE_OPERATION_INTENT,
                {"report:r1": 3},
                {
                    "task_id": "t1",
                    "operation_id": "op1",
                    "capability_name": "verify",
                    "idempotent": False,
                },
            ),
            (
                "cc1",
                CommandKind.CLAIM_ATTEMPT,
                {"operation:op1": 1},
                {"operation_id": "op1", "attempt_id": "att1"},
            ),
            (
                "co1",
                CommandKind.SUBMIT_ATTEMPT_OUTCOME,
                {"operation:op1": 2},
                {"attempt_id": "att1", "fence_token": 1, "outcome": "unknown"},
            ),
            (
                "crec",
                CommandKind.RECONCILE_ATTEMPT,
                {"operation:op1": 3},
                {
                    "attempt_id": "att1",
                    "resolution": "verified",
                    "artifact_refs": [
                        {
                            "ref_id": bench_artifact.protected_ref.ref_id,
                            "domain": ProtectionDomain.WORKSPACE.value,
                        }
                    ],
                },
            ),
        ]:
            res = svc.submit_command(
                CommandRequest(
                    command_id=cid,
                    correlation_id="cb",
                    scope_ref="ws/ws1",
                    expected_revisions=revs,
                    command_kind=kind,
                    payload=payload,
                ),
                authenticated_actor_ref="h1",
            )
            assert res.status == ResultStatus.ACCEPTED
        return svc.replay_canonical_state().tasks["t1"].state.value

    assert benchmark.pedantic(_run_cycle, rounds=3, iterations=1, warmup_rounds=1) == "verified"


@pytest.mark.benchmark
def test_bench_offline_hermetic_rebuild(benchmark: Any, tmp_path: Path) -> None:
    tpl = _b5_tpl()
    db_path = tmp_path / "oh.sqlite3"
    cas = CasProtectedStore(tmp_path / "cas_oh", db_path)
    SQLiteEventStore(db_path, cas_store=cas)
    ref = cas.stage_bytes(
        b"{}",
        domain=ProtectionDomain.SENSITIVE,
        content_type="application/json",
        now_utc="2026-12-02T00:00:00+00:00",
    ).protected_ref
    doc = _sample_doc(tpl, ref)
    renderer = TypstRendererAdapter()
    seq = [0]

    def _rebuild() -> str:
        seq[0] += 1
        i = seq[0]
        art = renderer.render(
            doc,
            tpl,
            build_root=tmp_path / f"rb_{i}",
            output_pdf=tmp_path / f"rb_{i}.pdf",
            output_svg_dir=tmp_path / f"rb_svg_{i}",
            staged_assets={},
            student_display_fields={"name": "Bench Student", "nim": "999999075"},
        )
        return art.pdf_sha256

    digest = benchmark.pedantic(_rebuild, rounds=3, iterations=1, warmup_rounds=1)
    assert len(digest) == 64
