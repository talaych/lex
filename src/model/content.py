"""The content of a provision: inline runs within text, and simple blocks of text."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from model.extent import Extent

if TYPE_CHECKING:
    from model.provision import Provision


class _Node(BaseModel):
    model_config = ConfigDict(frozen=True)


# ---- Inline runs ----------------------------------------------------------------------------


class Text(_Node):
    """A run of characters."""

    kind: Literal["text"] = "text"
    text: str


class Marked(_Node):
    """Text with a presentational or semantic mark: emphasis, strong, small caps, superscript,
    subscript, a defined term, and similar."""

    kind: Literal["marked"] = "marked"
    mark: str  # CLML element name in lower case, e.g. "emphasis", "term"
    id: str | None = None  # present on defined terms
    children: list[Inline]


class Citation(_Node):
    """A citation of another item of legislation, or of a provision within it."""

    kind: Literal["citation"] = "citation"
    uri: str | None = None
    doc_class: str | None = None  # CLML `Class`, e.g. "UnitedKingdomPublicGeneralAct"
    year: str | None = None
    number: str | None = None
    section_ref: str | None = None  # for a reference to a provision of the cited item
    children: list[Inline]


class Link(_Node):
    """A hyperlink: internal (to an element of the same document by id) or external."""

    kind: Literal["link"] = "link"
    uri: str | None = None
    ref: str | None = None
    children: list[Inline]


class Amendment(_Node):
    """Text marked as an applied amendment: an addition, substitution or retained repeal. Runs
    for one amendment share `change_id`; `commentary_ref` points to its commentary."""

    kind: Literal["amendment"] = "amendment"
    change: Literal["addition", "substitution", "repeal"]
    change_id: str | None = None
    commentary_ref: str | None = None
    extent: Extent | None = None  # set when the amendment applies to part of the provision's extent
    retain_text: bool = False  # for a repeal: the text still applies elsewhere
    substitution_ref: str | None = None  # for a repeal: the change id of the replacing addition
    children: list[Inline]


class NoteRef(_Node):
    """A reference to a footnote, commentary or margin note held outside the text."""

    kind: Literal["note_ref"] = "note_ref"
    note: Literal["footnote", "commentary", "margin"]
    ref: str


class Elision(_Node):
    """Repealed text, shown as a run of dots. `text` is the run as written in the source."""

    kind: Literal["elision"] = "elision"
    text: str


class FallbackInline(_Node):
    """Fallback inline for any unmodelled inline markup. Its text is kept."""

    kind: Literal["fallback_inline"] = "fallback_inline"
    tag: str
    attrs: dict[str, str] = Field(default_factory=dict)
    children: list[Inline]


Inline = Annotated[
    Text | Marked | Citation | Link | Amendment | NoteRef | Elision | FallbackInline,
    Field(discriminator="kind"),
]


# ---- Blocks ---------------------------------------------------------------------------------


class Paragraph(_Node):
    """A paragraph of text (CLML `Text`, or a `Para` holding a single `Text`)."""

    kind: Literal["paragraph"] = "paragraph"
    runs: list[Inline]


class ListItem(_Node):
    number_override: str | None = None  # label as written, when the source gives one
    blocks: list[Block]


class ListBlock(_Node):
    """An ordered or unordered list. Labels are not stored beyond `number_override`; see
    `model.render.format.list_label`."""

    kind: Literal["list"] = "list"
    ordered: bool
    list_type: str | None = None  # CLML `Type`: alpha, roman, arabic, ...
    decoration: str | None = None  # CLML `Decoration`: parens, none, ...
    start: int | None = None
    css_class: str | None = None  # CLML `Class`, e.g. "Definition"
    items: list[ListItem]


class Table(_Node):
    """A table, kept as the XHTML `table` element it was written as."""

    kind: Literal["table"] = "table"
    xhtml: str


class FallbackBlock(_Node):
    """Fallback block for any unmodelled block. Its text and nested blocks are kept."""

    kind: Literal["fallback_block"] = "fallback_block"
    tag: str
    attrs: dict[str, str] = Field(default_factory=dict)
    runs: list[Inline] = Field(default_factory=list)
    blocks: list[Block] = Field(default_factory=list)


class QuotedAmendment(_Node):
    """Text of another enactment quoted by an amendment (CLML `BlockAmendment`, or `Extract`).
    It may hold whole provisions, with their own numbers."""

    kind: Literal["quoted_amendment"] = "quoted_amendment"
    format: str | None = None  # CLML `Format`
    blocks: list[Block] = Field(default_factory=list)
    provisions: list[Provision] = Field(default_factory=list)  # defined in model.provision
    append_text: list[Inline] = Field(default_factory=list)  # text that runs on after the quote


Block = Annotated[
    Paragraph | ListBlock | Table | FallbackBlock | QuotedAmendment, Field(discriminator="kind")
]
