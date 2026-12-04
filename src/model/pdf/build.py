"""Assembly of a `Legislation` from the metadata of an item and one of its PDFs.

There is one function for each fallback. Each takes the item's metadata from CLML and replaces
the missing body with one built from the PDF.
"""

from __future__ import annotations

from model.legislation import Legislation, LegislationMetadata, Source


def legislation_from_text_pdf(
    pdf: bytes, metadata: LegislationMetadata, *, source: Source
) -> Legislation:
    """Builds a `Legislation` from a PDF with a machine-readable text layer.

    This is the lightweight fallback. It extracts the text layer, infers the structure and
    attaches the resulting body to `metadata`.

    Args:
        pdf: The bytes of the PDF.
        metadata: The metadata of the item, from its CLML.
        source: Where the PDF came from, with kind `SourceKind.PDF_TEXT`. It replaces the source
            in `metadata`.

    Returns:
        The legislation, with the metadata and source given and the body inferred from the PDF.
    """
    raise NotImplementedError


def legislation_from_ocr_pdf(
    pdf: bytes, metadata: LegislationMetadata, *, source: Source
) -> Legislation:
    """Builds a `Legislation` from a PDF that has no usable text layer.

    This is the heavier fallback. It extracts the text by OCR, infers the structure and attaches
    the resulting body to `metadata`.

    Args:
        pdf: The bytes of the PDF.
        metadata: The metadata of the item, from its CLML.
        source: Where the PDF came from, with kind `SourceKind.PDF_OCR` and the mean recognition
            confidence. It replaces the source in `metadata`.

    Returns:
        The legislation, with the metadata and source given and the body inferred from the PDF.
    """
    raise NotImplementedError
