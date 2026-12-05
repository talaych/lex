"""Joining the lines of a paragraph, and telling the lines of a table from running text.

Both work on the lines of a PDF page as `model.pdf.extract` reads them.
"""

from __future__ import annotations

from collections.abc import Sequence

from model.pdf.extract import Segment

SOFT_HYPHEN = "\u00ad"

# Segments of neighbouring lines are in the same columns if their x positions agree within
# `_COLUMN_BIN` points (and the bin next to it) on at least `_TABLE_COLUMNS` columns, for lines up
# to `_TABLE_REACH` lines apart.
_COLUMN_BIN = 3.0
_TABLE_REACH = 4
_TABLE_COLUMNS = 2


def join_lines(first: str, second: str) -> str:
    """Joins two lines of one paragraph, repairing a word broken at a line end.

    A soft hyphen at the end of the first is dropped. A hyphen is kept, because it may belong to
    the word, but the space is left out when the next line continues in lower case.
    """
    first = first.rstrip()
    if first.endswith(SOFT_HYPHEN):
        return first[:-1] + second
    if first.endswith("-") and second[:1].islower():
        return first + second
    return first + " " + second


def table_rows(lines: Sequence[Sequence[Segment]]) -> list[bool]:
    """Marks the lines that are rows of a table.

    A line of several segments is a table row if a line within `_TABLE_REACH` lines has segments at
    the same x positions in at least two columns. Any other line of several segments has a stray
    gap in running text.

    Args:
        lines: The segments of each line, in order.

    Returns:
        For each line, whether it is a table row.
    """
    columns = [
        {round(s.x0 / _COLUMN_BIN) for s in segments} if len(segments) >= 2 else set()
        for segments in lines
    ]
    marks = []
    for i, mine in enumerate(columns):
        near = [
            columns[j]
            for j in range(max(0, i - _TABLE_REACH), min(len(columns), i + _TABLE_REACH + 1))
            if j != i and columns[j]
        ]
        spread = {c + d for c in mine for d in (-1, 0, 1)}
        marks.append(bool(mine) and any(len(spread & other) >= _TABLE_COLUMNS for other in near))
    return marks
