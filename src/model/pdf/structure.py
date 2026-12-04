"""Inference of document structure from pages of text."""

from __future__ import annotations

from model.pdf.extract import Page
from model.provision import Provision


def strip_page_furniture(pages: list[Page]) -> list[Page]:
    """Remove text repeated on the pages of a document that is not part of the legislation:
    running headers and footers, page numbers, and print-run marks."""
    raise NotImplementedError


def join_wrapped_lines(pages: list[Page]) -> list[str]:
    """Paragraphs of text: lines wrapped within a paragraph are joined (including across pages
    and with hyphenated words rejoined), and paragraph breaks kept."""
    raise NotImplementedError


def build_provisions(pages: list[Page]) -> list[Provision]:
    """The provisions of the document in order.

    Headings are recognised from layout and wording (parts, chapters, cross-headings,
    schedules), and numbered provisions from their numbering (`1.`, `(1)`, `(a)`) and
    indentation, so a numbered section nests its subsections where the numbering allows. Where
    structure cannot be inferred, paragraphs become a flat list of provisions. `tag` is the CLML
    element the provision corresponds to where known. Extent, dates, status and annotations are
    left unset.
    """
    raise NotImplementedError
