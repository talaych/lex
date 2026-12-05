"""Recognition of page furniture: page numbers and the running headers and footers that repeat.

Furniture is told from text by repetition. A segment or block at the top or bottom of a page is
furniture if similar text is in the same zone of a page near it. `model.pdf.layout` applies this to
the lines of a PDF and `model.pdf.transcript` to the blocks of a transcript.
"""

from __future__ import annotations

import difflib
import re

# A zone segment is furniture if one this similar (by `difflib` ratio of its letters) is in the
# same zone of a page within `FURNITURE_REACH` pages. Alternating headers repeat every second page.
FURNITURE_SIMILARITY = 0.8
FURNITURE_REACH = 4
FURNITURE_MIN_LETTERS = 4
PAGE_NUMBER = re.compile(r"^[\dIVXLivxl]{1,5}\.?$")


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
        True if the text has at least `FURNITURE_MIN_LETTERS` letters and its letters match those
        of an entry for the same zone with a ratio of `FURNITURE_SIMILARITY` or more.
    """
    key = letters(text)
    if len(key) < FURNITURE_MIN_LETTERS:
        return False
    matcher = difflib.SequenceMatcher(None, autojunk=False)
    matcher.set_seq2(key)
    for other_zone, other in near:
        if other_zone != zone:
            continue
        matcher.set_seq1(other)
        if (
            matcher.real_quick_ratio() >= FURNITURE_SIMILARITY
            and matcher.quick_ratio() >= FURNITURE_SIMILARITY
            and matcher.ratio() >= FURNITURE_SIMILARITY
        ):
            return True
    return False
