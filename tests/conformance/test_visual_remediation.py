"""Visual remediation regressions (VIS-xxx): typography, strict fonts, logos, blank pages.

See VISUAL_REMEDIATION_LEDGER.md. Template files are protected design artifacts:
test_template_hashes_preserved guards them.
"""

from __future__ import annotations

import hashlib
import struct
import zlib
from typing import TYPE_CHECKING

import pytest
from typer.testing import CliRunner

from itera_lab_report.adapters.rendering import TypstRendererAdapter
from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
from itera_lab_report.domain.ir import (
    DocumentMetadata,
    FigureNode,
    ParagraphNode,
    SectionNode,
    SemanticDocument,
    TextRun,
)
from itera_lab_report.plugins.builtins.computer_networks import computer_networks_template_config
from itera_lab_report.plugins.builtins.database import database_template_config
from itera_lab_report.plugins.builtins.object_oriented_programming import oop_template_config
from itera_lab_report.verification import PdfSvgDocumentVerifier
from itera_lab_report.verification.document_verifier import embedded_font_names

if TYPE_CHECKING:
    from pathlib import Path

    from itera_lab_report.domain.ir import ComposedTemplate


def _png(width: int, height: int) -> bytes:
    """Solid RGB PNG fixture bytes (valid CRCs, wide aspect for screenshots)."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x40\x80\xc0" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


_BODY = (
    "Praktikum ini mengonfigurasi dua router dan memverifikasi adjacency "
    "serta kemampuan memilih ulang jalur ketika topologi berubah."
)


def _doc(
    tpl: ComposedTemplate,
    *,
    course_key: str = "computer-networks",
    title: str = "Laporan Fixture Visual",
    members: tuple[str, ...] = (),
    assistants: tuple[str, ...] = ("Asisten Fixture",),
    extra_children: dict[str, tuple[object, ...]] | None = None,
) -> SemanticDocument:
    ref = ProtectedRef(ref_id="pref_visual_fixture", domain=ProtectionDomain.SENSITIVE)
    sections = []
    for key in ("summary", "documentation", "tools", "tasks", "references"):
        children: list[object] = [ParagraphNode(node_id=f"p_{key}", runs=(TextRun(text=_BODY),))]
        if extra_children and key in extra_children:
            children.extend(extra_children[key])
        sections.append(
            SectionNode(
                node_id=f"s_{key}",
                section_key=key,
                heading=key.capitalize(),
                children=tuple(children),  # type: ignore[arg-type]
            )
        )
    return SemanticDocument(
        ir_version="1.0.0",
        document_id="doc_visual",
        revision=1,
        template_pin=tpl.composition_digest,
        metadata=DocumentMetadata(
            report_id="rep_visual",
            course_key=course_key,
            module_number="11",
            title=title,
            cover_title=title,
            inner_title=title,
            date_label="Desember 2026",
            session=11,
            student_protected_ref=ref,
            class_label="RA",
            assistants=assistants,
            members=members,
        ),
        sections=tuple(sections),
    )


def _render(tmp_path: Path, tpl: ComposedTemplate, doc: SemanticDocument, **kwargs: object):
    return TypstRendererAdapter().render(
        doc,
        tpl,
        build_root=tmp_path / "build",
        output_pdf=tmp_path / "out.pdf",
        output_svg_dir=tmp_path / "svg",
        staged_assets=kwargs.get("staged_assets", {}),  # type: ignore[arg-type]
        student_display_fields={"name": "Fixture Student", "nim": "999999075"},
        font_dirs=kwargs.get("font_dirs", ()),  # type: ignore[arg-type]
        ignore_system_fonts=bool(kwargs.get("ignore_system_fonts", False)),
    )


@pytest.mark.conformance
def test_template_hashes_preserved() -> None:
    import importlib.resources

    expected = {
        "b5.typ": "2e7ce2c545f1aef9250949111e3af919a42197e7a02e89b28e7fca2967de1578",
        "a4.typ": "c886cddc94745e0ee23d93aa1b129f595c342ea29a636c69c3e7de9c69684ed8",
    }
    root = importlib.resources.files("itera_lab_report.resources.templates")
    for name, digest in expected.items():
        data = root.joinpath(name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest, name


@pytest.mark.conformance
def test_plugin_body_font_primaries_match_template_design() -> None:
    # VIS-001: Python primaries must mirror the template-file design heads
    # (DOCX Normal = Garamond for B5; a4.typ head = Times New Roman for A4).
    assert computer_networks_template_config().body_font_family == "Garamond"
    assert database_template_config().body_font_family == "Garamond"
    assert oop_template_config().body_font_family == "Times New Roman"


@pytest.mark.conformance
def test_b5_body_font_family_reaches_typst_and_pdf(tmp_path: Path) -> None:
    tpl = computer_networks_template_config(course_fields={"body_font_family": "DejaVu Serif"})
    assert tpl.body_font_family == "DejaVu Serif"
    art = _render(tmp_path, tpl, _doc(tpl))
    main_typ = art.generated_typst_entry.read_text(encoding="utf-8")
    assert "body-font:" in main_typ
    assert '"DejaVu Serif"' in main_typ.split("body-font:", 1)[1].split(",", 1)[0]
    assert "dejavuserif" in embedded_font_names(art.pdf_path)


@pytest.mark.conformance
def test_a4_body_font_family_reaches_typst(tmp_path: Path) -> None:
    tpl = oop_template_config(course_fields={"body_font_family": "DejaVu Serif"})
    assert tpl.body_font_family == "DejaVu Serif"
    doc = _doc(tpl, course_key="object-oriented-programming")
    art = _render(tmp_path, tpl, doc)
    main_typ = art.generated_typst_entry.read_text(encoding="utf-8")
    assert "body-font:" in main_typ
    assert '"DejaVu Serif"' in main_typ.split("body-font:", 1)[1].split(",", 1)[0]
    report = PdfSvgDocumentVerifier().verify(art, tpl)
    assert report.passed, report.errors + report.overflow_violations


@pytest.mark.conformance
def test_sdk_required_font_families_derived_from_template() -> None:
    from itera_lab_report.interfaces.sdk.client import required_font_families_for_template

    tpl = computer_networks_template_config(course_fields={"body_font_family": "DejaVu Serif"})
    assert required_font_families_for_template(tpl, strict_fonts=True) == ("DejaVu Serif",)
    assert required_font_families_for_template(tpl, strict_fonts=False) == ()


@pytest.mark.conformance
def test_cli_produce_exposes_font_and_logo_options() -> None:
    from itera_lab_report.interfaces.cli.app import app as cli_app

    result = CliRunner().invoke(cli_app, ["produce", "--help"])
    assert result.exit_code == 0, result.stdout
    for flag in ("--font-dir", "--logo-dir", "--strict-fonts"):
        assert flag in result.stdout, result.stdout


@pytest.mark.conformance
def test_stage_logo_assets_maps_cleared_files(tmp_path: Path) -> None:
    from itera_lab_report.interfaces.cli.app import stage_logo_assets

    logo_dir = tmp_path / "logos"
    logo_dir.mkdir()
    (logo_dir / "logo-itera.png").write_bytes(_png(16, 16))
    (logo_dir / "logo-fti.png").write_bytes(_png(16, 16))
    staged = stage_logo_assets(logo_dir)
    assert set(staged) == {
        "assets/logos/logo-itera.png",
        "assets/logos/logo-fti.png",
    }
    assert stage_logo_assets(None) == {}


@pytest.mark.conformance
def test_verifier_detects_blank_body_page(tmp_path: Path) -> None:
    import pypdfium2 as pdfium

    tpl = computer_networks_template_config()
    art = _render(tmp_path, tpl, _doc(tpl))
    src = pdfium.PdfDocument(str(art.pdf_path))
    new_doc = pdfium.PdfDocument.new()
    new_doc.import_pages(src)
    new_doc.new_page(498.9, 708.7)  # appended blank B5 page
    blank_pdf = tmp_path / "blank.pdf"
    new_doc.save(str(blank_pdf))
    new_doc.close()
    src.close()
    from dataclasses import replace as dc_replace

    crafted = dc_replace(art, pdf_path=blank_pdf)
    report = PdfSvgDocumentVerifier().verify(crafted, tpl)
    assert report.passed is False
    assert any("blank" in e.lower() for e in report.errors), report.errors


@pytest.mark.conformance
def test_missing_font_reported_when_system_fonts_ignored(tmp_path: Path) -> None:
    tpl = computer_networks_template_config(course_fields={"body_font_family": "DejaVu Serif"})
    art = _render(tmp_path, tpl, _doc(tpl), ignore_system_fonts=True)
    report = PdfSvgDocumentVerifier().verify(
        art, tpl, required_font_families=(tpl.body_font_family,)
    )
    assert tpl.body_font_family in report.missing_fonts, report.missing_fonts
    assert report.passed is False


@pytest.mark.conformance
def test_long_title_names_and_group_render_without_trim_overflow(tmp_path: Path) -> None:
    tpl = computer_networks_template_config()
    long_title = (
        "Routing MikroTik Konfigurasi OSPF Dinamis pada Dua Router "
        "dengan Verifikasi Adjacency dan Analisis Kegagalan Rute"
    )
    members = tuple(f"Anggota Kelompok Dengan Nama Panjang {i} (12414010{i})" for i in range(8))
    assistants = ("Asisten Satu", "Asisten Dua", "Asisten Tiga")
    doc = _doc(tpl, title=long_title, members=members, assistants=assistants)
    art = _render(
        tmp_path,
        tpl,
        doc,
    )
    report = PdfSvgDocumentVerifier().verify(art, tpl)
    assert report.passed, report.errors + report.overflow_violations + report.placeholder_violations


@pytest.mark.conformance
def test_consecutive_screenshots_render_and_verify(tmp_path: Path) -> None:
    tpl = computer_networks_template_config()
    figures = tuple(
        FigureNode(
            node_id=f"fig_{i}",
            asset_ref=ProtectedRef(ref_id=f"pref_shot{i}", domain=ProtectionDomain.WORKSPACE),
            caption=f"Tangkapan layar pengujian ke-{i} dari terminal router",
            alt_text="Screenshot terminal",
            width_pct=85,
        )
        for i in (1, 2, 3)
    )
    doc = _doc(tpl, extra_children={"documentation": figures})
    staged = {f"assets/pref_shot{i}.png": _png(64, 32) for i in (1, 2, 3)}
    art = _render(tmp_path, tpl, doc, staged_assets=staged)
    report = PdfSvgDocumentVerifier().verify(art, tpl)
    assert report.passed, report.errors + report.overflow_violations
    import pdfplumber

    with pdfplumber.open(str(art.pdf_path)) as pdf:
        image_count = sum(len(p.images) for p in pdf.pages)
    assert image_count >= 3


@pytest.mark.conformance
def test_renderer_sees_user_fonts_via_home_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # VIS-011: production renders run Typst with a cleaned environment.
    # Dropping HOME made per-user fonts (e.g. ~/.local/share/fonts/Garamond)
    # invisible to Typst even though a direct `typst compile` finds them,
    # so institutional primaries silently fell back. The renderer must
    # propagate HOME (profile: allow_local_user_font_dirs = true).
    import shutil
    from pathlib import Path as _Path

    user_font = _Path.home() / ".local" / "share" / "fonts" / "GARA.TTF"
    if not user_font.is_file():
        pytest.skip("host Garamond user font fixture not available")
    fake_home = tmp_path / "home"
    font_dir = fake_home / ".local" / "share" / "fonts"
    font_dir.mkdir(parents=True)
    shutil.copy(user_font, font_dir / "GARA.TTF")
    monkeypatch.setenv("HOME", str(fake_home))
    tpl = computer_networks_template_config()
    art = _render(tmp_path / "work", tpl, _doc(tpl))
    assert "garamond" in embedded_font_names(art.pdf_path)


@pytest.mark.conformance
def test_cli_verification_failure_reasons_include_missing_fonts() -> None:
    # Reviewer Important-2: a strict-fonts failure must name the missing
    # family instead of collapsing to a generic message.
    from itera_lab_report.interfaces.cli.app import verification_failure_reasons
    from itera_lab_report.ports.pipeline import DocumentVerificationReport

    report = DocumentVerificationReport(
        passed=False,
        page_count=3,
        paper_format="B5",
        checked_anchors={},
        overflow_violations=(),
        placeholder_violations=(),
        missing_fonts=("Garamond",),
        errors=(),
    )
    reasons = verification_failure_reasons(report)
    assert any("Garamond" in r for r in reasons), reasons


@pytest.mark.conformance
def test_verifier_blank_cover_page_is_not_flagged(tmp_path: Path) -> None:
    import pypdfium2 as pdfium

    tpl = computer_networks_template_config()
    art = _render(tmp_path, tpl, _doc(tpl))
    src = pdfium.PdfDocument(str(art.pdf_path))
    new_doc = pdfium.PdfDocument.new()
    new_doc.import_pages(src, pages=list(range(1, len(src))))
    new_doc.new_page(498.9, 708.7, index=0)
    blank_cover_pdf = tmp_path / "blank_cover.pdf"
    new_doc.save(str(blank_cover_pdf))
    new_doc.close()
    src.close()
    from dataclasses import replace as dc_replace

    crafted = dc_replace(art, pdf_path=blank_cover_pdf)
    report = PdfSvgDocumentVerifier().verify(crafted, tpl)
    assert not any("blank" in e.lower() for e in report.errors), report.errors


@pytest.mark.e2e
def test_cli_produce_logo_dir_and_strict_fonts_threading(tmp_path: Path) -> None:
    # Reviewer Important-1 (CLI): real CLI produce with staged logos and
    # strict fonts must thread through to the renderer/verifier. Strict
    # mode legitimately fails closed on hosts without Garamond, so probe
    # font availability with a real render first and skip elsewhere.
    probe_tpl = computer_networks_template_config()
    probe = _render(tmp_path / "probe", probe_tpl, _doc(probe_tpl))
    if "garamond" not in embedded_font_names(probe.pdf_path):
        pytest.skip("Garamond not available on this host; strict CLI produce would fail closed")

    from itera_lab_report.interfaces.cli.app import app as cli_app

    runner = CliRunner()
    data_dir = tmp_path / "data"
    steps = [
        ["init", "--workspace-id", "ws1", "--data-dir", str(data_dir), "--json"],
        [
            "workspace",
            "semester-add",
            "--workspace-id",
            "ws1",
            "--semester-id",
            "sem1",
            "--label",
            "2026-1",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
        [
            "workspace",
            "course-add",
            "--semester-id",
            "sem1",
            "--course-id",
            "c_cn",
            "--course-key",
            "computer-networks",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
        [
            "report",
            "create",
            "--course-id",
            "c_cn",
            "--report-id",
            "rep1",
            "--module-id",
            "mod11",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    ]
    for argv in steps:
        result = runner.invoke(cli_app, argv)
        assert result.exit_code == 0, (argv, result.stdout, result.stderr)

    logo_dir = tmp_path / "logos"
    logo_dir.mkdir()
    for name in ("logo-itera.png", "logo-fti.png", "logo-if.png"):
        (logo_dir / name).write_bytes(_png(64, 32))
    out_dir = tmp_path / "dist"
    res = runner.invoke(
        cli_app,
        [
            "produce",
            "--report-id",
            "rep1",
            "--title",
            "Modul Visual Threading",
            "--student-name",
            "Fixture Student",
            "--student-nim",
            "999999075",
            "--assistant",
            "Asisten Fixture",
            "--out-dir",
            str(out_dir),
            "--logo-dir",
            str(logo_dir),
            "--strict-fonts",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.stdout
    import pdfplumber

    with pdfplumber.open(str(out_dir / "rep1.pdf")) as pdf:
        assert len(pdf.pages[0].images) >= 3


@pytest.mark.conformance
def test_sdk_produce_strict_fonts_threading(tmp_path: Path) -> None:
    # Reviewer Important-1 (SDK): spy-through wrapper records the exact
    # required_font_families handed to the real verifier; rendering and
    # verification still execute for real. Empty claims make G3 fail after
    # verification, which is expected and asserted separately.
    from itera_lab_report.domain.errors import DomainError
    from itera_lab_report.interfaces.sdk.client import IteraLabReportClient

    tpl = computer_networks_template_config(course_fields={"body_font_family": "DejaVu Serif"})
    client = IteraLabReportClient.from_data_dir(tmp_path / "data")
    seen: dict[str, object] = {}
    real_verify = client.bundle.doc_verifier.verify

    def spy(artifact: object, template: object, **kwargs: object) -> object:
        seen.update(kwargs)
        return real_verify(artifact, template, **kwargs)  # type: ignore[arg-type]

    client.bundle.doc_verifier.verify = spy  # type: ignore[method-assign]
    with pytest.raises(DomainError):
        client.produce_verified_report(
            document=_doc(tpl),
            template=tpl,
            claims=(),
            fragments={},
            derivations={},
            build_root=tmp_path / "build",
            output_pdf=tmp_path / "out.pdf",
            output_svg_dir=tmp_path / "svg",
            output_zip=tmp_path / "out.zip",
            pdf_archive_name="rep_visual.pdf",
            student_display_fields={"name": "Fixture Student", "nim": "999999075"},
            strict_fonts=True,
        )
    assert seen.get("required_font_families") == ("DejaVu Serif",), seen


@pytest.mark.conformance
def test_cover_logo_staging_places_image_on_page1(tmp_path: Path) -> None:
    tpl = computer_networks_template_config()
    art = _render(
        tmp_path,
        tpl,
        _doc(tpl),
        staged_assets={"assets/logos/logo-itera.png": _png(16, 16)},
    )
    main_typ = art.generated_typst_entry.read_text(encoding="utf-8")
    assert "logo-itera:" in main_typ
    import pdfplumber

    with pdfplumber.open(str(art.pdf_path)) as pdf:
        assert len(pdf.pages[0].images) >= 1
    report = PdfSvgDocumentVerifier().verify(art, tpl)
    assert report.passed, report.errors + report.overflow_violations
