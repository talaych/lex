"""Conversion of the lines of a PDF's pages into chunks of text, from layout alone.

A `Chunk` is one paragraph, heading, table or footnote, in reading order. The conversion

1. removes page furniture: page numbers, and running headers and footers, which are the segments
   that repeat in the top or bottom zone of nearby pages;
2. takes footnotes off the foot of a typeset page, as the lines set smaller than the body text;
3. takes margin notes out of the text: the segments that lie outside the body column become
   heading chunks, placed before the paragraph they stand beside;
4. gathers the lines into paragraphs, starting a new one at a numbering label, or after a short
   line when the next line is indented or set off by extra space; and
5. makes a table of a run of lines whose segments line up in the same columns.

Everything it knows about a page is its geometry. What the paragraphs mean is for
`model.legislation.pdf.structure`.
"""

from __future__ import annotations

import itertools
import re
import statistics
from dataclasses import dataclass
from collections import Counter

from model.legislation.pdf.chunks import Chunk, ChunkKind
from model.legislation.pdf.labels import read_label
from model.pdf.extract import Line, Page, Segment
from model.pdf.furniture import strip_furniture
from model.pdf.lines import join_lines, table_rows

# The bottom zone of a page, as a share of its height, where furniture is looked for.
_BOTTOM_ZONE = 0.90
# A line is footnote text if its font size is below this share of the body size, it is in the
# lower part of the page, and a footnote began above it. Footnotes begin `(a)`.
_FOOTNOTE_SIZE = 0.85
_FOOTNOTE_ZONE = 0.6
_FOOTNOTE_START = re.compile(r"^\(\w{1,2}\)")
# The body column is read from lines of one segment of at least this many characters. A segment
# outside it by `_MARGIN_SLACK` points, shorter than `_NOTE_MAX_CHARS`, is a margin note.
_BODY_MIN_CHARS = 40
_BODY_MIN_LINES = 3
_EDGE_JITTER = 2.0  # points within which two left edges are one
_LEFT_MIN_LINES = 6  # lines that make an edge the left edge of the body over the commonest
_RIGHT_PERCENTILE = 0.85
_MARGIN_SLACK = 3.0
_NOTE_MAX_CHARS = 40
# Lines of a margin note are one note if they are within this many line pitches of each other and
# start within `_NOTE_ALIGN_X` points of each other.
_NOTE_PITCH = 2.0
_NOTE_ALIGN_X = 25.0
# A margin note stands beside the first paragraph that starts within this many points above or
# below its first line.
_NOTE_ALIGN_Y = 8.0
# A new paragraph starts after a line that ends this many em short of the right edge, if the next
# line is indented by `_INDENT_EM` or set off by `_PARAGRAPH_GAP` line pitches.
_SHORT_EM = 1.5
_INDENT_EM = 0.5
_PARAGRAPH_GAP = 1.3
# A line after a table row is a wrapped cell if it starts more than this many points to the right
# of the table's first column.
_TABLE_INDENT_SLACK = 3.0


def chunks_from_pages(pages: list[Page]) -> list[Chunk]:
    """Converts the pages of a PDF into chunks in reading order.

    Args:
        pages: The pages, from `model.pdf.extract.read_pages`.

    Returns:
        The chunks. Footnotes are in the list too, after the other chunks of their page.
    """
    lines = strip_furniture(pages, bottom_zone=_BOTTOM_ZONE, lone_page_numbers=False)
    footnotes = _take_footnotes(pages, lines)
    pitch = _line_pitch(lines)
    keyed: list[tuple[tuple[int, float], Chunk]] = []
    paragraphs: list[Chunk] = []
    for page in pages:
        body, notes = _split_margins(lines[page.number])
        left, right = _column(body) or _extent(body)
        found = _gather(body, left, right, pitch)
        if paragraphs and found and _continues(paragraphs[-1], found[0]):
            paragraphs[-1] = paragraphs[-1].model_copy(
                update={"text": join_lines(paragraphs[-1].text, found[0].text)}
            )
            found = found[1:]
        paragraphs.extend(found)
        for note in _note_blocks(notes, pitch):
            # Sorted before the paragraphs that start within `_NOTE_ALIGN_Y` of the note's top.
            keyed.append(((page.number, note.y - _NOTE_ALIGN_Y - 0.001), note))
    keyed.extend(((c.page, c.y), c) for c in paragraphs)
    keyed.extend(((c.page, float("inf")), c) for c in footnotes)
    keyed.sort(key=lambda item: item[0])
    return [chunk for _, chunk in keyed]


# ---- furniture and footnotes ----------------------------------------------------------------


def _take_footnotes(pages: list[Page], lines: dict[int, list[Line]]) -> list[Chunk]:
    """Removes the footnote lines from `lines` and returns them as footnote chunks.

    Only typeset pages are searched, because the font size of a scan's recognition layer carries
    no meaning.
    """
    sizes: Counter[float] = Counter()
    for page_lines in lines.values():
        for line in page_lines:
            sizes[round(line.size, 1)] += len(line.text)
    if not sizes:
        return []
    body_size = sizes.most_common(1)[0][0]
    out: list[Chunk] = []
    for page in pages:
        if page.scanned:
            continue
        kept: list[Line] = []
        current: list[str] | None = None
        for line in lines[page.number]:
            small = line.size < _FOOTNOTE_SIZE * body_size and line.y > _FOOTNOTE_ZONE * page.height
            if small and _FOOTNOTE_START.match(line.text):
                if current:
                    out.append(_footnote(current, page.number))
                current = [line.text]
            elif small and current is not None:
                current.append(line.text)
            else:
                if current:
                    out.append(_footnote(current, page.number))
                current = None
                kept.append(line)
        if current:
            out.append(_footnote(current, page.number))
        lines[page.number] = kept
    return out


def _footnote(parts: list[str], page: int) -> Chunk:
    """Makes a footnote chunk from its lines."""
    text = parts[0]
    for part in parts[1:]:
        text = join_lines(text, part)
    return Chunk(kind="footnote", text=text, page=page)


# ---- margins --------------------------------------------------------------------------------


def _split_margins(lines: list[Line]) -> tuple[list[Line], list[Line]]:
    """Separates the lines of the body column from margin notes.

    Returns:
        The body lines, and the margin lines, each with the segments that lie beyond the body
        column. Without enough text to find the column, every line is body.
    """
    column = _column(lines)
    if column is None:
        return lines, []
    left, right = column
    body: list[Line] = []
    notes: list[Line] = []
    for line in lines:
        inside = [
            s
            for s in line.segments
            if not (s.x1 <= left - _MARGIN_SLACK or s.x0 >= right + _MARGIN_SLACK)
        ]
        outside = [s for s in line.segments if s not in inside]
        if outside and all(len(s.text) < _NOTE_MAX_CHARS for s in outside):
            notes.append(line.model_copy(update={"segments": outside}))
            if inside:
                body.append(line.model_copy(update={"segments": inside}))
        else:
            body.append(line)
    return body, notes


def _column(lines: list[Line]) -> tuple[float, float] | None:
    """Returns the left and right edges of the body column of a page, or None if unclear.

    The left edge is the commonest left edge of the lines of one long segment, the right edge a
    high percentile of their right edges.
    """
    wide = [ln for ln in lines if len(ln.segments) == 1 and len(ln.text) >= _BODY_MIN_CHARS]
    if len(wide) < _BODY_MIN_LINES:
        return None
    edges = Counter(round(ln.x0) for ln in wide)
    most = max(edges.values())
    left = min(edge for edge, count in edges.items() if count == most)
    # If the rows of a table start their second column at that edge, the body is the lines that
    # start further left, if there are many of them.
    rows = sum(
        1 for ln in lines if len(ln.segments) >= 2 and abs(ln.segments[1].x0 - left) <= _EDGE_JITTER
    )
    outer = [e for e, n in edges.items() if e < left - _EDGE_JITTER and n >= _LEFT_MIN_LINES]
    if rows and outer:
        left = max(outer, key=lambda e: edges[e])
    rights = sorted(ln.x1 for ln in wide)
    return float(left), rights[int(_RIGHT_PERCENTILE * (len(rights) - 1))]


def _extent(lines: list[Line]) -> tuple[float, float]:
    """Returns the leftmost and rightmost edges of the lines, for a page with no clear column."""
    return min((ln.x0 for ln in lines), default=0.0), max((ln.x1 for ln in lines), default=0.0)


def _note_blocks(notes: list[Line], pitch: float) -> list[Chunk]:
    """Joins the consecutive lines of each margin note into one heading chunk."""
    blocks: list[list[Line]] = []
    for line in sorted(notes, key=lambda n: (n.page, n.y)):
        last = blocks[-1] if blocks else None
        if (
            last
            and line.y - last[-1].y < _NOTE_PITCH * pitch
            and abs(line.x0 - last[0].x0) < _NOTE_ALIGN_X
        ):
            last.append(line)
        else:
            blocks.append([line])
    out = []
    for block in blocks:
        text = block[0].text
        for line in block[1:]:
            text = join_lines(text, line.text)
        out.append(Chunk(kind="heading", text=text, page=block[0].page, y=block[0].y))
    return out


# ---- paragraphs and tables ------------------------------------------------------------------


def _line_pitch(lines: dict[int, list[Line]]) -> float:
    """Returns the median distance between consecutive lines of a page, over the document."""
    steps = [
        b.y - a.y
        for page_lines in lines.values()
        for a, b in itertools.pairwise(page_lines)
        if 0 < b.y - a.y < 30
    ]
    return statistics.median(steps) if steps else 12.0


@dataclass
class _Open:
    """A chunk being gathered line by line."""

    kind: ChunkKind
    text: str
    y: float
    indented: bool = False

    def add_row(self, row: str) -> None:
        """Adds a row to a table."""
        self.text += ("\n" if self.text else "") + row


def _gather(lines: list[Line], left: float, right: float, pitch: float) -> list[Chunk]:
    """Gathers the body lines of one page into paragraph and table chunks."""
    if not lines:
        return []
    page = lines[0].page
    table_row = table_rows([line.segments for line in lines])
    out: list[_Open] = []
    columns: list[float] | None = None
    previous: Line | None = None
    for i, line in enumerate(lines):
        if len(line.segments) >= 2 and (not table_row[i] or _hangs(line)):
            joined = " ".join(s.text for s in line.segments)
            line = line.model_copy(
                update={"segments": [Segment(x0=line.x0, x1=line.x1, text=joined, size=line.size)]}
            )
        if len(line.segments) >= 2:
            if columns is None:
                out.append(_Open("table", "", line.y))
            columns = sorted({round(s.x0) for s in line.segments} | set(columns or ()))
            out[-1].add_row(" | ".join(s.text for s in line.segments))
            previous = line
            continue
        if columns is not None:
            if line.x0 > columns[0] + _TABLE_INDENT_SLACK:  # a wrapped cell
                out[-1].text += " " + line.text
                previous = line
                continue
            columns = None
        starts = previous is None or out[-1].kind == "table" or read_label(line.text) is not None
        if not starts:
            assert previous is not None
            short = previous.x1 < right - _SHORT_EM * line.size
            indented = line.x0 >= left + _INDENT_EM * line.size
            spaced = line.y - previous.y >= _PARAGRAPH_GAP * pitch
            starts = short and (indented or spaced)
        if starts:
            out.append(_Open("text", line.text, line.y, line.x0 >= left + _INDENT_EM * line.size))
        else:
            out[-1].text = join_lines(out[-1].text, line.text)
        previous = line
    return [Chunk(kind=c.kind, text=c.text, page=page, y=c.y, indented=c.indented) for c in out]


def _hangs(line: Line) -> bool:
    """Reports whether a line is the first line of a paragraph whose label stands apart from its text.

    The label (`1.`) is a segment of its own, and the text that follows it is a run of prose rather
    than a cell. Such a line has the columns of a table row when the paragraphs next to it are set
    the same way, but a table's rows are short.
    """
    if len(line.segments) != 2:
        return False
    label = read_label(line.segments[0].text)
    return (
        label is not None
        and not label.rest.strip()
        and len(line.segments[1].text) >= _BODY_MIN_CHARS
    )


def _continues(previous: Chunk, first: Chunk) -> bool:
    """Reports whether the first chunk of a page continues the last chunk of the page before.

    It does if both are text, the first neither starts with a label nor is indented, and the
    last one does not end a sentence.
    """
    return (
        previous.kind == "text"
        and first.kind == "text"
        and not first.indented
        and read_label(first.text) is None
        and not previous.text.rstrip().endswith((".", ";", ":"))
    )
