"""PDF ingestion adapters (pdfplumber, pypdfium2, optional OCR)."""

from __future__ import annotations

from laprak.adapters.pdf.ingestor import PdfPlumberPyPdfiumIngestor

__all__ = ["PdfPlumberPyPdfiumIngestor"]
