"""Extraction of lines of text from a PDF, with the layout detail needed to infer structure."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class TextLine(BaseModel):
    """One line of text on a page."""

    model_config = ConfigDict(frozen=True)

    text: str
    x: float  # left edge, in points from the page's left
    y: float  # baseline, in points from the page's top
    font_size: float | None = None
    bold: bool = False
    confidence: float | None = None  # OCR only: mean character confidence, 0..1


class Page(BaseModel):
    model_config = ConfigDict(frozen=True)

    number: int  # 1-based
    width: float
    height: float
    lines: list[TextLine]


def has_text_layer(pdf: bytes, *, min_chars_per_page: int = 100) -> bool:
    """Whether the PDF has a machine-readable text layer: enough extractable characters per page
    on average. Used to choose between the text-layer and OCR extraction."""
    raise NotImplementedError


def extract_text_layer(pdf: bytes) -> list[Page]:
    """Pages and lines read from the PDF's text layer, in reading order."""
    raise NotImplementedError


def extract_ocr(pdf: bytes, *, language: str = "eng") -> list[Page]:
    """Pages and lines read by rendering each page and running optical character recognition.
    Lines carry the recogniser's confidence."""
    raise NotImplementedError
