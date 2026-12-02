"""PDF ingestion adapters (pdfplumber, pypdfium2, optional OCR)."""

from __future__ import annotations

from itera_lab_report.adapters.pdf.ingestor import PdfPlumberPyPdfiumIngestor

__all__ = ["PdfPlumberPyPdfiumIngestor"]
