"""Conversion of a PDF explanatory note into an `ExplanatoryNote`, from the text layer of the PDF.

This is for explanatory memoranda, executive notes and policy notes of statutory instruments,
which are published only as PDFs, and for the PDF of an Act's explanatory notes, which is used
when the item has no XML or HTML note. All of them are typeset digitally, and none is
structured like legislation: the paragraphs are numbered `4.1` or `18.` and run on through the
document, and what groups them is a heading. The numbering rules of `model.pdf.structure` do not
apply, so this module reads its own.

    PDF bytes --read_pages--> pages of lines --> rows --> blocks --> headings --> tree
      --> `ExplanatoryNote`

A PDF is read as follows.

1. **Clean or raw.** The first `PROBE_PAGES` pages decide, as `model.pdf.route.choose_route` does
   under `TranscriptionPolicy.ALL_SCANNED`: a PDF whose probe pages include a scan is not read,
   whatever recognition layer the scan carries, and one with fewer than `MIN_CHARS` characters
   in all has no text layer. Either is an `ExplanatoryNote` with `ExplanatoryNoteForm.PDF_RAW`,
   which holds the file's hash and no text. The check of the text against the item's title is left
   out, because a note is named for the instrument that it explains and the title that the caller
   holds is the note's own. A scanned page after the probe pages, or a page with no text, adds
   nothing to an otherwise clean note, and a warning says how many were left out.
2. **Rows.** The segments of a line are put in order from the left, which brings a hanging
   paragraph number (`4.1`, drawn after the text on some PDFs) back to the front, and a number
   alone in front of its text is joined to it. Page numbers, running headers and footers are
   removed by their repetition, as `model.pdf.furniture` finds them. A page that holds the
   rotated text of a cover, and the pages of a table of contents, are dropped. A font with no
   character map gives glyph references such as `(cid:3)`; the three that mean the same in every
   PDF seen (space, underscore, bullet) are read, and the others are left in the text.
3. **Blocks.** Rows are gathered into paragraphs, list items, tables and footnotes. A paragraph
   starts at a number that continues the numbering, at a bullet or `(a)`, after a line set off
   by extra space, and after a short line that the next one is indented from. A table is a run
   of rows whose cells line up. A footnote, a small digit-led block at the foot of a page, is a
   paragraph of its own, placed after the paragraph that it interrupts.
4. **Headings.** PDFs carry no font weight here and the sizes differ little, so a heading is a
   short block that has no final stop and a signal: it is larger than the text, set in capitals,
   centred, numbered `1.` or smaller than the text and set off by space, or a short title-case
   line set off by space. A run of heading-like blocks at the head of the first page is the
   title block, which is text. Headings are ranked by their style, larger first.
5. **Tree.** A heading that has no heading below it is a section, a node of kind `PROVISION`
   (`ExplanatoryNote.body` and `model.explanatory_notes.passages`: one passage for each), and one
   that has headings below it is a container. A numbered paragraph is a `PARAGRAPH` of level 1 that
   holds the unnumbered blocks that follow it. Every node has its `page`. A PDF with no heading is
   one section, or sections of `SECTION_PAGES` pages if it is long.
6. **Joins.** A passage is joined to the item as a whole (`JoinKind.ITEM`). For the PDF of an
   Act's notes (`join_headings`) a heading of the form `Section 5: Title`, `Sections 5 to 7`,
   `Section 5 and Schedule 2`, `Part 1 of Schedule 4`, `Part 2`, `Chapter 1` or `Schedule 3`
   also gives a `JoinKind.HEADING` link, to the provision `known` to the caller or else none.
"""

from __future__ import annotations

import datetime as dt
import itertools
import logging
import re
import statistics
from collections import Counter
from collections.abc import Iterable, Set as AbstractSet
from dataclasses import dataclass, field, replace
from typing import Literal

from model import content
from model.explanatory_notes.explanatory_note import (
    ExplanatoryNote,
    ExplanatoryNoteForm,
    ExplanatoryNoteKind,
    ExplanatoryNoteSource,
    JoinKind,
    ProvisionRef,
)
from model.explanatory_notes.passages import passages
from model.identity import LegislationId
from model.pdf.chunks import SOFT_HYPHEN, join_lines
from model.pdf.extract import WORD_GAP_EM, Line, Page, Segment, read_pages
from model.pdf.furniture import (
    FURNITURE_MIN_LETTERS,
    FURNITURE_REACH,
    PAGE_NUMBER,
    letters,
    repeats,
)
from model.pdf.route import MIN_CHARS, PROBE_PAGES
from model.provision import Provision, ProvisionKind
from utils.hashing import content_hash

log = logging.getLogger(__name__)

# The pages of a long PDF with no heading that make up one section.
SECTION_PAGES = 5

# The top and bottom zones of a page, as shares of its height, where furniture is looked for.
_TOP_ZONE = 0.12
_BOTTOM_ZONE = 0.86
# A page is rotated text, as on a cover, if at least this share of its lines are one character.
_ROTATED_SHARE = 0.5
# Two rows are one line if they are less than `_RAISED_GAP` em apart and meet within `_RAISED_JOIN`
# points of each other.
_RAISED_GAP = 0.55
_RAISED_JOIN = 4.0
# A page is part of a table of contents if at least this share of its rows (and `_TOC_MIN_ROWS`
# of them) end in a page number, and the contents are the pages from the first such page to the
# last page where at least `_TOC_KEEP_SHARE` do.
_TOC_SHARE = 0.4
_TOC_KEEP_SHARE = 0.2
_TOC_MIN_ROWS = 5
# A line of a footnote is smaller than this share of the size of the body text, in the lower part
# of the page, and the first line of one starts with its number.
_FOOTNOTE_SIZE = 0.88
_FOOTNOTE_ZONE = 0.55
_FOOTNOTE_START = re.compile(r"^\d{1,3}[.)]?\s+\S")
# A paragraph starts after a gap of this many times the usual gap between lines of its size, or
# after a short line if the next is indented by `_INDENT_EM` em. A line is short if it ends more
# than `_SHORT_EM` em before the right edge of the text.
_GAP = 1.25
_SHORT_EM = 1.5
_INDENT_EM = 0.5
_INDENT_SLACK = 2.0
# A line is centred if its middle is this close to the middle of the page.
_CENTRE_SLACK = 8.0
_CENTRE_INSET = 8.0
# The title block's lines are centred within this many points of the middle of the page.
_TITLE_SLACK = 30.0
_TITLE_START = 3
_TITLE_PAGES = 1
# Cells that line up: x positions within `_COLUMN_BIN` points, in at least `_TABLE_COLUMNS`
# columns, among rows up to `_TABLE_REACH` rows apart.
_COLUMN_BIN = 3.0
_TABLE_REACH = 4
_TABLE_COLUMNS = 2
_TABLE_INDENT_SLACK = 3.0
# The right edge of the text is a high percentile of the ends of its long lines.
_EDGE_MIN_CHARS = 40
_EDGE_PERCENTILE = 0.85
# A heading is at most this many lines and characters. Its size is larger than the text if over
# `_LARGER`, and smaller if under `_SMALLER`, of the body size.
_HEADING_LINES = 3
_HEADING_CHARS = 150
_NUMBERED_HEADING_CHARS = 100
_NUMBERED_PLAIN_WORDS = 6
_PLAIN_HEADING_WORDS = 14
_LARGER = 1.08
_SMALLER = 0.97
_SMALLEST = 0.8

_CID = re.compile(r"\(cid:(?P<n>\d+)\)")
_GLYPHS = {1: "•", 2: "•", 3: " ", 66: "_", 120: "•", 131: "•"}
# The text of a segment that is a paragraph number, bullet or list marker in front of its text.
_MARKER = re.compile(r"^(?:\d{1,4}(?:\.\d{1,3})*\.?|[•▪·●■◦–]|\(?[A-Za-z0-9]{1,4}[).])$")
_BULLET = re.compile(r"^(?:[•▪·●■◦–]|\([a-z]{1,4}\)|\([A-Z]\)|[a-z][.)])\s")
# A paragraph number at the start of a block: `12.` or `4.1`, then a capital, quote or bracket.
_NUMBER = re.compile(r"^(\d{1,4})(?:\.(\d{1,3}))?(\.?)(?:\s+(?=[A-Z0-9“‘\"'(])|(?<=\.)(?=[A-Z“‘]))")
# A heading of the notes of an Act: `Section 5: Title`, `Sections 5 to 7 - Title`, `Part 2: Title`.
_UNIT_HEADING = re.compile(
    r"^(?:Sections?|Schedules?|Parts?|Chapters?)\s+\d+[A-Z]{0,3}\b.{0,40}?(?::|\s[-–—]\s)\s*\S"
)
_NUMBER_STEP = 10
_NUMBER_FIRST = 3
_NUMBER_NEAR = 3
_NUMBER_SKIP = 5
_PAGE_REF = re.compile(r"(?:\s{2,}|\.{3,}\s*)\d{1,3}$")

Kind = Literal["text", "table"]


class PdfError(ValueError):
    """The bytes are not a PDF that can be read."""


@dataclass
class _Row:
    """One line of a page, as cells in order from the left."""

    page: int
    y: float
    size: float
    cells: list[Segment]
    marker: str | None = None  # a paragraph number or bullet that stood in front of the text

    @property
    def x0(self) -> float:
        """The left edge of the text, after any marker."""
        return min(c.x0 for c in self.cells)

    @property
    def x1(self) -> float:
        """The right edge of the row."""
        return max(c.x1 for c in self.cells)

    @property
    def text(self) -> str:
        """The row as one line of text, marker first, cells joined by a space."""
        text = " ".join(c.text for c in self.cells)
        return f"{self.marker} {text}" if self.marker else text


@dataclass
class _Block:
    """A paragraph, list item, table or footnote, before it is read as a heading or not."""

    kind: Kind
    page: int
    y: float
    size: float
    x0: float
    inset: bool  # set in from the left margin
    drift: float  # how far the middle of its widest-drifting line is from the page's middle
    spaced: bool  # set off from the line above by extra space, or first on a page
    text: str = ""
    rows: list[list[str]] = field(default_factory=list)
    lines: int = 1
    number: str | None = None  # the paragraph number, once the numbering has confirmed it
    footnote: bool = False
    hanging: bool = False  # its first line has its number apart from the text, in the margin
    heading: bool = False
    style: tuple[int, int] = (0, 0)  # minus the size, and the kind of heading, for the ranking

    @property
    def centred(self) -> bool:
        """Whether every line of the block is set in and centred on the page."""
        return self.inset and self.drift <= _CENTRE_SLACK

    def add_row(self, cells: list[str]) -> None:
        """Adds a row to a table."""
        self.rows.append(cells)


@dataclass
class _Node:
    """An open heading, with what it holds."""

    block: _Block
    rank: int
    items: list[content.Paragraph | content.Table | Provision | _Node] = field(default_factory=list)
    paragraph: Provision | _Open | None = None


@dataclass
class _Open:
    """A numbered paragraph being collected, with the unnumbered blocks that follow it."""

    block: _Block
    items: list[content.Paragraph | content.Table] = field(default_factory=list)


def parse_pdf(
    pdf: bytes,
    *,
    item: LegislationId,
    url: str,
    explanatory_note_id: str,
    kind: ExplanatoryNoteKind,
    title: str | None = None,
    date: dt.date | None = None,
    known: AbstractSet[str] = frozenset(),
    join_headings: bool = False,
    retrieved_at: dt.datetime | None = None,
) -> ExplanatoryNote:
    """Converts a PDF explanatory note into an `ExplanatoryNote`.

    A PDF that opens but has no usable text layer is not an error. It gives a note with form
    `PDF_RAW`, `has_text` false and no body, which records that the file exists.

    Args:
        pdf: The bytes of the PDF.
        item: The item that the note belongs to.
        url: The address that the PDF was fetched from.
        explanatory_note_id: The identity of the note (`ExplanatoryNote.id`).
        kind: What the document is called.
        title: The title of the note, as the metadata gives it.
        date: When the note was published, as the metadata gives it.
        known: The URIs of the provisions of the item, for `join_headings`.
        join_headings: Whether to join passages to the provisions that their headings name, as
            for the PDF of an Act's notes. A note of a statutory instrument is joined to the
            item as a whole only.
        retrieved_at: When the PDF was fetched.

    Returns:
        The note.

    Raises:
        PdfError: If the bytes are not a PDF that can be read. It is a `ValueError`.
    """
    digest = content_hash(pdf)
    pages = _read(pdf, PROBE_PAGES)
    scanned = [p for p in pages if p.scanned]
    if not scanned and len(pages) == PROBE_PAGES:
        pages = _read(pdf, None)  # the rest is read only for a PDF that is typeset
    ocr = any(p.scanned and p.lines for p in pages)

    def explanatory_note(
        form: ExplanatoryNoteForm, body: list[Provision], refs: dict
    ) -> ExplanatoryNote:
        return ExplanatoryNote(
            id=explanatory_note_id,
            item=item,
            kind=kind,
            title=title,
            date=date,
            source=ExplanatoryNoteSource(
                form=form, urls=[url], retrieved_at=retrieved_at, content_hash=digest, ocr_layer=ocr
            ),
            has_text=form is ExplanatoryNoteForm.PDF_TEXT,
            body=body,
            refs=refs,
        )

    usable = [p for p in pages if not p.scanned]
    chars = sum(len(line.text) for p in usable for line in p.lines)
    if scanned or chars < MIN_CHARS:
        reason = "a scan in the first pages" if scanned else "no text layer"
        log.info("%s: kept as a file only: %s", explanatory_note_id, reason)
        return explanatory_note(ExplanatoryNoteForm.PDF_RAW, [], {})

    blank = [p.number for p in usable if not p.lines and p.number not in (1, len(pages))]
    if blank:
        log.warning(
            "%s: no text on %d of %d pages: %s", explanatory_note_id, len(blank), len(pages), blank
        )
    if len(usable) < len(pages):
        log.warning(
            "%s: %d of %d pages left out: scanned",
            explanatory_note_id,
            len(pages) - len(usable),
            len(pages),
        )
    body = _body(usable)
    if not body:
        log.info("%s: kept as a file only: no text after furniture", explanatory_note_id)
        return explanatory_note(ExplanatoryNoteForm.PDF_RAW, [], {})
    built = explanatory_note(ExplanatoryNoteForm.PDF_TEXT, body, {})
    return built.model_copy(update={"refs": _refs(built, join_headings, known)})


def _read(pdf: bytes, max_pages: int | None) -> list[Page]:
    """Reads the pages, raising `PdfError` for bytes that are not a PDF or hold no page."""
    try:
        pages = read_pages(pdf, max_pages=max_pages)
    except ValueError as e:
        raise PdfError(str(e)) from e
    if not pages:
        raise PdfError("cannot read the PDF: no pages, as in a truncated file")
    return [_decode_glyphs(page) for page in pages]


def _decode_glyphs(page: Page) -> Page:
    """Returns the page with the glyph references `(cid:N)` that are known read as characters.

    A font without a character map leaves its glyphs as `(cid:N)`, whose meaning is the font's
    own. Those in `_GLYPHS` stand for the same character in every PDF seen with them: the space
    that follows a paragraph number, a bullet and the underscore of a rule. Any other reference
    is left as it is, not guessed. A segment left with no text, such as a lone space, is dropped.
    """
    if not any(_CID.search(s.text) for line in page.lines for s in line.segments):
        return page
    lines = []
    for line in page.lines:
        segments = [
            s.model_copy(update={"text": _CID.sub(_glyph, s.text).strip()}) for s in line.segments
        ]
        segments = [s for s in segments if s.text]
        if segments:
            lines.append(line.model_copy(update={"segments": segments}))
    return page.model_copy(update={"lines": lines})


def _glyph(match: re.Match[str]) -> str:
    """Returns the character of a `(cid:N)` reference, or the reference if it is not known."""
    return _GLYPHS.get(int(match["n"]), match[0])


# ---- rows -----------------------------------------------------------------------------------


def _rows(pages: list[Page]) -> tuple[dict[int, list[_Row]], dict[int, Page]]:
    """Returns the rows of each page that holds text, without furniture or contents pages."""
    pages = [p for p in pages if not _rotated(p)]
    lines = _strip_furniture(pages)
    rows = {p.number: _join_raised([_row(line) for line in lines[p.number]]) for p in pages}
    skip = _contents_pages(rows)
    return (
        {n: r for n, r in rows.items() if r and n not in skip},
        {p.number: p for p in pages},
    )


def _rotated(page: Page) -> bool:
    """Returns whether the page is rotated text, which reads as lines of one character."""
    return len(page.lines) > 8 and (
        sum(len(line.text) <= 1 for line in page.lines) >= _ROTATED_SHARE * len(page.lines)
    )


def _zone(page: Page, line: Line) -> str | None:
    """Returns `top` or `bottom` if the line is in a furniture zone of its page."""
    if line.y < _TOP_ZONE * page.height:
        return "top"
    if line.y > _BOTTOM_ZONE * page.height:
        return "bottom"
    return None


def _strip_furniture(pages: list[Page]) -> dict[int, list[Line]]:
    """Returns each page's lines without page numbers and repeated headers and footers.

    A segment in the top or bottom zone is furniture if it is a page number on a line of its own,
    or if similar text is in the same zone of a page within `FURNITURE_REACH`. A number that
    stands in front of other text, such as the `4.` of a heading, is not a page number.
    """
    zoned = {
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
            entry
            for q, entries in zoned.items()
            if q != page.number and abs(q - page.number) <= FURNITURE_REACH
            for entry in entries
        ]
        kept: list[Line] = []
        for line in page.lines:
            zone = _zone(page, line)
            segments = line.segments
            if zone:
                alone = len(segments) == 1
                segments = [
                    s
                    for s in segments
                    if not (alone and PAGE_NUMBER.match(s.text)) and not repeats(zone, s.text, near)
                ]
            if segments:
                kept.append(line.model_copy(update={"segments": segments}))
        out[page.number] = kept
    return out


def _row(line: Line) -> _Row:
    """Makes a row of a line, its cells from the left and a marker joined to its text."""
    cells = sorted(line.segments, key=lambda s: s.x0)
    marker = None
    if len(cells) == 2 and _MARKER.match(cells[0].text):
        marker, cells = cells[0].text, cells[1:]
    return _Row(page=line.page, y=line.y, size=line.size, cells=cells, marker=marker)


def _join_raised(rows: list[_Row]) -> list[_Row]:
    """Joins a row of raised text, such as the `th` of a date, to the row it belongs to.

    Raised characters far enough above the baseline form a row of their own, together with the
    text after them, which sits above the row that holds the text before them. The two are one
    line if they are less than `_RAISED_GAP` em apart and the end of one meets the start of the
    other.
    """
    out: list[_Row] = []
    for row in rows:
        last = out[-1] if out else None
        if (
            last is not None
            and row.y - last.y < _RAISED_GAP * row.size
            and (abs(last.x1 - row.x0) <= _RAISED_JOIN or abs(row.x1 - last.x0) <= _RAISED_JOIN)
        ):
            cells = _abut(sorted([*last.cells, *row.cells], key=lambda c: c.x0))
            out[-1] = replace(row, cells=cells, marker=last.marker or row.marker)
            continue
        out.append(row)
    return out


def _abut(cells: list[Segment]) -> list[Segment]:
    """Joins neighbouring cells that meet, as the parts of one run of text."""
    out = [cells[0]]
    for cell in cells[1:]:
        last = out[-1]
        if cell.x0 - last.x1 <= _RAISED_JOIN:
            spaced = (cell.x0 - last.x1) / max(last.size, 1.0) > WORD_GAP_EM
            text = last.text + (" " if spaced else "") + cell.text
            out[-1] = Segment(x0=last.x0, x1=cell.x1, text=text, size=last.size)
        else:
            out.append(cell)
    return out


def _contents_pages(rows: dict[int, list[_Row]]) -> set[int]:
    """Returns the pages of a table of contents, which repeats the headings that follow.

    A contents page is mostly rows of text and a page number. The contents are the pages from the
    first page that is such a page to the last page of the run of pages that are at least
    `_TOC_KEEP_SHARE` such rows.
    """
    shares = {}
    for number, page_rows in rows.items():
        marked = sum(
            1
            for r in page_rows
            if (len(r.cells) >= 2 and r.cells[-1].text.isdigit() and len(r.cells[-1].text) <= 3)
            or _PAGE_REF.search(r.text)
        )
        shares[number] = (marked / len(page_rows), len(page_rows)) if page_rows else (0.0, 0)
    skip: set[int] = set()
    start = next(
        (n for n, (s, c) in shares.items() if s >= _TOC_SHARE and c >= _TOC_MIN_ROWS), None
    )
    if start is None:
        return skip
    for number in sorted(n for n in shares if n >= start):
        share, count = shares[number]
        if share < _TOC_KEEP_SHARE and count >= _TOC_MIN_ROWS:
            break
        skip.add(number)
    return skip


# ---- blocks ---------------------------------------------------------------------------------


def _blocks(rows: dict[int, list[_Row]], pages: dict[int, Page]) -> list[_Block]:
    """Gathers the rows into blocks, in reading order."""
    all_rows = [r for n in sorted(rows) for r in rows[n]]
    body_size = _body_size(all_rows)
    ratio = _line_ratio(all_rows)
    left = _left_margin(all_rows)
    out: list[_Block] = []
    last: dict[tuple[bool, ...], int] = {}
    pending: list[_Block] = []
    current: _Block | None = None
    previous: _Row | None = (
        None  # the row above, which on a new page is the last of the page before
    )
    for number in sorted(rows):
        page = pages[number]
        body, notes = _split_footnotes(rows[number], page, body_size)
        right = _right_edge(body) or _right_edge(all_rows) or page.width
        marks = _table_rows(body)
        columns: list[float] | None = None
        for i, row in enumerate(body):
            if len(row.cells) >= 2 and not marks[i]:
                row = _flatten(row)
            if len(row.cells) >= 2:
                if columns is None:
                    _flush(out, pending)
                    current = _start(row, page, left, True, "table")
                    out.append(current)
                columns = sorted({round(c.x0) for c in row.cells} | set(columns or ()))
                assert current is not None
                current.add_row([c.text for c in row.cells])
                previous = row
                continue
            if columns is not None:
                assert current is not None
                if row.x0 > columns[0] + _TABLE_INDENT_SLACK and current.rows:  # a wrapped cell
                    current.rows[-1][-1] += " " + row.text
                    previous = row
                    continue
                columns = None
            fresh = previous is None or row.page != previous.page
            spaced = fresh or row.y - previous.y >= _GAP * ratio * row.size
            starts = (
                current is None
                or current.kind == "table"
                or _starts_numbered(row.text, last, row.marker is not None)
                or _BULLET.match(row.text) is not None
                or _UNIT_HEADING.match(row.text) is not None
                or abs(row.size - previous.size) >= 0.9
                or _breaks(
                    previous, row, left, right, spaced, fresh, bool(current) and _ends(current.text)
                )
            )
            if starts:
                _flush(out, pending)
                current = _start(row, page, left, spaced, "text")
                current.text = row.text
                current.hanging = row.marker is not None
                out.append(current)
            else:
                assert current is not None
                current.text = join_lines(current.text, row.text)
                current.lines += 1
                current.inset = current.inset and _inset(row, left)
                current.drift = max(current.drift, _drift(row, page))
            previous = row
        pending.extend(_note_blocks(notes, page, left))
    _flush(out, pending)
    _number(out)
    for block in out:
        block.text = block.text.replace(SOFT_HYPHEN, "")
    return out


def _flush(out: list[_Block], pending: list[_Block]) -> None:
    """Appends the footnotes that wait for the end of a paragraph, and empties the list."""
    out.extend(pending)
    pending.clear()


def _start(row: _Row, page: Page, left: float, spaced: bool, kind: Kind) -> _Block:
    """Starts a block at a row."""
    return _Block(
        kind=kind,
        page=row.page,
        y=row.y,
        size=row.size,
        x0=row.x0,
        inset=_inset(row, left),
        drift=_drift(row, page),
        spaced=spaced,
    )


def _inset(row: _Row, left: float) -> bool:
    """Returns whether the row is set in from the left margin."""
    return row.x0 > left + _CENTRE_INSET


def _drift(row: _Row, page: Page) -> float:
    """Returns how far the middle of the row is from the middle of the page."""
    return abs((row.x0 + row.x1) / 2 - page.width / 2)


def _flatten(row: _Row) -> _Row:
    """Joins the cells of a row that is not part of a table into one cell."""
    joined = " ".join(c.text for c in row.cells)
    cell = Segment(x0=row.x0, x1=row.x1, text=joined, size=row.size)
    return replace(row, cells=[cell])


def _breaks(
    previous: _Row, row: _Row, left: float, right: float, spaced: bool, fresh: bool, ended: bool
) -> bool:
    """Returns whether a line starts a paragraph, by its distance from the line above.

    A line starts one if it is set off by extra space, or if the line above is short and this one
    is indented. At the top of a page it starts one only if the last line of the page before was
    short and ended a sentence (`ended`), and otherwise continues the paragraph.
    """
    short = previous.x1 < right - _SHORT_EM * row.size
    if fresh:
        return short and ended
    indented = (
        previous.x0 <= left + _INDENT_SLACK
        and row.x0 >= previous.x0 + _INDENT_EM * row.size
        and not previous.marker
    )
    return spaced or (short and indented)


def _ends(text: str) -> bool:
    """Returns whether the text ends a sentence."""
    return text.rstrip().endswith((".", ";", ":", "?", "!", ")", "”", "’", '"'))


def _starts_numbered(text: str, last: dict[tuple[bool, ...], int], hanging: bool) -> bool:
    """Returns whether the text starts with a paragraph number that continues the numbering.

    `last` holds the last number of each kind of numbering, `(False,)` for `12.` and `(True,)` for
    `4.1`, as the integers that count them, and is updated when a number is accepted.
    """
    found = _NUMBER.match(text)
    if not found:
        return False
    major, minor, dot = int(found.group(1)), found.group(2), found.group(3)
    if major > _NUMBER_STEP and (False,) not in last and (True,) not in last:
        return False  # numbering starts near 1, so a year at the start of a line is not a number
    if minor is None:
        before = last.get((False,))
        if not (dot or hanging) and (before is None or not 1 <= major - before <= _NUMBER_NEAR):
            return False  # with no stop, a number is one if it hangs, or is near the last
        if before is not None and not 1 <= major - before <= _NUMBER_STEP:
            return False
        last[(False,)] = major
        return True
    sub = int(minor)
    before = last.get((True,))
    if before is not None:
        old_major, old_minor = divmod(before, 1000)
        same = major == old_major and 1 <= sub - old_minor <= _NUMBER_SKIP
        next_ = 1 <= major - old_major <= _NUMBER_STEP and sub <= _NUMBER_FIRST
        if not (same or next_):
            return False
    last[(True,)] = major * 1000 + sub
    return True


def _number(blocks: list[_Block]) -> None:
    """Records the number at the start of each text block that the numbering accepted."""
    last: dict[tuple[bool, ...], int] = {}
    for block in blocks:
        if (
            block.kind == "text"
            and not block.footnote
            and _starts_numbered(block.text, last, block.hanging)
        ):
            block.number = _NUMBER.match(block.text).group(0).strip()  # type: ignore[union-attr]


def _body_size(rows: list[_Row]) -> float:
    """Returns the font size that most of the text is set in."""
    sizes: Counter[float] = Counter()
    for row in rows:
        sizes[round(row.size, 1)] += len(row.text)
    return sizes.most_common(1)[0][0] if sizes else 12.0


def _line_ratio(rows: list[_Row]) -> float:
    """Returns the usual distance between lines of one size, as a multiple of the size."""
    steps = [
        (b.y - a.y) / b.size
        for a, b in zip(rows, rows[1:])
        if a.page == b.page and abs(a.size - b.size) < 0.5 and 0.8 * b.size < b.y - a.y < 2 * b.size
    ]
    return statistics.median(steps) if steps else 1.2


def _left_margin(rows: list[_Row]) -> float:
    """Returns the left edge that most long lines of text start at."""
    starts = Counter(
        round(r.x0) for r in rows if len(r.cells) == 1 and len(r.text) >= _EDGE_MIN_CHARS
    )
    return float(starts.most_common(1)[0][0]) if starts else 0.0


def _right_edge(rows: list[_Row]) -> float | None:
    """Returns the right edge of the text of the rows: a high percentile of long lines' ends."""
    ends = sorted(r.x1 for r in rows if len(r.cells) == 1 and len(r.text) >= _EDGE_MIN_CHARS)
    return ends[int(_EDGE_PERCENTILE * (len(ends) - 1))] if len(ends) >= 3 else None


def _split_footnotes(
    rows: list[_Row], page: Page, body_size: float
) -> tuple[list[_Row], list[list[_Row]]]:
    """Separates the footnotes at the foot of a page from the other rows.

    A footnote starts at a small row in the lower part of the page that starts with a number, and
    goes on while the rows are small.
    """
    body: list[_Row] = []
    notes: list[list[_Row]] = []
    open_note: list[_Row] | None = None
    for row in rows:
        small = row.size <= _FOOTNOTE_SIZE * body_size and row.y > _FOOTNOTE_ZONE * page.height
        if small and _FOOTNOTE_START.match(row.text):
            open_note = [row]
            notes.append(open_note)
        elif small and open_note is not None:
            open_note.append(row)
        else:
            open_note = None
            body.append(row)
    return body, notes


def _note_blocks(notes: list[list[_Row]], page: Page, left: float) -> list[_Block]:
    """Makes a block of each footnote."""
    out = []
    for rows in notes:
        block = _start(rows[0], page, left, True, "text")
        block.footnote = True
        block.text = rows[0].text
        for row in rows[1:]:
            block.text = join_lines(block.text, row.text)
        out.append(block)
    return out


def _table_rows(rows: list[_Row]) -> list[bool]:
    """Marks the rows that belong to a table.

    A row of several cells is part of a table if a row within `_TABLE_REACH` rows has cells at the
    same x positions in at least two columns. Any other row of several cells has a stray gap in
    running text.
    """
    columns = [
        {round(c.x0 / _COLUMN_BIN) for c in r.cells} if len(r.cells) >= 2 else set() for r in rows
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


# ---- headings -------------------------------------------------------------------------------

_WORD_STOP = frozenset(
    "a an and as at by for from in into of on or the to under with via per than that this".split()
)


def _find_headings(blocks: list[_Block], body_size: float) -> None:
    """Marks the blocks that are headings, and gives each its style.

    A run of heading-like blocks at the head of the first page is the title block, which stays
    text. A heading must be followed by a block that is not a heading, so that a run of short
    lines at the end of a note, such as a signature, stays text.
    """
    for block in blocks:
        block.heading = _is_heading(block, body_size)
    for block in _title_block(blocks):
        block.heading = False
    follows = False
    for block in reversed(blocks):
        if block.heading and not follows:
            block.heading = False
        elif not block.heading:
            follows = True
    for block in blocks:
        if block.heading:
            block.style = _style(block)
    run = _first_run(blocks)
    last = max((i for i, b in enumerate(run) if b.heading), default=0)
    for block in run[:last]:
        block.heading = False


def _first_run(blocks: list[_Block]) -> list[_Block]:
    """Returns the first run of headings with nothing between them, if it starts the note.

    Headings that follow one another at the head of a note, with no text between, are the title
    of the note and then its first heading, as `Act 2022`, `Explanatory Notes`, `Introduction`.
    """
    first = next((i for i, b in enumerate(blocks) if b.heading), None)
    if first is None or blocks[first].page > blocks[0].page + _TITLE_PAGES:
        return []
    if any(b.number for b in blocks[:first]):
        return []
    # A rule or other mark with no letter in it, set between headings, does not end the run.
    return list(
        itertools.takewhile(
            lambda b: b.heading or not any(c.isalpha() for c in b.text), blocks[first:]
        )
    )


def _is_heading(block: _Block, body_size: float) -> bool:
    """Returns whether a block reads as a heading, from its shape and its size."""
    text = block.text.strip()
    if block.kind != "text" or block.footnote or block.lines > _HEADING_LINES:
        return False
    if len(text) > _HEADING_CHARS or _BULLET.match(text) or text[:1].islower():
        return False
    found = _NUMBER.match(text)
    if block.number and found and found.group(2) is not None:
        return False  # `4.1`: a numbered paragraph
    ended = text.endswith((".", ";", ",", ":", "–", "—", "-"))
    if block.number:  # `4.`: a heading if short and not a sentence, `4` only if set off
        words = text[len(block.number) :].split()
        return (
            not ended
            and (block.number.endswith(".") or block.spaced or block.size >= _LARGER * body_size)
            and len(text) <= _NUMBERED_HEADING_CHARS
            and block.lines <= 2
            and (len(words) <= _NUMBERED_PLAIN_WORDS or _title_like(" ".join(words)))
        )
    if _UNIT_HEADING.match(text):
        return True
    larger = block.size >= _LARGER * body_size
    if ended and not larger:
        return False
    smaller = _SMALLEST * body_size <= block.size <= _SMALLER * body_size
    if larger or _caps(text) or block.centred:
        return True
    return block.spaced and (smaller or _title_like(text))


def _caps(text: str) -> bool:
    """Returns whether the text is set in capitals: at least four letters, and none lower case."""
    marks = [c for c in text if c.isalpha()]
    return len(marks) >= 4 and all(c.isupper() for c in marks)


def _title_like(text: str) -> bool:
    """Returns whether short text with no final stop reads as a title, not as a sentence."""
    words = text.split()
    if (
        not words
        or len(words) > _PLAIN_HEADING_WORDS
        or not (text[0].isupper() or text[0].isdigit())
    ):
        return False
    if text.endswith("?") or len(words) <= 4:
        return True
    significant = [w for w in words if w.lower() not in _WORD_STOP and len(w) > 3]
    return bool(significant) and sum(w[0].isupper() for w in significant) >= 0.6 * len(significant)


def _style(block: _Block) -> tuple[int, int]:
    """Returns the style of a heading, which orders headings: larger sizes, then kinds, first."""
    text = block.text.strip()
    if block.number:
        kind = 2
    elif _caps(text):
        kind = 1
    elif block.centred:
        kind = 0
    else:
        kind = 3
    return (-round(block.size), kind)


# ---- tree -----------------------------------------------------------------------------------


def _body(pages: list[Page]) -> list[Provision]:
    """Builds the sections of the note."""
    rows, by_number = _rows(pages)
    blocks = _blocks(rows, by_number)
    if not blocks:
        return []
    all_rows = [r for n in sorted(rows) for r in rows[n]]
    body = _body_size(all_rows)
    _find_headings(blocks, body)
    ranks = {s: i for i, s in enumerate(sorted({b.style for b in blocks if b.heading}))}
    front = _Node(block=blocks[0], rank=-1)
    stack = [front]
    for block in blocks:
        if block.heading:
            while stack[-1].rank >= ranks[block.style]:
                stack.pop()
            node = _Node(block=block, rank=ranks[block.style])
            stack[-1].items.append(node)
            stack.append(node)
        else:
            _add(stack[-1], block)
    if not ranks:
        return _unheaded(blocks)
    lead = list(itertools.takewhile(lambda i: not isinstance(i, _Node), front.items))
    body = [_section(i) for i in front.items if isinstance(i, _Node)]
    if lead:
        body.insert(0, _leaf(replace(front, items=lead), ProvisionKind.PROVISION))
    return body


def _title_block(blocks: list[_Block]) -> list[_Block]:
    """Returns the title block: blocks at the head of the first page that are centred or capitals.

    The block is a run of such blocks that starts within the first `_TITLE_START` blocks.
    """

    def titled(block: _Block) -> bool:
        if block.kind != "text" or block.page != blocks[0].page:
            return False
        centred = block.drift <= _TITLE_SLACK
        return (block.inset and (centred or _caps(block.text))) or (centred and _caps(block.text))

    start = next((i for i, b in enumerate(blocks[:_TITLE_START]) if titled(b)), None)
    if start is None:
        return []
    return list(itertools.takewhile(titled, blocks[start:]))


def _add(node: _Node, block: _Block) -> None:
    """Adds a block that is not a heading to a node: a numbered paragraph or what follows one."""
    if block.number and block.kind == "text" and not block.footnote:
        text = block.text[len(block.number) :].strip()
        node.paragraph = _Open(block=block)
        node.paragraph.items.append(content.Paragraph(runs=[content.Text(text=text)]))
        node.items.append(node.paragraph)
        return
    item = _item(block)
    target = node.paragraph.items if isinstance(node.paragraph, _Open) else node.items
    target.append(item)  # type: ignore[arg-type]


def _item(block: _Block) -> content.Paragraph | content.Table:
    """Makes the block of text or the table that a block holds."""
    if block.kind == "text":
        return content.Paragraph(runs=[content.Text(text=block.text.strip())])
    rows = [
        content.Row(
            cells=[
                content.Cell(blocks=[content.Paragraph(runs=[content.Text(text=cell)])])
                for cell in row
            ]
        )
        for row in block.rows
    ]
    return content.Table(body=[content.RowGroup(rows=rows)])


def _section(node: _Node) -> Provision:
    """Builds a heading as a section, or as a container if it has headings below it."""
    children = [i for i in node.items if isinstance(i, _Node)]
    kind = ProvisionKind.PROVISION
    if not node.items:
        kind = ProvisionKind.HEADING  # a heading with nothing under it holds no passage
    elif children:
        title = node.block.text
        kind = (
            ProvisionKind.PART
            if re.match(r"Part\s+\d", title)
            else ProvisionKind.CHAPTER
            if re.match(r"Chapter\s+\d", title)
            else ProvisionKind.HEADING
        )
    return _leaf(node, kind)


def _leaf(node: _Node, kind: ProvisionKind | None) -> Provision:
    """Builds a `Provision` from an open heading and what it holds."""
    items = []
    for item in node.items:
        if isinstance(item, _Node):
            items.append(_section(item))
        elif isinstance(item, _Open):
            items.append(_paragraph(item))
        else:
            items.append(item)
    heading = node.block.text.strip() if node.block.heading else ""
    return Provision(
        tag="Section" if kind is ProvisionKind.PROVISION else "Heading",
        kind=kind or ProvisionKind.PROVISION,
        page=node.block.page,
        title=[content.Text(text=heading)] if heading else [],
        content=items,
    )


def _paragraph(open_: _Open) -> Provision:
    """Builds a numbered paragraph."""
    block = open_.block
    printed = block.number or ""
    number = printed.rstrip(".")
    # The number prints with a stop after it, as `18.`, unless it is `4.1` or has none.
    plain = printed.endswith(".") and "." not in number
    return Provision(
        tag="Paragraph",
        kind=ProvisionKind.PARAGRAPH,
        level=1,
        page=block.page,
        number=number,
        punc_after=None if plain else "",
        content=list(open_.items),
    )


def _unheaded(blocks: list[_Block]) -> list[Provision]:
    """Builds the sections of a note that has no heading: one for each `SECTION_PAGES` pages."""
    first = blocks[0].page
    groups: dict[int, _Node] = {}
    for block in blocks:
        group = groups.setdefault((block.page - first) // SECTION_PAGES, _Node(block=block, rank=0))
        _add(group, block)
    return [_leaf(node, ProvisionKind.PROVISION) for node in groups.values()]


# ---- joins ----------------------------------------------------------------------------------

_UNIT = re.compile(
    r"^(?:(?P<part>Part)\s+(?P<pn>\d+[A-Z]{0,3})\s+of\s+(?P<sched>Schedule)\s+(?P<sn>\d+[A-Z]{0,3})"
    r"|(?P<kind>Sections?|Schedules?|Parts?|Chapters?)\s+(?P<numbers>\d+[A-Z]{0,3}"
    r"(?:\s*(?:,|and|to|-|–)\s*\d+[A-Z]{0,3})*))"
    r"(?P<more>\s+and\s+(?:Sections?|Schedules?)\s+\d+[A-Z]{0,3}(?:\s*(?:,|and|to|-|–)\s*\d+[A-Z]{0,3})*)?"
    r"\s*(?::|\s[-–—]\s|$)"
)


def _refs(
    explanatory_note: ExplanatoryNote, join_headings: bool, known: AbstractSet[str]
) -> dict[str, list[ProvisionRef]]:
    """Returns the links of each passage of the note to its item."""
    out: dict[str, list[ProvisionRef]] = {}
    base = explanatory_note.item.id_uri
    context: dict[str, str] = {}
    for passage in passages(explanatory_note):
        found: list[ProvisionRef] = []
        if join_headings:
            title = passage.path[-1] if passage.path else ""
            found = _heading_refs(title, base, context, known)
        out[passage.key] = found or [ProvisionRef(uri=base, via=JoinKind.ITEM, raw=None)]
    return out


def _heading_refs(
    title: str, base: str, context: dict[str, str], known: AbstractSet[str]
) -> list[ProvisionRef]:
    """Reads the provisions that a heading names, as links with `raw` the heading."""
    match = _UNIT.match(title)
    if not match:
        return []
    refs: list[tuple[str, str | None]] = []
    if match["part"]:
        refs.append((f"{base}/schedule/{match['sn']}/part/{match['pn']}", None))
    else:
        for kind, numbers in _kinds(match):
            refs.extend(_numbers(base, kind, numbers, context))
    if match["kind"] and match["kind"].lower().startswith("part"):
        context["part"] = refs[0][0] if refs else ""
    return [
        ProvisionRef(
            uri=uri,
            end=end,
            via=JoinKind.HEADING,
            resolved=uri if uri in known else None,
            resolved_end=end if end and end in known else None,
            raw=title,
        )
        for uri, end in refs
    ]


def _kinds(match: re.Match[str]) -> Iterable[tuple[str, str]]:
    """Yields the unit kind and number list of each unit expression in a heading."""
    yield match["kind"].lower().rstrip("s"), match["numbers"]
    if match["more"]:
        rest = re.match(r"\s+and\s+(Sections?|Schedules?)\s+(.*)", match["more"])
        if rest:
            yield rest.group(1).lower().rstrip("s"), rest.group(2)


def _numbers(
    base: str, kind: str, numbers: str, context: dict[str, str]
) -> list[tuple[str, str | None]]:
    """Returns the URIs of a list of numbers of one kind, a range as its first and last."""
    tokens = re.findall(r"\d+[A-Z]{0,3}|to|-|–", numbers)
    prefix = base
    if kind == "chapter" and context.get("part"):
        prefix = context["part"]
    out: list[tuple[str, str | None]] = []
    i = 0
    while i < len(tokens):
        if i + 2 < len(tokens) + 0 and tokens[i + 1] in ("to", "-", "–"):
            out.append((f"{prefix}/{kind}/{tokens[i]}", f"{prefix}/{kind}/{tokens[i + 2]}"))
            i += 3
        elif tokens[i][0].isdigit():
            out.append((f"{prefix}/{kind}/{tokens[i]}", None))
            i += 1
        else:
            i += 1
    return out
