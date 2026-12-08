"""Inference of provisions from the chunks of a document.

The chunks are those of a PDF's pages (`model.legislation.pdf.layout`) or of a vision model's
transcript (`model.legislation.pdf.transcript`). Both come out in the same form, so one set of
rules reads either:

* A numbering label (`1.`, `(1)`, `(a)`, `(i)`, `(A)`, `Article 1`) opens a provision at the level
  it implies. It is accepted only if it continues the numbering that went before: the next number
  of its level, or one a few ahead where a recognition error may have lost a number. Anything
  else, such as the wrapped line `(3) of that Act`, is text.
* A short chunk with no closing punctuation that comes before a level-1 label is that provision's
  title, as is a margin note beside it. After a part, schedule or `Article N`, such a chunk is
  the title of that element.
* `PART`, `CHAPTER` and `SCHEDULE` open an element only when they are the whole of a short chunk.
  The numbering starts again in each schedule.
* Chunks before the first provision are the prelims.
* The contents list that follows an `ARRANGEMENT OF` heading is dropped.
* A table is kept as one paragraph for each row.
* In secondary legislation, an `EXPLANATORY NOTE` or `NOTE AS TO EARLIER COMMENCEMENT ORDERS` and
  everything after it is taken out first (`model.legislation.pdf.notes`) and comes last, as
  top-level provisions of kind `EXPLANATORY_NOTE` and `EARLIER_ORDERS`.

Where a document has no labels, its chunks are a flat list of paragraphs. The `tag` of a
provision is the CLML element it corresponds to; extent, dates, status and annotations are left
unset.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, Field

from model.content import Paragraph, Text
from model.legislation import Footnote
from model.identity import LegislationId, provision_uri
from model.legislation.pdf.chunks import Chunk
from model.legislation.pdf.ids import provision_id, provision_word
from model.legislation.pdf.notes import Note, note_provisions, split_notes
from model.legislation.pdf.labels import (
    Label,
    leading_int,
    letter_index,
    read_label,
    roman_value,
)
from model.pdf.lines import join_lines
from model.provision import Provision, ProvisionKind
from model.registry import Category

# A label may skip this many numbers ahead of the last one of its level, as a recognition error
# can lose a number.
_MAX_SKIP = 4
# At least this many `Article N` headings on their own make a document article-style.
_ARTICLE_STYLE_MIN = 3
# A heading is shorter than this and does not end in punctuation.
_HEADING_MAX_CHARS = 90
_HEADING_END = re.compile(r"(?<!\betc)\.$|[;,:—-]$")  # a title may end in "etc."
_SPACED_CAPITALS = re.compile(r"^(?:\S ){4,}\S[.:]?$")
_CONTAINERS = (
    (
        "Part",
        ProvisionKind.PART,
        re.compile(r"^(?:PART|Part)\s+([IVXLC]+|\d+[A-Z]?)\.?\s*(.{0,60})$"),
    ),
    (
        "Chapter",
        ProvisionKind.CHAPTER,
        re.compile(r"^(?:CHAPTER|Chapter)\s+([IVXLC]+|\d+)\.?\s*(.{0,60})$"),
    ),
    (
        "Schedule",
        ProvisionKind.SCHEDULE,
        # An EU act has annexes where an Act has schedules.
        re.compile(
            r"^((?:THE )?(?:[A-Z]+ )?(?:SCHEDULES?|ANNEXE?S?|APPENDIX)(?: (?:\d+[A-Z]?|[IVX]+))?)"
            r"[.:]?\s*(.{0,60})$"
        ),
    ),
)
_ARRANGEMENT = re.compile(r"^ARRANGEMENT OF\b.{0,40}$")
# The words that open the text of a document, after its contents list.
_OPENING = re.compile(
    r"^(An Act|A Measure|An Order|BE IT|Be it|WHEREAS|Whereas|NOW,? THEREFORE|Now,? therefore"
    r"|At the Court|At the Council)\b"
)
_FOOTNOTE_NUMBER = re.compile(r"^\((\w{1,2})\)\s*")
# A run of three lower-case words is running text, never a heading keyword.
_RUNNING_TEXT = re.compile(r"[a-z]{3,} [a-z]{3,} [a-z]{3,}")


class Structure(BaseModel):
    """The provisions inferred from a document, and its footnotes."""

    model_config = ConfigDict(frozen=True)

    provisions: list[Provision]
    footnotes: dict[str, Footnote] = Field(default_factory=dict)


@dataclass
class _Node:
    """A provision under construction."""

    tag: str
    kind: ProvisionKind
    level: int | None = None
    number: str | None = None
    title: str = ""
    page: int | None = None
    content: list[_Node | Paragraph] = field(default_factory=list)

    def freeze(self, ids: _Ids, scope: _Scope) -> Provision:
        """Converts the node and its descendants into a `Provision`, with ids.

        Args:
            ids: What ids are made from.
            scope: What holds the node.
        """
        is_schedule = self.kind is ProvisionKind.SCHEDULE
        holder = scope.parent if self.level and self.level > 1 else scope.container
        id_ = provision_id(
            self.kind,
            self.tag,
            self.number,
            holder,
            word=ids.word,
            in_schedule=scope.in_schedule or is_schedule,
        )
        inner = scope
        if is_schedule or self.kind is ProvisionKind.PART:
            inner = _Scope(id_, None, scope.in_schedule or is_schedule)
        elif self.kind is ProvisionKind.PROVISION:
            inner = _Scope(scope.container, id_, scope.in_schedule)
        return Provision(
            tag=self.tag,
            kind=self.kind,
            level=self.level,
            number=self.number,
            title=[Text(text=self.title)] if self.title else [],
            page=self.page,
            id=id_,
            uri=provision_uri(ids.work, id_) if ids.work and id_ else None,
            content=[c.freeze(ids, inner) if isinstance(c, _Node) else c for c in self.content],
        )


class _Ids(NamedTuple):
    """What the ids of an item are made from."""

    work: LegislationId | None  # the item, for the URIs; None gives no URIs
    word: str  # what its first-level provisions are called


class _Scope(NamedTuple):
    """What holds a node, as far as ids go."""

    container: str | None  # the id of the part or schedule that it is in
    parent: str | None  # the id of the provision that it is in
    in_schedule: bool


def build_provisions(
    chunks: list[Chunk],
    category: Category | None = None,
    number: str | None = None,
    *,
    unnumbered: bool = False,
    work: LegislationId | None = None,
    title: str = "",
) -> Structure:
    """Infers the provisions of a document from its chunks.

    Args:
        chunks: The chunks in reading order.
        category: The category of the item, which decides the tag of the prelims.
        number: The chapter or registered number of the item. A `CHAPTER` heading with this
            number before the text begins is the citation of the Act, and not a chapter.
        unnumbered: Whether a margin note followed by text with no number opens a section with no
            number. It is for a transcript, in which a model decides what a margin note is: the
            notes that a layout finds can be citations as well as titles.
        work: The item, which the URIs of the provisions are made from. Without it they have none.
        title: The title of the item, which says what its first-level provisions are called.

    Returns:
        The top-level provisions in document order (prelims, body, schedules, then the notes) and
        the footnotes, numbered as the document numbers them and keyed by an id made from page and
        position.
        Numbered provisions, parts, chapters and schedules have the id that CLML would give them
        (`model.legislation.pdf.ids`).
    """
    footnotes = {
        f"footnote-{c.page}-{i}": _footnote(f"footnote-{c.page}-{i}", c)
        for i, c in enumerate(c for c in chunks if c.kind == "footnote")
    }
    reader = _Reader(
        category, number, article_style=_is_article_style(chunks), unnumbered=unnumbered
    )
    text = [c for c in chunks if c.kind != "footnote"]
    notes: list[Note] = []
    if category is Category.SECONDARY:
        text, notes = split_notes(text, lambda t: container(t) is not None, number)
    for chunk in _without_arrangement(text):
        reader.read(chunk)
    ids = _Ids(work, provision_word(category, title))
    provisions = [*reader.finish(ids), *note_provisions(notes, work)]
    return Structure(provisions=provisions, footnotes=footnotes)


def _is_article_style(chunks: list[Chunk]) -> bool:
    """Reports whether a document's articles are headings on their own, as in an EU act.

    It is decided from the whole document, so that one sentence that starts `Article 17 applies`
    in a different kind of document cannot change how that document is numbered.
    """
    headings = 0
    for chunk in chunks:
        label = read_label(chunk.text) if chunk.kind == "text" else None
        if label is not None and label.number.startswith("Article") and not label.rest:
            headings += 1
    return headings >= _ARTICLE_STYLE_MIN


def _footnote(id_: str, chunk: Chunk) -> Footnote:
    """Makes a footnote from a footnote chunk, taking its `(a)` label as the number."""
    match = _FOOTNOTE_NUMBER.match(chunk.text)
    number = match.group(1) if match else None
    text = chunk.text[match.end() :] if match else chunk.text
    return Footnote(id=id_, number=number, content=[_paragraph(text)])


def _paragraph(text: str) -> Paragraph:
    """Makes a paragraph block of plain text."""
    return Paragraph(runs=[Text(text=text)])


def _is_heading(chunk: Chunk) -> bool:
    """Reports whether a chunk is a heading: a margin note, or short with no closing punctuation."""
    if chunk.kind == "heading":
        return True
    return (
        chunk.kind == "text"
        and len(chunk.text) < _HEADING_MAX_CHARS
        and not _HEADING_END.search(chunk.text)
    )


def container(text: str) -> tuple[str, ProvisionKind, re.Match[str]] | None:
    """Reads a part, chapter or schedule heading, if the whole text is one."""
    if len(text) >= _HEADING_MAX_CHARS:
        return None
    flat = text.replace(" ", "") if _SPACED_CAPITALS.match(text) else text
    if _RUNNING_TEXT.search(flat):
        return None
    for tag, kind, pattern in _CONTAINERS:
        match = pattern.match(flat)
        if match:
            return tag, kind, match
    return None


def _without_arrangement(chunks: list[Chunk]) -> list[Chunk]:
    """Drops the contents list that follows an `ARRANGEMENT OF` heading.

    The list ends at the next schedule heading or at the words that open the document's text. A
    list that never ends is kept, as it was probably not a contents list.
    """
    out: list[Chunk] = []
    i = 0
    while i < len(chunks):
        chunk = chunks[i]
        if chunk.kind == "text" and _ARRANGEMENT.match(chunk.text):
            end = next(
                (
                    j
                    for j in range(i + 1, len(chunks))
                    if chunks[j].kind == "text"
                    and (_OPENING.match(chunks[j].text) or _is_schedule(chunks[j].text))
                ),
                None,
            )
            if end is not None:
                i = end
                continue
        out.append(chunk)
        i += 1
    return out


def _is_schedule(text: str) -> bool:
    """Reports whether the text is a schedule heading."""
    found = container(text)
    return found is not None and found[0] == "Schedule"


class _Reader:
    """Reads chunks one at a time and builds the provision tree."""

    def __init__(
        self,
        category: Category | None,
        number: str | None,
        *,
        article_style: bool = False,
        unnumbered: bool = False,
    ) -> None:
        self.unnumbered = unnumbered  # a margin note and text with no number is a section
        self.article_style = article_style  # `Article N` is a provision, `N.` a paragraph in it
        self.in_articles = False  # an article has opened, outside a schedule
        self.number = number  # the chapter or registered number of the item
        self.prelims = _Node(_prelims_tag(category), ProvisionKind.PRELIMS)
        self.top: list[_Node] = [self.prelims]
        self.body: _Node | None = None
        self.schedule: _Node | None = None  # the open schedule
        self.part: _Node | None = None  # the open part
        self.container: _Node | None = None  # the deepest open schedule, part or chapter
        self.stack: list[_Node] = []  # open numbered provisions, outermost first
        self.last = dict.fromkeys(range(1, 6), 0)  # the last number accepted at each level
        self.pending: Chunk | None = None  # a heading waiting to see what follows
        self.awaiting: _Node | None = None  # an element waiting for its title
        self.tail: _Node | None = None  # the node whose text a rejected label continues

    def finish(self, ids: _Ids) -> list[Provision]:
        """Flushes what is pending and returns the top-level provisions, with ids."""
        self._flush()
        if self.body is None and len(self.prelims.content) > 1:
            self._split_title_block()
        scope = _Scope(None, None, False)
        return [
            node.freeze(ids, scope)
            for node in self.top
            if node.content or node.kind != ProvisionKind.PRELIMS
        ]

    def read(self, chunk: Chunk) -> None:
        """Reads one chunk."""
        if chunk.kind == "table":
            self._flush()
            self._place(chunk, [_paragraph(row) for row in chunk.text.split("\n")])
            return
        if (
            self.awaiting is not None
            and _is_heading(chunk)
            and container(chunk.text) is None
            and read_label(chunk.text) is None
            # A margin note titles a section, and cannot title the chapter above it.
            and not (chunk.kind == "heading" and self.awaiting.kind is not ProvisionKind.PROVISION)
        ):
            self.awaiting.title = chunk.text
            self.awaiting = None
            return
        self.awaiting = None
        if chunk.kind == "text":
            found = container(chunk.text)
            if found and read_label(chunk.text) is None:
                if self._is_citation(*found):
                    self._place(chunk, [_paragraph(chunk.text)])
                elif not self._is_open(*found):  # a repeat is a running header
                    self._open_container(chunk, *found)
                return
        label = self._label(chunk.text) if chunk.kind == "text" else None
        accepted = self._accept(label) if label else None
        if accepted is not None:
            self._open(chunk, accepted)
            return
        if label is not None and self.tail is not None:
            # A wrapped line that starts like a label continues the text before it.
            self._flush()
            self._append_text(self.tail, chunk.text, join=True)
            return
        if _is_heading(chunk):
            if (
                self.pending is not None
                and self.pending.kind == "heading"
                and chunk.kind != "heading"
            ):
                # The margin note is the title; a bare heading after it is a cross-heading.
                self._place(chunk, [_paragraph(chunk.text)])
                return
            self._flush()
            self.pending = chunk
        elif self.unnumbered and self.pending is not None and self.pending.kind == "heading":
            self._open_unnumbered(chunk)
        else:
            self._flush()
            self._place(chunk, [_paragraph(chunk.text)])

    # -- numbering ---------------------------------------------------------------------------

    def _accept(self, label: Label) -> tuple[int, str] | None:
        """Decides whether the label continues the numbering, and at which level.

        Returns:
            The level and number, or None if the label is not the next of any level.
        """
        level, number = label.level, label.number
        if level == 1:
            n = leading_int(number)
            if n == self.last[1]:
                return (1, number) if number[-1:].isalpha() else None
            return (1, number) if self.last[1] < n <= self.last[1] + _MAX_SKIP else None
        if not self.stack:
            return None
        if level == 2:
            n = leading_int(number)
            ok = n == self.last[2] + 1 or (n == self.last[2] and number[-1:].isalpha())
            return (2, number) if ok else None
        if level == 3:
            index = letter_index(number)
            roman = roman_value(number)
            if number == "i" and self.last[3] != 8 and self.last[4] == 0:
                return (4, number)
            if index is not None and index == self.last[3] + 1:
                return (3, number)
            if roman is not None and roman == self.last[4] + 1 and self.last[3]:
                return (4, number)
            return None
        if level == 5:
            return (5, number) if letter_index(number) == self.last[5] + 1 else None
        return None

    def _mark(self, level: int, number: str) -> None:
        """Records an accepted label and starts the numbering of the levels below it again."""
        if level == 4:
            self.last[4] = roman_value(number) or 0
            return
        if level == 3:
            self.last[3] = letter_index(number) or 0
        elif level == 5:
            self.last[5] = letter_index(number) or 0
        else:
            self.last[level] = leading_int(number)
        for lower in range(level + 1, 6):
            self.last[lower] = 0

    # -- tree --------------------------------------------------------------------------------

    def _open(self, chunk: Chunk, accepted: tuple[int, str]) -> None:
        """Opens a numbered provision for an accepted label."""
        level, number = accepted
        label = self._label(chunk.text)
        assert label is not None
        self._mark(level, number)
        node = _Node(f"P{level}", ProvisionKind.PROVISION, level, number, page=chunk.page)
        if level == 1 and self.pending is not None:
            node.title = self.pending.text
            self.pending = None
        self._flush()
        while self.stack and (self.stack[-1].level or 0) >= level:
            self.stack.pop()
        parent = self.stack[-1] if self.stack else self._home()
        parent.content.append(node)
        self.stack.append(node)
        self.tail = node
        rest = label.rest
        nested = read_label(rest) if level == 1 else None
        if nested and nested.level == 2 and (accepted2 := self._accept(nested)):
            self._mark(*accepted2)
            child = _Node("P2", ProvisionKind.PROVISION, 2, accepted2[1], page=chunk.page)
            node.content.append(child)
            self.stack.append(child)
            self.tail = child
            rest = nested.rest
        if rest:
            self._append_text(self.tail, rest)
        elif number.startswith("Article"):
            self.awaiting = node
        if number.startswith("Article") and self.schedule is None:
            self.in_articles = True

    def _open_unnumbered(self, chunk: Chunk) -> None:
        """Opens a section that has a margin note and no number.

        A margin note is the title of the section beside it. Text that follows one, with no
        number, is the start of a section whose number is missing: because the Act does not
        number its clauses, as before about 1800, or because a recognition error lost it.
        """
        assert self.pending is not None
        node = _Node("P1", ProvisionKind.PROVISION, 1, None, page=chunk.page)
        node.title = self.pending.text
        self.pending = None
        for lower in range(2, 6):
            self.last[lower] = 0
        parent = self._home()
        parent.content.append(node)
        self.stack = [node]
        self.tail = node
        self._append_text(node, chunk.text)

    def _label(self, text: str) -> Label | None:
        """Reads a numbering label, as a paragraph if the document numbers its articles.

        In an EU act the articles are `Article 1`, `Article 2`, and their paragraphs `1.`, `2.`,
        which would otherwise be read as sections that skip ahead of the next article. Once an
        article has opened, outside a schedule, they are paragraphs, at level 2. A document in
        which the articles come after sections, such as the Convention in a schedule to the Human
        Rights Act 1998, keeps its sections.
        """
        label = read_label(text)
        if (
            label is not None
            and self.article_style
            and self.in_articles
            and label.level == 1
            and not label.number.startswith("Article")
        ):
            return label._replace(level=2)
        return label

    def _is_citation(self, tag: str, kind: ProvisionKind, match: re.Match[str]) -> bool:
        """Reports whether a chapter heading is the Act's own chapter number on its title page.

        `CHAPTER 56` on the title page of the Education Act 1996 is the citation of the Act, not
        a chapter of it. It is told by being the number of the item, before anything is open.
        """
        return (
            kind is ProvisionKind.CHAPTER
            and self.number is not None
            and match.group(1) == self.number
            and self.body is None
            and self.container is None
        )

    def _is_open(self, tag: str, kind: ProvisionKind, match: re.Match[str]) -> bool:
        """Reports whether the part, chapter or schedule is the one that is already open.

        A part or chapter printed at the top of every page repeats the heading that is open, and
        is not a new element. A new schedule resets the part, so the same part number in the next
        schedule is new.
        """
        if kind is ProvisionKind.SCHEDULE:
            current = self.schedule
        elif kind is ProvisionKind.PART:
            current = self.part
        else:
            current = self.container if self.container and self.container.tag == tag else None
        return current is not None and current.number == match.group(1)

    def _open_container(
        self, chunk: Chunk, tag: str, kind: ProvisionKind, match: re.Match[str]
    ) -> None:
        """Opens a part, chapter or schedule."""
        self._flush()
        node = _Node(tag, kind, number=match.group(1), page=chunk.page)
        node.title = match.group(2).strip()
        if kind is ProvisionKind.SCHEDULE:
            self.top.append(node)
            self.schedule, self.part = node, None
            self.in_articles = False
            self.last = dict.fromkeys(range(1, 6), 0)
        elif kind is ProvisionKind.PART:
            (self.schedule or self._body()).content.append(node)
            self.part = node
        else:
            (self.part or self.schedule or self._body()).content.append(node)
        self.container = node
        if not node.title:
            self.awaiting = node
        self.stack = []
        self.tail = node

    def _body(self) -> _Node:
        """Returns the body node, making it if there is none."""
        if self.body is None:
            self.body = _Node("Body", ProvisionKind.BODY)
            self.top.insert(1, self.body)
        return self.body

    def _home(self) -> _Node:
        """Returns the node that a new numbered provision belongs in when none is open."""
        return self.container or self._body()

    def _place(self, chunk: Chunk, blocks: list[Paragraph]) -> None:
        """Puts blocks in the open provision, or in the container, or in the prelims."""
        if self.stack:
            target = self.stack[-1]
        elif self.container is not None:
            target = self.container
        elif self.body is not None:
            target = self.body
        else:
            target = self.prelims
        target.content.extend(blocks)
        self.tail = target
        if target.page is None:
            target.page = chunk.page

    def _append_text(self, node: _Node, text: str, *, join: bool = False) -> None:
        """Adds text to a node as a paragraph, or to its last paragraph if `join` is set."""
        last = node.content[-1] if node.content else None
        if join and isinstance(last, Paragraph) and isinstance(last.runs[0], Text):
            node.content[-1] = _paragraph(join_lines(last.runs[0].text, text))
        else:
            node.content.append(_paragraph(text))

    def _flush(self) -> None:
        """Writes a waiting heading out as a paragraph."""
        if self.pending is not None:
            chunk, self.pending = self.pending, None
            self._place(chunk, [_paragraph(chunk.text)])

    def _split_title_block(self) -> None:
        """Moves the text after a title block into a body, for a document with no provisions.

        The title block is the run of short chunks at the start; the rest is the body's text.
        """
        blocks = self.prelims.content
        cut = next(
            (
                i
                for i, b in enumerate(blocks)
                if isinstance(b, Paragraph) and len(b.runs[0].text) >= _HEADING_MAX_CHARS  # type: ignore[union-attr]
            ),
            len(blocks),
        )
        if cut >= len(blocks):
            return
        body = self._body()
        body.content = blocks[cut:]
        self.prelims.content = blocks[:cut]


def _prelims_tag(category: Category | None) -> str:
    """Returns the CLML element name for the prelims of a category."""
    if category is Category.SECONDARY:
        return "SecondaryPrelims"
    if category is Category.EU_RETAINED:
        return "EUPrelims"
    return "PrimaryPrelims"
