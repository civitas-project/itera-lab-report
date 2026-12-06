"""Independent multi-layer PDF & SVG geometry/font/overflow/placeholder verifier."""

from __future__ import annotations

import math
import re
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


def literal_font_name(raw: object) -> str:
    """Normalize a pdfminer literal name like /'IVIVKC+LiberationSerif'."""
    text = str(raw).strip()
    if text.startswith("/"):
        text = text[1:]
    if len(text) >= 2 and text[0] in ("'", '"') and text[-1] == text[0]:
        text = text[1:-1]
    return text


def norm_font_name(name: str) -> str:
    base = literal_font_name(name).rsplit("+", 1)[-1]
    return re.sub(r"[^a-z0-9]", "", base.lower())


def descriptor_has_embedded_program(descriptor: object) -> bool:
    """True when a font descriptor carries an embedded program stream."""
    if not isinstance(descriptor, dict):
        return False
    return any(key in descriptor for key in ("FontFile", "FontFile2", "FontFile3"))


def embedded_font_names(pdf_path: Path) -> set[str]:
    """Normalized names of fonts with embedded programs (B27).

    Walks PDF font dictionaries (including Type0 descendants): a font counts
    only when its FontDescriptor references a FontFile/FontFile2/FontFile3
    stream. Type3 fonts define glyphs in-content and count as embedded.
    A merely *named* font without a program is never reported.
    """
    from pdfminer.pdfpage import PDFPage

    embedded: set[str] = set()

    def _resolve(obj: object) -> object:
        resolve = getattr(obj, "resolve", None)
        return resolve() if callable(resolve) else obj

    def _check(font: object) -> None:
        if not isinstance(font, dict):
            return
        descendants = font.get("DescendantFonts")
        candidates = list(descendants) if isinstance(descendants, (list, tuple)) else [font]
        for cand_ref in candidates:
            cand = _resolve(cand_ref)
            if not isinstance(cand, dict):
                continue
            if str(cand.get("Subtype", "")).endswith("Type3"):
                # Type3 glyphs are in-content programs: require CharProcs.
                charprocs = cand.get("CharProcs")
                name = literal_font_name(cand.get("BaseFont", ""))
                if name and isinstance(charprocs, dict) and charprocs:
                    embedded.add(norm_font_name(name))
                continue
            descriptor = _resolve(cand.get("FontDescriptor"))
            if descriptor_has_embedded_program(descriptor):
                name = literal_font_name(cand.get("BaseFont", ""))
                if name:
                    embedded.add(norm_font_name(name))

    with open(pdf_path, "rb") as handle:
        for page in PDFPage.get_pages(handle):
            resources = _resolve(page.resources)
            if not isinstance(resources, dict):
                continue
            fonts = _resolve(resources.get("Font"))
            if isinstance(fonts, dict):
                for font_ref in fonts.values():
                    _check(_resolve(font_ref))
    return embedded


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

        if expected_anchors_p1 and not p1_elements:
            for anchor_name in expected_anchors_p1:
                errors.append(
                    f"Anchor {anchor_name!r} could not be verified: "
                    "no geometry elements on SVG page 1"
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

        used_font_names: set[str] = set()
        with pdfplumber.open(str(artifact.pdf_path)) as pdoc:
            page_count = len(pdoc.pages)
            if artifact.svg_pages and len(artifact.svg_pages) != page_count:
                errors.append(
                    f"PDF/SVG page count mismatch: PDF has {page_count} pages, "
                    f"SVG has {len(artifact.svg_pages)} pages"
                )
            for idx, page in enumerate(pdoc.pages):
                for ch in page.chars:
                    fname = str(ch.get("fontname", ""))
                    if fname:
                        used_font_names.add(fname)
                pnum = idx + 1
                if (
                    abs(float(page.width) - expected_w_pt) > 2.0
                    or abs(float(page.height) - expected_h_pt) > 2.0
                ):
                    errors.append(
                        f"Page {pnum} PDF size "
                        f"({float(page.width):.1f}x{float(page.height):.1f}pt) "
                        f"deviates from {template.paper_format} "
                        f"({expected_w_pt:.1f}x{expected_h_pt:.1f}pt)"
                    )
                # Trim bounds on every page incl. cover/pre-body pages (IMP-10).
                for word in page.extract_words() or []:
                    if (
                        float(word["x0"]) < -2.0
                        or float(word["x1"]) > float(page.width) + 2.0
                        or float(word.get("bottom", 0.0)) > float(page.height) + 2.0
                    ):
                        overflow_violations.append(
                            f"Page {pnum} word {word['text']!r} lies outside page trim"
                        )
                        break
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
                    # 3pt measurement tolerance: Typst justified lines end
                    # ~2.4pt past the nominal margin edge in extracted
                    # glyph boxes, so a 2pt bound rejects valid documents.
                    left_bound = max(0.0, template.margin_left_pt - 3.0)
                    right_bound = pw - max(0.0, template.margin_right_pt - 3.0)
                    body_top = template.margin_top_pt - 3.0
                    body_bottom = float(page.height) - template.margin_bottom_pt + 3.0
                    # VIS-008: a body page with no words and no images inside
                    # the body zone is an accidental blank page (running
                    # header/footer text alone does not count as content).
                    _body_words = page.extract_words() or []
                    _has_body_word = any(
                        body_top <= float(w["top"]) <= body_bottom for w in _body_words
                    )
                    _has_body_image = any(
                        body_top <= float(img.get("top", 0.0)) <= body_bottom for img in page.images
                    )
                    if not _has_body_word and not _has_body_image:
                        errors.append(f"Page {pnum} is a blank body page")
                    for word in page.extract_words() or []:
                        wx0 = float(word["x0"])
                        wx1 = float(word["x1"])
                        wtop = float(word["top"])
                        wbottom = float(word.get("bottom", wtop))
                        # Running headers/footers live in the outer margins;
                        # body content must stay inside both axes (B28).
                        if body_top <= wtop <= body_bottom and (
                            wx0 < left_bound or wx1 > right_bound
                        ):
                            overflow_violations.append(
                                f"Page {pnum} word {word['text']!r} overflows margin "
                                f"[{left_bound:.1f}, {right_bound:.1f}] "
                                f"(x0={wx0:.1f}, x1={wx1:.1f})"
                            )
                        if body_top <= wtop <= body_bottom and wbottom > body_bottom:
                            overflow_violations.append(
                                f"Page {pnum} word {word['text']!r} overflows body bottom "
                                f"(bottom={wbottom:.1f}pt > {body_bottom:.1f}pt)"
                            )
                    for img in page.images:
                        ix0 = float(img["x0"])
                        ix1 = float(img["x1"])
                        itop = float(img.get("top", 0.0))
                        ibottom = float(img.get("bottom", itop))
                        if ix0 < left_bound or ix1 > right_bound:
                            overflow_violations.append(
                                f"Page {pnum} image overflows margin "
                                f"[{left_bound:.1f}, {right_bound:.1f}] "
                                f"(x0={ix0:.1f}, x1={ix1:.1f})"
                            )
                        if body_top <= itop <= body_bottom and ibottom > body_bottom:
                            overflow_violations.append(
                                f"Page {pnum} image overflows body bottom "
                                f"(bottom={ibottom:.1f}pt > {body_bottom:.1f}pt)"
                            )
                    try:
                        tables = page.find_tables()
                    except ValueError, TypeError:
                        tables = []
                    for table in tables or []:
                        tx0, ttop, tx1, tbottom = (float(v) for v in table.bbox)
                        if tx0 < left_bound or tx1 > right_bound:
                            overflow_violations.append(
                                f"Page {pnum} table overflows margin "
                                f"[{left_bound:.1f}, {right_bound:.1f}] "
                                f"(x0={tx0:.1f}, x1={tx1:.1f})"
                            )
                        if body_top <= ttop <= body_bottom and tbottom > body_bottom:
                            overflow_violations.append(
                                f"Page {pnum} table overflows body bottom "
                                f"(bottom={tbottom:.1f}pt > {body_bottom:.1f}pt)"
                            )

        if required_font_families:
            # B27: a required family counts only when the PDF embeds its
            # program (FontDescriptor FontFile*), never by installed-font
            # listing or character fontname alone.
            try:
                embedded_norm = embedded_font_names(artifact.pdf_path)
            except (OSError, ValueError) as exc:  # fail closed: cannot prove embedding
                errors.append(f"Font embedding inspection failed: {exc}")
                embedded_norm = set()
            used_norm = {norm_font_name(f) for f in used_font_names}
            for fam in required_font_families:
                if norm_font_name(fam) not in embedded_norm or norm_font_name(fam) not in used_norm:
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
