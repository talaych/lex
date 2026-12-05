"""Inline runs and blocks: the text that a provision holds.

Inline runs (`Inline`) make up a line of text: plain characters, marked text, citations, links,
amendments, note references, elisions, mathematical expressions and images. Blocks (`Block`) are
the units that hold runs: paragraphs, lists, tables, figures, formulae, quoted amendments and the
elements the model keeps by name. Provisions (`model.provision`) hold blocks and child provisions.
Every node is immutable and carries a `kind` tag, which Pydantic uses to choose the right class
when it loads stored data. `Resource` describes a file that an image or included document refers
to.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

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

    The mark may be emphasis, strong, small caps, superscript, subscript, a defined term, the
    definition of a term, a proviso, a general-purpose span or similar. The marked content is in
    `children`, which may hold further marks. A definition or proviso that has `Mark` `Start` or
    `End` is empty: it marks where a definition or proviso that spans several blocks begins or
    ends.
    """

    kind: Literal["marked"] = "marked"
    mark: str  # CLML element name in lower case, e.g. "emphasis", "term", "definition"
    id: str | None = None  # present on defined terms, and on a `Span` that a link targets
    # The attributes that have no field above, as written: `Expansion` of an acronym, `TermRef` of
    # a definition (the `id` of the term it defines), `Mark` of a definition or proviso that only
    # marks the start or end of its text (`Start` or `End`), `lang` of a span.
    attrs: dict[str, str] = Field(default_factory=dict)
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
    # The attributes that have no field above, as written. A citation has `Locator`,
    # `Prospective`, the series numbers (`WelshNumber` and so on) and others. A sub-reference has
    # `Operative`, `Type`, and `UpTo`, `StartSectionRef` and `EndSectionRef` for a range.
    attrs: dict[str, str] = Field(default_factory=dict)
    children: list[Inline]


class Link(_Node):
    """A hyperlink, either external (`uri`) or to an element of the same document (`ref`).

    The link text is in `children`.
    """

    kind: Literal["link"] = "link"
    uri: str | None = None
    ref: str | None = None
    id: str | None = None
    title: str | None = None  # the title of an external link's target
    # The attributes that have no field above, as written: `DocumentURI` (the page form of the
    # `IdURI` that is in `uri`) and `EndRef` for a range of elements.
    attrs: dict[str, str] = Field(default_factory=dict)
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
    prospective: bool = False  # the amending provision is not yet in force
    # The attributes that have no field above, as written: `Status` (`Proposed` for an amending
    # provision in a bill or draft instrument), `Mark` and `id`.
    attrs: dict[str, str] = Field(default_factory=dict)
    children: list[Inline]


NoteKind = Literal["footnote", "commentary", "margin"]


class NoteRef(_Node):
    """A reference to a footnote, commentary or margin note that is held outside the text.

    `note` says which kind of note it is and `ref` is the id of the note.
    """

    kind: Literal["note_ref"] = "note_ref"
    note: NoteKind
    ref: str
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)


class Elision(_Node):
    """Repealed text, shown as a run of dots.

    `text` is the run of dots as written in the source.
    """

    kind: Literal["elision"] = "elision"
    text: str


class Math(_Node):
    """A mathematical expression, kept as the MathML `math` element that it was written as.

    `xml` holds that element, serialised. It declares the MathML namespace, so it can be read on
    its own. `children` is the text of the expression without its markup, for search and for code
    that walks the runs of a paragraph.
    """

    kind: Literal["math"] = "math"
    xml: str
    children: list[Inline] = Field(default_factory=list)


class Image(_Node):
    """An image, shown from a resource of the document.

    It is a run when it sits in a line of text, and a block when it is a child of a `Figure`.
    `resource` is the id of the `Resource` that holds the file. The sizes are as written: `auto`,
    `scale-to-fit`, `fit-page-to-image`, `spread`, or a number with the unit `pt`, `em` or `%`.
    A size that is absent is `auto`.
    """

    kind: Literal["image"] = "image"
    id: str | None = None
    resource: str  # CLML `ResourceRef`
    description: str | None = None
    width: str | None = None
    height: str | None = None
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)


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
    Text | Marked | Citation | Link | Amendment | NoteRef | Elision | Math | Image | FallbackInline,
    Field(discriminator="kind"),
]


# ---- Blocks ---------------------------------------------------------------------------------


class Paragraph(_Node):
    """A paragraph of text.

    It comes from a CLML `Text` element, or from a `Para` that holds a single `Text`.
    """

    kind: Literal["paragraph"] = "paragraph"
    id: str | None = None
    # `Align` of a `Text`: `inherit`, `left`, `centre`, `right` or `justify`; None if absent.
    align: str | None = None
    # `Hanging` of a `Text`: `hanging` for a hanging indent, `indented` for an indented first
    # line; None if absent.
    hanging: str | None = None
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)
    runs: list[Inline]


class ListItem(_Node):
    """One item of a list, holding blocks and so possibly a nested list.

    The content is converted as the content of a table cell is, so an item can hold child
    provisions (a `Division`, for example) as well as blocks.
    """

    id: str | None = None
    number_override: str | None = None  # label as written, when the source gives one
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)
    blocks: list[Content]


class ListBlock(_Node):
    """An ordered or unordered list.

    Item labels are not stored, except for a label that the source gives in
    `ListItem.number_override`. Other labels are worked out from `list_type`, `decoration` and
    `start` when the list is rendered; see `model.render.format.list_label`.
    """

    kind: Literal["list"] = "list"
    id: str | None = None
    ordered: bool
    list_type: str | None = None  # CLML `Type`: alpha, roman, arabic, ...
    decoration: str | None = None  # CLML `Decoration`: parens, none, ...
    start: int | None = None
    css_class: str | None = None  # CLML `Class`, e.g. "Definition"
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)
    items: list[ListItem]


class _TablePart(_Node):
    """Base class of a table and its parts: an `id` and the attributes that have no field."""

    id: str | None = None  # `id`
    # The other attributes by local name, as written, so `fo:border-top-style` is
    # `border-top-style`. They are the borders, colours, sizes, alignment and the like. A table
    # element that has two attributes with the same local name is reported to drift.
    attrs: dict[str, str] = Field(default_factory=dict)


class Cell(_TablePart):
    """One cell of a row: a `td`, or a `th` when `heading` is true.

    The content is in `blocks`, converted as the content of a provision is: paragraphs, lists,
    figures, nested tables and child provisions. Text that the cell holds directly is a
    paragraph. A footnote that the cell defines is a `Tagged` block named `Footnote`.
    """

    heading: bool = False  # `th` rather than `td`
    colspan: int = 1  # `colspan`: the number of columns that the cell spans
    rowspan: int = 1  # `rowspan`: the number of rows that the cell spans
    blocks: list[Content] = Field(default_factory=list)


class Row(_TablePart):
    """A row of cells: a `tr`."""

    cells: list[Cell]


class RowGroup(_TablePart):
    """A group of rows: a `thead`, `tbody` or `tfoot`, which `Table` tells apart by field."""

    rows: list[Row]


class Column(_TablePart):
    """The properties of a column, or of several: a `col`, or a `colgroup` when `group` is true.

    `columns` holds the `col` elements of a `colgroup`.
    """

    group: bool = False  # `colgroup` rather than `col`
    span: int = 1  # `span`: the number of columns that the element applies to
    columns: list[Column] = Field(default_factory=list)


class Table(_TablePart):
    """A table, as the XHTML `table` element of CLML describes it.

    It has an optional `caption`, the column properties, an optional header group (`thead`), one
    or more body groups (`tbody`) and an optional footer group (`tfoot`). Each group holds rows
    and each row holds cells. A cell that spans columns or rows is one `Cell` with a `colspan` or
    `rowspan`, so the rows hold fewer cells than the table has columns. An element that the schema
    does not allow where it is found is kept as a fallback block in a cell of its own, and
    reported to drift.

    A `Tabular` can hold several tables, and each takes the attributes of the `Tabular`. Its
    number, title and text are blocks that come before the tables.
    """

    kind: Literal["table"] = "table"
    cols: int | None = None  # `cols`: the number of columns
    summary: str | None = None  # `summary`: a description for accessibility
    caption: Tagged | None = None  # `caption`: runs, with `align` and the other attributes
    columns: list[Column] = Field(default_factory=list)  # `colgroup` elements, or `col` elements
    header: RowGroup | None = None  # `thead`
    body: list[RowGroup] = Field(default_factory=list)  # `tbody`, which may repeat
    footer: RowGroup | None = None  # `tfoot`
    landscape: bool = False  # the `Orientation` of the CLML `Tabular` that holds the table
    # The `id` (in the format t00000) and `IdURI` of the `Tabular` that holds the table. They are
    # not the table's own `id`, which is in `id`.
    tabular_id: str | None = None
    tabular_uri: str | None = None
    # The attributes of the `Tabular` that have no field of their own, as written: `lang`, `space`,
    # `base`, `AltVersionRefs`, `NotesURI`, `AltDates`, `ValidDates`, `ConfersPower` and
    # `BlanketAmendment`.
    tabular_attrs: dict[str, str] = Field(default_factory=dict)
    # The attributes of the `Tabular`, which say where and when the tables apply. None, or empty
    # for `status`, means that the `Tabular` does not state them. `extent` is not inherited from
    # the enclosing provision.
    extent: Extent | None = None  # `RestrictExtent`
    territorial_application: Extent | None = None  # `TerritorialApplication`
    start: dt.date | None = None  # `RestrictStartDate`
    end: dt.date | None = None  # `RestrictEndDate`
    # `Status`, as the values of `model.provision.Status`; written to JSON in sorted order.
    status: Annotated[frozenset[str], PlainSerializer(sorted, when_used="json")] = frozenset()


class Figure(_Node):
    """A figure: images with an optional number, title, text and notes.

    `blocks` holds them in the order they were written. The images are `Image` blocks. The
    `orientation` is as written, and the schema gives it as `portrait` or `landscape`. `layout`
    is the `ImageLayout`: `vertical`, `horizontal` or a matrix such as `matrix-2-wide`.
    """

    kind: Literal["figure"] = "figure"
    id: str | None = None
    orientation: str | None = None
    layout: str | None = None
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)
    blocks: list[Block] = Field(default_factory=list)


class IncludedDocument(_Node):
    """A document that is not marked up as CLML, shown from a resource of the document.

    `resource` is the id of the `Resource` that holds it. `runs` is the explanatory text that
    the element may hold.
    """

    kind: Literal["included_document"] = "included_document"
    id: str | None = None
    resource: str  # CLML `ResourceRef`
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)
    runs: list[Inline] = Field(default_factory=list)


class Form(_Node):
    """A form, written as an included document or as markup.

    The `content` holds the number, title and reference of the form, and then either its
    `IncludedDocument` blocks or the provisions and blocks that make up its text. `orientation`
    is as written.
    """

    kind: Literal["form"] = "form"
    id: str | None = None
    orientation: str | None = None
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)
    content: list[Content] = Field(default_factory=list)


class KeyListItem(_Node):
    """One entry of a key list: the key, and the text that defines it."""

    id: str | None = None
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)
    key: list[Inline]
    definition: ListItem


class KeyList(_Node):
    """A list of keys and their definitions, such as the legend of a formula.

    `separator` is the text that goes between a key and its definition, when the source gives
    one. `attrs` holds the other attributes, as written.
    """

    kind: Literal["key_list"] = "key_list"
    id: str | None = None
    separator: str | None = None
    attrs: dict[str, str] = Field(default_factory=dict)
    items: list[KeyListItem]


class Formula(_Node):
    """A mathematical formula and the legend that explains its symbols.

    The formula is in `runs`: `Math` runs, which may be wrapped in amendment runs when the formula
    was added, substituted or repealed. `equation_number` is the number of the equation, when it
    has one, and `where` the legend, as a key list, a list or paragraphs. `alt_version_refs` are
    the ids of the `Version` elements that hold other forms of the formula, such as an image.
    """

    kind: Literal["formula"] = "formula"
    id: str | None = None
    alt_version_refs: list[str] = Field(default_factory=list)
    attrs: dict[str, str] = Field(default_factory=dict)  # the other attributes, as written
    equation_number: list[Inline] = Field(default_factory=list)
    runs: list[Inline]
    where: list[Block] = Field(default_factory=list)


class ResourceVersion(BaseModel):
    """One form in which a resource is held: a file that is located by reference, or content.

    `kind` says which. An `external` version has a `uri`. A `binary` version has the base64 text
    of the file in `data`. An `xml` version has the serialised XML in `data`. `format` is the file
    format, such as `png` or `pdf`, when the source gives one. The sizes are as for `Image`.
    """

    model_config = ConfigDict(frozen=True)

    kind: Literal["external", "binary", "xml"]
    id: str | None = None
    uri: str | None = None
    format: str | None = None
    width: str | None = None
    height: str | None = None
    data: str | None = None
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written. The `BinaryContent` or `XMLcontent` of an internal
    # version gives its own under `BinaryContent.` or `XMLcontent.`.
    attrs: dict[str, str] = Field(default_factory=dict)


class Resource(BaseModel):
    """A file that the text refers to, such as the image in a figure or a form.

    A resource has an id, which `Image.resource` and `IncludedDocument.resource` name. It has one
    or more versions, and the first is the one that `uri` gives. `group` is the id of the
    resource group that holds it, if there is one.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    group: str | None = None
    versions: list[ResourceVersion] = Field(default_factory=list)
    attrs: dict[str, str] = Field(default_factory=dict)  # as for `ResourceVersion.attrs`

    @property
    def uri(self) -> str | None:
        """Returns the URI of the first version that is located by reference, or None."""
        return next((v.uri for v in self.versions if v.uri), None)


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
    holds only text and inline markup, and otherwise in `blocks`. `IntroductoryText` holds `P`
    elements, so its `blocks` are child provisions.
    """

    kind: Literal["tagged"] = "tagged"
    tag: str
    attrs: dict[str, str] = Field(default_factory=dict)
    runs: list[Inline] = Field(default_factory=list)
    blocks: list[Content] = Field(default_factory=list)


class QuotedAmendment(_Node):
    """Text of another enactment that an amendment quotes.

    It comes from a CLML `BlockAmendment`, which quotes the new text of an enactment that is being
    amended, or from a `BlockExtract`, which quotes text of another document. `tag` says which.
    The quote may hold whole provisions, with their own numbers, so `content` can contain child
    provisions as well as blocks.
    """

    kind: Literal["quoted_amendment"] = "quoted_amendment"
    tag: Literal["BlockAmendment", "BlockExtract"] = "BlockAmendment"
    format: str | None = None  # CLML `Format`
    # CLML `TargetClass` and `TargetSubClass` of an amendment: what kind of enactment is amended.
    target_class: str | None = None
    target_subclass: str | None = None
    # CLML `SourceClass` and `SourceSubClass` of an extract: what kind of enactment the text is
    # from.
    source_class: str | None = None
    source_subclass: str | None = None
    # CLML `Context`: whether the quote belongs in the main text or a schedule. `PartialRefs`: ids
    # of the paragraphs the quote continues from.
    context: str | None = None
    partial_refs: str | None = None
    # The quoted text and provisions in document order (`Content` is defined in model.provision).
    content: list[Content] = Field(default_factory=list)
    append_text: list[Inline] = Field(default_factory=list)  # text that runs on after the quote
    # The attributes that any element may have and that have no field here (`id`, `lang`, `space`,
    # `base`, `AltVersionRefs`), as written, and those of the `AppendText` under the key
    # `AppendText.<name>`.
    attrs: dict[str, str] = Field(default_factory=dict)


# Any block. The `kind` field says which class a value is.
Block = Annotated[
    Paragraph
    | ListBlock
    | Table
    | Image
    | Figure
    | IncludedDocument
    | Form
    | KeyList
    | Formula
    | Tagged
    | FallbackBlock
    | QuotedAmendment,
    Field(discriminator="kind"),
]
