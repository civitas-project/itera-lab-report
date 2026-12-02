"""Page-linked PDF ingestion using pdfplumber, pypdfium2, and optional OCR fallback."""

from __future__ import annotations

import importlib
import io
import shutil
from typing import TYPE_CHECKING, cast

import pdfplumber
import pypdfium2 as pdfium

from itera_lab_report.domain.errors import DomainError
from itera_lab_report.domain.knowledge import SourceFragment
from itera_lab_report.ports.pipeline import IngestedPdfResult

if TYPE_CHECKING:
    from pathlib import Path

_LOW_TEXT_CHAR_THRESHOLD = 25


class PdfPlumberPyPdfiumIngestor:
    """Extracts page-linked text, tables, renders PNGs, and flags OCR coverage gaps."""

    def ingest_pdf(
        self,
        pdf_path: Path,
        *,
        source_id: str,
        version: str,
        enable_ocr: bool = True,
    ) -> IngestedPdfResult:
        """Extract text/tables per page, render PNGs via pypdfium2, and check coverage."""
        if not pdf_path.is_file():
            raise DomainError("NOT_FOUND", f"PDF file not found: {pdf_path}")

        fragments: list[SourceFragment] = []
        rendered_pngs: dict[int, bytes] = {}
        low_coverage_pages: list[int] = []
        ocr_unavailable_pages: list[int] = []

        tesseract_bin = shutil.which("tesseract")

        # Render every page via pypdfium2 into PNG bytes for visual grounding/inspection
        pdf_doc = pdfium.PdfDocument(str(pdf_path))
        try:
            page_count = len(pdf_doc)
            for idx in range(page_count):
                page_num = idx + 1
                bitmap = pdf_doc[idx].render(scale=2)
                pil_img = bitmap.to_pil()
                buf = io.BytesIO()
                pil_img.save(buf, format="PNG")
                rendered_pngs[page_num] = buf.getvalue()
        finally:
            pdf_doc.close()

        with pdfplumber.open(str(pdf_path)) as plumber_doc:
            for idx, page in enumerate(plumber_doc.pages):
                page_num = idx + 1
                raw_text = page.extract_text() or ""
                tables = page.extract_tables() or []
                text_parts = [raw_text.strip()] if raw_text.strip() else []
                for tbl in tables:
                    for row in tbl:
                        cells = [str(c).strip() for c in row if c is not None]
                        if cells:
                            text_parts.append(" | ".join(cells))
                combined_text = "\n".join(text_parts).strip()

                bbox = (0.0, 0.0, float(page.width), float(page.height))
                if len(combined_text) >= _LOW_TEXT_CHAR_THRESHOLD:
                    coverage = min(1.0, len(combined_text) / 500.0)
                    fragments.append(
                        SourceFragment(
                            fragment_id=f"{source_id}_p{page_num}_text",
                            source_id=source_id,
                            version=version,
                            page=page_num,
                            bbox=bbox,
                            section=f"page-{page_num}",
                            extraction_method="pdfplumber-text-table",
                            coverage_ratio=max(0.5, coverage),
                            confidence=0.95,
                            ocr_used=False,
                            text_excerpt=combined_text,
                            is_instruction_image=False,
                            untrusted_data_only=True,
                        )
                    )
                else:
                    low_coverage_pages.append(page_num)
                    ocr_text = ""
                    ocr_used = False
                    if enable_ocr and tesseract_bin is not None:
                        ocr_text = self._run_optional_ocr(rendered_pngs[page_num])
                        ocr_used = bool(ocr_text.strip())
                    elif enable_ocr and tesseract_bin is None:
                        ocr_unavailable_pages.append(page_num)

                    fragments.append(
                        SourceFragment(
                            fragment_id=f"{source_id}_p{page_num}_lowcov",
                            source_id=source_id,
                            version=version,
                            page=page_num,
                            bbox=bbox,
                            section=f"page-{page_num}",
                            extraction_method="ocr" if ocr_used else "image-only-no-ocr",
                            coverage_ratio=0.6 if ocr_used else 0.0,
                            confidence=0.7 if ocr_used else 0.0,
                            ocr_used=ocr_used,
                            text_excerpt=ocr_text,
                            is_instruction_image=True,
                            untrusted_data_only=True,
                        )
                    )

        return IngestedPdfResult(
            source_id=source_id,
            version=version,
            page_count=page_count,
            fragments=tuple(fragments),
            rendered_page_pngs=rendered_pngs,
            low_coverage_pages=tuple(low_coverage_pages),
            ocr_unavailable_pages=tuple(ocr_unavailable_pages),
        )

    def _run_optional_ocr(self, png_bytes: bytes) -> str:
        try:
            pytesseract = importlib.import_module("pytesseract")
            pil_image = importlib.import_module("PIL.Image")
        except ImportError:
            return ""
        img = pil_image.open(io.BytesIO(png_bytes))
        raw = cast("object", pytesseract.image_to_string(img))
        return str(raw)
