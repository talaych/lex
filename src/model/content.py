"""Inline runs and blocks: the text that a provision holds.

Inline runs (`Inline`) make up a line of text: plain characters, marked text, citations, links,
amendments, note references and elisions. Blocks (`Block`) are the units that hold runs:
paragraphs, lists, tables, quoted amendments and the elements the model keeps by name. Provisions
(`model.provision`) hold blocks and child provisions. Every node is immutable and carries a
`kind` tag, which Pydantic uses to choose the right class when it loads stored data.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from model.extent import Extent

if TYPE_CHECKING:
    from model.provision import Content


class _Node(BaseModel):
    """Base class of inline runs and blocks: an immutable Pydantic model."""

    model_config = ConfigDict(frozen=True)


# ---- Inline runs ----------------------------------------------------------------------------


class Text(_Node):
    """Plain characters with no markup."""

    kind: Literal["text"] = "text"
    text: str


class Marked(_Node):
    """Text with a presentational or semantic mark.

    The mark may be emphasis, strong, small caps, superscript, subscript, a defined term or
    similar. The marked content is in `children`, which may hold further marks.
    """

    kind: Literal["marked"] = "marked"
    mark: str  # CLML element name in lower case, e.g. "emphasis", "term"
    id: str | None = None  # present on defined terms
    attrs: dict[str, str] = Field(default_factory=dict)  # e.g. `Expansion` of an acronym
    children: list[Inline]


class Citation(_Node):
    """A citation of another item of legislation, or of a provision within it.

    The cited item is identified by `uri`, or by `year` and `number` with `doc_class`. The words
    of the citation are in `children`.
    """

    kind: Literal["citation"] = "citation"
    uri: str | None = None
    doc_class: str | None = None  # CLML `Class`, e.g. "UnitedKingdomPublicGeneralAct"
    year: str | None = None
    number: str | None = None
    alternative_number: str | None = None  # e.g. "C.12" for a commencement order
    title: str | None = None
    date: str | None = None  # as written, for citations of the Official Journal
    id: str | None = None  # a `Citation` is the target of `citation_ref` in sub-references
    section_ref: str | None = None  # for a reference to a provision of the cited item
    citation_ref: str | None = None  # for a sub-reference: the `id` of the cited item's `Citation`
    # Other attributes of a sub-reference (`Operative`, and `UpTo`, `Type`, `StartSectionRef`,
    # `EndSectionRef` for a range of provisions).
    attrs: dict[str, str] = Field(default_factory=dict)
    children: list[Inline]


class Link(_Node):
    """A hyperlink, either external (`uri`) or to an element of the same document (`ref`).

    The link text is in `children`.
    """

    kind: Literal["link"] = "link"
    uri: str | None = None
    ref: str | None = None
    children: list[Inline]


class Amendment(_Node):
    """Text marked as an applied amendment: an addition, substitution or retained repeal.

    One amendment can be split over several runs, which share a `change_id`. `commentary_ref` is
    the id of the commentary that describes the amendment. The amended text is in `children`.
    """

    kind: Literal["amendment"] = "amendment"
    change: Literal["addition", "substitution", "repeal"]
    change_id: str | None = None
    commentary_ref: str | None = None
    extent: Extent | None = None  # set when the amendment applies to part of the provision's extent
    correction: bool = False  # the amendment corrects an error rather than changing the law
    retain_text: bool = False  # for a repeal: the text still applies elsewhere
    substitution_ref: str | None = None  # for a repeal: the change id of the replacing addition
    children: list[Inline]


NoteKind = Literal["footnote", "commentary", "margin"]


class NoteRef(_Node):
    """A reference to a footnote, commentary or margin note that is held outside the text.

    `note` says which kind of note it is and `ref` is the id of the note.
    """

    kind: Literal["note_ref"] = "note_ref"
    note: NoteKind
    ref: str


class Elision(_Node):
    """Repealed text, shown as a run of dots.

    `text` is the run of dots as written in the source.
    """

    kind: Literal["elision"] = "elision"
    text: str


class FallbackInline(_Node):
    """Any inline markup that the model does not interpret.

    The element name is kept in `tag`, and the text and nested runs in `children`.
    """

    kind: Literal["fallback_inline"] = "fallback_inline"
    tag: str
    attrs: dict[str, str] = Field(default_factory=dict)
    children: list[Inline]


# Any inline run. The `kind` field says which class a value is.
Inline = Annotated[
    Text | Marked | Citation | Link | Amendment | NoteRef | Elision | FallbackInline,
    Field(discriminator="kind"),
]


# ---- Blocks ---------------------------------------------------------------------------------


class Paragraph(_Node):
    """A paragraph of text.

    It comes from a CLML `Text` element, or from a `Para` that holds a single `Text`.
    """

    kind: Literal["paragraph"] = "paragraph"
    id: str | None = None
    runs: list[Inline]


class ListItem(_Node):
    """One item of a list, holding blocks and so possibly a nested list."""

    id: str | None = None
    number_override: str | None = None  # label as written, when the source gives one
    blocks: list[Block]


class ListBlock(_Node):
    """An ordered or unordered list.

    Item labels are not stored, except for a label that the source gives in
    `ListItem.number_override`. Other labels are worked out from `list_type`, `decoration` and
    `start` when the list is rendered; see `model.render.format.list_label`.
    """

    kind: Literal["list"] = "list"
    ordered: bool
    list_type: str | None = None  # CLML `Type`: alpha, roman, arabic, ...
    decoration: str | None = None  # CLML `Decoration`: parens, none, ...
    start: int | None = None
    css_class: str | None = None  # CLML `Class`, e.g. "Definition"
    items: list[ListItem]


class Table(_Node):
    """A table, kept as the XHTML `table` element that it was written as.

    `xhtml` holds that element, serialised.
    """

    kind: Literal["table"] = "table"
    xhtml: str
    landscape: bool = False  # the `Orientation` of the CLML `Tabular` that holds the table


class FallbackBlock(_Node):
    """Any block element that the model does not interpret.

    The element name is kept in `tag`, its text in `runs` and its nested blocks in `blocks`.
    """

    kind: Literal["fallback_block"] = "fallback_block"
    tag: str
    attrs: dict[str, str] = Field(default_factory=dict)
    runs: list[Inline] = Field(default_factory=list)
    blocks: list[Block] = Field(default_factory=list)


class Tagged(_Node):
    """An element of the front matter, signature or notes that is kept under its CLML name.

    Examples are `LongTitle`, `DateText`, `Signee`, `BlockText` (an indented block) and
    `Reference`. The model does not interpret them. The content is in `runs` when the element
    holds only text and inline markup, and otherwise in `blocks`.
    """

    kind: Literal["tagged"] = "tagged"
    tag: str
    attrs: dict[str, str] = Field(default_factory=dict)
    runs: list[Inline] = Field(default_factory=list)
    blocks: list[Block] = Field(default_factory=list)


class QuotedAmendment(_Node):
    """Text of another enactment that an amendment quotes.

    It comes from a CLML `BlockAmendment` or `Extract` element. The quote may hold whole
    provisions, with their own numbers, so `content` can contain child provisions as well as
    blocks.
    """

    kind: Literal["quoted_amendment"] = "quoted_amendment"
    format: str | None = None  # CLML `Format`
    # CLML `TargetClass`, `TargetSubClass` and `Context`: what kind of enactment is amended, and
    # whether the quote belongs in its main text or a schedule. `PartialRefs`: ids of the
    # paragraphs the quote continues from.
    target_class: str | None = None
    target_subclass: str | None = None
    context: str | None = None
    partial_refs: str | None = None
    # The quoted text and provisions in document order (`Content` is defined in model.provision).
    content: list[Content] = Field(default_factory=list)
    append_text: list[Inline] = Field(default_factory=list)  # text that runs on after the quote


# Any block. The `kind` field says which class a value is.
Block = Annotated[
    Paragraph | ListBlock | Table | Tagged | FallbackBlock | QuotedAmendment,
    Field(discriminator="kind"),
]
