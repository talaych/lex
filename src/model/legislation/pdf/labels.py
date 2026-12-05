"""Recognition of the numbering and headings that start structural elements in plain text.

A label is the number that opens a numbered provision: `1.`, `1.—(1)`, `(2)`, `(a)`, `(i)`, `(A)`
or `Article 1`. `read_label` reads one from the start of a paragraph. A label read here is only a
candidate: `model.legislation.pdf.structure` accepts it only if it continues the numbering that
went before.
"""

from __future__ import annotations

import re
from typing import NamedTuple


class Label(NamedTuple):
    """A numbering label read from the start of a paragraph."""

    level: int  # 1 for `1.` or `Article 1`, 2 for `(1)`, 3 for `(a)` or `(i)`, 5 for `(A)`
    number: str  # as it is written, without punctuation: `1`, `3A`, `Article 4`, `a`, `ii`
    rest: str  # the text of the paragraph after the label


# The stray non-word characters allowed inside the brackets of `(1)` absorb a recognition error
# such as `({1)`.
_PATTERNS = (
    (1, re.compile(r"^(Article\s+\d{1,3}[A-Z]{0,2})\s*\.?\s*(?=\S|$)")),
    (1, re.compile(r"^(\d{1,3}[A-Z]{0,2})\s*\.(?!\d)\s*[—–-]*\s*(?=\S|$)")),
    (2, re.compile(r"^\(\W?(\d{1,3}[A-Z]{0,2})\W?\)\s*")),
    (3, re.compile(r"^\(([a-z]{1,4})\)\s*")),
    (5, re.compile(r"^\(([A-Z]{1,2})\)\s*")),
)

_ROMAN = {"i": 1, "v": 5, "x": 10}


def read_label(text: str) -> Label | None:
    """Reads the numbering label at the start of a paragraph.

    A bracketed lower-case token is read as a level-3 label, whether it is a letter or a roman
    numeral such as `(ii)`; the caller chooses between level 3 and level 4.

    Args:
        text: The text of the paragraph.

    Returns:
        The label, or None if the paragraph does not start with one.
    """
    for level, pattern in _PATTERNS:
        match = pattern.match(text)
        if match:
            return Label(level, match.group(1), text[match.end() :])
    return None


def roman_value(token: str) -> int | None:
    """Returns the value of a lower-case roman numeral of `i`, `v` and `x`, or None."""
    if not token or any(c not in _ROMAN for c in token):
        return None
    total = 0
    for c, following in zip(token, token[1:] + " "):
        value = _ROMAN[c]
        total += -value if following in _ROMAN and _ROMAN[following] > value else value
    return total


def leading_int(number: str) -> int:
    """Returns the integer part of a number such as `3A` or `Article 12`."""
    return int(re.search(r"\d+", number).group())  # type: ignore[union-attr]


def letter_index(token: str) -> int | None:
    """Returns 1 for `a` to 26 for `z` and 1..26 for `A`..`Z`, or None for any other token."""
    if len(token) == 1 and token.isalpha():
        return ord(token.lower()) - 96
    return None
