"""Safe Typst source generation and isolated Typst CLI compilation adapter."""

from __future__ import annotations

import hashlib
import importlib.resources
import os
import shutil
import subprocess
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.ir import (
    CitationNode,
    CodeBlockNode,
    ComposedTemplate,
    ExtensionNode,
    FigureNode,
    HeadingNode,
    ListNode,
    MathNode,
    ParagraphNode,
    SemanticDocument,
    TableNode,
    TextRun,
    validate_semantic_document,
)
from itera_lab_report.ports.pipeline import TypstRenderArtifact

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from itera_lab_report.domain.state import EvidenceRecord

_TYPST_TIMEOUT_SECONDS = 30.0
_TYPST_MARKUP_SPECIAL = set(r"\#$@<>*_`[]~=")


def escape_typst_markup(text: str) -> str:
    """Escape arbitrary untrusted text for safe Typst content markup."""
    out: list[str] = []
    for ch in text:
        if ch in _TYPST_MARKUP_SPECIAL:
            out.append(f"\\{ch}")
        elif ch == "\r":
            continue
        else:
            out.append(ch)
    return "".join(out)


def escape_typst_string(text: str) -> str:
    """Escape text for a double-quoted Typst string literal."""
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )


def _validate_safe_relpath(rel_path: str) -> Path:
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path:
        raise DomainError("SECURITY_ERROR", f"Unsafe asset path {rel_path!r}")
    p = Path(rel_path)
    if p.is_absolute() or ".." in p.parts:
        raise DomainError("SECURITY_ERROR", f"Path traversal forbidden in asset path {rel_path!r}")
    return p


class TypstRendererAdapter:
    """Renders validated SemanticDocument through isolated Typst build root."""

    def __init__(
        self,
        *,
        typst_bin: str | None = None,
        extension_renderers: Mapping[tuple[str, str], Callable[[ExtensionNode], str]] | None = None,
    ) -> None:
        self._typst_bin = typst_bin
        self._extension_renderers = dict(extension_renderers or {})

    def render(
        self,
        doc: SemanticDocument,
        template: ComposedTemplate,
        *,
        build_root: Path,
        output_pdf: Path,
        output_svg_dir: Path,
        staged_assets: Mapping[str, bytes],
        student_display_fields: Mapping[str, str],
        font_dirs: tuple[Path, ...] = (),
        ignore_system_fonts: bool = False,
        known_evidences: Mapping[str, EvidenceRecord] | None = None,
        known_claim_ids: frozenset[str] = frozenset(),
    ) -> TypstRenderArtifact:
        """Validate Semantic IR, stage isolated assets, compile PDF and SVGs."""
        registered_exts = frozenset(self._extension_renderers.keys())
        violations = validate_semantic_document(
            doc,
            template,
            known_evidences=known_evidences or MappingProxyType({}),
            known_claim_ids=known_claim_ids,
            registered_extensions=registered_exts,
        )
        if violations:
            raise DomainError("VALIDATION_ERROR", "; ".join(violations))

        typst_exe = self._typst_bin or shutil.which("typst")
        if typst_exe is None:
            raise DomainError("EXECUTION_FAILURE", "Typst executable not found in PATH")

        resolved_build_root = build_root.resolve()
        if resolved_build_root in (Path("/"), Path.home().resolve(), Path.cwd().resolve()):
            raise DomainError(
                "SECURITY_ERROR", f"Refusing unsafe build_root: {resolved_build_root}"
            )
        if output_pdf.resolve().is_relative_to(resolved_build_root) or (
            resolved_build_root == output_svg_dir.resolve()
        ):
            raise DomainError("SECURITY_ERROR", "build_root must not contain renderer outputs")

        if build_root.exists():
            shutil.rmtree(build_root)
        build_root.mkdir(parents=True, exist_ok=True)
        (build_root / "template").mkdir(parents=True, exist_ok=True)

        # Stage packaged template resource (works from wheel, source, or PyInstaller)
        tpl_name = "a4.typ" if template.paper_format == "A4" else "b5.typ"
        tpl_bytes = (
            importlib.resources.files("itera_lab_report.resources.templates")
            .joinpath(tpl_name)
            .read_bytes()
        )
        (build_root / "template" / tpl_name).write_bytes(tpl_bytes)

        # Stage authorized assets inside build_root only
        asset_by_ref: dict[str, str] = {}
        for rel_str, raw_bytes in staged_assets.items():
            rel = _validate_safe_relpath(rel_str)
            rel_posix = rel.as_posix()
            if rel_posix == "main.typ" or rel_posix.startswith("template/"):
                raise DomainError(
                    "SECURITY_ERROR",
                    f"Staged asset path is reserved for renderer internals: {rel_str!r}",
                )
            dest = (build_root / rel).resolve()
            if not dest.is_relative_to(build_root.resolve()):
                raise DomainError("SECURITY_ERROR", f"Escaped build_root: {rel_str!r}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw_bytes)
            asset_by_ref[rel_str] = f"/{rel.as_posix()}"

        main_typ_text = self._generate_main_typ(
            doc, template, tpl_name, asset_by_ref, student_display_fields
        )
        main_typ = build_root / "main.typ"
        main_typ.write_text(main_typ_text, encoding="utf-8")

        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        if output_svg_dir.exists():
            shutil.rmtree(output_svg_dir)
        output_svg_dir.mkdir(parents=True, exist_ok=True)

        font_flags: list[str] = []
        for fdir in font_dirs:
            font_flags.extend(["--font-path", str(fdir)])
        if ignore_system_fonts:
            font_flags.append("--ignore-system-fonts")

        common_flags = ["--root", str(build_root), *font_flags]
        clean_env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
        # VIS-011: per-user fonts (profiles allow_local_user_font_dirs) live
        # under $HOME/.local/share/fonts; without HOME the Typst subprocess
        # cannot see them and institutional primaries silently fall back,
        # unlike a direct `typst compile` in the operator's shell.
        for _var in ("HOME", "XDG_DATA_HOME"):
            if os.environ.get(_var):
                clean_env[_var] = os.environ[_var]

        res_pdf = subprocess.run(  # noqa: S603
            [typst_exe, "compile", *common_flags, str(main_typ), str(output_pdf)],
            cwd=build_root,
            env=clean_env,
            capture_output=True,
            text=True,
            timeout=_TYPST_TIMEOUT_SECONDS,
            check=False,
        )
        if res_pdf.returncode != 0 or not output_pdf.is_file():
            raise DomainError(
                "EXECUTION_FAILURE",
                f"Typst PDF compile failed ({res_pdf.returncode}): {res_pdf.stderr.strip()}",
            )

        svg_pattern = output_svg_dir / "page-{0p}.svg"
        res_svg = subprocess.run(  # noqa: S603
            [typst_exe, "compile", *common_flags, str(main_typ), str(svg_pattern)],
            cwd=build_root,
            env=clean_env,
            capture_output=True,
            text=True,
            timeout=_TYPST_TIMEOUT_SECONDS,
            check=False,
        )
        if res_svg.returncode != 0:
            raise DomainError(
                "EXECUTION_FAILURE",
                f"Typst SVG compile failed ({res_svg.returncode}): {res_svg.stderr.strip()}",
            )

        svg_pages = tuple(sorted(output_svg_dir.glob("page-*.svg")))
        pdf_sha = hashlib.sha256(output_pdf.read_bytes()).hexdigest()
        return TypstRenderArtifact(
            pdf_path=output_pdf,
            pdf_sha256=pdf_sha,
            svg_pages=svg_pages,
            generated_typst_entry=main_typ,
            font_paths_used=font_dirs,
        )

    def _generate_main_typ(
        self,
        doc: SemanticDocument,
        template: ComposedTemplate,
        tpl_name: str,
        asset_by_ref: Mapping[str, str],
        student_display_fields: Mapping[str, str],
    ) -> str:
        student_name = escape_typst_string(
            student_display_fields.get("name", "[REAL DATA: STUDENT_NAME]")
        )
        student_nim = escape_typst_string(
            student_display_fields.get("nim", "[REAL DATA: STUDENT_NIM]")
        )
        meta = doc.metadata
        assistants_lit = ", ".join(f'"{escape_typst_string(a)}"' for a in meta.assistants)
        if len(meta.assistants) == 1:
            assistants_lit += ","
        members_lit = ", ".join(f'"{escape_typst_string(m)}"' for m in meta.members)
        if len(meta.members) == 1:
            members_lit += ","

        lines: list[str] = []
        if template.paper_format == "A4":
            lines.append(
                f'#import "/template/{tpl_name}": lab-report-a4, output-figure, comparison-table'
            )
            lines.append("#show: lab-report-a4.with(")
            lines.append(f'  modul: "{escape_typst_string(meta.module_number)}",')
            lines.append(f'  judul: "{escape_typst_string(meta.title)}",')
            lines.append(f'  bulan: "{escape_typst_string(meta.date_label)}",')
            lines.append('  tahun: "2026",')
            lines.append(f'  student: (name: "{student_name}", nim: "{student_nim}"),')
            lines.append(
                "  class-info: ("
                'prodi: "Teknik Informatika", '
                f'matkul: "{escape_typst_string(meta.course_name or meta.course_key)}", '
                f'kelas: "{escape_typst_string(meta.class_label)}", '
                f'dosen: "{escape_typst_string(meta.lecturer or "Tim Dosen")}"),'
            )
            lines.append(f"  assistants: ({assistants_lit}),")
            lines.append(f"  margin-top: {template.margin_top_pt:.2f}pt,")
            lines.append(f"  margin-bottom: {template.margin_bottom_pt:.2f}pt,")
            lines.append(f"  margin-left: {template.margin_left_pt:.2f}pt,")
            lines.append(f"  margin-right: {template.margin_right_pt:.2f}pt,")
            lines.append(f"  body-size: {template.min_body_font_pt:.2f}pt,")
            lines.append(
                '  body-font: ("'
                + escape_typst_string(template.body_font_family)
                + '", "Times New Roman", "Liberation Serif", "DejaVu Serif"),'
            )
            if "assets/logos/logo-itera.png" in asset_by_ref:
                lines.append('  logo-itera: "/assets/logos/logo-itera.png",')
            lines.append(")")
        else:
            imp = (
                f'#import "/template/{tpl_name}": '
                "lab-report, summary-box, step-figure, comparison-table"
            )
            lines.append(imp)
            lines.append("#show: lab-report.with(")
            lines.append(f"  session: {meta.session},")
            lines.append(f'  title: "{escape_typst_string(meta.title)}",')
            lines.append(f'  cover-title: "{escape_typst_string(meta.cover_title)}",')
            lines.append(f'  inner-title: "{escape_typst_string(meta.inner_title)}",')
            lines.append(f'  date: "{escape_typst_string(meta.date_label)}",')
            lines.append(
                f'  course: (code: "{escape_typst_string(meta.course_code)}", '
                f'name: "{escape_typst_string(meta.course_name)}"),'
            )
            lines.append(f'  student: (name: "{student_name}", nim: "{student_nim}"),')
            lines.append(f'  class: "{escape_typst_string(meta.class_label)}",')
            lines.append(f"  assistants: ({assistants_lit}),")
            lines.append(f"  members: ({members_lit}),")
            lines.append(f"  page-width: {template.page_width_mm:.2f}mm,")
            lines.append(f"  page-height: {template.page_height_mm:.2f}mm,")
            lines.append(f"  margin-left: {template.margin_left_pt:.2f}pt,")
            lines.append(f"  margin-right: {template.margin_right_pt:.2f}pt,")
            lines.append(f"  margin-top: {template.margin_top_pt:.2f}pt,")
            lines.append(f"  margin-bottom: {template.margin_bottom_pt:.2f}pt,")
            lines.append(f"  body-size: {template.min_body_font_pt:.2f}pt,")
            lines.append(
                '  body-font: ("'
                + escape_typst_string(template.body_font_family)
                + '", "Garamond", "Liberation Serif", "DejaVu Serif"),'
            )
            lines.append(f"  leading-em: {template.line_leading_em:.2f}em,")
            lines.append(f"  spacing-em: {template.paragraph_spacing_em:.2f}em,")
            if "assets/logos/logo-itera.png" in asset_by_ref:
                lines.append('  logo-itera: "/assets/logos/logo-itera.png",')
            if "assets/logos/logo-fti.png" in asset_by_ref:
                lines.append('  logo-fti: "/assets/logos/logo-fti.png",')
            if "assets/logos/logo-if.png" in asset_by_ref:
                lines.append('  logo-if: "/assets/logos/logo-if.png",')
            lines.append(")")

        lines.append("")
        fig_fn = "output-figure" if template.paper_format == "A4" else "step-figure"
        for sec in doc.sections:
            lines.append(f"= {escape_typst_markup(sec.heading)}")
            lines.append("")
            for child in sec.children:
                lines.append(self._render_child(child, asset_by_ref, fig_fn))
                lines.append("")
        return "\n".join(lines)

    def _render_runs(self, runs: tuple[TextRun, ...]) -> str:
        parts: list[str] = []
        for r in runs:
            esc = escape_typst_markup(r.text)
            if r.code:
                parts.append(f'#raw("{escape_typst_string(r.text)}")')
            elif r.bold and r.italic:
                parts.append(f"#strong[#emph[{esc}]]")
            elif r.bold:
                parts.append(f"#strong[{esc}]")
            elif r.italic:
                parts.append(f"#emph[{esc}]")
            else:
                parts.append(esc)
        return "".join(parts)

    def _render_child(
        self,
        node: object,
        asset_by_ref: Mapping[str, str],
        fig_fn: str,
    ) -> str:
        if isinstance(node, ParagraphNode):
            return self._render_runs(node.runs)
        if isinstance(node, HeadingNode):
            lvl = "=" * min(4, max(2, node.level))
            return f"{lvl} {escape_typst_markup(node.title)}"
        if isinstance(node, ListNode):
            lines: list[str] = []
            if node.ordered:
                lines.append(f'#set enum(numbering: "{escape_typst_string(node.numbering)}")')
            prefix = "+" if node.ordered else "-"
            for item in node.items:
                body = self._render_runs(item.runs)
                if item.title is not None:
                    lines.append(f"{prefix} *{escape_typst_markup(item.title)}* \\")
                    lines.append(f"  {body}")
                else:
                    lines.append(f"{prefix} {body}")
            return "\n".join(lines)
        if isinstance(node, TableNode):
            cols = ", ".join(f"{w:.2f}mm" for w in node.columns_mm)
            cells = [f"[{escape_typst_markup(h)}]" for h in node.headers]
            for row in node.rows:
                cells.extend(f"[{escape_typst_markup(c)}]" for c in row)
            joined = ", ".join(cells)
            return f"#comparison-table(({cols}), [{escape_typst_markup(node.caption)}], {joined})"
        if isinstance(node, FigureNode):
            key = f"assets/{node.asset_ref.ref_id}.png"
            staged_path = asset_by_ref.get(key)
            if staged_path is None:
                # Fall back to matching suffix or direct ref_id key if staged under explicit name
                staged_path = next(
                    (v for k, v in asset_by_ref.items() if node.asset_ref.ref_id in k),
                    None,
                )
            if staged_path is None:
                raise DomainError(
                    "NOT_FOUND",
                    f"Asset for FigureNode {node.node_id!r} ({node.asset_ref.ref_id}) not staged",
                )
            return (
                f'#{fig_fn}("{escape_typst_string(staged_path)}", '
                f"[{escape_typst_markup(node.caption)}], width: {node.width_pct}%)"
            )
        if isinstance(node, CodeBlockNode):
            return (
                f'#raw(block: true, lang: "{escape_typst_string(node.language)}", '
                f'"{escape_typst_string(node.code)}")'
            )
        if isinstance(node, MathNode):
            safe_expr = escape_typst_string(node.expression)
            return f"#text[{escape_typst_markup(safe_expr)}]"
        if isinstance(node, CitationNode):
            return f"- {escape_typst_markup(node.citation_text)}"
        if isinstance(node, ExtensionNode):
            renderer = self._extension_renderers.get((node.plugin_id, node.extension_kind))
            if renderer is None:
                raise DomainError(
                    "UNSUPPORTED_EXTENSION",
                    f"No Typst extension renderer for ({node.plugin_id}, {node.extension_kind})",
                )
            return renderer(node)
        raise DomainError("VALIDATION_ERROR", f"Unknown Semantic IR node type: {type(node)}")
