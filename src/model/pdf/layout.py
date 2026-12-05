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
`model.pdf.structure`.
"""

from __future__ import annotations

import difflib
import itertools
import re
import statistics
from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict

from model.pdf.extract import Line, Page, Segment
from model.pdf.labels import read_label

# The top and bottom zones of a page, as shares of its height, where furniture is looked for.
TOP_ZONE = 0.12
BOTTOM_ZONE = 0.90
# A zone segment is furniture if one this similar (by `difflib` ratio of its letters) is in the
# same zone of a page within `FURNITURE_REACH` pages. Alternating headers repeat every second page.
FURNITURE_SIMILARITY = 0.8
FURNITURE_REACH = 4
FURNITURE_MIN_LETTERS = 4
PAGE_NUMBER = re.compile(r"^[\dIVXLivxl]{1,5}\.?$")
# A line is footnote text if its font size is below this share of the body size, it is in the
# lower part of the page, and a footnote began above it. Footnotes begin `(a)`.
FOOTNOTE_SIZE = 0.85
FOOTNOTE_ZONE = 0.6
FOOTNOTE_START = re.compile(r"^\(\w{1,2}\)")
# The body column is read from lines of one segment of at least this many characters. A segment
# outside it by `MARGIN_SLACK` points, shorter than `NOTE_MAX_CHARS`, is a margin note.
BODY_MIN_CHARS = 40
BODY_MIN_LINES = 3
RIGHT_PERCENTILE = 0.85
MARGIN_SLACK = 3.0
NOTE_MAX_CHARS = 40
# Lines of a margin note are one note if they are within this many line pitches of each other and
# start within `NOTE_ALIGN_X` points of each other.
NOTE_PITCH = 2.0
NOTE_ALIGN_X = 25.0
# A margin note stands beside the first paragraph that starts within this many points above or
# below its first line.
NOTE_ALIGN_Y = 8.0
# A new paragraph starts after a line that ends this many em short of the right edge, if the next
# line is indented by `INDENT_EM` or set off by `PARAGRAPH_GAP` line pitches.
SHORT_EM = 1.5
INDENT_EM = 0.5
PARAGRAPH_GAP = 1.3
# Segments of neighbouring lines are in the same columns if their x positions agree within
# `COLUMN_SLACK` points on at least two columns, for lines up to `TABLE_REACH` lines apart.
COLUMN_BIN = 3.0
TABLE_REACH = 4
TABLE_COLUMNS = 2
TABLE_INDENT_SLACK = 3.0

ChunkKind = Literal["text", "heading", "table", "footnote"]


class Chunk(BaseModel):
    """One block of text from a PDF.

    A table is the rows joined by newlines, each row's cells joined by ` | `.
    """

    model_config = ConfigDict(frozen=True)

    kind: ChunkKind
    text: str
    page: int  # 1-based page where the chunk starts
    y: float = 0.0  # vertical position of its first line on that page
    indented: bool = False  # its first line is indented relative to the body column


def chunks_from_pages(pages: list[Page]) -> list[Chunk]:
    """Converts the pages of a PDF into chunks in reading order.

    Args:
        pages: The pages, from `model.pdf.extract.read_pages`.

    Returns:
        The chunks. Footnotes are in the list too, after the other chunks of their page.
    """
    lines = _strip_furniture(pages)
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
            # Sorted before the paragraphs that start within `NOTE_ALIGN_Y` of the note's top.
            keyed.append(((page.number, note.y - NOTE_ALIGN_Y - 0.001), note))
    keyed.extend(((c.page, c.y), c) for c in paragraphs)
    keyed.extend(((c.page, float("inf")), c) for c in footnotes)
    keyed.sort(key=lambda item: item[0])
    return [chunk for _, chunk in keyed]


# ---- furniture and footnotes ----------------------------------------------------------------


def letters(text: str) -> str:
    """Returns the lower-case letters of the text, which is how furniture is compared."""
    return re.sub(r"[^a-z]", "", text.lower())


def _zone(page: Page, line: Line) -> str | None:
    """Returns `top` or `bottom` if the line is in a furniture zone of its page."""
    if line.y < TOP_ZONE * page.height:
        return "top"
    if line.y > BOTTOM_ZONE * page.height:
        return "bottom"
    return None


def _strip_furniture(pages: list[Page]) -> dict[int, list[Line]]:
    """Returns each page's lines without page numbers and repeated headers and footers."""
    zoned: dict[int, list[tuple[str, str]]] = {
        p.number: [
            (zone, letters(s.text))
            for line in p.lines
            if (zone := _zone(p, line))
            for s in line.segments
            if len(letters(s.text)) >= FURNITURE_MIN_LETTERS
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
            zone = _zone(page, line)
            segments = line.segments
            if zone:
                segments = [
                    s
                    for s in segments
                    if not PAGE_NUMBER.match(s.text) and not repeats(zone, s.text, near)
                ]
            if segments:
                kept.append(line.model_copy(update={"segments": segments}))
        out[page.number] = kept
    return out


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
        if matcher.real_quick_ratio() >= FURNITURE_SIMILARITY and (
            matcher.quick_ratio() >= FURNITURE_SIMILARITY
            and matcher.ratio() >= FURNITURE_SIMILARITY
        ):
            return True
    return False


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
            small = line.size < FOOTNOTE_SIZE * body_size and line.y > FOOTNOTE_ZONE * page.height
            if small and FOOTNOTE_START.match(line.text):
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
            if not (s.x1 <= left - MARGIN_SLACK or s.x0 >= right + MARGIN_SLACK)
        ]
        outside = [s for s in line.segments if s not in inside]
        if outside and all(len(s.text) < NOTE_MAX_CHARS for s in outside):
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
    wide = [ln for ln in lines if len(ln.segments) == 1 and len(ln.text) >= BODY_MIN_CHARS]
    if len(wide) < BODY_MIN_LINES:
        return None
    left = statistics.mode(round(ln.x0) for ln in wide)
    rights = sorted(ln.x1 for ln in wide)
    return float(left), rights[int(RIGHT_PERCENTILE * (len(rights) - 1))]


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
            and line.y - last[-1].y < NOTE_PITCH * pitch
            and abs(line.x0 - last[0].x0) < NOTE_ALIGN_X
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


def _gather(lines: list[Line], left: float, right: float, pitch: float) -> list[Chunk]:
    """Gathers the body lines of one page into paragraph and table chunks."""
    if not lines:
        return []
    page = lines[0].page
    table_row = _table_rows(lines)
    out: list[list] = []  # [kind, text, y, indented]
    columns: list[float] | None = None
    previous: Line | None = None
    for i, line in enumerate(lines):
        if len(line.segments) >= 2 and not table_row[i]:
            joined = " ".join(s.text for s in line.segments)
            line = line.model_copy(
                update={"segments": [Segment(x0=line.x0, x1=line.x1, text=joined, size=line.size)]}
            )
        if len(line.segments) >= 2:
            if columns is None:
                out.append(["table", "", line.y, False])
            columns = sorted({round(s.x0) for s in line.segments} | set(columns or ()))
            row = " | ".join(s.text for s in line.segments)
            out[-1][1] += ("\n" if out[-1][1] else "") + row
            previous = line
            continue
        if columns is not None:
            if line.x0 > columns[0] + TABLE_INDENT_SLACK:  # a wrapped cell
                out[-1][1] += " " + line.text
                previous = line
                continue
            columns = None
        starts = previous is None or out[-1][0] == "table" or read_label(line.text) is not None
        if not starts:
            assert previous is not None
            short = previous.x1 < right - SHORT_EM * line.size
            indented = line.x0 >= left + INDENT_EM * line.size
            spaced = line.y - previous.y >= PARAGRAPH_GAP * pitch
            starts = short and (indented or spaced)
        if starts:
            out.append(["text", line.text, line.y, line.x0 >= left + INDENT_EM * line.size])
        else:
            out[-1][1] = join_lines(out[-1][1], line.text)
        previous = line
    return [Chunk(kind=kind, text=text, page=page, y=y, indented=ind) for kind, text, y, ind in out]


def _table_rows(lines: list[Line]) -> list[bool]:
    """Marks the lines that are rows of a table.

    A line of several segments is a table row if a line within `TABLE_REACH` lines has segments at
    the same x positions in at least two columns. Any other line of several segments has a
    stray gap in running text, and is read as text.
    """
    columns = [
        {round(s.x0 / COLUMN_BIN) for s in ln.segments} if len(ln.segments) >= 2 else set()
        for ln in lines
    ]
    marks = []
    for i, mine in enumerate(columns):
        near = [
            columns[j]
            for j in range(max(0, i - TABLE_REACH), min(len(columns), i + TABLE_REACH + 1))
            if j != i and columns[j]
        ]
        spread = {c + d for c in mine for d in (-1, 0, 1)}
        marks.append(bool(mine) and any(len(spread & other) >= TABLE_COLUMNS for other in near))
    return marks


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


def join_lines(first: str, second: str) -> str:
    """Joins two lines of one paragraph, repairing a word broken at a line end.

    A soft hyphen at the end of the first is dropped. A hyphen is kept, because it may belong to
    the word, but the space is left out when the next line continues in lower case.
    """
    first = first.rstrip()
    if first.endswith("­"):
        return first[:-1] + second
    if first.endswith("-") and second[:1].islower():
        return first + second
    return first + " " + second
