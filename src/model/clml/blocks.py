"""Conversion of CLML block content into blocks.

`BlockParser` converts paragraphs, lists, tables, quotations of other enactments and the named
blocks of the front matter into the blocks of `model.content`. It also converts the content of a
structural element into blocks and child provisions in document order. Text is delegated to
`InlineParser`, and structural children to `ProvisionParser`.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypeVar

from lxml import etree
from lxml.etree import _Element

from model.clml.provisions import CLASS_CONTAINERS, PARA_WRAPPERS, STRUCTURAL_KINDS
from model.clml.xml import attrs, build_node, check_attributes, children, local, parse_value
from model.content import (
    Block,
    FallbackBlock,
    ListBlock,
    ListItem,
    Paragraph,
    QuotedAmendment,
    Table,
    Tagged,
)
from model.extent import Extent
from model.provision import Content

if TYPE_CHECKING:
    from model.clml.parser import Parser

_Named = TypeVar("_Named", Tagged, FallbackBlock)


@dataclass(frozen=True)
class _Walk:
    """The state of one pass over the children of an element, passed to each handler."""

    parent: str  # the name of the element being read
    structural: bool  # whether child provisions are converted
    extent: Extent | None  # the extent that child provisions inherit
    out: list[Any]  # blocks, and provisions when `structural`, in document order


# A handler converts one child element and adds the result to `walk.out`.
Handler = Callable[[_Element, _Walk], None]

# Named elements of the front matter, signatures and notes that are kept as `Tagged` blocks:
# the headings and dates of the prelims, the text of the preamble, signatories and their details,
# explanatory notes, and the labels of schedules. `Title`, `Number` and `TitleBlock` are here for
# headings that the enclosing provision did not read as its own: the `Number` and `Title` of
# the prelims, and a second heading.
TAGGED_BLOCKS = frozenset(
    {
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
    }
)

# The attributes that a wrapper element such as `P` may have. `IdURI`, `DocumentURI` and `shortId`
# identify the wrapper as `id` does, so they are accepted but not kept.
_WRAPPER_ATTRIBUTES = frozenset({"id", "IdURI", "DocumentURI", "shortId"})


class BlockParser:
    """Converts block content, and the content of structural elements.

    Inline elements and loose text are not blocks. They are gathered into a `Paragraph` by
    `InlineParser`. Every other element is dispatched by name, in this order:

    1. A wrapper in `PARA_WRAPPERS` (such as `P2para`) is replaced by its content.
    2. When provisions are wanted, a structural element is converted by
       `ProvisionParser.parse_provision`, and a class container by
       `ProvisionParser.parse_class_container`.
    3. Any other name is looked up in `handlers`.
    4. A name that is in none of these is kept as a `FallbackBlock` and reported to drift.

    The table in `handlers` has these entries:

    * `Text` becomes a `Paragraph`.
    * `OrderedList` and `UnorderedList` become a `ListBlock`.
    * `Tabular` becomes the `Table` blocks it holds, with its titles as paragraphs.
    * `table` becomes a `Table`.
    * `Para`, `P` and `FootnoteText` are not blocks: their content takes their place.
    * `BlockAmendment` and `BlockExtract` become a `QuotedAmendment`.
    * `AppendText` is attached to the quotation before it.
    * The names in `TAGGED_BLOCKS` become `Tagged` blocks.

    Attributes:
        parser: The parser that owns this converter.
        drift: The record to which unfamiliar content is reported.
        handlers: The handler for each element name in the table above. It is built when the
            converter is created.
    """

    def __init__(self, parser: Parser) -> None:
        self.parser = parser
        self.drift = parser.drift
        self.handlers: dict[str, Handler] = {
            "Text": self._adding(self._parse_text_block),
            "OrderedList": self._adding(self._parse_list),
            "UnorderedList": self._adding(self._parse_list),
            "Tabular": self._adding(self._parse_tabular),
            "table": self._handle_table,
            **dict.fromkeys(("Para", "P", "FootnoteText"), self._handle_transparent),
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
        `ProvisionParser.parse_provision`. Both are returned in one list in document order. A
        `P` or a wrapper such as `P2para` is not a provision: its content takes its place.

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
        inline = self.parser.inline
        inline_handlers = inline.handlers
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
                if name in inline_handlers and child not in skip:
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
            walk.out.append(self.parser.provisions.parse_provision(child, walk.extent))
        elif walk.structural and name in CLASS_CONTAINERS:
            walk.out.extend(self.parser.provisions.parse_class_container(child, walk.extent))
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

        The wrappers are `Para`, `P`, `FootnoteText` and the wrappers in `PARA_WRAPPERS` such as
        `P1para`. The `id` of the wrapper passes to its first paragraph, if that has none. When
        there is no such paragraph, the `id` is reported to drift.
        """
        check_attributes(element, _WRAPPER_ATTRIBUTES, self.drift)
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
            check_attributes(element, (), self.drift)
            walk.out[-1] = last.model_copy(
                update={"append_text": self.parser.inline.parse_inline(element)}
            )
        else:
            walk.out.append(self._parse_fallback_block(element, walk.parent))

    def _handle_table(self, element: _Element, walk: _Walk) -> None:
        """Adds a `table` as a `Table` block."""
        walk.out.append(_parse_table(element))

    def _handle_tagged(self, element: _Element, walk: _Walk) -> None:
        """Adds an element of `TAGGED_BLOCKS` as a `Tagged` block."""
        walk.out.append(self._parse_named_block(element, Tagged))

    def _handle_fallback(self, element: _Element, walk: _Walk) -> None:
        """Adds an element that has no handler as a `FallbackBlock`."""
        walk.out.append(self._parse_fallback_block(element, walk.parent))

    # ---- Block converters -------------------------------------------------------------------

    def _parse_text_block(self, element: _Element) -> list[Block]:
        """Converts a `Text` into one paragraph that keeps its `id`.

        A `Text` with no content and no `id` gives no paragraph.
        """
        node = build_node(
            Paragraph,
            element,
            self.drift,
            {"id": "id"},
            runs=self.parser.inline.parse_inline(element),
        )
        return [node] if node.runs or node.id else []

    def _parse_list(self, element: _Element) -> list[Block]:
        """Converts an `OrderedList` or `UnorderedList` into a `ListBlock`."""
        name = local(element)
        mapping = {"Type": "list_type", "Decoration": "decoration", "Class": "css_class"}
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
        """Converts a `ListItem`. Any other child of a list becomes a fallback block in an item."""
        if local(element) != "ListItem":
            return ListItem(blocks=[self._parse_fallback_block(element, parent)])
        mapping = {"id": "id", "NumberOverride": "number_override"}
        return build_node(
            ListItem,
            element,
            self.drift,
            mapping,
            blocks=self._parse_children(element, False, None, ()),
        )

    def _parse_tabular(self, element: _Element) -> list[Block]:
        """Converts a `Tabular` into paragraphs and tables, in document order.

        Its `Title`, `Number` and `Subtitle` become paragraphs. Each `table` becomes a `Table`
        that takes its landscape flag from the `Orientation` of the `Tabular`. Any other child is
        kept as a fallback block.
        """
        check_attributes(element, ("Orientation",), self.drift)
        orientation = element.get("Orientation", "portrait")
        if orientation not in ("portrait", "landscape"):
            self.drift.bad_value("Tabular", "Orientation", orientation)
        blocks: list[Block] = []
        for child in children(element):
            name = local(child)
            if name == "table":
                blocks.append(_parse_table(child, orientation == "landscape"))
            elif name in ("Title", "Number", "Subtitle"):
                check_attributes(child, (), self.drift)
                if runs := self.parser.inline.parse_inline(child):
                    blocks.append(Paragraph(runs=runs))
            else:
                blocks.append(self._parse_fallback_block(child, "Tabular"))
        return blocks

    def _parse_quoted(self, element: _Element) -> list[Block]:
        """Converts a `BlockAmendment` or `BlockExtract` into a `QuotedAmendment`.

        Its text and provisions are kept together in document order. The provisions are converted
        by `ProvisionParser.parse_provision` with no parent extent, because the quotation is not
        part of this document's own structure.

        A `BlockExtract` names the enactment it quotes with `SourceClass` and `SourceSubClass`,
        which are read as the target class and subclass. `NumberFormat` is a typesetting hint and
        is not kept.
        """
        mapping = {
            "Format": "format",
            "TargetClass": "target_class",
            "SourceClass": "target_class",
            "TargetSubClass": "target_subclass",
            "SourceSubClass": "target_subclass",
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
                content=self._parse_children(element, True, None, ()),
            )
        ]

    def _parse_named_block(self, element: _Element, cls: type[_Named]) -> _Named:
        """Converts an element into a `Tagged` or `FallbackBlock`, keeping its name and attributes.

        The content becomes runs when the element holds only text and inline markup, and the
        blocks of its content otherwise.
        """
        inline_handlers = self.parser.inline.handlers
        if all(local(c) in inline_handlers for c in children(element)):
            return cls(
                tag=local(element),
                attrs=attrs(element),
                runs=self.parser.inline.parse_inline(element),
            )
        return cls(
            tag=local(element),
            attrs=attrs(element),
            blocks=self._parse_children(element, False, None, ()),
        )

    def _parse_fallback_block(self, element: _Element, parent: str) -> FallbackBlock:
        """Keeps an element that the model does not interpret, and reports it to drift."""
        self.drift.unknown_element(local(element), parent)
        return self._parse_named_block(element, FallbackBlock)


def _parse_table(element: _Element, landscape: bool = False) -> Table:
    """Converts an XHTML `table` element into a `Table`.

    The table is serialised as XHTML with the namespaces removed from its elements and
    attributes. A cell attribute such as `fo:border-top-style` keeps only its local name. Inline
    markup in the cells is kept as written.

    Args:
        element: The `table` element. It is not changed.
        landscape: Whether the `Tabular` that holds the table is in landscape orientation.

    Returns:
        The table.
    """
    table = copy.deepcopy(element)
    table.tail = None
    for node in table.iter():
        if not isinstance(node.tag, str):
            continue
        node.tag = local(node)
        for key in [k for k in node.attrib if "}" in k]:
            node.attrib[key.rpartition("}")[2]] = node.attrib.pop(key)
    etree.cleanup_namespaces(table)
    return Table(xhtml=etree.tostring(table, encoding="unicode"), landscape=landscape)
