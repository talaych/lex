"""Extraction of lines of text from the text layer of a PDF.

pdfminer supplies the characters of each page with their position, size and font, in the order
the PDF draws them. Its own layout analysis is not used. A page is read in three steps:

1. Characters on one baseline form a row. A row keeps the PDF's drawing order, because the word
   boxes of a scan's recognition layer drift by a few points, which makes left-to-right order
   unreliable there, while the drawing order is the order the words were recognised in.
2. A row is cut into segments where the horizontal gap between characters is wide, and where a
   justified page's right edge is crossed, so that margin notes, columns and table cells come out
   as separate segments of a line instead of running into the text. The segments of a line are
   put in left-to-right order.
3. Each segment's text is built with a space wherever the gap is that of a word.

`Page` and `Line` hold the result. A page also records whether images cover it, which
is how a scanned page is told from one typeset digitally.

A page whose content stream cannot be decoded, which a damaged file can have, is read as a page
with no text, and a warning says which. The other pages are still read.
"""

from __future__ import annotations

import io
import itertools
import logging
import statistics
from collections import Counter
from collections.abc import Iterator

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import LTChar, LTImage, LTPage
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage
from pydantic import BaseModel, ConfigDict

logger = logging.getLogger(__name__)

# Characters whose vertical centres are within this fraction of the font size share a row. The size
# is the larger of the character's and the row's, so that a superscript (`7th`) joins its line.
_ROW_TOLERANCE = 0.4
# A gap wider than this many em (font sizes) between characters is a space.
WORD_GAP_EM = 0.15
# A gap wider than this many em starts a new segment. Word gaps of typeset and recognised text
# are almost all below 0.75 em; the gaps between columns and margin notes are above 1.5 em.
_SEGMENT_GAP_EM = 1.25
# A step back by more than this many em, in drawing order, starts a new segment.
_BACKWARD_EM = -1.0
# A page has a justified right edge when this share of its rows of at least `_EDGE_MIN_CHARS`
# characters end within `_EDGE_BIN` points of the same x position. Text beyond the edge is cut off
# as a segment of its own, if the gap before it is more than `_EDGE_MIN_GAP_EM`.
_EDGE_MIN_CHARS = 30
_EDGE_BIN = 1.5
_EDGE_SHARE = 0.2
_EDGE_MIN_ROWS = 4
_EDGE_MARGIN = 2.0
_EDGE_MIN_GAP_EM = 0.3
# A page is a scan if its images together cover at least this share of it. A scan is often stored
# as several strips, so the areas are added up.
_SCAN_COVERAGE = 0.7


# The pages read to decide whether a PDF has a text layer, from the start of the PDF.
PROBE_PAGES = 3
# The PDF has text if its probe pages hold at least this many characters in all.
MIN_CHARS = 100


class Segment(BaseModel):
    """A run of text on one line with no wide gap in it."""

    model_config = ConfigDict(frozen=True)

    x0: float  # left edge, in points from the page's left
    x1: float  # right edge
    text: str
    size: float  # median font size in points


class Line(BaseModel):
    """One line of a page: its segments in drawing order."""

    model_config = ConfigDict(frozen=True)

    page: int  # 1-based number of the page
    y: float  # vertical centre, in points from the page's top
    segments: list[Segment]

    @property
    def x0(self) -> float:
        """Returns the left edge of the line."""
        return min(s.x0 for s in self.segments)

    @property
    def x1(self) -> float:
        """Returns the right edge of the line."""
        return max(s.x1 for s in self.segments)

    @property
    def size(self) -> float:
        """Returns the median font size of the line."""
        return statistics.median(s.size for s in self.segments)

    @property
    def text(self) -> str:
        """Returns the text of the line, with its segments joined by two spaces."""
        return "  ".join(s.text for s in self.segments)


class Page(BaseModel):
    """One page of a PDF with its lines from top to bottom."""

    model_config = ConfigDict(frozen=True)

    number: int  # 1-based
    width: float
    height: float
    scanned: bool  # images cover the page, so any text on it is a recognition layer
    lines: list[Line]


def read_pages(pdf: bytes, *, max_pages: int | None = None) -> list[Page]:
    """Reads the pages and lines from the text layer of a PDF.

    Args:
        pdf: The bytes of the PDF.
        max_pages: The number of pages to read from the start, or None for all.

    Returns:
        The pages in order. A page with no text layer has no lines.

    Raises:
        ValueError: If the bytes are not a PDF that can be read.
    """
    try:
        return [
            _read_page(page, number)
            for number, page in enumerate(_layout_pages(io.BytesIO(pdf), max_pages or 0), 1)
        ]
    except Exception as e:  # pdfminer raises many types for a damaged file
        raise ValueError(f"cannot read the PDF: {e}") from e


def _layout_pages(file: io.BytesIO, max_pages: int) -> Iterator[LTPage]:
    """Yields pdfminer's page objects with their characters in the order the PDF draws them.

    `pdfminer.high_level.extract_pages` runs pdfminer's layout analysis even when it is given no
    `laparams`. This uses the page aggregator directly, with no `laparams`, so no characters are
    regrouped or reordered.
    """
    manager = PDFResourceManager()
    device = PDFPageAggregator(manager, laparams=None)
    interpreter = PDFPageInterpreter(manager, device)
    for number, page in enumerate(PDFPage.get_pages(file, maxpages=max_pages), 1):
        try:
            interpreter.process_page(page)
        except Exception as e:  # the content stream of a damaged page raises many types
            logger.warning("page %d: the content cannot be read, so it has no text: %s", number, e)
            yield LTPage(number, page.mediabox)
        else:
            yield device.get_result()


def _read_page(page: LTPage, number: int) -> Page:
    """Converts a pdfminer page into a `Page`."""
    chars: list[LTChar] = []
    covered = 0.0
    area = page.width * page.height
    for item in _walk(page):
        if isinstance(item, LTChar):
            if item.get_text().strip():
                chars.append(item)
        elif isinstance(item, LTImage):
            covered += item.width * item.height
    rows = _rows(chars)
    cut = _right_edge(rows)
    lines = [
        Line(
            page=number,
            y=page.height - mid,
            segments=sorted(_segments(row, cut), key=lambda segment: segment.x0),
        )
        for mid, row in rows
    ]
    lines.sort(key=lambda line: line.y)
    return Page(
        number=number,
        width=page.width,
        height=page.height,
        scanned=covered >= _SCAN_COVERAGE * area,
        lines=lines,
    )


def _walk(node: object) -> Iterator[object]:
    """Yields every layout object below `node`, descending into figures."""
    for child in node:  # type: ignore[attr-defined]
        yield child
        if hasattr(child, "__iter__"):
            yield from _walk(child)


def _rows(chars: list[LTChar]) -> list[tuple[float, list[LTChar]]]:
    """Groups characters into rows by baseline, keeping their drawing order within a row."""
    rows: list[tuple[float, list[LTChar]]] = []
    sizes: list[float] = []  # the largest character size of each row
    for c in chars:
        mid = (c.y0 + c.y1) / 2
        # The most recent rows are tried first: text is drawn a row at a time.
        for k in range(len(rows) - 1, -1, -1):
            row_mid, row = rows[k]
            if abs(row_mid - mid) <= _ROW_TOLERANCE * max(c.size, sizes[k]):
                row.append(c)
                sizes[k] = max(sizes[k], c.size)
                break
        else:
            rows.append((mid, [c]))
            sizes.append(c.size)
    return rows


def _right_edge(rows: list[tuple[float, list[LTChar]]]) -> float | None:
    """Returns the x position of a justified page's right edge, or None if it has none."""
    ends = Counter(
        round(max(c.x1 for c in row) / _EDGE_BIN) for _, row in rows if len(row) >= _EDGE_MIN_CHARS
    )
    if not ends:
        return None
    bin_, count = ends.most_common(1)[0]
    if count < max(_EDGE_MIN_ROWS, _EDGE_SHARE * sum(ends.values())):
        return None
    return bin_ * _EDGE_BIN + _EDGE_MARGIN


def _segments(row: list[LTChar], cut: float | None) -> list[Segment]:
    """Cuts a row into segments at wide gaps and at the page's right edge, and reads their text."""
    runs: list[list[LTChar]] = [[row[0]]]
    for a, b in itertools.pairwise(row):
        gap = (b.x0 - a.x1) / max(a.size, 1.0)
        beyond_edge = cut is not None and a.x0 < cut <= b.x0 and gap > _EDGE_MIN_GAP_EM
        if gap >= _SEGMENT_GAP_EM or gap < _BACKWARD_EM or beyond_edge:
            runs.append([b])
        else:
            runs[-1].append(b)
    out = []
    for run in runs:
        text = run[0].get_text()
        for a, b in itertools.pairwise(run):
            spaced = (b.x0 - a.x1) / max(a.size, 1.0) > WORD_GAP_EM
            text += (" " if spaced else "") + b.get_text()
        out.append(
            Segment(
                x0=min(c.x0 for c in run),
                x1=max(c.x1 for c in run),
                text=text.strip(),
                size=statistics.median(c.size for c in run),
            )
        )
    return out
