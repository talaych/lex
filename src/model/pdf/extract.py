"""Extraction of lines of text from a PDF.

Each line keeps the layout detail that is needed to infer structure: its position, font size and
weight. `TextLine` and `Page` hold the result. The functions produce it either from the PDF's
text layer or by optical character recognition (OCR).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class TextLine(BaseModel):
    """One line of text on a page, with its position and typography.

    `confidence` is set only for text read by OCR.
    """

    model_config = ConfigDict(frozen=True)

    text: str
    x: float  # left edge, in points from the page's left
    y: float  # baseline, in points from the page's top
    font_size: float | None = None
    bold: bool = False
    confidence: float | None = None  # OCR only: mean character confidence, 0..1


class Page(BaseModel):
    """One page of a PDF, with its lines in reading order."""

    model_config = ConfigDict(frozen=True)

    number: int  # 1-based
    width: float
    height: float
    lines: list[TextLine]


def has_text_layer(pdf: bytes, *, min_chars_per_page: int = 100) -> bool:
    """Reports whether a PDF has a machine-readable text layer.

    This chooses between text-layer and OCR extraction.

    Args:
        pdf: The bytes of the PDF.
        min_chars_per_page: The average number of extractable characters per page that the PDF
            must reach to count as having a text layer.

    Returns:
        True if the PDF has a text layer.
    """
    raise NotImplementedError


def extract_text_layer(pdf: bytes) -> list[Page]:
    """Reads the pages and lines from the text layer of a PDF.

    Args:
        pdf: The bytes of the PDF.

    Returns:
        The pages in order, each with its lines in reading order.
    """
    raise NotImplementedError


def extract_ocr(pdf: bytes, *, language: str = "eng") -> list[Page]:
    """Reads the pages and lines of a PDF by optical character recognition.

    Each page is rendered as an image and recognised. Each line carries the confidence of the
    recogniser.

    Args:
        pdf: The bytes of the PDF.
        language: The language that the recogniser expects, as its language code.

    Returns:
        The pages in order, each with its lines in reading order.
    """
    raise NotImplementedError
