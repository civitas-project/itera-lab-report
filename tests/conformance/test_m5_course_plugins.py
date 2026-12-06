"""Course plugin conformance & real toolchain tests (M5 synthetic test-only fixtures)."""

from __future__ import annotations

import importlib.resources
import json
import subprocess
import zipfile
from typing import TYPE_CHECKING, Any

import defusedxml.ElementTree as Det
import pdfplumber
import pypdfium2 as pdfium
import pytest
from typer.testing import CliRunner

from itera_lab_report.adapters.diagrams import PlantUmlSvgAdapter
from itera_lab_report.adapters.packaging import DeterministicZipPackager
from itera_lab_report.adapters.persistence import CasProtectedStore, SQLiteEventStore
from itera_lab_report.adapters.rendering import TypstRendererAdapter
from itera_lab_report.application.authority_service import AuthorityService
from itera_lab_report.domain import (
    DomainError,
    ProtectionDomain,
)
from itera_lab_report.domain.ir import (
    CodeBlockNode,
    DocumentMetadata,
    FigureNode,
    ParagraphNode,
    SectionNode,
    SemanticDocument,
    TableNode,
    TextRun,
)
from itera_lab_report.infrastructure.clock import SystemClock, UuidIdGenerator
from itera_lab_report.infrastructure.host_inspect import inspect_host_workstation
from itera_lab_report.interfaces.cli.app import app as cli_app
from itera_lab_report.plugins import BubblewrapSandboxRunner, PluginRegistry
from itera_lab_report.plugins.builtins import (
    CN_PLUGIN_ID,
    DB_PLUGIN_ID,
    OOP_PLUGIN_ID,
    VlsmAllocation,
    analyze_sql_static,
    computer_networks_template_config,
    database_template_config,
    oop_template_config,
    package_oop_submission,
    register_builtin_plugins,
    verify_vlsm_plan,
)
from itera_lab_report.verification import PdfSvgDocumentVerifier

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.conformance
def test_host_workstation_inspection_is_empirical_and_honest() -> None:
    spec = inspect_host_workstation()
    assert spec.ram_total_mib > 0
    assert spec.cpu_model != ""
    assert spec.python_version.startswith("3.14")
    assert spec.typst_version is not None
    assert spec.bwrap_version is not None
    assert spec.javac_version is not None
    assert spec.java_version is not None
    assert spec.plantuml_status in (
        "offline_jar_available",
        "remote_http_wrapper_blocked",
        "local_executable",
        "absent",
    )


@pytest.mark.conformance
def test_computer_networks_plugin_b5_vlsm_overlap_wildcard_and_pdf_render(tmp_path: Path) -> None:
    # Reject overlapping subnets and invalid OSPF wildcards mathematically.
    bad_rep = verify_vlsm_plan(
        "192.0.2.0/24",
        [
            VlsmAllocation(name="LAN_A", cidr="192.0.2.0/25", expected_hosts=100),
            VlsmAllocation(
                name="LAN_B",
                cidr="192.0.2.64/26",
                expected_hosts=30,
                expected_ospf_wildcard="0.0.0.127",
            ),
        ],
        has_manual_simulator_evidence=False,
    )
    assert bad_rep.passed is False
    assert any("overlap" in v.lower() for v in bad_rep.violations)
    assert any("wildcard" in v.lower() for v in bad_rep.violations)
    assert bad_rep.external_simulator_blocker is not None

    # Accept valid VLSM allocation paired with manual simulator attestation.
    reg = PluginRegistry(host_platform="linux-x86_64")
    register_builtin_plugins(reg)
    spec_payload = {
        "parent_cidr": "192.0.2.0/24",
        "has_manual_simulator_evidence": True,
        "simulator_evidence": {
            "tool": "cisco-packet-tracer",
            "config_digest": "b" * 64,
            "screenshot_ref": "pref_sim_m5",
        },
        "allocations": [
            {
                "name": "Segment_A",
                "cidr": "192.0.2.0/25",
                "expected_hosts": 120,
                "expected_ospf_wildcard": "0.0.0.127",
            },
            {
                "name": "Segment_B",
                "cidr": "192.0.2.128/26",
                "expected_hosts": 60,
                "expected_ospf_wildcard": "0.0.0.63",
            },
        ],
    }
    exec_res = reg.invoke(
        CN_PLUGIN_ID,
        "verify_vlsm",
        attempt_id="att_cn_1",
        operation_id="op_cn_1",
        granted_capabilities=frozenset({"verify_vlsm", "verify"}),
        input_bytes={"spec.json": json.dumps(spec_payload).encode("utf-8")},
        attempt_root=tmp_path / "cn_attempt",
        sandbox=BubblewrapSandboxRunner(),
    )
    assert exec_res.outcome == "verified"
    vlsm_data = json.loads(exec_res.output_artifacts["cn_vlsm_report.json"].decode("utf-8"))
    assert len(vlsm_data["rows"]) == 2
    assert vlsm_data["rows"][0]["broadcast_address"] == "192.0.2.127"

    tpl = computer_networks_template_config()
    assert tpl.paper_format == "B5"
    db_path = tmp_path / "cn.sqlite3"
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    svc = AuthorityService(store, cas, SystemClock(), UuidIdGenerator())
    student_ref = svc.stage_protected_bytes(
        b"{}", domain=ProtectionDomain.SENSITIVE, content_type="application/json"
    ).protected_ref

    doc = SemanticDocument(
        ir_version="1.0.0",
        document_id="doc_cn_m5",
        revision=1,
        template_pin=tpl.composition_digest,
        metadata=DocumentMetadata(
            report_id="rep_cn",
            course_key="computer-networks",
            module_number="1",
            title="Test-Only VLSM Subnetting Fixture",
            cover_title="Test-Only VLSM Subnetting Fixture",
            inner_title="Test-Only VLSM Subnetting Fixture",
            date_label="2026-12-02",
            session=1,
            student_protected_ref=student_ref,
            class_label="RA",
            assistants=("Asisten Jarkom",),
        ),
        sections=(
            SectionNode(
                "s1",
                "summary",
                "Ringkasan",
                (ParagraphNode("p1", (TextRun("Fixture ok."),)),),
            ),
            SectionNode(
                "s2",
                "documentation",
                "Dokumentasi",
                (ParagraphNode("p2", (TextRun("Manual simulator verified."),)),),
            ),
            SectionNode(
                "s3",
                "tools",
                "Alat dan Bahan",
                (ParagraphNode("p3", (TextRun("Router CLI + ipaddress."),)),),
            ),
            SectionNode(
                "s4",
                "tasks",
                "Tugas",
                (
                    TableNode(
                        node_id="t_vlsm",
                        caption="Alokasi VLSM Test-Only",
                        columns_mm=(28.0, 32.0, 32.0, 28.0),
                        headers=("Segmen", "CIDR", "Broadcast", "Wildcard"),
                        rows=tuple(
                            (r["name"], r["cidr"], r["broadcast_address"], r["wildcard_mask"])
                            for r in vlsm_data["rows"]
                        ),
                    ),
                ),
            ),
            SectionNode(
                "s5",
                "references",
                "Referensi",
                (ParagraphNode("p5", (TextRun("RFC 5737."),)),),
            ),
        ),
    )
    art = TypstRendererAdapter().render(
        doc,
        tpl,
        build_root=tmp_path / "cn_build",
        output_pdf=tmp_path / "cn.pdf",
        output_svg_dir=tmp_path / "cn_svg",
        staged_assets={},
        student_display_fields={"name": "Test Student", "nim": "999999075"},
    )
    ver = PdfSvgDocumentVerifier().verify(art, tpl)
    assert ver.passed is True, (ver.errors, ver.overflow_violations)
    assert ver.paper_format == "B5"


@pytest.mark.conformance
def test_database_plugin_b5_sql_static_bwrap_sandbox_and_external_blocker(tmp_path: Path) -> None:
    _tbls, bad_static = analyze_sql_static(
        "ATTACH DATABASE '/tmp/x.db' AS x; CREATE TABLE a (id INT);"
    )
    assert any("ATTACH" in d for d in bad_static)
    assert any("PRIMARY KEY" in d for d in bad_static)

    reg = PluginRegistry(host_platform="linux-x86_64")
    register_builtin_plugins(reg)
    spec_ok = {
        "ddl": (
            "CREATE TABLE mahasiswa (id INTEGER PRIMARY KEY, angkatan INTEGER NOT NULL);"
            "CREATE TABLE nilai ("
            "  id INTEGER PRIMARY KEY,"
            "  mhs_id INTEGER NOT NULL REFERENCES mahasiswa(id),"
            "  skor INTEGER NOT NULL"
            ");"
            "INSERT INTO mahasiswa VALUES (1, 2025), (2, 2025);"
            "INSERT INTO nilai VALUES (10, 1, 95), (11, 2, 88);"
        ),
        "query": (
            "SELECT m.id, n.skor FROM mahasiswa m JOIN nilai n ON n.mhs_id = m.id ORDER BY m.id;"
        ),
    }
    res_ok = reg.invoke(
        DB_PLUGIN_ID,
        "verify_sql",
        attempt_id="att_db_ok",
        operation_id="op_db_1",
        granted_capabilities=frozenset({"verify_sql", "verify"}),
        input_bytes={"spec.json": json.dumps(spec_ok).encode("utf-8")},
        attempt_root=tmp_path / "db_ok",
        sandbox=BubblewrapSandboxRunner(),
    )
    assert res_ok.outcome == "verified", res_ok.diagnostics
    report_json = json.loads(res_ok.output_artifacts["db_sql_report.json"].decode("utf-8"))
    assert report_json["columns"] == ["id", "skor"]
    assert report_json["rows"] == [[1, 95], [2, 88]]

    # Requesting missing external DBMS daemon must surface BLK-TOOLS-EXTERNAL notice cleanly
    spec_ext = {**spec_ok, "require_external_dbms": "nonexistent_pg_daemon_binary"}
    res_ext = reg.invoke(
        DB_PLUGIN_ID,
        "verify_sql",
        attempt_id="att_db_ext",
        operation_id="op_db_2",
        granted_capabilities=frozenset({"verify_sql", "verify"}),
        input_bytes={"spec.json": json.dumps(spec_ext).encode("utf-8")},
        attempt_root=tmp_path / "db_ext",
        sandbox=BubblewrapSandboxRunner(),
    )
    assert res_ext.outcome == "failed"
    assert any("BLK-TOOLS-EXTERNAL" in d for d in res_ext.diagnostics)
    assert database_template_config().paper_format == "B5"


@pytest.mark.conformance
def test_oop_plugin_a4_bwrap_java_offline_uml_svg_and_root_java_zip(tmp_path: Path) -> None:
    # Reject unsafe PlantUML include directive fail-closed.
    uml = PlantUmlSvgAdapter()
    with pytest.raises(DomainError) as exc_uml:
        uml.render_svg("@startuml\n!include /etc/passwd\nclass Evil\n@enduml")
    assert exc_uml.value.code == "SECURITY_ERROR"

    reg = PluginRegistry(host_platform="linux-x86_64")
    register_builtin_plugins(reg)

    main_java = (
        "public class Main {\n"
        "  public static void main(String[] args) {\n"
        '    Greeter g = new Greeter("ITERA-OOP");\n'
        "    System.out.println(g.greet());\n"
        "  }\n"
        "}\n"
    )
    greeter_java = (
        "public class Greeter {\n"
        "  private final String target;\n"
        "  public Greeter(String target) { this.target = target; }\n"
        '  public String greet() { return "Hello from " + this.target; }\n'
        "}\n"
    )
    puml_src = (
        "@startuml\n"
        "class Main {\n"
        "  + main(args: String[]): void\n"
        "}\n"
        "class Greeter {\n"
        "  - target: String\n"
        "  + greet(): String\n"
        "}\n"
        "Main --> Greeter : uses\n"
        "@enduml\n"
    )

    oop_res = reg.invoke(
        OOP_PLUGIN_ID,
        "compile_run_java",
        attempt_id="att_oop_1",
        operation_id="op_oop_1",
        granted_capabilities=frozenset({"compile_run_java", "render_uml_svg", "verify"}),
        input_bytes={
            "spec.json": json.dumps(
                {
                    "main_class": "Main",
                    "sources": {"Main.java": main_java, "Greeter.java": greeter_java},
                    "puml": puml_src,
                }
            ).encode("utf-8")
        },
        attempt_root=tmp_path / "oop_attempt",
        sandbox=BubblewrapSandboxRunner(),
    )
    assert oop_res.outcome == "verified", oop_res.diagnostics
    java_run = json.loads(oop_res.output_artifacts["java_run.json"].decode("utf-8"))
    assert java_run["compiled"] is True
    assert java_run["executed"] is True
    assert "Hello from ITERA-OOP" in java_run["stdout"]
    assert "Greeter.class" in java_run["class_files"]

    svg_bytes = oop_res.output_artifacts["diagram.svg"]
    svg_root = Det.fromstring(svg_bytes)
    assert svg_root.tag.endswith("svg")

    tpl = oop_template_config()
    assert tpl.paper_format == "A4"
    db_path = tmp_path / "oop.sqlite3"
    cas = CasProtectedStore(tmp_path / "cas", db_path)
    store = SQLiteEventStore(db_path, cas_store=cas)
    svc = AuthorityService(store, cas, SystemClock(), UuidIdGenerator())
    student_ref = svc.stage_protected_bytes(
        b"{}", domain=ProtectionDomain.SENSITIVE, content_type="application/json"
    ).protected_ref
    svg_staged = svc.stage_protected_bytes(
        svg_bytes, domain=ProtectionDomain.WORKSPACE, content_type="image/svg+xml"
    )

    doc = SemanticDocument(
        ir_version="1.0.0",
        document_id="doc_oop_m5",
        revision=1,
        template_pin=tpl.composition_digest,
        metadata=DocumentMetadata(
            report_id="rep_oop",
            course_key="object-oriented-programming",
            module_number="1",
            title="Test-Only Java Encapsulation Fixture",
            cover_title="Test-Only Java Encapsulation Fixture",
            inner_title="Test-Only Java Encapsulation Fixture",
            date_label="2026-12-02",
            session=1,
            student_protected_ref=student_ref,
            class_label="RA",
            assistants=("Asisten PBO",),
        ),
        sections=(
            SectionNode(
                "s1",
                "summary",
                "Ringkasan",
                (ParagraphNode("p1", (TextRun("Fixture ok."),)),),
            ),
            SectionNode(
                "s2",
                "documentation",
                "Class Diagram",
                (
                    FigureNode(
                        node_id="fig_uml",
                        asset_ref=svg_staged.protected_ref,
                        caption="Diagram UML Kelas Test-Only (Vector SVG)",
                        alt_text="UML Class Diagram",
                        width_pct=85,
                        is_empirical_proof=False,
                    ),
                ),
            ),
            SectionNode(
                "s3",
                "tools",
                "Alat dan Bahan",
                (ParagraphNode("p3", (TextRun("OpenJDK 21 + bubblewrap."),)),),
            ),
            SectionNode(
                "s4",
                "tasks",
                "Output Program",
                (CodeBlockNode("c1", "text", "java Main", java_run["stdout"].strip()),),
            ),
            SectionNode(
                "s5",
                "references",
                "Referensi",
                (ParagraphNode("p5", (TextRun("Java SE 21 Spec."),)),),
            ),
        ),
    )

    art = TypstRendererAdapter().render(
        doc,
        tpl,
        build_root=tmp_path / "oop_build",
        output_pdf=tmp_path / "oop_a4.pdf",
        output_svg_dir=tmp_path / "oop_svg",
        staged_assets={f"assets/{svg_staged.protected_ref.ref_id}.svg": svg_bytes},
        student_display_fields={"name": "Test Student", "nim": "999999075"},
    )
    ver = PdfSvgDocumentVerifier().verify(art, tpl)
    assert ver.passed is True, (ver.errors, ver.overflow_violations)
    assert ver.paper_format == "A4"

    # Flat OOP archive contract forbids nested directories for .java files.
    with pytest.raises(DomainError) as bad_pkg:
        package_oop_submission(
            DeterministicZipPackager(),
            pdf_path=art.pdf_path,
            output_zip=tmp_path / "bad_oop.zip",
            pdf_archive_name="OOP_Test.pdf",
            java_sources={"src/Main.java": main_java.encode("utf-8")},
        )
    assert bad_pkg.value.code == "SECURITY_ERROR"

    pkg_res = package_oop_submission(
        DeterministicZipPackager(),
        pdf_path=art.pdf_path,
        output_zip=tmp_path / "OOP_Test_999999075.zip",
        pdf_archive_name="OOP_Test.pdf",
        java_sources={
            "Main.java": main_java.encode("utf-8"),
            "Greeter.java": greeter_java.encode("utf-8"),
        },
    )
    assert pkg_res.pdf_digest_verified is True
    assert pkg_res.privacy_exclusion_verified is True
    with zipfile.ZipFile(pkg_res.zip_path, "r") as zf:
        assert sorted(zf.namelist()) == ["Greeter.java", "Main.java", "OOP_Test.pdf"]


@pytest.mark.conformance
def test_builtin_plugins_listed_by_cli() -> None:
    res = CliRunner().invoke(cli_app, ["plugin", "list", "--json"])
    assert res.exit_code == 0, res.stdout
    manifests = json.loads(res.stdout)
    ids = {m["plugin_id"] for m in manifests}
    assert {CN_PLUGIN_ID, DB_PLUGIN_ID, OOP_PLUGIN_ID}.issubset(ids)


@pytest.mark.conformance
def test_shared_b5_template_banner_symmetry_monospace_scaling_and_heading_parity(
    tmp_path: Path,
) -> None:
    # Both Computer Networks and Database use the shared B5 template invariants.
    cn_tpl = computer_networks_template_config()
    db_tpl = database_template_config()
    assert cn_tpl.paper_format == "B5"
    assert db_tpl.paper_format == "B5"

    # Verify proportional inline monospace scaling inside summary-box (8.5pt) vs prose (12pt)
    # and vertical pixel symmetry inside cover banner rectangle (y=237.52..335.06pt).
    b5_bytes = (
        importlib.resources.files("itera_lab_report.resources.templates")
        .joinpath("b5.typ")
        .read_bytes()
    )
    b5_dir = tmp_path / "b5_shared_check"
    b5_dir.mkdir(parents=True, exist_ok=True)
    (b5_dir / "b5.typ").write_bytes(b5_bytes)

    def _word_char_sizes(page: Any, target_word: str) -> list[float]:
        return [
            round(float(c["size"]), 2)
            for wd in page.extract_words()
            if wd["text"] == target_word
            for c in page.chars
            if (
                abs(float(c["top"]) - float(wd["top"])) < 2
                and float(c["x0"]) >= float(wd["x0"]) - 1
            )
        ]

    def _mask_dark(px: int) -> int:
        return 255 if px < 150 else 0

    cases = [
        ("db_short", "database", "DML Lanjut: UPDATE dan DELETE"),
        (
            "cn_long",
            "computer_networks",
            "Arsitektur Jaringan Multi-Router VLSM dan OSPF Area 0 Single-Area Routing",
        ),
    ]
    for label, course_key, title_txt in cases:
        case_dir = b5_dir / label
        case_dir.mkdir(parents=True, exist_ok=True)
        typ = case_dir / "main.typ"
        pdf = case_dir / "out.pdf"
        typ.write_text(
            '#import "../b5.typ": lab-report, summary-box, comparison-table\n'
            "#show: lab-report.with(\n"
            "  session: 8,\n"
            f'  title: "{title_txt}",\n'
            '  date: "2026",\n'
            f'  course: (code: "IF25", name: "{course_key}"),\n'
            '  student: (name: "Test Student", nim: "999999075"),\n'
            '  assistants: ("Asisten 1",),\n'
            ")\n"
            "#summary-box[\n"
            "  - Perintah `UPDATE` dan `TRUNCATE TABLE` bernilai `0`.\n"
            "]\n"
            "#pagebreak()\n"
            "= Dokumentasi Praktikum\n\n"
            "Prosa normal memuat `fk_nilai_nim` dan `ON UPDATE CASCADE`.\n\n"
            "= Alat dan Bahan\n\n"
            "Daftar perangkat praktikum.\n",
            encoding="utf-8",
        )
        res = subprocess.run(
            ["typst", "compile", "--root", str(b5_dir), str(typ), str(pdf)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, res.stderr

        # Cover banner vertical ink symmetry check (rect: y=237.52..335.06pt)
        pdfium_doc = pdfium.PdfDocument(str(pdf))
        try:
            scale = 4
            crop: Any = (
                pdfium_doc[0]
                .render(scale=scale)
                .to_pil()
                .convert("L")
                .crop(
                    (
                        round(16 * scale),
                        round(237.52 * scale),
                        round(480 * scale),
                        round(335.06 * scale),
                    )
                )
            )
            bbox: tuple[int, int, int, int] | None = crop.point(_mask_dark).getbbox()
            assert bbox is not None
            _, h_px = crop.size
            top_gap_pt = float(bbox[1]) / scale
            bot_gap_pt = float(int(h_px) - bbox[3]) / scale
            assert abs(top_gap_pt - bot_gap_pt) <= 1.0, (label, top_gap_pt, bot_gap_pt)
        finally:
            pdfium_doc.close()

        # Monospace scaling & level-1 heading parity checks via pdfplumber
        with pdfplumber.open(pdf) as pdoc:
            p3_text = pdoc.pages[2].extract_text() or ""
            assert "TRUNCATE TABLE" in p3_text
            p3_mono_sizes = [
                round(float(c["size"]), 2)
                for c in pdoc.pages[2].chars
                if "Mono" in str(c.get("fontname", ""))
            ]
            p4_mono_sizes = [
                round(float(c["size"]), 2)
                for c in pdoc.pages[3].chars
                if "Mono" in str(c.get("fontname", ""))
            ]
            assert p3_mono_sizes
            assert p4_mono_sizes
            assert max(p3_mono_sizes) < min(p4_mono_sizes)
            assert abs(p3_mono_sizes[0] - 8.5 * 0.72) <= 0.1
            assert abs(p4_mono_sizes[0] - 12.0 * 0.72) <= 0.1

            p4_text = pdoc.pages[3].extract_text() or ""
            assert "ON UPDATE CASCADE" in p4_text
            doc_heading_sizes = _word_char_sizes(pdoc.pages[3], "Dokumentasi")
            tools_heading_sizes = _word_char_sizes(pdoc.pages[3], "Alat")
            assert doc_heading_sizes
            assert tools_heading_sizes
            assert doc_heading_sizes[0] == tools_heading_sizes[0] == 18.0
