"""Recognition of the notes that an instrument prints after its own text.

A statutory instrument usually ends with an `EXPLANATORY NOTE (This note is not part of the
Order)`, and a commencement order can print a `NOTE AS TO EARLIER COMMENCEMENT ORDERS (This note
is not part of the Order)` as well. A parsed CLML document holds each as a top-level provision of
`Legislation.body`, of kind `EXPLANATORY_NOTE` or `EARLIER_ORDERS`. This module finds them in the
chunks of a PDF or a transcript and makes the same nodes, so that they do not become the text of
the provision or schedule that comes last.

A heading is recognised in three places:

* a chunk that is the heading and nothing else, in any case (`Explanatory Note`);
* the end of a chunk, in capitals, where the text layer ran the heading on from the signature or
  the last table row above it (`... Department for Transport EXPLANATORY NOTE`);
* the start of the text of a chunk, in capitals, followed by the `(This note is not part of ...)`
  that makes it a note (`EXPLANATORY NOTE (This note is not part of the Regulations) These ...`).

The words in parentheses that follow a heading (`not part of`, `does not form part of`) confirm
it. A heading without them is still taken if it is the singular `EXPLANATORY NOTE` on a chunk of its
own or at the end of a chunk, comes after some text of the instrument, and has no part, chapter or
schedule heading after it: old prints leave the parenthesis out. `Explanatory Notes` in the plural,
which a prescribed form can carry, is taken only with the parenthesis.

A chunk that opens with such a parenthesis, after text of the instrument and with no heading before
it, opens a note with no title: a transcript can leave the heading out.

A note runs to the end of the document or to the next heading of a note. Notes are found only in
secondary legislation, since an Act has none. A heading with no text of the instrument before it is
left where it is.

A volume that prints several instruments gives a PDF of whole pages, which can start with the end
of the instrument before, with its note, and end with the start of the next. The line that heads an
instrument, `1948 No. 725`, tells where the item's own text starts and where another's does: a
heading before the item's own line is left in the text, and the first line with another number ends
the notes, so what follows is left in the text too.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from model.content import Paragraph, Text
from model.identity import LegislationId
from model.legislation.pdf.chunks import Chunk
from model.provision import Provision, ProvisionKind

_EXPLANATORY = r"EXPLANATORY\s+NOTE(?P<plural>S?)"
_EARLIER_ORDERS = r"NOTE\s+AS\s+TO\s+EARLIER\s+(?:COMMENCEMENT\s+)?ORDERS"
_HEADING_WORDS = rf"(?:(?P<explanatory>{_EXPLANATORY})|(?P<earlier>{_EARLIER_ORDERS}))"
# A chunk that is the heading, in any case, with the punctuation that a printer may add.
_WHOLE_HEADING = re.compile(rf"\W*{_HEADING_WORDS}\W*", re.IGNORECASE)
# A heading in capitals that ends a chunk, or opens the parenthesis that follows it.
_RUN_ON_HEADING = re.compile(rf"(?<!\w){_HEADING_WORDS}(?=\s*$|\s*\()")
# The parenthesis that follows a heading and says that the note is not part of the instrument.
_NOT_PART = re.compile(r"\(\s*[^()]{0,120}?\bnot\s+(?:form\s+)?(?:a\s+)?part\b", re.IGNORECASE)

# The line that heads an instrument with its year and registered number: `1948 No. 725`,
# `S.R. 1988 No. 380 (C. 6)`.
_REGISTERED = re.compile(
    r"(?:S\.[IR]\.(?: & O\.)? |S\.S\.I\. )?\d{4} No\.? ?(\d+)(?: \([^()]{1,12}\))*\.?"
)
_OPENING_PARENTHESIS = re.compile(
    r"\(\s*(?:This|These)\b[^()]{0,60}?\bnot\s+(?:form\s+)?(?:a\s+)?part\b", re.IGNORECASE
)
_PARENTHESIS = re.compile(r"\([^()]*\)")
# The CLML element that each kind of note is, and the last segment of its URI.
_TAGS = {
    ProvisionKind.EXPLANATORY_NOTE: ("ExplanatoryNotes", "note"),
    ProvisionKind.EARLIER_ORDERS: ("EarlierOrders", "earlier-orders"),
}


@dataclass
class Note:
    """A note under construction: its kind, its heading as printed, where it starts, its text."""

    kind: ProvisionKind
    title: str
    page: int
    blocks: list[Paragraph] = field(default_factory=list)


def split_notes(
    chunks: list[Chunk], opens_container: Callable[[str], bool], number: str | None = None
) -> tuple[list[Chunk], list[Note]]:
    """Takes the notes that an instrument prints out of its chunks.

    Args:
        chunks: The chunks in reading order, without footnotes.
        opens_container: Whether a text is a part, chapter or schedule heading, which a note with no
            parenthesis may not be followed by.
        number: The registered number of the item. A page of a volume that prints several
            instruments can open with the end of the one before and close with the start of the
            next, and the line `1948 No. 725` that heads an instrument says where the item's own
            text starts and where another's does. A heading before the first is left in the text,
            and a note ends at the second.

    Returns:
        The chunks that are not part of a note, with the text before a heading that ran on from
        the chunk it is in, and the notes in the order they come. A table in a note is a
        paragraph for each row.
    """
    own = next((i for i, c in enumerate(chunks) if number and _registered(c.text) == number), None)
    ended = False  # another instrument has started, and what follows is not the item's
    kept: list[Chunk] = []
    notes: list[Note] = []
    current: Note | None = None
    opened = -1  # the index of the chunk that opened the current note
    for index, chunk in enumerate(chunks):
        found = None
        if not ended and index >= (own or 0):
            found = _find_heading(
                chunks, index, started=bool(kept), opens_container=opens_container
            )
            # The parenthesis after a heading belongs to that heading, found or not.
            after_heading = index > 0 and (opened == index - 1 or _is_heading(chunks[index - 1]))
            if found is None and not after_heading:
                found = _find_parenthesis(chunk, started=bool(kept))
        if found is None:
            other = _registered(chunk.text)
            if own is not None and index > own and other is not None and other != number:
                current, ended = None, True
            if current is not None:
                current.blocks.extend(_paragraphs(chunk.text, chunk.kind == "table"))
            else:
                kept.append(chunk)
            continue
        kind, start, end = found
        if before := chunk.text[:start].strip():
            if current is not None:
                current.blocks.extend(_paragraphs(before, chunk.kind == "table"))
            else:
                kept.append(chunk.model_copy(update={"text": before}))
        current = Note(kind, chunk.text[start:end].strip(), chunk.page)
        opened = index
        notes.append(current)
        current.blocks.extend(_paragraphs(chunk.text[end:], chunk.kind == "table"))
    return kept, notes


def _registered(text: str) -> str | None:
    """Returns the number in a line such as `1948 No. 725 (C. 3)`, or None if it is not one."""
    match = _REGISTERED.fullmatch(text.strip())
    return match.group(1) if match else None


def note_provisions(notes: list[Note], work: LegislationId | None) -> list[Provision]:
    """Makes the top-level provisions for the notes.

    Args:
        notes: The notes, from `split_notes`.
        work: The item. The URI of a note is the item's `/id/` URI with `/note` or
            `/earlier-orders` added, as in CLML, so two notes of a kind share one. Without the
            item the notes have no URIs.
    """
    out = []
    for note in notes:
        tag, segment = _TAGS[note.kind]
        out.append(
            Provision(
                tag=tag,
                kind=note.kind,
                title=[Text(text=note.title)] if note.title else [],
                page=note.page,
                uri=f"{work.id_uri}/{segment}" if work else None,
                content=list(note.blocks),
            )
        )
    return out


def _is_heading(chunk: Chunk) -> bool:
    """Reports whether a chunk is the heading of a note and nothing else."""
    return chunk.kind != "table" and _WHOLE_HEADING.fullmatch(chunk.text) is not None


def _find_parenthesis(chunk: Chunk, *, started: bool) -> tuple[ProvisionKind, int, int] | None:
    """Finds a note whose heading is missing, from the parenthesis that opens its first chunk.

    A transcript can leave the heading out, and the parenthesis `(This Note is not part of the
    Order, ...)` is then the first thing of the note. The note has no title.
    """
    if started and chunk.kind == "text" and _OPENING_PARENTHESIS.match(chunk.text):
        return ProvisionKind.EXPLANATORY_NOTE, 0, 0
    return None


def _find_heading(
    chunks: list[Chunk], index: int, *, started: bool, opens_container: Callable[[str], bool]
) -> tuple[ProvisionKind, int, int] | None:
    """Finds the heading of a note in a chunk.

    Args:
        chunks: All the chunks.
        index: The chunk to look in.
        started: Whether text of the instrument has come before this chunk.
        opens_container: Whether a text is a part, chapter or schedule heading.

    Returns:
        The kind of note and the start and end of its heading in the text of the chunk, or None.
    """
    chunk = chunks[index]
    text = chunk.text
    if chunk.kind not in ("text", "heading", "table"):
        return None
    match = _WHOLE_HEADING.fullmatch(text) if chunk.kind != "table" else None
    match = match or _RUN_ON_HEADING.search(text)
    if match is None:
        return None
    group = "explanatory" if match["explanatory"] else "earlier"
    start, end = match.start(group), match.end(group)
    if not (started or text[:start].strip()):
        return None
    kind = ProvisionKind.EARLIER_ORDERS if match["earlier"] else ProvisionKind.EXPLANATORY_NOTE
    rest = text[end:].lstrip()
    if rest:
        # More text after the heading: it is a heading only if the parenthesis comes straight after.
        return (kind, start, end) if _NOT_PART.match(rest) else None
    following = chunks[index + 1 :]
    if following and _NOT_PART.match(following[0].text):
        return kind, start, end
    if kind is ProvisionKind.EXPLANATORY_NOTE and not match["plural"]:
        if not any(c.kind == "text" and opens_container(c.text) for c in following):
            return kind, start, end
    return None


def _paragraphs(text: str, table: bool) -> list[Paragraph]:
    """Makes paragraphs of text: one, or for a table one for each row. Blank text gives none.

    A leading parenthesis of the form `(This note is not part of the Order)` is a paragraph of its
    own, with the text that the printer ran on after it a second.
    """
    text = text.strip()
    parts = text.split("\n") if table else [text]
    if not table and _NOT_PART.match(text) and (found := _PARENTHESIS.match(text)):
        parts = [found.group(), text[found.end() :]]
    return [Paragraph(runs=[Text(text=" ".join(p.split()))]) for p in parts if p.strip()]
