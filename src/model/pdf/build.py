"""Assembling a `Legislation` from item metadata and a PDF."""

from __future__ import annotations

from model.legislation import Legislation, LegislationMetadata, Source


def legislation_from_text_pdf(
    pdf: bytes, metadata: LegislationMetadata, *, source: Source
) -> Legislation:
    """The lightweight fallback, for a PDF with a machine-readable text layer: extract the text
    layer, infer the structure, and return `metadata` with that body. `source` describes the PDF
    (`SourceKind.PDF_TEXT`) and replaces the metadata's own source on the result."""
    raise NotImplementedError


def legislation_from_ocr_pdf(
    pdf: bytes, metadata: LegislationMetadata, *, source: Source
) -> Legislation:
    """The heavier fallback, for a PDF with no usable text layer: extract the text by OCR, infer
    the structure, and return `metadata` with that body. `source` describes the PDF
    (`SourceKind.PDF_OCR`) and carries the mean recognition confidence."""
    raise NotImplementedError
