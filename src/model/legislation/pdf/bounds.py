"""Trimming of a PDF's chunks to the text of the item itself.

Many PDFs on legislation.gov.uk are runs of pages cut from a bound volume. The first page can
carry the end of the item before and the last page the start of the item after, and the text of
such a neighbour must not become provisions of the item. `item_chunks` finds where the item's own
text starts and ends from the number that each item prints at its start, and leaves out the rest:

* An Act opens with its chapter number (`CAP. XXXII.`, `C A P. LXXXII.`, `1964 CHAPTER 25`), above
  its long title and sometimes below a regnal heading (`ANNO QUINTO` / `GEORGII IV. REGIS.`) or its
  own title. The text before that is the end of another Act. The chapter number one more than the
  item's, with a long title after it, is the next Act and ends the item's text.
* An instrument opens with its year and number (`1949. No. 147`). A volume of Northern Ireland
  orders or of statutory rules and orders prints a title block above the number, and a statutory
  instrument prints its title below. Another number, with the year of the item, is the next
  instrument. The volumes are in no order of number, so a number can also be that of the instrument
  before, and it ends the item only when the item's own number has been found.

A marker counts only if the whole of a chunk is one. The item's own is looked for on the first two
pages only. Where no marker is found nothing is cut, so an item whose print has none, or whose
markers a transcript garbled, is left whole; a heading block that is mistaken for part of the
neighbour's text stays in the item.
"""

from __future__ import annotations

import re

from model.legislation import LegislationMetadata
from model.legislation.pdf.chunks import Chunk
from model.legislation.pdf.labels import capital_roman_value
from model.registry import Category

# A chapter number alone in a chunk: `CAP. XXXII.`, `C A P. LXXXII.`, `Cap.xcviii.`, `CHAPTER 64.`,
# `1964 CHAPTER 25`, `ELIZABETH II 1964 CHAPTER 25`. Letters and numerals are of either case, as
# the local Acts of one series print `cxxiii` and the public Acts `CXXIII`.
_CHAPTER = re.compile(
    r"^(?:[A-Za-z&. \d]{0,30}?\s)?(?i:C\s?A\s?P|CHAP|CHAPTER|CH)\s*\.?\s*"
    r"(\d{1,4}|[IVXLCDMivxlcdm]{1,10})\s*\.?$"
)
# The opening words of an Act's long title, which follow its chapter number within `_TITLE_REACH`
# chunks.
_LONG_TITLE = re.compile(r"^(?i:an act|a measure)\b")
_TITLE_REACH = 3
# The year and number of an instrument alone in a chunk: `1949. No. 147`, `1946 No. 191.`,
# `1966. No. 212 [C]`, `STATUTORY INSTRUMENTS 1979 No. 1710 (N.I. 17)`.
_INSTRUMENT = re.compile(
    r"^(?:(?:STATUTORY INSTRUMENTS?|S\.?\s?R\.?\s?(?:&|AND)\s?O\.?|S\.?\s?I\.?)\s+)?"
    r"(\d{4})\s*\.?\s*,?\s*No\.?\s*(\d{1,4})\s*\.?(?:\s*[(\[][^()\[\]]{1,20}[)\]])*$"
)
# The first pages on which the item's own start is looked for.
_START_PAGES = 2

# The heading block above a marker is at most this many chunks.
_BLOCK_MAX = 6
# A regnal heading above a chapter number, as old Acts print it: `ANNO QUINTO`,
# `Georgii III. Regis.`, `VICTORIÆ REGINÆ.`, `Sess. 2.`, and the row of asterisks that can separate
# it from the text above.
_REGNAL = re.compile(
    r"^(?i:anno\b.*|.{0,40}\b(?:regis|reginae|reginæ|regin)[.,]?|sess\.\s*\d+\.?)$|^(?:\*\s*)+$"
)
# The lines of an Act's own title block above its chapter number: a short line with no closing
# punctuation (`Consolidated Fund Act 1986`), a bracketed one (`[Ch. lxxiii.]`), or one that is
# part of the item's title. At the end of an item only a short line in capitals counts.
_BRACKETED = re.compile(r"^\[[^\]]{1,30}\]$")
_ACT_TITLE_MAX_CHARS = 90
_MIN_TITLE_LETTERS = 6
# A line of the title block of an instrument, which a volume prints above its number (a subject
# heading, the title, `ORDER, DATED 27TH AUGUST, 1941, MADE BY ...`), is one of:
#   * in capitals, or a title that says when it was made, of at most `_TITLE_MAX_CHARS` characters;
#   * a title that ends in a year (`Order, 1919.`), or any other line with no closing punctuation,
#     of at most `_OPEN_MAX_CHARS`;
#   * at the item's own start only, of at most `_CLOSED_MAX_CHARS` with closing punctuation
#     (`Pay.`).
# A line that names an office or is a line of signature, a date or a leader is part of the text
# of the item before and is never in the block.
_TITLE_MAX_CHARS = 1000
_OPEN_MAX_CHARS = 200
_CLOSED_MAX_CHARS = 80
_MIN_CAPITALS = 4  # letters that a line in capitals has at least
_CLOSED = re.compile(r"[.;:,][”’\"')\]]*$")
_TITLE_FORM = re.compile(
    r"[\w)], (?i:dated)\b|(?i:\bdated\b.{3,60}\bmade\b)|^Made\s+(?:by|under)\b"
)
_YEAR_TITLE = re.compile(
    r"\b(?:Orders?|Regulations|Rules|Schemes?|Acts?|Byelaws|Warrant|Directions)\b.{0,30}\b\d{4}\)?\.?$"
)
_SIGNED = re.compile(
    r"^\(?(?:L\.?\s?S|Signed)\b|^(?:Dated|Given|Sealed)\b|\bday of\b|(?:\b[A-Z]\.\s?){2,}[A-Z]"
    r"|\w\. [A-Z]\.$|^\d{1,2}(?:st|nd|rd|th)?\s+\w+,?\s+\d{4}\.?$|\.{4}|(?:\.\.\.\s+){2}"
)
_OFFICE = re.compile(
    r"\b(?:Secretary|Minister|Clerk|President|Chairman|Registrar|Commissioners?|Director)\b"
)
# The notice that a statutory instrument can print above its heading (`This Statutory Instrument
# has been published in substitution of ...`), a line of the item that is not part of its title.
_NOTICE = re.compile(
    r"^This Statutory Instrument has been (?:published|printed|issued|reprinted)\b"
)
# The line that opens an explanatory note: `(This Note is not part of the Regulations, but ...)`.
_NOTE_INTRO = re.compile(r"^\(?(?i:this note)\b")
# The heading that a statutory instrument can have above its number.
_STATUTORY_INSTRUMENTS = re.compile(r"^STATUTORY INSTRUMENTS?$")


def item_chunks(chunks: list[Chunk], metadata: LegislationMetadata) -> list[Chunk]:
    """Returns the chunks that are the item's own, leaving out the neighbours' in a page range.

    Args:
        chunks: The chunks of the PDF in reading order.
        metadata: The metadata of the item, whose category, number and year say what to look for.

    Returns:
        The chunks from the item's start to the start of the next item. They are all returned if
        the item is not an Act or an instrument with a number, or if no marker is found.
    """
    category = metadata.classification.category
    if category not in (Category.PRIMARY, Category.SECONDARY) or not metadata.number.isdigit():
        return chunks
    own, primary = int(metadata.number), category is Category.PRIMARY
    markers = [
        (i, number)
        for i, chunk in enumerate(chunks)
        if (number := _read(chunk, primary, metadata.year)) is not None
        and (not primary or _titled(chunks, i))
    ]
    last_page = (chunks[0].page if chunks else 1) + _START_PAGES - 1
    start = next((i for i, n in markers if n == own and chunks[i].page <= last_page), None)
    begin = (
        0
        if start is None
        else _block_start(chunks, start, 0, primary, title=_letters(metadata.title))
    )
    after = -1 if start is None else start
    if primary:
        wanted = [i for i, n in markers if n == own + 1 and i > after]
    else:
        wanted = [i for i, n in markers if n != own and i > after and start is not None]
    stop = len(chunks)
    if wanted:
        # An instrument with a title block above its number has the next one's above too; a
        # statutory instrument has only its heading.
        narrow = not primary and begin == start
        stop = _block_start(chunks, wanted[0], after + 1, primary, narrow=narrow)
    return chunks[begin:stop] if begin < stop else chunks


def _read(chunk: Chunk, primary: bool, year: int | None) -> int | None:
    """Reads the chapter number of an Act, or the number of an instrument, from a chunk."""
    if chunk.kind == "footnote":
        return None
    text = " ".join(chunk.text.split())
    if primary:
        match = _CHAPTER.match(text)
        if match is None:
            return None
        token = match.group(1)
        return int(token) if token.isdigit() else capital_roman_value(token)
    match = _INSTRUMENT.match(text)
    if match is None or (year is not None and int(match.group(1)) != year):
        return None
    return int(match.group(2))


def _titled(chunks: list[Chunk], index: int) -> bool:
    """Reports whether the long title of an Act follows the chapter number at `index`."""
    following = [c for c in chunks[index + 1 :] if c.kind != "footnote"][:_TITLE_REACH]
    return any(_LONG_TITLE.match(c.text) for c in following)


def _block_start(
    chunks: list[Chunk],
    index: int,
    floor: int,
    primary: bool,
    *,
    title: str | None = None,
    narrow: bool = False,
) -> int:
    """Returns the index at which the heading block above the marker at `index` starts.

    For an Act the block is the regnal heading above the chapter number and, above the item's own
    start, where `title` (the letters of the item's title) is given, the lines of its title block.
    For an instrument it is the lines of the title block that a volume prints above its number;
    with `narrow` it is only the `STATUTORY INSTRUMENTS` heading. The block does not reach below
    `floor`. At the item's own start the block takes in more kinds of line than at its end, because
    a line left in the block there stays in the item, whereas at the end it is cut from it.
    """
    reach = min(index - floor, _BLOCK_MAX)
    # At the end of an instrument, a note that opens in the lines above the marker has its own text
    # in the lines below it, so only a line that is a title in form is in the block.
    noted = (
        not primary
        and title is None
        and any(_NOTE_INTRO.match(c.text) for c in chunks[max(0, index - reach - 1) : index])
    )
    for _ in range(reach):
        if not _in_block(chunks[index - 1], primary, title, narrow, noted):
            break
        index -= 1
    return index


def _in_block(
    chunk: Chunk, primary: bool, title: str | None, narrow: bool, noted: bool = False
) -> bool:
    """Reports whether a chunk can be a line of the heading block above a marker."""
    text = chunk.text
    if narrow:
        return chunk.kind == "text" and _STATUTORY_INSTRUMENTS.match(text) is not None
    if chunk.kind not in ("text", "heading") or "\n" in text or " | " in text:
        return False
    if primary:
        return chunk.kind == "text" and _in_act_block(text, title)
    if chunk.kind == "heading" or _NOTICE.match(text):
        return True
    if _SIGNED.search(text):
        return False
    if _capitals(text) or _TITLE_FORM.search(text):
        return len(text) <= _TITLE_MAX_CHARS
    if _YEAR_TITLE.search(text):
        return len(text) <= _OPEN_MAX_CHARS
    if noted or _OFFICE.search(text):
        return False
    if not _CLOSED.search(text):
        return len(text) <= _OPEN_MAX_CHARS
    return title is not None and len(text) <= _CLOSED_MAX_CHARS


def _in_act_block(text: str, title: str | None) -> bool:
    """Reports whether a text is a regnal heading, or, given `title`, a line of an Act's title."""
    if _REGNAL.match(text):
        return True
    short = not _CLOSED.search(text) and len(text) <= _ACT_TITLE_MAX_CHARS
    if title is None:
        return short and _capitals(text)
    key = _letters(text)
    return (
        short
        or _BRACKETED.match(text) is not None
        or (len(key) >= _MIN_TITLE_LETTERS and key in title)
    )


def _capitals(text: str) -> bool:
    """Reports whether most of the letters of the text are capitals."""
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= _MIN_CAPITALS and sum(c.isupper() for c in letters) >= 0.8 * len(letters)


def _letters(text: str) -> str:
    """Returns the lower-case letters and digits of the text."""
    return re.sub(r"[^a-z0-9]", "", text.lower())
