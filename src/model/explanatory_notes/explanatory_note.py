"""The explanatory notes model: one explanatory note, memorandum or policy note of an item.

An `ExplanatoryNote` is the text that accompanies an item and explains it. It is built from XML,
from HTML or from a PDF (`ExplanatoryNoteForm`), and holds the same shape whichever it came from:

* The text is a tree of `Provision` nodes (`ExplanatoryNote.body`), using the types of
  `model.provision` and `model.content`. A division, part, chapter or schedule of the note is a
  container node. A unit of commentary, such as the notes on one section, or the section of a PDF,
  is a node of kind `PROVISION` with no level, titled as printed (`Section 5: Heading`). A
  numbered paragraph is a node of kind `PARAGRAPH` with level 1, so that it prints as `12.`. A
  node's `uri` is the address that the source gives it, in the namespace of the note
  (`.../notes/paragraph/12`), and a node of a PDF has its `page`.
* The links from the text of the note to provisions of the item are held out of line, in
  `ExplanatoryNote.refs`, by the key of the passage that they belong to. They are not fields of
  the provisions, so a change to how a note is joined never alters the tree. A `ProvisionRef`
  keeps what the source says, how the link was made, and the provision of the item that it
  resolves to, if the item has one.

A passage is the unit that is searched and embedded as one record (see
`model.explanatory_notes.passages`). It is a unit of commentary in an XML note, a group under one
heading in an HTML note, and a section in a PDF note, together with the numbered paragraphs that it
holds.

An explanatory note is of the English text only. A note in Welsh, or a bilingual PDF, is not
modelled.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from model.content import Resource
from model.identity import LegislationId
from model.legislation import Footnote
from model.provision import Provision


class ExplanatoryNoteKind(StrEnum):
    """What the document is called: the kind of explanatory note that it is."""

    EXPLANATORY_NOTE = "explanatory_note"  # of an Act, or of a Measure
    EXPLANATORY_MEMORANDUM = "explanatory_memorandum"  # of a statutory instrument or an Order
    POLICY_NOTE = "policy_note"  # of a Scottish statutory instrument, from 2013
    EXECUTIVE_NOTE = "executive_note"  # of a Scottish statutory instrument, to 2011


class ExplanatoryNoteForm(StrEnum):
    """The form that an explanatory note was read from, and how well it was read."""

    EN_XML = "en_xml"  # the XML of the notes (`en.xsd`)
    EN_HTML = "en_html"  # the static pages of the notes, one for each division
    PDF_TEXT = "pdf_text"  # a PDF, from its text layer
    PDF_RAW = "pdf_raw"  # a PDF that has no usable text layer, kept as a file with no text


class ExplanatoryNoteSource(BaseModel):
    """Where an explanatory note came from.

    It records enough to tell whether the source has changed (`content_hash`) and how far the
    text can be trusted (`form`, `ocr_layer`).
    """

    model_config = ConfigDict(frozen=True)

    form: ExplanatoryNoteForm
    # The address of every file that the note was built from, in the order of the text: the XML,
    # the pages of the divisions of an HTML note, or the PDF.
    urls: list[str]
    retrieved_at: dt.datetime | None = None
    # The hash of what was fetched: the bytes of the XML or PDF, or of the text of the pages of an
    # HTML note. The headers of a response are not a measure of change, so only this decides it.
    content_hash: str | None = None
    # `PDF_TEXT` and `PDF_RAW`: whether the file has a recognition layer over page images, as in a
    # scanned print. None for XML and HTML.
    ocr_layer: bool | None = None


class JoinKind(StrEnum):
    """How a passage was joined to the provisions of the item."""

    EXPLICIT = "explicit"  # the note cites the provision by its URI (XML)
    HEADING = "heading"  # the heading of the passage names it (`Section 5`, `Part 2`) (HTML, PDF)
    ITEM = "item"  # the passage is joined to the item as a whole


class RefRole(StrEnum):
    """Where in a passage a link was found, which says how closely it ties it to the provision."""

    TITLE = "title"  # the heading of the passage names the provision: the passage explains it
    INLINE = "inline"  # the text of the passage cites the provision: the passage mentions it


class ProvisionRef(BaseModel):
    """One link from a passage of an explanatory note to a provision of the item.

    Nothing is guessed: a link whose provision the item does not have keeps what the source says,
    with `resolved` empty, so that a better way to resolve it can be applied later to the stored
    note, without fetching it again.
    """

    model_config = ConfigDict(frozen=True)

    # The URI of the provision as the note cites it, in its canonical host and scheme. For a
    # link joined to the whole item (`JoinKind.ITEM`) it is the item's `/id/` URI.
    uri: str
    # The last provision of a range that begins at `uri` (`Sections 70 to 74`), as cited.
    end: str | None = None
    via: JoinKind
    # Whether the heading of the passage or its text gave the link. A link made from a heading
    # (`JoinKind.HEADING`) or to the whole item is a title link.
    role: RefRole = RefRole.TITLE
    # The URI of the provision of the item that the link joins, or None if there is none. It is
    # `uri` when the item has that provision, or the URI that a repair that needs only the note
    # gives it (a paragraph with no schedule takes the schedule that holds the commentary). It is
    # never a URI that the item does not have.
    resolved: str | None = None
    resolved_end: str | None = None  # the same for `end`
    # What the source says, as written: the text of the citation or of the heading that gave the
    # link, such as `Section 3` or `paragraph 4 of Schedule 2`.
    raw: str | None = None


class ExplanatoryNote(BaseModel):
    """One explanatory note of an item of legislation, with its text and its links to the item.

    The identity of a note is `id`: the address of the note as the site serves it, such as
    `http://www.legislation.gov.uk/id/asp/2010/1/notes`, or the address of the PDF. An item can
    have more than one note, since a memorandum can be revised and published as another file.
    The metadata of the item is the place for what is true of the item, so the note holds only
    `item`.

    The keys of `refs` are the keys of the passages (`model.explanatory_notes.passages`). A passage
    key is the `uri` of its node, which a source gives to what it numbers: a commentary unit, a
    division or a numbered paragraph. A node that has no `uri` is keyed by its position, as
    `<key of the node above>#<n>`, where n counts from 1 among the siblings of the node. A numbered
    key stays the same when the note is republished with other passages around it, and a
    positional key changes when passages before it are added or removed.

    `has_text` is false for a PDF with no usable text layer (`ExplanatoryNoteForm.PDF_RAW`), which
    has an empty `body`. Such a note is a record that the file exists, with its address and hash,
    and nothing else.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    item: LegislationId
    kind: ExplanatoryNoteKind
    title: str | None = None
    date: dt.date | None = None  # when the note was published or last changed, as the source says
    source: ExplanatoryNoteSource
    has_text: bool

    # The top-level nodes in document order: the divisions of the note, or for a PDF its sections.
    body: list[Provision] = Field(default_factory=list)
    footnotes: dict[str, Footnote] = Field(default_factory=dict)
    # The files that images in the text refer to, by id, as for `Legislation.resources`.
    resources: dict[str, Resource] = Field(default_factory=dict)
    # The links of each passage to the item, by passage key. A passage with no links of its own
    # holds one of `JoinKind.ITEM`, so that every passage records how it was joined.
    refs: dict[str, list[ProvisionRef]] = Field(default_factory=dict)

    def walk(self) -> Iterator[Provision]:
        """Yields every node of the body in document order."""
        for provision in self.body:
            yield from provision.walk(variants=False)

    def find(self, uri: str) -> Provision | None:
        """Returns the node with the given `uri`, or None if there is none.

        Args:
            uri: The address of the node, as held in `Provision.uri`.

        Returns:
            The matching node, or None.
        """
        return next((p for p in self.walk() if p.uri == uri), None)
