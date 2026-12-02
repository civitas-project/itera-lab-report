"""Independent multi-layer PDF & SVG geometry/font/overflow/placeholder verifier."""

from __future__ import annotations

import math
import re
import shutil
import subprocess
from typing import TYPE_CHECKING

import defusedxml.ElementTree as Det
import pdfplumber
import pypdfium2 as pdfium

from itera_lab_report.ports.pipeline import DocumentVerificationReport, TypstRenderArtifact

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from itera_lab_report.domain.ir import ComposedTemplate

_PT_PER_MM = 72.0 / 25.4
_TRANSLATE_RE = re.compile(r"translate\(\s*([+-]?\d*\.?\d+)\s*(?:[\s,]+([+-]?\d*\.?\d+))?\s*\)")
_PLACEHOLDER_CHECKS: tuple[re.Pattern[str], ...] = (
    re.compile(r"jelaskan\s+langkah-langkah", re.IGNORECASE),
    re.compile(r"tuliskan\s+kesimpulan", re.IGNORECASE),
    re.compile(r"\[tuliskan", re.IGNORECASE),
    re.compile(r"\[REAL\s+DATA", re.IGNORECASE),
    re.compile(r"\b000000000\b"),
    re.compile(r"Operator\s+Output", re.IGNORECASE),
    re.compile(r"Nama\s*(?:Mahasiswa\s*)?:?\s*Peserta\b", re.IGNORECASE),
    re.compile(r"JUDUL\s+PRAKTIKUM"),
    re.compile(r"BULAN\s+PENGERJAAN"),
    re.compile(r"gambar\s+dokumentasi\s+belum\s+tersedia", re.IGNORECASE),
)


def _extract_svg_viewbox_and_elements(
    svg_path: Path,
) -> tuple[tuple[float, float, float, float], list[tuple[str, float, float]]]:
    root = Det.parse(str(svg_path)).getroot()
    if root is None:
        return ((0.0, 0.0, 0.0, 0.0), [])
    vb_raw = root.attrib.get("viewBox", "0 0 0 0").split()
    vb = (
        (float(vb_raw[0]), float(vb_raw[1]), float(vb_raw[2]), float(vb_raw[3]))
        if len(vb_raw) >= 4
        else (0.0, 0.0, 0.0, 0.0)
    )
    elements: list[tuple[str, float, float]] = []

    def walk(node: object, tx: float, ty: float, *, in_defs: bool) -> None:
        attrib: dict[str, str] = getattr(node, "attrib", {})
        tag_full = str(getattr(node, "tag", ""))
        tag = tag_full.split("}", 1)[-1]
        now_defs = in_defs or (tag == "defs")
        cur_x, cur_y = tx, ty
        tf = attrib.get("transform", "")
        if tf:
            m = _TRANSLATE_RE.search(tf)
            if m is not None:
                cur_x += float(m.group(1))
                cur_y += float(m.group(2) or "0")
        if not now_defs and tag in ("path", "rect", "image"):
            ex = cur_x + float(attrib.get("x", "0").removesuffix("pt") or "0")
            ey = cur_y + float(attrib.get("y", "0").removesuffix("pt") or "0")
            elements.append((tag, ex, ey))
        for child in node:  # type: ignore[attr-defined]
            walk(child, cur_x, cur_y, in_defs=now_defs)

    walk(root, 0.0, 0.0, in_defs=False)
    return vb, elements


class PdfSvgDocumentVerifier:
    """Verifies compiled PDF and SVG artifacts independently of Typst exit status."""

    def verify(
        self,
        artifact: TypstRenderArtifact,
        template: ComposedTemplate,
        *,
        required_font_families: tuple[str, ...] = (),
        expected_anchors_p1: Mapping[str, tuple[float, float, float]] | None = None,
    ) -> DocumentVerificationReport:
        """Inspect SVG viewBox/anchors, rendered PDF bitmaps, fonts, overflow, placeholders."""
        errors: list[str] = []
        overflow_violations: list[str] = []
        placeholder_violations: list[str] = []
        missing_fonts: list[str] = []
        checked_anchors: dict[str, float] = {}

        if not artifact.pdf_path.is_file():
            errors.append(f"Compiled PDF missing at {artifact.pdf_path}")
            return DocumentVerificationReport(
                passed=False,
                page_count=0,
                paper_format=template.paper_format,
                checked_anchors={},
                overflow_violations=(),
                placeholder_violations=(),
                missing_fonts=(),
                errors=tuple(errors),
            )

        if not artifact.svg_pages:
            errors.append("No rendered SVG pages available for geometry verification")

        expected_w_pt = template.page_width_mm * _PT_PER_MM
        expected_h_pt = template.page_height_mm * _PT_PER_MM

        p1_elements: list[tuple[str, float, float]] = []
        for idx, svg_path in enumerate(artifact.svg_pages):
            vb, elems = _extract_svg_viewbox_and_elements(svg_path)
            if idx == 0:
                p1_elements = elems
            if abs(vb[2] - expected_w_pt) > 1.5 or abs(vb[3] - expected_h_pt) > 1.5:
                errors.append(
                    f"Page {idx + 1} viewBox ({vb[2]:.1f}x{vb[3]:.1f}pt) deviates from "
                    f"{template.paper_format} ({expected_w_pt:.1f}x{expected_h_pt:.1f}pt)"
                )

        if expected_anchors_p1 and p1_elements:
            for anchor_name, (ax, ay, tol) in expected_anchors_p1.items():
                best = min(
                    (math.hypot(ex - ax, ey - ay) for _tag, ex, ey in p1_elements),
                    default=math.inf,
                )
                checked_anchors[anchor_name] = round(best, 3)
                if best > tol:
                    errors.append(
                        f"Anchor {anchor_name!r} delta {best:.2f}pt exceeds tolerance {tol:.2f}pt"
                    )

        # Render via pypdfium2 and extract text/geometry via pdfplumber
        pdf_doc = pdfium.PdfDocument(str(artifact.pdf_path))
        try:
            page_count = len(pdf_doc)
            if page_count == 0:
                errors.append("PDF has 0 pages")
            else:
                # Verify first and last pages render cleanly to bitmaps
                for p_idx in sorted({0, page_count - 1}):
                    bmp = pdf_doc[p_idx].render(scale=1)
                    _ = bmp.width, bmp.height
        finally:
            pdf_doc.close()

        with pdfplumber.open(str(artifact.pdf_path)) as pdoc:
            page_count = len(pdoc.pages)
            for idx, page in enumerate(pdoc.pages):
                pnum = idx + 1
                text = page.extract_text() or ""
                for pat in _PLACEHOLDER_CHECKS:
                    if pat.search(text):
                        placeholder_violations.append(
                            f"Page {pnum} contains forbidden placeholder pattern {pat.pattern!r}"
                        )
                # Body pages (2+ for A4, 3+ for B5): check words/rects stay inside margins
                body_start = 2 if template.paper_format == "A4" else 3
                if pnum >= body_start:
                    pw = float(page.width)
                    left_bound = max(0.0, template.margin_left_pt - 2.0)
                    right_bound = pw - max(0.0, template.margin_right_pt - 2.0)
                    for word in page.extract_words() or []:
                        wx0 = float(word["x0"])
                        wx1 = float(word["x1"])
                        wtop = float(word["top"])
                        # Ignore running header/footer regions outside body top/bottom
                        body_top = template.margin_top_pt - 2.0
                        body_bottom = float(page.height) - template.margin_bottom_pt + 2.0
                        if body_top <= wtop <= body_bottom and (
                            wx0 < left_bound or wx1 > right_bound
                        ):
                            overflow_violations.append(
                                f"Page {pnum} word {word['text']!r} overflows margin "
                                f"[{left_bound:.1f}, {right_bound:.1f}] "
                                f"(x0={wx0:.1f}, x1={wx1:.1f})"
                            )

        if required_font_families:
            typst_exe = shutil.which("typst")
            if typst_exe is not None:
                cmd = [typst_exe, "fonts"]
                for fdir in artifact.font_paths_used:
                    cmd.extend(["--font-path", str(fdir)])
                res = subprocess.run(  # noqa: S603
                    cmd, capture_output=True, text=True, timeout=10.0, check=False
                )
                listed = res.stdout.lower()
                for fam in required_font_families:
                    if fam.lower() not in listed:
                        missing_fonts.append(fam)

        passed = not (errors or overflow_violations or placeholder_violations or missing_fonts)
        return DocumentVerificationReport(
            passed=passed,
            page_count=page_count,
            paper_format=template.paper_format,
            checked_anchors=checked_anchors,
            overflow_violations=tuple(overflow_violations),
            placeholder_violations=tuple(placeholder_violations),
            missing_fonts=tuple(missing_fonts),
            errors=tuple(errors),
        )
