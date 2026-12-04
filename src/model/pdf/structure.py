"""Inference of document structure from pages of text.

The functions here turn the pages read from a PDF into provisions. They remove page furniture,
join wrapped lines and recognise headings and numbering.
"""

from __future__ import annotations

from model.pdf.extract import Page
from model.provision import Provision


def strip_page_furniture(pages: list[Page]) -> list[Page]:
    """Removes text that is repeated on the pages but is not part of the legislation.

    This covers running headers and footers, page numbers and print-run marks.

    Args:
        pages: The pages of the document.

    Returns:
        The pages without the furniture.
    """
    raise NotImplementedError


def join_wrapped_lines(pages: list[Page]) -> list[str]:
    """Joins the lines that a paragraph is wrapped over into whole paragraphs.

    Lines are joined across page breaks, and hyphenated words are rejoined. Breaks between
    paragraphs are kept.

    Args:
        pages: The pages of the document.

    Returns:
        The paragraphs, in order.
    """
    raise NotImplementedError


def build_provisions(pages: list[Page]) -> list[Provision]:
    """Infers the provisions of a document from its pages.

    Headings are recognised from layout and wording: parts, chapters, cross-headings and
    schedules. Numbered provisions are recognised from their numbering (`1.`, `(1)`, `(a)`) and
    indentation, so a numbered section holds its subsections where the numbering allows.

    Where structure cannot be inferred, the paragraphs become a flat list of provisions. The
    `tag` of a provision is the CLML element that it corresponds to, where that is known. Extent,
    dates, status and annotations are left unset.

    Args:
        pages: The pages of the document.

    Returns:
        The top-level provisions, in order.
    """
    raise NotImplementedError
