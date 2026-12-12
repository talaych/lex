"""Recognition of page furniture: page numbers and the running headers and footers that repeat.

Furniture is told from text by repetition. A segment or block at the top or bottom of a page is
furniture if similar text is in the same zone of a page near it. `strip_furniture` applies this to
the lines of a PDF's pages; `repeats` and `letters` serve the same test on other text.
"""

from __future__ import annotations

import difflib
import re

from model.pdf.extract import Line, Page

# A zone segment is furniture if one this similar (by `difflib` ratio of its letters) is in the
# same zone of a page within `FURNITURE_REACH` pages. Alternating headers repeat every second page.
_FURNITURE_SIMILARITY = 0.8
FURNITURE_REACH = 4
_FURNITURE_MIN_LETTERS = 4
# A running header or footer is short. Text with more letters than this is never furniture, which
# keeps similar passages of a document's own text (sections in the same form on nearby pages) and
# bounds the cost of the comparison.
_FURNITURE_MAX_LETTERS = 600
PAGE_NUMBER = re.compile(r"^[\dIVXLivxl]{1,5}\.?$")
# A segment that opens with a paragraph label (`27. That length of ...`) is the text of a provision
# or of a table row, whatever it repeats. The first row of each page of a table is often a
# repeat of the first row of the page before it, with another number.
_LABELLED = re.compile(r"^\(?\d{1,3}[A-Za-z]?[.)]\s+[A-Za-z\u201c\"(]")
# The running head or foot of a page of the Official Journal: the language, the issue and page
# (`L 225/13`) and the date, in any order, or the name of the Journal. A page number in it makes
# each page's differ, and its few letters are too few to match.
_JOURNAL_PAGE = re.compile(
    r"^(?:EN|(?:[LC]\s?\d{1,3}/\d{1,3}|\d{1,2}\.\s?\d{1,2}\.\s?\d{2,4}"
    r"|Official Journal of the European (?:Communities|Union))(?:\s+|$))+$"
)
_JOURNAL_REFERENCE = re.compile(r"[LC]\s?\d{1,3}/\d{1,3}|Official Journal")
# The top zone of a page, as a share of its height, where furniture is looked for. The bottom zone
# starts at a share that the caller gives.
_TOP_ZONE = 0.12


def _is_journal_page(text: str) -> bool:
    """Reports whether a segment is the running head or foot of a page of the Official Journal."""
    text = text.strip()
    return text == "EN" or bool(_JOURNAL_PAGE.match(text) and _JOURNAL_REFERENCE.search(text))


def letters(text: str) -> str:
    """Returns the lower-case letters of the text, which is how furniture is compared."""
    return re.sub(r"[^a-z]", "", text.lower())


def repeats(zone: str, text: str, near: list[tuple[str, str]]) -> bool:
    """Reports whether similar text is in the same zone of a nearby page.

    Args:
        zone: `top` or `bottom`.
        text: The text of a segment or block at the edge of a page.
        near: The `(zone, letters)` of the edge text of the pages within `FURNITURE_REACH`.

    Returns:
        True if the text has between `_FURNITURE_MIN_LETTERS` and `_FURNITURE_MAX_LETTERS` letters
        and its letters match those of an entry for the same zone, no longer than that, with a
        ratio of `_FURNITURE_SIMILARITY` or more.
    """
    key = letters(text)
    if not _FURNITURE_MIN_LETTERS <= len(key) <= _FURNITURE_MAX_LETTERS:
        return False
    matcher = difflib.SequenceMatcher(None, autojunk=False)
    matcher.set_seq2(key)
    for other_zone, other in near:
        if other_zone != zone or len(other) > _FURNITURE_MAX_LETTERS:
            continue
        matcher.set_seq1(other)
        if (
            matcher.real_quick_ratio() >= _FURNITURE_SIMILARITY
            and matcher.quick_ratio() >= _FURNITURE_SIMILARITY
            and matcher.ratio() >= _FURNITURE_SIMILARITY
        ):
            return True
    return False


def strip_furniture(
    pages: list[Page], *, bottom_zone: float, lone_page_numbers: bool
) -> dict[int, list[Line]]:
    """Returns each page's lines without page numbers and repeated headers and footers.

    A segment in the top or bottom zone is furniture if it is a page number, or if similar text is
    in the same zone of a page within `FURNITURE_REACH`, or if it is the running head or foot of a
    page of the Official Journal. A segment that opens with a paragraph label is not furniture
    because it repeats.

    Args:
        pages: The pages, from `model.pdf.extract.read_pages`.
        bottom_zone: The share of a page's height below which a line is in the bottom zone.
        lone_page_numbers: Whether a page number is furniture only when it is alone on its line,
            so that a number in front of other text, such as the `4.` of a heading, is kept.

    Returns:
        The kept lines, by page number. A line that loses some segments keeps the rest.
    """

    def zone(page: Page, line: Line) -> str | None:
        if line.y < _TOP_ZONE * page.height:
            return "top"
        if line.y > bottom_zone * page.height:
            return "bottom"
        return None

    zoned: dict[int, list[tuple[str, str]]] = {
        p.number: [
            (where, letters(s.text))
            for line in p.lines
            if (where := zone(p, line))
            for s in line.segments
            if len(letters(s.text)) >= _FURNITURE_MIN_LETTERS
        ]
        for p in pages
    }
    out: dict[int, list[Line]] = {}
    for page in pages:
        near = [
            item
            for q, items in zoned.items()
            if q != page.number and abs(q - page.number) <= FURNITURE_REACH
            for item in items
        ]
        kept: list[Line] = []
        for line in page.lines:
            where = zone(page, line)
            segments = line.segments
            if where:
                alone = len(segments) == 1
                segments = [
                    s
                    for s in segments
                    if not ((alone or not lone_page_numbers) and PAGE_NUMBER.match(s.text))
                    and not _is_journal_page(s.text)
                    and (_LABELLED.match(s.text) or not repeats(where, s.text, near))
                ]
            if segments:
                kept.append(line.model_copy(update={"segments": segments}))
        out[page.number] = kept
    return out
