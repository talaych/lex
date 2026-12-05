"""Transcription of page images by a vision model, and reading the transcript into chunks.

The model is asked to write each page the way a document typeset digitally would read when its
text is extracted, so that the transcript goes through the same rules as any other text
(`model.pdf.structure`). `TRANSCRIPTION_PROMPT` states the form. `chunks_from_transcript` reads it.

Calling a model needs credentials and a network, which this package has none of. The caller gives
a `Transcriber`, a function from the bytes of a PDF to the text of each of its pages.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from model.pdf.layout import Chunk, join_lines

# A function that reads the pages of a PDF, as images, and returns the transcript of each page in
# the form that `TRANSCRIPTION_PROMPT` describes.
Transcriber = Callable[[bytes], list[str]]

TRANSCRIPTION_PROMPT = """\
Transcribe the legislation on this page exactly as printed. Do not correct, modernise or \
summarise anything, and do not add commentary. Write plain text in this form:

* One block of text for each paragraph, heading or table, separated by a blank line. Join the \
lines of a paragraph into one line and rejoin words that were hyphenated at a line end.
* Keep the numbering as printed at the start of the paragraph it numbers, such as `1.`, `(2)`, \
`(a)`, `(iv)` or `Article 3`. For a section whose first subsection is on the same line, write \
`1.—(1) text`.
* Write each heading on a line of its own, before the text it heads.
* Where a note stands in the margin beside a section, write it as a block of its own, before \
that section, in the form `[Margin note: Short title.]`.
* Write a table as one line for each row, with the cells separated by ` | `.
* Write each footnote as a block in the form `[Footnote: (a) text]`.
* Leave out page numbers, and running headers and footers that repeat on every page.
* Write a word or figure that cannot be read as `[illegible]`.
"""

_MARGIN = re.compile(r"^\[Margin note:\s*(.*)\]$", re.DOTALL)
_FOOTNOTE = re.compile(r"^\[Footnote:\s*(.*)\]$", re.DOTALL)
_BLANK_LINES = re.compile(r"\n\s*\n")


def chunks_from_transcript(pages: list[str]) -> list[Chunk]:
    """Reads a transcript into chunks in reading order.

    A block of `[Margin note: ...]` is a heading, `[Footnote: ...]` a footnote, and a block whose
    every line has ` | ` is a table. Any other block is text, its lines joined. A page that
    starts in lower case and follows a page that ended without a full stop continues that page's
    last paragraph.

    Args:
        pages: The transcript of each page, in order.

    Returns:
        The chunks. A chunk's `page` is that of the page it starts on.
    """
    out: list[Chunk] = []
    for number, text in enumerate(pages, 1):
        for position, block in enumerate(_BLANK_LINES.split(text.strip())):
            block = block.strip()
            if not block:
                continue
            chunk = _chunk(block, number, float(position))
            if (
                position == 0
                and chunk.kind == "text"
                and out
                and out[-1].kind == "text"
                and chunk.text[:1].islower()
                and not out[-1].text.rstrip().endswith((".", ";", ":"))
            ):
                out[-1] = out[-1].model_copy(update={"text": join_lines(out[-1].text, chunk.text)})
            else:
                out.append(chunk)
    return out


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
