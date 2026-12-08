"""Transcription of page images by a vision model, and reading the transcript into chunks.

The model is asked to write each page the way a document typeset digitally would read when its
text is extracted, so that the transcript goes through the same rules as any other text
(`model.legislation.pdf.structure`). `TRANSCRIPTION_PROMPT` states the form.
`chunks_from_transcript` reads it.

Calling a model needs credentials and a network, which this package has none of. The caller gives
a `Transcriber`, a function from the bytes of a PDF to the text of each of its pages;
`scraper.legislation.vision.VisionTranscriber` is the one that calls the model.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from model.legislation.pdf.chunks import Chunk
from model.legislation.pdf.labels import read_label
from model.legislation.pdf.structure import container
from model.pdf.furniture import FURNITURE_REACH, PAGE_NUMBER, letters, repeats
from model.pdf.lines import join_lines

# A function that reads the pages of a PDF, as images, and returns the transcript of each page in
# the form that `TRANSCRIPTION_PROMPT` describes.
Transcriber = Callable[[bytes], list[str]]

TRANSCRIPTION_PROMPT = """\
Transcribe the text printed on this page exactly as printed. Do not correct, modernise or \
summarise anything, do not add commentary, and do not add words that are not on the page: if the \
page ends in the middle of a sentence, stop where the page stops. Write plain text in this form:

* One block of text for each paragraph, heading or table, separated by a blank line. Join the \
lines of a paragraph into one line and rejoin words that were hyphenated at a line end.
* Keep the numbering as printed at the start of the paragraph it numbers, such as `1.`, `(2)`, \
`(a)`, `(iv)` or `Article 3`. For a section whose first subsection is on the same line, write \
`1.—(1) text`.
* Each section or article has a short title, printed in the margin beside it or on a line just \
above its number. Write that title as a block of its own, immediately before the section, in the \
form `[Margin note: Short title.]`. In old prints a margin note can stand beside the middle of a \
section, and several can be stacked in the margin: write each as a block of its own, before the \
section it belongs to, with its words exactly as printed in the margin.
* A heading that groups several sections, such as `PART II` or a heading centred over a run of \
sections, goes on a line of its own, without brackets, before the text it heads.
* Write a table as one line for each row, with the cells separated by ` | `.
* Write each footnote, and each reference in the margin to another Act or instrument (for \
example `1976 c. 36`), as a block in the form `[Footnote: (a) text]`. Leave out `(a)` if there is \
no number or letter.
* Transcribe an explanatory note, a note as to earlier commencement orders, or any other note \
printed after the text, with its heading, although it says that it is not part of the instrument.
* Leave out page numbers, the running header or footer that is repeated on the pages (such as \
the title of the instrument at the top of each page, or the year in the margin, `A.D. 1925.`), \
the catchword printed alone at the foot of a page (the first word of the next page), and the \
printer's imprint, price and publisher's details.
* Leave out a table of contents that comes before the text, headed `Arrangement of sections`, \
`Contents` or the like, which lists the numbers and titles of the provisions. Write nothing for a \
page that has only that. A list of sections within the text, such as the sections of another Act \
that a section applies, is text: transcribe it.
* Write a word or figure that cannot be read as `[illegible]`.
"""

_MARGIN = re.compile(r"^\[Margin note:\s*(.*)\]$", re.DOTALL)
_FOOTNOTE = re.compile(r"^\[Footnote:\s*(.*)\]$", re.DOTALL)
_BLANK_LINES = re.compile(r"\n\s*\n")
_TAGGED_LINE = re.compile(r"^\[(?:Margin note|Footnote):.*\]$")


def chunks_from_transcript(pages: list[str]) -> list[Chunk]:
    """Reads a transcript into chunks in reading order.

    A block of `[Margin note: ...]` is a heading, `[Footnote: ...]` a footnote, and a block whose
    every line has ` | ` is a table. Any other block is text, its lines joined. A page number, or
    a first or last block that repeats on a page within `FURNITURE_REACH`, is dropped as the model
    often copies a running header although it is told not to. A page that starts in lower case
    and follows a page that ended without a full stop continues that page's last paragraph, even
    if footnotes come between.

    Args:
        pages: The transcript of each page, in order.

    Returns:
        The chunks. A chunk's `page` is that of the page it starts on.
    """
    out: list[Chunk] = []
    for number, blocks in enumerate(_without_furniture(pages), 1):
        for position, block in enumerate(blocks):
            chunk = _chunk(block, number, float(position))
            # The paragraph that a page's first block may continue is the last one before it,
            # which can be followed by the footnotes at the foot of the page before.
            previous = next(
                (i for i in range(len(out) - 1, -1, -1) if out[i].kind != "footnote"), -1
            )
            if (
                position == 0
                and chunk.kind == "text"
                and previous >= 0
                and out[previous].kind == "text"
                and chunk.text[:1].islower()
                and not out[previous].text.rstrip().endswith((".", ";", ":"))
            ):
                joined = join_lines(out[previous].text, chunk.text)
                out[previous] = out[previous].model_copy(update={"text": joined})
            else:
                out.append(chunk)
    return out


def _split_blocks(page: str) -> list[str]:
    """Splits a page into blocks at blank lines, and around each whole line that is a tagged note.

    The model sometimes writes a margin note and the section it is beside on consecutive lines.
    """
    blocks: list[str] = []
    for block in _BLANK_LINES.split(page.strip()):
        current: list[str] = []
        for line in block.strip().splitlines():
            if _TAGGED_LINE.match(line.strip()):
                if current:
                    blocks.append("\n".join(current))
                    current = []
                blocks.append(line.strip())
            else:
                current.append(line)
        if current:
            blocks.append("\n".join(current))
    return [b.strip() for b in blocks if b.strip()]


def _without_furniture(pages: list[str]) -> list[list[str]]:
    """Splits each page into blocks, leaving out page numbers and repeated headers and footers.

    The first block of a page is compared with the first blocks of the pages near it, and the
    last with the last, in the way that `model.pdf.furniture` compares the lines in the top and
    bottom zones of a page. A block that is a table, a margin note, a footnote, a numbered
    paragraph, or a part, chapter or schedule heading is never furniture, because `Article 5` and
    `SCHEDULE 2` have the same letters as `Article 6` and `SCHEDULE 4`. A heading that is printed
    at the top of each page is left to the reader of the structure, which ignores a heading that
    repeats the one that is open.
    """
    split = [_split_blocks(page) for page in pages]
    edges = [
        [("top", letters(blocks[0])), ("bottom", letters(blocks[-1]))] if blocks else []
        for blocks in split
    ]
    out: list[list[str]] = []
    for index, blocks in enumerate(split):
        near = [
            edge
            for other, found in enumerate(edges)
            if other != index and abs(other - index) <= FURNITURE_REACH
            for edge in found
        ]
        kept: list[str] = []
        for position, block in enumerate(blocks):
            zone = "top" if position == 0 else "bottom" if position == len(blocks) - 1 else None
            if zone and _is_furniture(block, zone, near):
                continue
            kept.append(block)
        out.append(kept)
    return out


def _is_furniture(block: str, zone: str, near: list[tuple[str, str]]) -> bool:
    """Reports whether a block at the top or bottom of a page is a page number or a repeat."""
    if PAGE_NUMBER.match(block):
        return True
    if block.startswith("[") or " | " in block or read_label(block) or container(block):
        return False
    return repeats(zone, block, near)


def _chunk(block: str, page: int, y: float) -> Chunk:
    """Makes a chunk from one block of a transcript."""
    if match := _MARGIN.match(block):
        return Chunk(kind="heading", text=" ".join(match.group(1).split()), page=page, y=y)
    if match := _FOOTNOTE.match(block):
        return Chunk(kind="footnote", text=" ".join(match.group(1).split()), page=page, y=y)
    rows = block.splitlines()
    if len(rows) > 1 and all(" | " in row for row in rows):
        return Chunk(kind="table", text="\n".join(rows), page=page, y=y)
    text = rows[0].strip()
    for row in rows[1:]:
        text = join_lines(text, row.strip())
    return Chunk(kind="text", text=text, page=page, y=y)
