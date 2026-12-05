"""Conversion of CLML block content into blocks.

`BlockParser` converts paragraphs, lists, tables, figures, formulae, quotations of other
enactments and the named blocks of the front matter into the blocks of `model.content`. It also
converts the content of a structural element into blocks and child provisions in document order.
Text is delegated to `InlineParser`, and structural children to `ProvisionParser`.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypeVar

from lxml.etree import _Element

from model.clml.provisions import CLASS_CONTAINERS, GROUPS, PARA_WRAPPERS, STRUCTURAL_KINDS
from model.clml.xml import (
    COMMON_ATTRIBUTES,
    attrs,
    build_node,
    check_attributes,
    check_children,
    children,
    local,
    parse_date,
    parse_extent,
    parse_value,
    part_attrs,
)
from model.content import (
    Block,
    Cell,
    Column,
    FallbackBlock,
    Figure,
    Form,
    Formula,
    IncludedDocument,
    Inline,
    KeyList,
    KeyListItem,
    ListBlock,
    ListItem,
    Paragraph,
    QuotedAmendment,
    Row,
    RowGroup,
    Table,
    Tagged,
)
from model.extent import Extent
from model.identity import normalise_uri
from model.provision import Content, Status

if TYPE_CHECKING:
    from model.clml.reader import Reader

_Named = TypeVar("_Named", Tagged, FallbackBlock)
_Part = TypeVar("_Part", Cell, Row, RowGroup, Column, Table)


@dataclass(frozen=True)
class _Walk:
    """The state of one pass over the children of an element, passed to each handler."""

    parent: str  # the name of the element being read
    structural: bool  # whether child provisions are converted
    extent: Extent | None  # the extent that child provisions inherit
    out: list[Any]  # blocks, and provisions when `structural`, in document order


# A handler converts one child element and adds the result to `walk.out`.
Handler = Callable[[_Element, _Walk], None]

# The elements of a table of contents: `Contents` and the entries in it. A schedule, an appendix
# or a quotation can hold one, in the form that the arrangement of the document was written in.
_CONTENTS = (
    "Contents",
    "ContentsGroup",
    "ContentsPart",
    "ContentsChapter",
    "ContentsPblock",
    "ContentsPsubBlock",
    "ContentsItem",
    "ContentsSubItem",
    "ContentsSchedules",
    "ContentsSchedule",
    "ContentsAppendix",
    "ContentsAttachments",
    "ContentsAttachmentGroup",
    "ContentsAttachment",
    "ContentsDivision",
    "ContentsEUPart",
    "ContentsEUTitle",
    "ContentsEUChapter",
    "ContentsEUSection",
    "ContentsEUSubsection",
    "ContentsNumber",
    "ContentsTitle",
)

# Named elements of the front matter, signatures and notes that are kept as `Tagged` blocks:
# the headings and dates of the prelims, the headnotes about the laying and correction of the
# document, the text of the preamble, signatories and their details, explanatory notes, the
# labels of schedules, and the elements of a table of contents. `Title`, `Number` and
# `TitleBlock` are here for headings that the enclosing provision did not read as its own: the
# `Number` and `Title` of the prelims, and a second heading. `FragmentNumber` and `FragmentTitle`
# are the number and heading that a `BlockAmendment` quotes on their own, and `ListItem` is a list
# item that it quotes outside a list. `Footnote` is a footnote that a table cell defines in place.
TAGGED_BLOCKS = frozenset(
    {
        *_CONTENTS,
        "Title",
        "Subtitle",
        "Number",
        "TitleBlock",
        "Reference",
        "LongTitle",
        "MultilineTitle",
        "DateOfEnactment",
        "MadeDate",
        "LaidDate",
        "SiftedDate",
        "ComingIntoForce",
        "ComingIntoForceClauses",
        "DateText",
        "SubjectInformation",
        "Subject",
        "Approved",
        "Draft",
        "Correction",
        "LaidDraft",
        "RoyalPresence",
        "Resolution",
        "IntroductoryText",
        "EnactingText",
        "EnactingTextOmitted",
        "Signatory",
        "Signee",
        "PersonName",
        "JobTitle",
        "Department",
        "Address",
        "AddressLine",
        "DateSigned",
        "LSseal",
        "Comment",
        "BlockText",
        "FragmentNumber",
        "FragmentTitle",
        "ListItem",
        "Footnote",
        "Notes",
        "Subtable",
        "DecoratedGroup",
        "GroupItem",
        "GroupItemRef",
        "Pnumber",
    }
)

# The attributes of the XHTML table elements that the schema defines, by local name (the namespace
# prefix of `fo:` and `xml:` attributes is dropped). `id` is read into a field. `_BOX` is the FO
# background colour and the border style, colour and width of each side, which every element of
# a table may have. A table element keeps these in `attrs`, and reports any other attribute.
_BOX = frozenset(
    {"background-color"}
    | {
        f"border-{side}-{prop}"
        for side in ("top", "left", "right", "bottom")
        for prop in ("style", "color", "width")
    }
)
_XML = frozenset({"lang", "space", "base"})
_TABLE_ATTRIBUTES = _BOX | _XML | {"width", "class"}
_COLUMN_ATTRIBUTES = _BOX | {"char", "width", "align", "valign"}
_ROW_GROUP_ATTRIBUTES = _BOX | _XML | {"height", "class", "align", "valign"}
_ROW_ATTRIBUTES = _BOX | _XML | {"height"}
_CELL_ATTRIBUTES = (
    _BOX
    | _XML
    | {"height", "width", "align", "valign", "reference-orientation"}
    | {
        "abbr",  # `th` only
        "scope",  # `th` only
        "headers",  # `td` only
    }
)
_POSITIVE_INTEGER = re.compile(r"\+?[0-9]+")

# The attributes of a `Tabular` that are read into the fields of its `Table` blocks. `DocumentURI`,
# the page form of `IdURI`, is accepted and not kept.
_TABULAR_ATTRIBUTES = frozenset(
    {
        "id",
        "IdURI",
        "DocumentURI",
        "Orientation",
        "RestrictExtent",
        "TerritorialApplication",
        "RestrictStartDate",
        "RestrictEndDate",
        "Status",
    }
)
# The other attributes that the schema gives a `Tabular`. Those in `_TABULAR_KEPT` are kept in
# `Table.tabular_attrs`. The rest are accepted and not kept, as on a provision.
_TABULAR_KEPT = COMMON_ATTRIBUTES | {
    "NotesURI",
    "AltDates",
    "ValidDates",
    "ConfersPower",
    "BlanketAmendment",
}
_TABULAR_UNKEPT = frozenset(
    {"Match", "NumberOfProvisions", "Concurrent", "FragmentId", "Version", "shortId"}
)

# The attributes that a wrapper element such as `Para` may have. `IdURI`, `DocumentURI` and
# `shortId` identify the wrapper as `id` does, so they are accepted but not kept.
_WRAPPER_ATTRIBUTES = frozenset({"id", "IdURI", "DocumentURI", "shortId"})


class BlockParser:
    """Converts block content, and the content of structural elements.

    Inline elements and loose text are not blocks. They are gathered into a `Paragraph` by
    `InlineParser`. Every other element is dispatched by name, in this order:

    1. A wrapper in `PARA_WRAPPERS` (such as `P2para`) is replaced by its content.
    2. When provisions are wanted, a structural element is converted by
       `ProvisionParser.parse_provision`, a class container by
       `ProvisionParser.parse_class_container` and `Schedules` or `Attachments` by
       `ProvisionParser.parse_group`.
    3. Any other name is looked up in `handlers`.
    4. A name that is in none of these is kept as a `FallbackBlock` and reported to drift.

    The table in `handlers` has these entries:

    * `Text` becomes a `Paragraph`.
    * `OrderedList` and `UnorderedList` become a `ListBlock`. The content of a list item is
      converted like the content of a provision.
    * `Tabular` becomes the `Table` blocks it holds, each with the attributes of the `Tabular`,
      and its number, title, subtitles and text as `Tagged` blocks.
    * `table` becomes a `Table` of rows and cells. The content of a cell is converted like the
      content of a provision.
    * `Figure` becomes a `Figure`, `Form` a `Form` and `IncludedDocument` an `IncludedDocument`.
      An `Image` that is a child of a `Figure` becomes an `Image` block. Each refers to a
      resource by id. Any other `Image` is an inline run.
    * `Formula` becomes a `Formula`, and `KeyList` a `KeyList`.
    * `Para` and `FootnoteText` are not blocks: their content takes their place. A `P` is a
      child provision when provisions are wanted. Otherwise it is kept as a fallback block.
    * `BlockAmendment` and `BlockExtract` become a `QuotedAmendment`.
    * `AppendText` is attached to the quotation before it.
    * The names in `TAGGED_BLOCKS` become `Tagged` blocks.

    Attributes:
        reader: The reader that owns this converter.
        drift: The record to which unfamiliar content is reported.
        handlers: The handler for each element name in the table above. It is built when the
            converter is created.
    """

    def __init__(self, reader: Reader) -> None:
        self.reader = reader
        self.drift = reader.drift
        self.handlers: dict[str, Handler] = {
            "Text": self._adding(self._parse_text_block),
            "OrderedList": self._adding(self._parse_list),
            "UnorderedList": self._adding(self._parse_list),
            "Tabular": self._adding(self._parse_tabular),
            "table": self._handle_table,
            "Figure": self._adding(self._parse_figure),
            "Image": self._adding(self._parse_figure_image),
            "Form": self._handle_form,
            "IncludedDocument": self._adding(self._parse_included_document),
            "Formula": self._adding(self._parse_formula),
            "KeyList": self._adding(self._parse_key_list),
            **dict.fromkeys(("Para", "FootnoteText"), self._handle_transparent),
            **dict.fromkeys(("BlockAmendment", "BlockExtract"), self._adding(self._parse_quoted)),
            "AppendText": self._handle_append_text,
            **dict.fromkeys(TAGGED_BLOCKS, self._handle_tagged),
        }

    def parse_blocks(self, element: _Element, skip: Collection[_Element] = ()) -> list[Block]:
        """Parses the block content of an element.

        The blocks are paragraphs, lists, tables, quoted amendments and the like, in document
        order. Child provisions are not expected here: a structural child is kept as a fallback
        block.

        Args:
            element: The element whose content is wanted.
            skip: Children to leave out, because the caller has already read them.

        Returns:
            The blocks.
        """
        return self._parse_children(element, False, None, skip)

    def parse_content(
        self, element: _Element, extent: Extent | None, skip: Collection[_Element] = ()
    ) -> list[Content]:
        """Parses the content of a structural element into blocks and child provisions.

        The blocks are as for `parse_blocks`. Child provisions are converted by
        `ProvisionParser.parse_provision`, a `P` among them. Both are returned in one list in
        document order. A wrapper such as `P2para` is not a provision: its content takes its
        place.

        Args:
            element: The structural element.
            extent: The extent that child provisions inherit.
            skip: Children to leave out, because the caller has already read them (the number
                and heading).

        Returns:
            The blocks and provisions.
        """
        return self._parse_children(element, True, extent, skip)

    def _parse_children(
        self,
        element: _Element,
        structural: bool,
        extent: Extent | None,
        skip: Collection[_Element],
    ) -> list[Any]:
        """Converts the children of `element` into a list in document order.

        Each child is handled according to its kind:

        * Text and inline elements that sit directly in the element, not inside a `Text`, are
          gathered into a paragraph. A paragraph ends at the next child that is not inline.
          Whitespace between block children makes no paragraph.
        * Other children are converted by `_parse_child`.
        * Children in `skip` are left out, but any text that follows them still counts.

        Args:
            element: The element to convert.
            structural: Whether child provisions are converted. If false, a structural child is
                kept as a fallback block.
            extent: The extent that child provisions inherit.
            skip: Children to leave out.

        Returns:
            The blocks and, when `structural` is true, the provisions.
        """
        parent = local(element)
        out: list[Any] = []
        walk = _Walk(parent, structural, extent, out)
        inline = self.reader.inline
        inline_handlers = inline.handlers
        # An `Image` is inline, except as a child of a `Figure`, where it is a block.
        block_image = "Image" if parent == "Figure" else None
        pending: list[str | _Element] = []

        def flush() -> None:
            if pending:
                if runs := inline.parse_items(pending, parent):
                    out.append(Paragraph(runs=runs))
                pending.clear()

        if element.text:
            pending.append(element.text)
        for child in element:
            if isinstance(child.tag, str):
                name = local(child)
                if name in inline_handlers and name != block_image and child not in skip:
                    pending.append(child)
                else:
                    flush()
                    if child not in skip:
                        self._parse_child(child, name, walk)
            if child.tail:
                pending.append(child.tail)
        flush()
        return out

    def _parse_child(self, child: _Element, name: str, walk: _Walk) -> None:
        """Adds what the non-inline element `child` converts to, to `walk.out`.

        This applies the dispatch order that is described for the class.
        """
        if name in PARA_WRAPPERS:
            self._handle_transparent(child, walk)
        elif walk.structural and name in STRUCTURAL_KINDS:
            walk.out.append(self.reader.provisions.parse_provision(child, walk.extent))
        elif walk.structural and name in CLASS_CONTAINERS:
            walk.out.extend(self.reader.provisions.parse_class_container(child, walk.extent))
        elif walk.structural and name in GROUPS:
            walk.out.extend(self.reader.provisions.parse_group(child, walk.extent))
        else:
            self.handlers.get(name, self._handle_fallback)(child, walk)

    # ---- Handlers ---------------------------------------------------------------------------

    def _adding(self, convert: Callable[[_Element], list[Block]]) -> Handler:
        """Returns a handler that adds the blocks that `convert` makes from the element."""

        def handle(element: _Element, walk: _Walk) -> None:
            walk.out.extend(convert(element))

        return handle

    def _handle_transparent(self, element: _Element, walk: _Walk) -> None:
        """Replaces a wrapper that is not a block by the blocks of its content.

        The wrappers are `Para`, `FootnoteText` and the wrappers in `PARA_WRAPPERS` such as
        `P1para`. The `id` of the wrapper passes to its first paragraph, if that has none. When
        there is no such paragraph, the `id` is reported to drift.

        A wrapper that has any other attribute (`Align`, `xml:lang`, `NotesURI`...) is kept as a
        `Tagged` block under its own name, with its attributes, so that they are not lost. A
        provision that it holds is then a child of that block.
        """
        if any(name not in _WRAPPER_ATTRIBUTES for name in attrs(element)):
            walk.out.append(self._parse_named_block(element, Tagged, walk.structural, walk.extent))
            return
        blocks = self._parse_children(element, walk.structural, walk.extent, ())
        node_id = element.get("id")
        if node_id:
            if blocks and isinstance(blocks[0], Paragraph) and blocks[0].id is None:
                blocks[0] = blocks[0].model_copy(update={"id": node_id})
            else:
                self.drift.unknown_attribute(local(element), "id")
        walk.out.extend(blocks)

    def _handle_append_text(self, element: _Element, walk: _Walk) -> None:
        """Attaches an `AppendText` to the quotation before it.

        `AppendText` holds the text that runs on after a quotation, such as a full stop or a
        semicolon. If the previous item is not a quotation, or already has such text, the element
        is kept as a fallback block.
        """
        last = walk.out[-1] if walk.out else None
        if isinstance(last, QuotedAmendment) and not last.append_text:
            check_attributes(element, {"id"} | COMMON_ATTRIBUTES, self.drift)
            walk.out[-1] = last.model_copy(
                update={
                    "append_text": self.reader.inline.parse_inline(element),
                    "attrs": {**last.attrs, **part_attrs(element)},
                }
            )
        else:
            walk.out.append(self._parse_fallback_block(element, walk.parent))

    def _handle_table(self, element: _Element, walk: _Walk) -> None:
        """Adds a `table` as a `Table` block."""
        walk.out.append(self._parse_table(element))

    def _handle_tagged(self, element: _Element, walk: _Walk) -> None:
        """Adds an element of `TAGGED_BLOCKS` as a `Tagged` block.

        When provisions are wanted, the provisions inside it are converted too, as for
        `IntroductoryText`, which holds `P` elements.
        """
        walk.out.append(self._parse_named_block(element, Tagged, walk.structural, walk.extent))

    def _handle_fallback(self, element: _Element, walk: _Walk) -> None:
        """Adds an element that has no handler as a `FallbackBlock`."""
        walk.out.append(self._parse_fallback_block(element, walk.parent))

    # ---- Block converters -------------------------------------------------------------------

    def _parse_text_block(self, element: _Element) -> list[Block]:
        """Converts a `Text` into one paragraph that keeps its `id`, `Align` and `Hanging`.

        A `Text` with no content and no `id` gives no paragraph.
        """
        node = build_node(
            Paragraph,
            element,
            self.drift,
            {"id": "id", "Align": "align", "Hanging": "hanging"},
            runs=self.reader.inline.parse_inline(element),
        )
        return [node] if node.runs or node.id else []

    def _parse_list(self, element: _Element) -> list[Block]:
        """Converts an `OrderedList` or `UnorderedList` into a `ListBlock`."""
        name = local(element)
        mapping = {
            "id": "id",
            "Type": "list_type",
            "Decoration": "decoration",
            "Class": "css_class",
        }
        return [
            build_node(
                ListBlock,
                element,
                self.drift,
                mapping,
                read=("Start",),
                ordered=name == "OrderedList",
                start=parse_value(int, element.get("Start"), name, "Start", self.drift),
                items=[self._parse_list_item(child, name) for child in children(element)],
            )
        ]

    def _parse_list_item(self, element: _Element, parent: str) -> ListItem:
        """Converts a `ListItem`. Any other child of a list becomes a fallback block in an item.

        The content is converted by `_parse_children` with provisions wanted, as for a table
        cell, so an item may hold child provisions. They inherit no extent.
        """
        if local(element) != "ListItem":
            return ListItem(blocks=[self._parse_fallback_block(element, parent)])
        mapping = {"id": "id", "NumberOverride": "number_override"}
        return build_node(
            ListItem,
            element,
            self.drift,
            mapping,
            blocks=self._parse_children(element, True, None, ()),
        )

    def _parse_tabular(self, element: _Element) -> list[Block]:
        """Converts a `Tabular` into its number, title, text and tables, in document order.

        Its `Number`, `Title`, `Subtitle` and `TableText` become `Tagged` blocks. Each `table`
        becomes a `Table` that takes the landscape flag and the restrictions (extent, dates and
        status) of the `Tabular`, and its `id` and `IdURI`. Any other child is kept as a fallback
        block.
        """
        check_attributes(element, _TABULAR_ATTRIBUTES | _TABULAR_KEPT | _TABULAR_UNKEPT, self.drift)
        orientation = element.get("Orientation", "portrait")
        if orientation not in ("portrait", "landscape"):
            self.drift.bad_value("Tabular", "Orientation", orientation)
        restrictions = {
            **self._read_restrictions(element),
            "tabular_id": element.get("id"),
            "tabular_uri": normalise_uri(uri) if (uri := element.get("IdURI")) else None,
            "tabular_attrs": {k: v for k, v in attrs(element).items() if k in _TABULAR_KEPT},
        }
        blocks: list[Block] = []
        for child in children(element):
            name = local(child)
            if name == "table":
                table = self._parse_table(child, orientation == "landscape")
                blocks.append(table.model_copy(update=restrictions))
            elif name == "TableText":
                blocks.append(self._parse_named_block(child, Tagged, True))
            elif name in ("Number", "Title", "Subtitle", "Subtable"):
                blocks.append(self._parse_named_block(child, Tagged))
            else:
                blocks.append(self._parse_fallback_block(child, "Tabular"))
        return blocks

    def _read_restrictions(self, element: _Element) -> dict[str, Any]:
        """Reads the extent, dates and status that an element states about where it applies.

        An extent with no recognised region is read as absent, and an unknown status value is
        reported to drift and left out.

        Returns:
            The fields of `Table` that hold them, by name.
        """
        name = local(element)
        extents = {}
        for field, attribute in (
            ("extent", "RestrictExtent"),
            ("territorial_application", "TerritorialApplication"),
        ):
            extent = parse_extent(element.get(attribute), name, attribute, self.drift)
            extents[field] = extent if extent is not None and extent.regions else None
        status = set()
        for token in (element.get("Status") or "").split():
            try:
                status.add(Status(token).value)
            except ValueError:
                self.drift.bad_value(name, "Status", token)
        return {
            **extents,
            "start": parse_date(
                element.get("RestrictStartDate"), name, "RestrictStartDate", self.drift
            ),
            "end": parse_date(element.get("RestrictEndDate"), name, "RestrictEndDate", self.drift),
            "status": frozenset(status),
        }

    def _parse_figure(self, element: _Element) -> list[Block]:
        """Converts a `Figure` into a `Figure` that holds its number, title, text and images."""
        mapping = {"id": "id", "Orientation": "orientation", "ImageLayout": "layout"}
        blocks = self._parse_children(element, False, None, ())
        return [build_node(Figure, element, self.drift, mapping, blocks=blocks)]

    def _parse_figure_image(self, element: _Element) -> list[Block]:
        """Converts an `Image` that is a child of a `Figure` into an `Image` block."""
        return [self.reader.inline.parse_image(element)]

    def _handle_form(self, element: _Element, walk: _Walk) -> None:
        """Adds a `Form` that holds the blocks of the element, and its provisions when wanted."""
        mapping = {"id": "id", "Orientation": "orientation"}
        content = self._parse_children(element, walk.structural, walk.extent, ())
        walk.out.append(build_node(Form, element, self.drift, mapping, content=content))

    def _parse_included_document(self, element: _Element) -> list[Block]:
        """Converts an `IncludedDocument` into an `IncludedDocument`, and records its resource.

        A missing `ResourceRef` is reported to drift.
        """
        node = build_node(
            IncludedDocument,
            element,
            self.drift,
            {"id": "id"},
            read=("ResourceRef",),
            resource=self.reader.inline.resource_ref(element),
            runs=self.reader.inline.parse_inline(element),
        )
        return [node]

    def _parse_formula(self, element: _Element) -> list[Block]:
        """Converts a `Formula` into a `Formula`.

        The `equationNumber` and the `Where` legend are read on their own. The other children
        (`Math` runs, and the amendment elements that may wrap them) are converted as one flow of
        runs, in `Formula.runs`.
        """
        inline = self.reader.inline
        equation: list[Inline] = []
        where: list[Block] = []
        parts: dict[str, str] = {}
        items: list[str | _Element] = [element.text] if element.text else []
        for child in element:
            if isinstance(child.tag, str):
                name = local(child)
                if name in ("equationNumber", "Where"):
                    known = {"Align", "id"} | COMMON_ATTRIBUTES if name == "Where" else ()
                    check_attributes(child, known, self.drift)
                    parts |= part_attrs(child)
                    if name == "equationNumber":
                        equation += inline.parse_inline(child)
                    else:
                        where += self._parse_children(child, False, None, ())
                else:
                    items.append(child)
            if child.tail:
                items.append(child.tail)
        formula = build_node(
            Formula,
            element,
            self.drift,
            {"ID": "id"},
            read=("AltVersionRefs",),
            keep_rest=True,
            alt_version_refs=(element.get("AltVersionRefs") or "").split(),
            equation_number=equation,
            runs=inline.parse_items(items, "Formula"),
            where=where,
        )
        return [formula.model_copy(update={"attrs": {**formula.attrs, **parts}})]

    def _parse_key_list(self, element: _Element) -> list[Block]:
        """Converts a `KeyList` into a `KeyList`."""
        mapping = {"id": "id", "Separator": "separator"}
        items = [self._parse_key_list_item(child) for child in children(element)]
        return [build_node(KeyList, element, self.drift, mapping, keep_rest=True, items=items)]

    def _parse_key_list_item(self, element: _Element) -> KeyListItem:
        """Converts a `KeyListItem` into its key and its definition.

        The first `Key` is the key and the first `ListItem` the definition. Any other child, or a
        child of the list that is not a `KeyListItem`, is kept as a fallback block in the
        definition.
        """
        if local(element) != "KeyListItem":
            fallback = self._parse_fallback_block(element, "KeyList")
            return KeyListItem(key=[], definition=ListItem(blocks=[fallback]))
        key = element.find("{*}Key")
        item = element.find("{*}ListItem")
        definition = (
            ListItem(blocks=[]) if item is None else self._parse_list_item(item, "KeyListItem")
        )
        extra = [
            self._parse_fallback_block(child, "KeyListItem")
            for child in children(element)
            if child is not key and child is not item
        ]
        if key is not None:
            check_attributes(key, {"Align", "id"} | COMMON_ATTRIBUTES, self.drift)
        node = build_node(
            KeyListItem,
            element,
            self.drift,
            {"id": "id"},
            key=[] if key is None else self.reader.inline.parse_inline(key),
            definition=definition.model_copy(update={"blocks": [*definition.blocks, *extra]}),
        )
        if key is None:
            return node
        return node.model_copy(update={"attrs": {**node.attrs, **part_attrs(key)}})

    def _parse_quoted(self, element: _Element) -> list[Block]:
        """Converts a `BlockAmendment` or `BlockExtract` into a `QuotedAmendment`.

        Its text and provisions are kept together in document order. The provisions are converted
        by `ProvisionParser.parse_provision` with no parent extent, because the quotation is not
        part of this document's own structure.

        The element name is kept in `tag`. A `BlockAmendment` names the enactment that it amends
        with `TargetClass` and `TargetSubClass`. A `BlockExtract` names the enactment that it
        quotes with `SourceClass` and `SourceSubClass`. The two pairs are kept apart.
        `NumberFormat` is a typesetting hint and is not kept.
        """
        mapping = {
            "Format": "format",
            "TargetClass": "target_class",
            "TargetSubClass": "target_subclass",
            "SourceClass": "source_class",
            "SourceSubClass": "source_subclass",
            "Context": "context",
            "PartialRefs": "partial_refs",
        }
        return [
            build_node(
                QuotedAmendment,
                element,
                self.drift,
                mapping,
                read=("NumberFormat",),
                tag=local(element),
                content=self._parse_children(element, True, None, ()),
            )
        ]

    def _parse_named_block(
        self,
        element: _Element,
        cls: type[_Named],
        structural: bool = False,
        extent: Extent | None = None,
    ) -> _Named:
        """Converts an element into a `Tagged` or `FallbackBlock`, keeping its name and attributes.

        The content becomes runs when the element holds only text and inline markup, and the
        blocks of its content otherwise. The blocks include child provisions when `structural` is
        true, which only a `Tagged` can hold. Those inherit `extent`.
        """
        inline_handlers = self.reader.inline.handlers
        if all(local(c) in inline_handlers for c in children(element)):
            return cls(
                tag=local(element),
                attrs=attrs(element),
                runs=self.reader.inline.parse_inline(element),
            )
        return cls(
            tag=local(element),
            attrs=attrs(element),
            blocks=self._parse_children(element, structural, extent, ()),
        )

    def _parse_fallback_block(self, element: _Element, parent: str) -> FallbackBlock:
        """Keeps an element that the model does not interpret, and reports it to drift."""
        self.drift.unknown_element(local(element), parent)
        return self._parse_named_block(element, FallbackBlock)

    def _parse_table(self, element: _Element, landscape: bool = False) -> Table:
        """Converts an XHTML `table` element into a `Table`.

        The children are read by name: `caption`, `colgroup` and `col`, `thead`, `tbody` and
        `tfoot`. A child that is not allowed where it is, or that repeats an element that may
        occur once, is kept as a fallback block in a cell of its own in the last body group, and
        reported to drift.

        Args:
            element: The `table` element.
            landscape: Whether the `Tabular` that holds the table is in landscape orientation.

        Returns:
            The table.
        """
        caption = header = footer = None
        columns: list[Column] = []
        body: list[RowGroup] = []
        misplaced: list[Row] = []
        for child in children(element):
            name = local(child)
            if name == "caption" and caption is None:
                caption = self._parse_named_block(child, Tagged)
            elif name in ("colgroup", "col"):
                columns.append(self._parse_column(child))
            elif name == "thead" and header is None:
                header = self._parse_row_group(child)
            elif name == "tfoot" and footer is None:
                footer = self._parse_row_group(child)
            elif name == "tbody":
                body.append(self._parse_row_group(child))
            else:
                misplaced.append(Row(cells=[self._misplaced(child, "table")]))
        if misplaced:
            body.append(RowGroup(rows=misplaced))
        return self._build_part(
            Table,
            element,
            _TABLE_ATTRIBUTES,
            read=("cols", "summary"),
            cols=self._positive(element, "cols"),
            summary=element.get("summary"),
            caption=caption,
            columns=columns,
            header=header,
            body=body,
            footer=footer,
            landscape=landscape,
        )

    def _parse_column(self, element: _Element) -> Column:
        """Converts a `col` or `colgroup` into a `Column`.

        A `col` has no children and a `colgroup` has only `col` children. Any other child is
        reported to drift and left out.
        """
        group = local(element) == "colgroup"
        check_children(element, ("col",) if group else (), self.drift)
        return self._build_part(
            Column,
            element,
            _COLUMN_ATTRIBUTES,
            read=("span",),
            group=group,
            span=self._positive(element, "span") or 1,
            columns=[
                self._parse_column(c) for c in children(element) if group and local(c) == "col"
            ],
        )

    def _parse_row_group(self, element: _Element) -> RowGroup:
        """Converts a `thead`, `tbody` or `tfoot` into a `RowGroup` of its `tr` children."""
        rows = [
            self._parse_row(c)
            if local(c) == "tr"
            else Row(cells=[self._misplaced(c, local(element))])
            for c in children(element)
        ]
        return self._build_part(RowGroup, element, _ROW_GROUP_ATTRIBUTES, rows=rows)

    def _parse_row(self, element: _Element) -> Row:
        """Converts a `tr` into a `Row` of its `td` and `th` children."""
        cells = [
            self._parse_cell(c) if local(c) in ("td", "th") else self._misplaced(c, "tr")
            for c in children(element)
        ]
        return self._build_part(Row, element, _ROW_ATTRIBUTES, cells=cells)

    def _parse_cell(self, element: _Element) -> Cell:
        """Converts a `td` or `th` into a `Cell`.

        The content is converted by `_parse_children` with provisions wanted, so a cell may hold
        child provisions. They inherit no extent. A footnote that the cell defines is a `Tagged`
        block. The check of `Reader.note_refs` counts the footnotes that the text defines, so its
        references are not reported as dangling.
        """
        return self._build_part(
            Cell,
            element,
            _CELL_ATTRIBUTES,
            read=("colspan", "rowspan"),
            heading=local(element) == "th",
            colspan=self._positive(element, "colspan") or 1,
            rowspan=self._positive(element, "rowspan") or 1,
            blocks=self._parse_children(element, True, None, ()),
        )

    def _misplaced(self, element: _Element, parent: str) -> Cell:
        """Keeps an element that the schema does not allow in a table as a fallback block."""
        return Cell(blocks=[self._parse_fallback_block(element, parent)])

    def _build_part(
        self, cls: type[_Part], element: _Element, known: Collection[str], **fields: Any
    ) -> _Part:
        """Builds a table part, reading its `id` and keeping its other attributes in `attrs`.

        Attributes that are not in `known` are kept too and reported to drift. So are attributes
        that share a local name once their namespaces are dropped, because `attrs` could keep
        only one of them.

        Args:
            cls: The class of the part.
            element: The table element.
            known: The local names of the attributes that the schema defines for the element.
            **fields: The other fields of the part. `read` names the attributes that are read
                into them.
        """
        if len(element.attrib) != len(attrs(element)):
            self.drift.bad_value(local(element), "attributes", " ".join(element.attrib))
        return build_node(
            cls, element, self.drift, {"id": "id"}, keep_rest=True, known=known, **fields
        )

    def _positive(self, element: _Element, attribute: str) -> int | None:
        """Reads an attribute that is a positive integer, or returns None if it is absent.

        An attribute that is not a positive integer is reported to drift and read as absent.
        """
        return parse_value(
            _positive_integer, element.get(attribute), local(element), attribute, self.drift
        )


def _positive_integer(raw: str) -> int:
    """Returns `raw` as a positive integer, raising `ValueError` for anything else."""
    if not _POSITIVE_INTEGER.fullmatch(raw.strip()) or int(raw) < 1:
        raise ValueError(raw)
    return int(raw)
