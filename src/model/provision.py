"""Provisions: the tree of parts, sections, paragraphs and schedules that makes up a document.

A `Provision` is one node of that tree. It holds its own blocks of text (`model.content`) and its
child provisions in a single list, in document order. This module also defines the enums that
classify a node (`ProvisionKind`, `Status`) and `Content`, the type of one item of that list.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Discriminator, Field, PlainSerializer, Tag

from model import content
from model.content import Block, Inline
from model.extent import Extent


class ProvisionKind(StrEnum):
    """The normalised kind of a CLML structural element.

    Several CLML elements can map to one kind, so `Provision.tag` keeps the original element
    name.
    """

    # The title page: title, number, long title, dates, subject. Unlike other provisions, a
    # prelims provision has no `number` or `title`: they stay in `content` as blocks, in source
    # order.
    PRELIMS = "prelims"
    # Enacting formula and introductory text; the recitals are `DIVISION` children.
    PREAMBLE = "preamble"
    BODY = "body"
    PART = "part"
    CHAPTER = "chapter"
    # An EU heading level with no generic equivalent (`EUTitle`, `EUSection`, `EUSubsection`),
    # and `Division`, which holds one recital of an EU preamble.
    DIVISION = "division"  # also a division of a note (`model.explanatory_notes`)
    CROSSHEADING = "crossheading"  # Pblock
    SUBHEADING = "subheading"  # PsubBlock
    GROUP = "group"  # P1group: a heading shared by one or more P1 provisions
    PROVISION = "provision"  # numbered P1..P7: section, article, regulation, rule, paragraph...
    # P: an unnumbered paragraph, which holds text and lists, and can hold numbered provisions.
    # `Provision.walk_blocks` reads the text of a provision through these nodes. The value
    # differs from the kind of the `Paragraph` block, because the two are told apart by `kind`.
    PARAGRAPH = "unnumbered_paragraph"
    SCHEDULE = "schedule"
    # The summary of the schedules that precedes them (`Abstract`), as in an Appropriation Act.
    ABSTRACT = "abstract"
    APPENDIX = "appendix"
    ATTACHMENT = "attachment"
    # A heading standing alone, such as the title above all the schedules; also the `Schedules`
    # element itself, when it has no title but carries a date, extent or status.
    HEADING = "heading"
    SIGNATURE = "signature"
    EXPLANATORY_NOTE = "explanatory_note"
    EARLIER_ORDERS = "earlier_orders"
    # A reference to a fragment of another document that is to be included at this place
    # (`Include`).
    INCLUDE = "include"
    OTHER = "other"  # fallback kind for any unmodelled structural element


class Status(StrEnum):
    """The reason a provision is not, or not yet, in force.

    The values are those of the CLML `Status` attribute.
    """

    PROSPECTIVE = "Prospective"
    REPEALED = "Repealed"
    DEAD = "Dead"
    DISCARDED = "Discarded"


class Provision(BaseModel):
    """One node of the document tree, made from a CLML structural element.

    The element can be a part, chapter, cross-heading, heading group, numbered provision,
    unnumbered paragraph (`P`), schedule and so on. The node holds the element's own content and
    its child provisions. Use `walk_blocks` to read the text that belongs to a provision whether
    or not the source wrapped it in a `P`.

    The number is held twice when it holds more than plain text: `number` is its plain text, with
    every run of whitespace folded to one space, and `number_runs` keeps all of its inline runs,
    including note references, as written. A number whose runs are only its text and note
    references has no `number_runs`, as the note references are already in `commentary_refs` and
    `footnote_refs`.

    For a provision of kind `PRELIMS`, `number` and `title` are empty by design, and so are
    `punc_before`, `punc_after`, `number_runs`, `commentary_refs` and `footnote_refs`. The number
    and title stay in `content` as blocks, in source order, because the order of the title-page
    items differs between documents. A document's own title and number are in its metadata.

    The comment on each field says where its value comes from: an attribute of the element, a
    child element, or a computation.

    These CLML attributes are not kept:

    * `Match`: added by legislation.gov.uk when it serves a page, to say whether the provision
      is in force. It describes the response and not the legislation. `status` and the dates
      already carry the underlying facts.
    * `Concurrent`: implied by `concurrent` being non-empty.
    * `AltVersionRefs`: used to find the concurrent variants, which are then held in `concurrent`.
    * `NumberOfProvisions`: a count generated on publication, which can be derived from the tree.
    * `FragmentId` and `Version`: identifiers from the Statute Law Database, which preceded
      legislation.gov.uk. They have no meaning outside it.
    * `DocumentURI`: the page form of `IdURI`, for the version served.
    * `NumberFormat`: a hint about how to typeset the number.
    * `shortId`: a shortened id for amendment-affected paragraphs. `id` and `IdURI` already
      identify the element.
    * `id` of a `Title`: a generic element identifier (`p00099`) that nothing refers to.
    """

    model_config = ConfigDict(frozen=True)

    # Computed from the element: its name, its mapping to a normalised kind, and the digit in
    # `P1`..`P7`.
    tag: str  # the CLML element name: Part, P1, P2, Schedule, ...
    kind: ProvisionKind  # curated mapping from `tag`
    level: int | None = None  # 1..7 for numbered provisions, parsed from `tag`

    # Computed for a body built from a PDF: the 1-based page of the PDF where the provision
    # starts. None for a body built from CLML.
    page: int | None = None

    # Attribute `id`, e.g. "section-19-2". Repeated across concurrent variants.
    id: str | None = None
    # Attribute `IdURI` (the stable `/id/` URI). Computed from `id` when the element has none.
    uri: str | None = None

    # Child `Pnumber` (or `Number` on containers): its text, with markup removed and whitespace
    # (the non-breaking space included) folded to single spaces. Where a retained `Repeal` that
    # names its replacement sits beside the `Addition` that replaces it, it is the text of the
    # `Repeal`, the label that still applies outside the amended extent, and `number_runs` keeps
    # both. Empty for kind `PRELIMS`, whose number stays in `content`.
    number: str | None = None
    # The inline content of the child `Pnumber` (or `Number`), all runs including note references,
    # kept so that the markup of the number (amendment markers, marks, citations, spaces other than
    # `" "`) survives. Empty when the runs are only the text of `number` and note references.
    # Empty for kind `PRELIMS`.
    number_runs: list[Inline] = Field(default_factory=list)
    # Attributes `PuncBefore` and `PuncAfter` of the child `Pnumber`. None means absent (the
    # punctuation is implied by the level); "" means suppressed; otherwise as written.
    punc_before: str | None = None
    punc_after: str | None = None
    # Child `Title` (or the first `Title` of a `TitleBlock`, whose other children stay in
    # `content`), as inline runs. A provision inside a `P1group` takes the group's `Title`.
    # Empty for kind `PRELIMS`, whose title stays in `content`.
    title: list[Inline] = Field(default_factory=list)
    # Attribute `Align` of the child `Number`: `inherit`, `left`, `centre`, `right` or `justify`.
    # None means absent.
    number_align: str | None = None
    # Attribute `Align` of the `Title` that `title` is read from, as for `number_align`. A
    # provision that takes the title of its group has none: the attribute is the group's.
    title_align: str | None = None
    # Attribute `Align` of the `TitleBlock` that holds the heading, as for `number_align`.
    title_block_align: str | None = None
    # Attribute `Layout` of a `P1group`: where the number of its first `P1` is shown in relation
    # to the heading, `below` or `side`, or `default` for the layout that the document type
    # implies, which is the same as the attribute being absent. None means absent.
    layout: str | None = None
    # Attribute `Type` of a `Division`, as written (`Preamble`, `Annotation`, `EUPart`...). The
    # schema leaves its values open. None means absent.
    division_type: str | None = None
    # Attribute `FragmentRef` of an `Include`: the identifier of the fragment to include.
    fragment_ref: str | None = None
    # Attribute `NotesURI`: the URI of the explanatory notes for the provision, normalised.
    notes_uri: str | None = None
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`) as written. The same attributes of the parts that have no node of
    # their own come under the key `<Part>.<name>`: the `Title`, `TitleBlock`, `Number` or
    # `Pnumber`.
    attrs: dict[str, str] = Field(default_factory=dict)

    # Attribute `RestrictExtent` when present; otherwise computed by inheriting the nearest
    # ancestor's. A value that names no region is kept with no regions and its text in `raw`, and
    # the children of the provision inherit from the nearest ancestor that does name a region.
    extent: Extent | None = None
    # Computed: whether `RestrictExtent` was present (and not blank) on this element.
    extent_explicit: bool = False
    # Attribute `TerritorialApplication`, else that of the group (`P1group`, `P2group`, `P3group`)
    # that holds the provision. Not inherited from other ancestors.
    territorial_application: Extent | None = None
    # Attributes `RestrictStartDate` and `RestrictEndDate`, else those of the group that holds the
    # provision. Not inherited from other ancestors.
    start: date | None = None
    end: date | None = None
    # Attributes `AltDates` (the dates at which amendments were applied) and `ValidDates` (the
    # dates at which the provision is in force). Each token is a date or the word `prospective`,
    # as written, else the group's. None means the attribute is absent and [] that it is empty.
    alt_dates: list[str] | None = None
    valid_dates: list[str] | None = None
    # Attribute `Status`, else the group's, split on whitespace; written to JSON in sorted order.
    status: Annotated[frozenset[Status], PlainSerializer(sorted, when_used="json")] = frozenset()
    # Attributes `ConfersPower` and `BlanketAmendment`, else the group's; absent means false.
    confers_power: bool = False
    blanket_amendment: bool = False

    # The remaining child elements, converted to blocks, and the child structural elements,
    # converted recursively, in document order. Text can follow child provisions (for example the
    # words that close a list of paragraphs), so the two are kept in one list. `blocks` and
    # `children` give each kind on its own.
    content: list[Content] = Field(default_factory=list)
    # Ids of the commentaries attached to the child `Pnumber` and `Title`: the `Ref` of their
    # `CommentaryRef` children, and the `CommentaryRef` of the amendment markers in them.
    commentary_refs: list[str] = Field(default_factory=list)
    # Ids of the footnotes on the provision's number: the attribute `FootnoteRef` (allowed on
    # `P1` to `P3` only) and the `FootnoteRef` children of `Pnumber`. Footnote
    # references in headings and text are inline note references.
    footnote_refs: list[str] = Field(default_factory=list)

    # Computed: the variants of this provision for other extents (this node is the main
    # variant). Found through the attribute `AltVersionRefs`, which names `Version` elements
    # elsewhere in the document; each is a full subtree with its own extent and dates, and
    # shares this node's ids.
    concurrent: list[Provision] = Field(default_factory=list)

    @property
    def blocks(self) -> list[Block]:
        """Returns the provision's own blocks, without its child provisions."""
        return [item for item in self.content if not isinstance(item, Provision)]

    @property
    def children(self) -> list[Provision]:
        """Returns the child provisions, in document order."""
        return [item for item in self.content if isinstance(item, Provision)]

    @property
    def is_repealed(self) -> bool:
        """Returns whether the provision is repealed.

        A provision is repealed in either of two cases:

        1. `status` contains `Status.REPEALED`.
        2. The source has not set the status, but the provision's own content holds nothing
           except elisions, blank text and note references, and every child provision is
           repealed. There must be at least one elision or child provision, so an empty
           provision is not repealed.

        A provision with any other status is not repealed, whatever it holds.

        Dots inside a `Repeal` marker that is not a retained repeal count as an elision, because
        the dots in a `Repeal` denote repealed text. Dots in a retained repeal do not, as that
        text still applies elsewhere.
        """
        if Status.REPEALED in self.status:
            return True
        if self.status:
            return False
        elided = False
        for block in self.blocks:
            if not isinstance(block, content.Paragraph):
                return False
            found = _elisions(block.runs)
            if found is None:
                return False
            elided = elided or found
        children = self.children
        return (elided or bool(children)) and all(c.is_repealed for c in children)

    def walk_blocks(self) -> Iterator[Block]:
        """Yields the blocks of this provision in document order, paragraph nodes included.

        A `P` element is a child provision of kind `PARAGRAPH`, so its text is not in `blocks` of
        the provision that holds it. This method reads `content` and goes down into those
        paragraph nodes, and into no other child provision, so that the result is the text that
        belongs to this provision itself, whichever way the source wrapped it. A numbered child
        provision, a heading and any other child have their own text and are not entered.

        Yields:
            Each block, with the blocks of a paragraph node in the place of that node.
        """
        for item in self.content:
            if not isinstance(item, Provision):
                yield item
            elif item.kind is ProvisionKind.PARAGRAPH:
                yield from item.walk_blocks()

    def walk(self, *, variants: bool = True) -> Iterator[Provision]:
        """Yields this node and its descendants in document order.

        Args:
            variants: Whether to include concurrent variants. When true, the variants of a node,
                each with its own subtree, follow the subtree of that node.

        Yields:
            Each provision, starting with this one.
        """
        yield self
        for child in self.children:
            yield from child.walk(variants=variants)
        if variants:
            for variant in self.concurrent:
                yield from variant.walk(variants=variants)

    def find(self, uri: str) -> Provision | None:
        """Returns the provision with the given `/id/` URI, or None if there is none.

        The search covers this node and its descendants. It does not look in concurrent
        variants, so where variants share a URI the main variant is the one returned.

        Args:
            uri: The `/id/` URI of the provision, as held in `Provision.uri`.

        Returns:
            The matching provision, or None.
        """
        return next((p for p in self.walk(variants=False) if p.uri == uri), None)


def _blank(run: Inline) -> bool:
    """Returns whether the run is text that holds only whitespace."""
    return isinstance(run, content.Text) and not run.text.strip()


def _elisions(runs: list[Inline]) -> bool | None:
    """Reports whether `runs` hold elisions and nothing else of substance.

    Note references and blank text are ignored. The children of a `Repeal` marker that is not a
    retained repeal are read in the same way, because the dots in such a marker denote repealed
    text. Any other run is substance.

    Returns:
        None if there is any substance. Otherwise whether there is at least one elision.
    """
    found = False
    for run in runs:
        if isinstance(run, content.Elision):
            found = True
        elif isinstance(run, content.Amendment) and run.change == "repeal" and not run.retain_text:
            inner = _elisions(run.children)
            if inner is None:
                return None
            found = found or inner
        elif not (isinstance(run, content.NoteRef) or _blank(run)):
            return None
    return found


_PROVISION_KINDS = frozenset(ProvisionKind)


def _content_tag(value: Any) -> str:
    """Returns the `Content` member that a value belongs to: "provision" or "block".

    The two are told apart by `kind`. A provision's `kind` is a `ProvisionKind` and no block's
    `kind` is. The value may be a model or the dict that it is loaded from.
    """
    kind = value.get("kind") if isinstance(value, dict) else value.kind
    return "provision" if kind in _PROVISION_KINDS else "block"


Content = Annotated[
    Annotated[Block, Tag("block")] | Annotated[Provision, Tag("provision")],
    Discriminator(_content_tag),
]
"""One item of a provision's content: a block of text, or a child provision."""


# Resolve the forward references between the content blocks and the provision tree. `Provision`
# holds blocks, and blocks that can hold a quoted amendment or a table cell hold `Content`, which
# includes `Provision`.
Provision.model_rebuild()
for _model in (
    content.Cell,
    content.Row,
    content.RowGroup,
    content.Table,
    content.ListItem,
    content.ListBlock,
    content.Tagged,
    content.FallbackBlock,
    content.QuotedAmendment,
    content.Form,
):
    _model.model_rebuild(_types_namespace={"Content": Content})
