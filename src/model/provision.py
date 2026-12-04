"""Provisions: the tree of parts, sections, paragraphs and schedules that makes up a document."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from model import content
from model.content import Block, Inline
from model.extent import Extent


class ProvisionKind(StrEnum):
    """A normalised kind for a CLML structural element."""

    PRELIMS = "prelims"  # title page, preamble, enacting formula
    BODY = "body"
    PART = "part"
    CHAPTER = "chapter"
    CROSSHEADING = "crossheading"  # Pblock
    SUBHEADING = "subheading"  # PsubBlock
    GROUP = "group"  # P1group: a heading shared by one or more P1 provisions
    PROVISION = "provision"  # numbered P1..P7: section, article, regulation, rule, paragraph...
    SCHEDULE = "schedule"
    APPENDIX = "appendix"
    ATTACHMENT = "attachment"
    SIGNATURE = "signature"
    EXPLANATORY_NOTE = "explanatory_note"
    EARLIER_ORDERS = "earlier_orders"
    OTHER = "other"  # fallback kind for any unmodelled structural element


class Status(StrEnum):
    """Why a provision is not (or not yet) in force; mirrors CLML `Status`."""

    PROSPECTIVE = "Prospective"
    REPEALED = "Repealed"
    DEAD = "Dead"
    DISCARDED = "Discarded"


class Provision(BaseModel):
    """One node of the document tree: a structural element of CLML (a part, chapter, cross-heading,
    heading group, numbered provision, schedule, ...) with its own content and its children.

    Each field notes where it comes from: an attribute of the element, a child element, or a
    computation. CLML attributes that are not kept:

    * `Match`: added by legislation.gov.uk when it serves a page, to say whether the provision
      is in force. It describes the response, not the legislation, and `status` and the dates
      already carry the underlying facts.
    * `Concurrent`: implied by `concurrent` being non-empty.
    * `AltVersionRefs`: used to find the concurrent variants, which are then held in `concurrent`.
    * `NumberOfProvisions`: a count generated on publication; derivable from the tree.
    * `FragmentId` and `Version`: identifiers from the Statute Law Database, which preceded
      legislation.gov.uk; they have no meaning outside it.
    * `AltDates` and `ValidDates`: used inside legislation.gov.uk to draw its timeline, and not
      present in its published output.
    """

    model_config = ConfigDict(frozen=True)

    # Computed from the element: its name, its mapping to a normalised kind, and the digit in
    # `P1`..`P7`.
    tag: str  # the CLML element name: Part, P1, P2, Schedule, ...
    kind: ProvisionKind  # curated mapping from `tag`
    level: int | None = None  # 1..7 for numbered provisions, parsed from `tag`

    # Attribute `id`, e.g. "section-19-2". Repeated across concurrent variants.
    id: str | None = None
    # Attribute `IdURI` (the stable `/id/` URI). Computed from `id` when the element has none.
    uri: str | None = None

    # Child `Pnumber` (or `Number` on containers): its text, with amendment wrappers removed.
    number: str | None = None
    # Attributes `PuncBefore` and `PuncAfter` of the child `Pnumber`. None means absent (the
    # punctuation is implied by the level); "" means suppressed; otherwise as written.
    punc_before: str | None = None
    punc_after: str | None = None
    # Child `Title`, as inline runs. A provision inside a `P1group` takes the group's `Title`.
    title: list[Inline] = Field(default_factory=list)

    # Attribute `RestrictExtent` when present; otherwise computed by inheriting the parent's.
    extent: Extent | None = None
    # Computed: whether `RestrictExtent` was present on this element.
    extent_explicit: bool = False
    # Attribute `TerritorialApplication`.
    territorial_application: Extent | None = None
    # Attributes `RestrictStartDate` and `RestrictEndDate`, as written (not inherited).
    start: date | None = None
    end: date | None = None
    # Attribute `Status`, split on whitespace.
    status: frozenset[Status] = frozenset()
    # Attributes `ConfersPower` and `BlanketAmendment`; absent means false.
    confers_power: bool = False
    blanket_amendment: bool = False

    # The remaining child elements other than child provisions, converted to blocks.
    content: list[Block] = Field(default_factory=list)
    # The child structural elements, converted recursively.
    children: list[Provision] = Field(default_factory=list)
    # Attribute `Ref` of the `CommentaryRef` children of the child `Pnumber` and `Title`.
    commentary_refs: list[str] = Field(default_factory=list)
    # Attribute `FootnoteRef` (ids of footnotes on the provision's number); rare, and allowed
    # on `P1` and `P2` only. Footnote references in headings and text are inline note references.
    footnote_refs: list[str] = Field(default_factory=list)

    # Computed: the variants of this provision for other extents (this node is the main
    # variant). Found through the attribute `AltVersionRefs`, which names `Version` elements
    # elsewhere in the document; each is a full subtree with its own extent and dates, and
    # shares this node's ids.
    concurrent: list[Provision] = Field(default_factory=list)

    @property
    def is_repealed(self) -> bool:
        """Whether the provision is repealed: `status` contains `Status.REPEALED`, or, since
        the source does not always set the status, its content is only an elision."""
        raise NotImplementedError

    def walk(self, *, variants: bool = True) -> Iterator[Provision]:
        """This node and its descendants in document order; concurrent variants follow the
        node they vary when `variants` is true."""
        raise NotImplementedError

    def find(self, uri: str) -> Provision | None:
        """The descendant (or this node) with the given `/id/` URI, if any."""
        raise NotImplementedError


# Resolve the forward references between the content blocks and the provision tree.
Provision.model_rebuild()
for _model in (
    content.Marked,
    content.Citation,
    content.Link,
    content.Amendment,
    content.FallbackInline,
    content.Paragraph,
    content.ListItem,
    content.ListBlock,
    content.FallbackBlock,
    content.QuotedAmendment,
):
    _model.model_rebuild(_types_namespace={"Provision": Provision})
