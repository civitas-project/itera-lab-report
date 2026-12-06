"""Remediation regression tests for temp.md §8.4/§8.5 (document verification, canonical produce)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest
from typer.testing import CliRunner

from itera_lab_report.adapters.packaging import DeterministicZipPackager
from itera_lab_report.adapters.rendering import TypstRendererAdapter
from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ids import ProtectedRef, ProtectionDomain
from itera_lab_report.domain.ir import (
    DocumentMetadata,
    ParagraphNode,
    SectionNode,
    SemanticDocument,
    TextRun,
)
from itera_lab_report.interfaces.cli.app import app as cli_app
from itera_lab_report.plugins.builtins.computer_networks import computer_networks_template_config
from itera_lab_report.ports.pipeline import TypstRenderArtifact
from itera_lab_report.verification import PdfSvgDocumentVerifier

if TYPE_CHECKING:
    from pathlib import Path


def _simple_doc():
    tpl = computer_networks_template_config()
    ref = ProtectedRef(ref_id="pref_remed45", domain=ProtectionDomain.SENSITIVE)
    sections = tuple(
        SectionNode(
            node_id=f"s_{key}",
            section_key=key,
            heading=key.capitalize(),
            children=(
                ParagraphNode(
                    node_id=f"p_{key}",
                    runs=(TextRun(text="Konten fixture remediation test-only."),),
                ),
            ),
        )
        for key in ("summary", "documentation", "tools", "tasks", "references")
    )
    doc = SemanticDocument(
        ir_version="1.0.0",
        document_id="doc_remed45",
        revision=1,
        template_pin=tpl.composition_digest,
        metadata=DocumentMetadata(
            report_id="rep1",
            course_key="computer-networks",
            module_number="1",
            title="Remediation Fixture 45",
            cover_title="Remediation Fixture 45",
            inner_title="Remediation Fixture 45",
            date_label="Desember 2026",
            session=1,
            student_protected_ref=ref,
            class_label="RA",
            assistants=("Asisten",),
        ),
        sections=sections,
    )
    return tpl, doc


def _render(tmp_path: Path, **kwargs: Any):
    tpl, doc = _simple_doc()
    renderer = TypstRendererAdapter()
    return tpl, renderer.render(
        doc,
        tpl,
        build_root=tmp_path / "build",
        output_pdf=tmp_path / "out.pdf",
        output_svg_dir=tmp_path / "svg",
        staged_assets=kwargs.get("staged_assets", {}),
        student_display_fields={"name": "Fixture Student", "nim": "999999075"},
    )


@pytest.mark.conformance
def test_verifier_detects_pdf_svg_page_count_mismatch(tmp_path: Path) -> None:
    tpl, art = _render(tmp_path)
    mismatched = TypstRenderArtifact(
        pdf_path=art.pdf_path,
        pdf_sha256=art.pdf_sha256,
        svg_pages=(*art.svg_pages, *art.svg_pages),
        generated_typst_entry=art.generated_typst_entry,
        font_paths_used=art.font_paths_used,
    )
    report = PdfSvgDocumentVerifier().verify(mismatched, tpl)
    assert report.passed is False
    assert any("page" in e.lower() and "svg" in e.lower() for e in report.errors), report.errors


@pytest.mark.conformance
def test_verifier_font_check_uses_fonts_actually_in_pdf(tmp_path: Path) -> None:
    from itera_lab_report.verification.document_verifier import embedded_font_names

    tpl, art = _render(tmp_path)
    verifier = PdfSvgDocumentVerifier()
    # DejaVu Sans is installed system-wide (typst fonts lists it) but the document
    # body is rendered in a serif face: installed != used must fail.
    report = verifier.verify(art, tpl, required_font_families=("DejaVu Sans",))
    assert "DejaVu Sans" in report.missing_fonts, report.missing_fonts
    assert report.passed is False
    # The serif face actually embedded satisfies the requirement. Which one
    # that is depends on the host (VIS-011: per-user Garamond now resolves
    # in production renders; hosts without it fall back to Liberation Serif),
    # so derive the expectation from the PDF's embedded programs instead of
    # pinning one host's fallback.
    embedded = embedded_font_names(art.pdf_path)
    body_family = "Garamond" if "garamond" in embedded else "Liberation Serif"
    assert body_family.lower().replace(" ", "") in embedded, embedded
    report_ok = verifier.verify(art, tpl, required_font_families=(body_family,))
    assert report_ok.missing_fonts == (), report_ok.missing_fonts


@pytest.mark.conformance
def test_verifier_anchor_check_fails_when_no_elements(tmp_path: Path) -> None:
    tpl, art = _render(tmp_path)
    empty_svg = tmp_path / "empty.svg"
    empty_svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 498.9 708.7"></svg>',
        encoding="utf-8",
    )
    crafted = TypstRenderArtifact(
        pdf_path=art.pdf_path,
        pdf_sha256=art.pdf_sha256,
        svg_pages=(empty_svg,),
        generated_typst_entry=art.generated_typst_entry,
        font_paths_used=art.font_paths_used,
    )
    report = PdfSvgDocumentVerifier().verify(
        crafted, tpl, expected_anchors_p1={"Meeting Box": (10.0, 10.0, 1.0)}
    )
    assert report.passed is False
    assert any("Meeting Box" in e for e in report.errors), report.errors


@pytest.mark.conformance
def test_typst_asset_staging_cannot_overwrite_internal_template(tmp_path: Path) -> None:
    with pytest.raises(DomainError) as exc:
        _render(tmp_path, staged_assets={"template/b5.typ": b"#evil"})
    assert exc.value.code == "SECURITY_ERROR"

    with pytest.raises(DomainError) as exc2:
        _render(tmp_path / "second", staged_assets={"main.typ": b"#evil"})
    assert exc2.value.code == "SECURITY_ERROR"


@pytest.mark.conformance
def test_zip_packager_failure_preserves_previous_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import itera_lab_report.adapters.packaging.zip_packager as packager_mod

    _tpl, art = _render(tmp_path)
    out_zip = tmp_path / "dist" / "subs.zip"
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    out_zip.write_bytes(b"SENTINEL-PREVIOUS-ZIP")

    real_zipfile = packager_mod.zipfile.ZipFile

    class _ExplodingZip:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self._inner = real_zipfile(*args, **kwargs)
            self._count = 0

        def __enter__(self) -> _ExplodingZip:
            self._inner.__enter__()
            return self

        def __exit__(self, *args: Any) -> None:
            self._inner.__exit__(*args)

        def writestr(self, *args: Any, **kwargs: Any) -> None:
            self._count += 1
            if self._count > 1:
                raise RuntimeError("injected write failure")
            self._inner.writestr(*args, **kwargs)

    monkeypatch.setattr(packager_mod.zipfile, "ZipFile", _ExplodingZip)
    with pytest.raises(RuntimeError):
        DeterministicZipPackager().package(
            pdf_path=art.pdf_path,
            output_zip=out_zip,
            pdf_archive_name="report.pdf",
            extra_root_files={"notes.txt": b"hello"},
        )
    assert out_zip.read_bytes() == b"SENTINEL-PREVIOUS-ZIP"


def _seed_workspace(runner: CliRunner, tmp_path: Path) -> Path:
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
            "mod1",
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    ]
    for argv in steps:
        result = runner.invoke(cli_app, argv)
        assert result.exit_code == 0, (argv, result.stdout, result.stderr)
    return data_dir


@pytest.mark.e2e
def test_cli_produce_unknown_report_and_failure_atomic_publish(tmp_path: Path) -> None:
    runner = CliRunner()
    data_dir = _seed_workspace(runner, tmp_path)
    out_dir = tmp_path / "dist"

    unknown = runner.invoke(
        cli_app,
        [
            "produce",
            "--report-id",
            "rep_ghost",
            "--title",
            "Ghost",
            "--student-name",
            "Ghost Student",
            "--student-nim",
            "123",
            "--assistant",
            "Asisten",
            "--out-dir",
            str(out_dir),
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    )
    assert unknown.exit_code != 0, unknown.stdout
    assert "NOT_FOUND" in unknown.stdout
    assert not (out_dir / "rep_ghost.pdf").exists()

    good = runner.invoke(
        cli_app,
        [
            "produce",
            "--report-id",
            "rep1",
            "--title",
            "Modul Remediation",
            "--student-name",
            "Fixture Student",
            "--student-nim",
            "999999075",
            "--assistant",
            "Asisten Fixture",
            "--out-dir",
            str(out_dir),
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    )
    assert good.exit_code == 0, good.stdout
    pdf_before = (out_dir / "rep1.pdf").read_bytes()
    zip_before = (out_dir / "rep1.zip").read_bytes()

    # Placeholder student defaults must fail verification and leave the
    # previously accepted artifacts byte-identical.
    blocked = runner.invoke(
        cli_app,
        [
            "produce",
            "--report-id",
            "rep1",
            "--title",
            "Modul Remediation",
            "--out-dir",
            str(out_dir),
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    )
    assert blocked.exit_code != 0, blocked.stdout
    assert (out_dir / "rep1.pdf").read_bytes() == pdf_before
    assert (out_dir / "rep1.zip").read_bytes() == zip_before


@pytest.mark.e2e
def test_cli_produce_date_label_comes_from_clock_not_hardcode(tmp_path: Path) -> None:
    import pdfplumber

    runner = CliRunner()
    data_dir = _seed_workspace(runner, tmp_path)
    out_dir = tmp_path / "dist"
    res = runner.invoke(
        cli_app,
        [
            "produce",
            "--report-id",
            "rep1",
            "--title",
            "Modul Tanggal",
            "--student-name",
            "Fixture Student",
            "--student-nim",
            "999999075",
            "--assistant",
            "Asisten Fixture",
            "--out-dir",
            str(out_dir),
            "--data-dir",
            str(data_dir),
            "--json",
        ],
    )
    assert res.exit_code == 0, res.stdout
    with pdfplumber.open(str(out_dir / "rep1.pdf")) as pdf:
        text = "\n".join((page.extract_text() or "") for page in pdf.pages)
    # date_label is rendered from the live clock (build date), never a fixed literal.
    assert datetime.now(UTC).date().isoformat() in text, text[:500]
    assert "2026-12-02" not in text


@pytest.mark.conformance
def test_verifier_font_embedding_descriptor_semantics() -> None:
    from itera_lab_report.verification.document_verifier import (
        descriptor_has_embedded_program,
        literal_font_name,
        norm_font_name,
    )

    assert literal_font_name("/'IVIVKC+LiberationSerif'") == "IVIVKC+LiberationSerif"
    assert norm_font_name("Liberation Serif") == "liberationserif"
    assert descriptor_has_embedded_program({"FontFile2": object()}) is True
    assert descriptor_has_embedded_program({"FontFile": object()}) is True
    assert descriptor_has_embedded_program({"FontName": "Helvetica"}) is False
    assert descriptor_has_embedded_program(None) is False


@pytest.mark.conformance
def test_verifier_embedded_font_detection_on_real_pdf(tmp_path: Path) -> None:
    from itera_lab_report.verification.document_verifier import embedded_font_names

    _tpl, art = _render(tmp_path)
    embedded = embedded_font_names(art.pdf_path)
    # Serif body face actually embedded (host-dependent per VIS-011:
    # Garamond where per-user fonts resolve, Liberation Serif otherwise).
    assert embedded & {"garamond", "liberationserif", "dejavuserif"}, embedded
