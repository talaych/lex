"""Request and response models of the API."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    WithJsonSchema,
    field_validator,
)

from index.reader import POOL
from model.explanatory_notes.explanatory_note import ExplanatoryNoteForm, ExplanatoryNoteKind
from model.extent import Region
from model.effects import Effect
from model.legislation.enabling import made_under_value
from model.legislation.legislation import (
    CitingItem,
    CommentaryType,
    LegislationMetadata,
    SourceKind,
)
from model.provision import Status
from model.registry import REGISTRY, Category, Legislature

Fusion = Literal["dbsf", "rrf"]
Mode = Literal["hybrid", "sparse"]

# The values that a filter accepts, as the index stores them. A value that is not one of these is
# refused, so a misspelt filter is an error and not an empty result.
TypeCode = Literal[*REGISTRY]
LegislatureName = Literal[*(m.value for m in Legislature)]
CategoryName = Literal[*(m.value for m in Category)]
SourceName = Literal[*(m.value for m in SourceKind)]
RegionCode = Literal[*(m.value for m in Region)]
StatusName = Literal[*(m.value for m in Status)]
CommentaryCode = Literal[*(m.value for m in CommentaryType)]
PartName = Literal["body", "preamble", "schedule", "appendix", "other"]
NoteKind = Literal[*(m.value for m in ExplanatoryNoteKind)]
NoteForm = Literal[*(m.value for m in ExplanatoryNoteForm)]

# What a provision's `status`, `start`, `end` and `in_force` mean, said once for every response
# that has them.
_STATUS = (
    "What the source states: `Prospective` (not yet in force, or since omitted), `Repealed`,"
    " `Dead`, `Discarded`. Empty means none stated, not that it is in force: a repealed provision"
    " often has none and only an `end` or the dots of its repeal. See `in_force`."
)
_START = (
    "The date the current text took effect, set by an amendment or a commencement: not the date"
    " the provision first came into force (for a repealed provision, the repeal date). Null if"
    " unchanged since enactment, and for PDF copies."
)
_END = (
    "The date from which the text no longer has effect. Null if none is given, which does not"
    " show that the provision is in force."
)
_IN_FORCE = (
    "Whether in force today. False if it has a status, has ended or has not started{dots}."
    " Otherwise true for a revised CLML item, and null (not known: not the same as in force)"
    " for an item as made or from a PDF, whose later changes are not applied. Partial"
    " commencement is in the `I` notes, not here."
)
_DOTS = ", or its text is only the dots of a repeal"
# The shape of `cited_by` that a client needs: the commentaries are left as objects, as their markup
# tree is as large as a document's.
_CITED_BY = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "uri": {"type": "string"},
            "title": {"type": "string"},
            "commentaries": {"type": "array", "items": {"type": "object"}},
        },
    },
}
_FILTERS = "Conditions that must all hold. A filter put beside `query` is a 422."


class Filters(BaseModel):
    """Conditions that a search puts on documents and provisions. Every one that is set holds."""

    model_config = ConfigDict(extra="forbid")

    types: list[TypeCode] | None = Field(
        None,
        description=(
            "Type codes in lower case, such as `ukpga`, `uksi`, `asp`, `nisr`; see"
            " `/legislation/coverage`."
        ),
    )
    categories: list[CategoryName] | None = Field(
        None,
        description=(
            "`primary`, `secondary` or `euretained` (EU-derived). Searches include EU-derived and"
            " repealed items unless filtered."
        ),
    )
    legislatures: list[LegislatureName] | None = Field(
        None,
        description=(
            "The body that made the item: `uk-parliament` (also NI Orders in Council, `nisi`),"
            " `scottish-parliament`, `welsh-parliament`, `ni-assembly`, `ni-parliament`,"
            " `gb-parliament`, `old-scottish-parliament`, `irish-parliament`, `church`, `eu`."
        ),
    )
    year_from: int | None = Field(None, description="The earliest year, inclusive.")
    year_to: int | None = Field(None, description="The latest year, inclusive.")
    items: list[str] | None = Field(
        None,
        description=(
            "Exact item paths, as `/legislation/resolve` gives them (`ukpga/2018/12`;"
            " `ukpga/Geo5/22-23/4` for an Act before 1963). A URL, a provision or an alias"
            " matches nothing and is not an error."
        ),
    )
    source_kinds: list[SourceName] | None = Field(
        None,
        description=(
            'What the text was made from: `clml`, `pdf_text` or `pdf_vision`. `["clml"]` leaves'
            " out PDF copies, which have no extent, dates or status."
        ),
    )


class InForce(BaseModel):
    """The filters on whether a provision is in force."""

    in_force: bool | None = Field(
        None,
        description=(
            "`true` keeps provisions not known to be out of force on `in_force_on` (today if"
            " absent): no status, no `end` on or before it, no `start` after it. A provision with"
            " no dates passes, as does every provision of an item as made or from a PDF (its"
            ' `in_force` is null): add `source_kinds: ["clml"]` to leave PDF copies out. `false`'
            " keeps those known to be out of force. Only the latest text is held, so for a past"
            " date this asks whether the current text was in force then: a provision amended"
            " since is not found. Item records have no dates and always pass."
        ),
    )
    in_force_on: dt.date | None = Field(
        None, description="The date for `in_force`. On its own it means `in_force: true`."
    )


class ItemFilters(Filters):
    """The filters of a search of the items' own records and provisions."""

    made_under: list[str] | None = Field(
        None,
        description=(
            "Instruments made under any of these powers, read from their enacting text: an item"
            " (`ukpga/2017/30`, or an instrument such as `uksi/2016/765`) matches those made under"
            " any provision of it; a section, article, regulation, rule or schedule"
            " (`ukpga/2017/30/section/108`, or its address) matches those that name it. Covers"
            " about 90% of instruments: it misses an instrument revoked in whole, most NI Orders in"
            " Council, a power named only in a recital, and a parent that is not held."
        ),
    )

    @field_validator("made_under")
    @classmethod
    def _made_under(cls, values: list[str] | None) -> list[str] | None:
        return [made_under_value(value) for value in values] if values else values


class ProvisionFilters(ItemFilters, InForce):
    """The filters of a provision search: those of a document, and those of a provision."""

    extent: list[RegionCode] | None = Field(
        None,
        description=(
            "Provisions that extend to any of `E`, `W`, `S`, `N.I.`, and also those with unknown"
            " extent (`null` in a result; every provision of a PDF copy) whose item's legislature"
            " can legislate for that region: the UK, GB and EU legislatures for any, and for `E`"
            " the Church, for `W` the Senedd, for `S` the old and present Scottish Parliaments,"
            " for `N.I.` the Irish and NI Parliaments and the Assembly. So unknown extent is a"
            " guess from the legislature. E and W are one jurisdiction."
        ),
    )
    exclude_status: list[StatusName] | None = Field(
        None,
        description=(
            "Leaves out provisions whose `status` has any of `Prospective`, `Repealed`, `Dead`,"
            " `Discarded`. It tests that and nothing else, and the source often states none for"
            " a repealed provision: use `in_force` to leave those out too."
        ),
    )
    confers_power: bool | None = Field(
        None, description="Provisions that, or whose sub-provisions, confer a power."
    )
    commentary_types: list[CommentaryCode] | None = Field(
        None,
        description=(
            "Provisions with a note of any of these types: `F` textual amendment, `C`"
            " modification, `I` commencement, `M` marginal citation (not an amendment), `E`"
            " extent, `P` subordinate legislation made, `X` editorial."
        ),
    )
    parts: list[PartName] | None = Field(
        None, description="Where in the document: `body`, `schedule`, `preamble`, `appendix`."
    )
    ancestor: str | None = Field(None, description="Only provisions below this container's URI.")


class SearchBase(BaseModel):
    """What every search takes. A field that is not listed is refused, not ignored."""

    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] = Field(
        description="What to look for, in words: a question, topic or distinctive phrase."
    )
    limit: int = Field(10, ge=1, le=100, description="The results to return.")
    offset: int = Field(
        0,
        ge=0,
        description=(
            f"How many results to skip. `offset` plus `limit` may be at most {POOL} for `hybrid`"
            " (a 422 says so). A search by content ranks the items of those results, so its list"
            " can end sooner."
        ),
    )
    mode: Mode = Field(
        "hybrid",
        description=(
            "`hybrid` joins a search by meaning with one by words. `sparse` is by words only: for"
            " an exact distinctive word or phrase. Neither resolves a citation."
        ),
    )
    fusion: Fusion = Field("dbsf", description="How `hybrid` joins its two ranks.")


class ProvisionSearch(SearchBase):
    """A search for provisions."""

    filters: ProvisionFilters = Field(
        default_factory=ProvisionFilters,
        description=_FILTERS,
    )


class LegislationSearch(SearchBase):
    """A search for documents by their title, long title and subjects."""

    filters: ItemFilters = Field(default_factory=ItemFilters, description=_FILTERS)


class ContentFilters(ItemFilters, InForce):
    """The filters of a search by content: those of a document, and the currency of provisions."""


class ContentSearch(SearchBase):
    """A search for documents by what their provisions say."""

    filters: ContentFilters = Field(default_factory=ContentFilters, description=_FILTERS)
    provisions: int = Field(3, ge=0, le=10, description="The best provisions to return per item.")


class TypeCoverage(BaseModel):
    """The items of one type that the index holds."""

    type: str = Field(description="The type code, such as `ukpga` or `nisr`.")
    items: int
    years: dict[int, int] = Field(description="The number of items by year, for the years held.")


class Coverage(BaseModel):
    """What the index holds, as counts of items."""

    items: int
    types: list[TypeCoverage]
    source_kinds: dict[str, int] = Field(
        description="Items by what their text was made from: `clml`, `pdf_text` or `pdf_vision`."
    )


class Summary(BaseModel):
    """What identifies a document in a result."""

    item: str = Field(description="The path of the item, such as `ukpga/2018/12`.")
    title: str | None = None
    type: str | None = Field(None, description="The type code, such as `ukpga`.")
    year: int | None = Field(None, description="The calendar year, also for a regnal-era Act.")
    number: str | None = None
    category: str | None = Field(None, description="`primary`, `secondary` or `euretained`.")
    source: str | None = Field(
        None,
        description=(
            "What the text was made from: `clml`, or `pdf_text` or `pdf_vision` (a model's"
            " transcription) for an item with no CLML text. A PDF copy has no extent, dates,"
            " status or notes and may have transcription errors: verify material facts in"
            " `GET /legislation/original` at the provision's `page`."
        ),
    )
    in_force: bool | None = Field(
        None,
        description=(
            "False if the title carries the site's mark that the item has been repealed, revoked"
            " or has expired. Null if not, which does not show that the item is in force:"
            " `GET /legislation` gives `currency`."
        ),
    )
    url: str = Field(description="The item on legislation.gov.uk.")


class ProvisionHit(BaseModel):
    """A provision found by a search."""

    document: Summary
    uri: str | None = Field(None, description="The provision's URI, which `uri=` takes.")
    url: str | None = Field(None, description="The provision on legislation.gov.uk.")
    unit: str | None = Field(None, description="What the provision is: `provision`, `schedule`...")
    number: str | None = None
    heading: str | None = None
    page: int | None = Field(None, description="In a copy made from a PDF: its page there.")
    breadcrumb: list[str] = Field(default_factory=list, description="The headings above it.")
    extent: list[str] | None = Field(
        None, description="Regions it extends to; null is unknown, not UK-wide."
    )
    status: list[str] = Field(default_factory=list, description=_STATUS)
    start: dt.date | None = Field(None, description=_START)
    end: dt.date | None = Field(None, description=_END)
    in_force: bool | None = Field(None, description=_IN_FORCE.format(dots=""))
    text: str | None = Field(
        None,
        description=(
            "Plain text without amendment notes, cut at 2,000 characters: read the whole"
            " provision with `GET /legislation/provisions`."
        ),
    )
    truncated: bool = Field(False, description="True if `text` was cut.")
    score: float | None = Field(None, description="Orders this list only; not comparable.")


class LegislationHit(BaseModel):
    """A document found by a search, with the provisions that matched in it."""

    document: Summary
    description: str | None = Field(
        None, description="The long title. In a content search, only if the item's record matched."
    )
    status: str | None = Field(
        None,
        description=(
            "The version held: `revised` (the site's later changes are applied) or `final` (as"
            " made or enacted: not applied). Not whether the item is in force: see"
            " `document.in_force`."
        ),
    )
    score: float | None = Field(None, description="Orders this list only; not comparable.")
    provisions: list[ProvisionHit] = Field(
        default_factory=list, description="The best matching provisions, for a content search."
    )


class PowerProvision(BaseModel):
    """A provision of the enabling legislation that an instrument names."""

    text: str = Field(description="As the enacting text names it: `section 108(1)`.")
    uri: str = Field(description="The top-level provision that holds it, which `made_under` takes.")
    url: str | None = Field(None, description="That provision on legislation.gov.uk.")


class MadeUnder(BaseModel):
    """An Act or instrument that an instrument says it is made under."""

    item: str = Field(description="The path of the Act or instrument, such as `ukpga/2017/30`.")
    title: str | None = Field(None, description="Its title, if the index holds it.")
    url: str = Field(description="The Act or instrument on legislation.gov.uk.")
    provisions: list[PowerProvision] = Field(
        description="The provisions that the enacting text names; none if it names only the item."
    )
    text: str = Field(description="The sentence of the enacting text that names it.")
    via: Literal["link", "title", "chapter", "back_reference"] = Field(
        description=(
            "How the item was identified: by a link or note in the text (`link`), by its title"
            " (`title`), by a chapter citation in a footnote (`chapter`), or as `that Act`"
            " (`back_reference`)."
        )
    )


class Node(BaseModel):
    """A part of a document's structure."""

    uri: str | None = Field(None, description="The URI that `GET /legislation/provisions` takes.")
    kind: str = Field(
        description="What it is: `part`, `chapter`, `crossheading`, `schedule`, `provision`..."
    )
    number: str | None = None
    heading: str | None = None
    extent: list[str] | None = Field(
        None, description="Regions it extends to; null is unknown, not UK-wide."
    )
    variant: str | None = Field(
        None,
        exclude_if=lambda value: value is None,
        description=(
            "For one of several concurrent versions of a provision, which differ by extent and"
            " share a URI: the suffix that selects it (`scotland`, `england+wales`), accepted"
            " after the URI. Absent if there are no variants."
        ),
    )
    status: list[str] = Field(default_factory=list, description=_STATUS)
    in_force: bool | None = Field(None, description=_IN_FORCE.format(dots=_DOTS))
    children: list[Node] = Field(default_factory=list)


class Currency(BaseModel):
    """Whether an item as a whole is in force, and how that is known."""

    in_force: bool | None = Field(
        None,
        description=(
            "False if the item has ended or is not yet in force; true if any of it is in force,"
            " including an item repealed in part (read the counts); null if not known, as for an"
            " item as made or from a PDF whose title does not show that it has ended."
        ),
    )
    ended: dt.date | None = Field(
        None, description="When an item that is not in force ended, if known."
    )
    basis: Literal["item", "title", "provisions"] | None = Field(
        None,
        description=(
            "Where `in_force` is read from: `item`, the status or `end` of the whole text;"
            " `title`, the `(repealed ...)` or `(revoked)` mark the site adds to the title of an"
            " item that has ended; `provisions`, the provisions themselves."
        ),
    )
    provisions: int = Field(
        0, description="The numbered provisions counted: sections, articles, rules, paragraphs."
    )
    provisions_not_in_force: int = Field(
        0, description="How many of them are known not to be in force today."
    )


class ItemMetadata(LegislationMetadata):
    """Everything about an item except its text, with whether it is in force.

    Its unapplied effects are given only on request, and for secondary legislation it has the
    powers it is made under.
    """

    unapplied_effects: list[Effect] | None = Field(  # type: ignore[assignment]
        None,
        description=(
            "Changes recorded but not yet applied to the text, listed only with `effects=true`."
            " Unapplied is not the same as not in force."
        ),
    )
    unapplied_effects_count: int = Field(
        0, description="How many unapplied effects the item has; `effects=true` lists them."
    )
    made_under: list[MadeUnder] = Field(
        default_factory=list,
        description=(
            "For an instrument: the Acts and instruments, and provisions, that its enacting text"
            " names as the source of its powers. Empty if it names none, or if none could be read:"
            " the list can be incomplete."
        ),
    )
    cited_by: Annotated[list[CitingItem], WithJsonSchema(_CITED_BY)] = Field(
        default_factory=list,
        description="Items that cite this one, with the notes that say how (items not held).",
    )
    currency: Currency


class Contents(BaseModel):
    """The structure of a document, or of one provision of it."""

    document: Summary
    contents: list[Node]
    detail: str | None = Field(
        None, description="Says that the item has no text here and where to read it."
    )


class Text(BaseModel):
    """The text of a document, or of one provision of it."""

    document: Summary
    uri: str | None = Field(None, description="The provision, if the request named one.")
    format: Literal["text", "markdown", "html"] = "text"
    text: str
    detail: str | None = Field(
        None, description="Says that the item has no text here and where to read it."
    )


class ChildRef(BaseModel):
    """A provision below another, by its URI."""

    uri: str | None = None
    number: str | None = None
    heading: str | None = None


class Citation(BaseModel):
    """An item or a provision that a note cites, as the note's markup identifies it."""

    text: str = Field(description="The citation as the note words it, such as `s. 142(1)`.")
    uri: str | None = Field(
        None,
        description="The `/id/` URI of the cited provision or item, if the markup gives one.",
    )
    item: str | None = Field(
        None, description="The path of the cited item, such as `ukpga/2025/18`, from `uri`."
    )
    operative: bool = Field(
        False,
        description="Marked as the provision of an amending item that makes the change.",
    )


class Commentary(BaseModel):
    """A note that legislation.gov.uk prints with a provision: an amendment, a commencement..."""

    id: str = Field(description="The note's identity in the item. It is the same in every format.")
    label: str = Field(
        description=(
            "Its type and its number among the notes of that type in this response, such as `F3`,"
            " as the Markdown and HTML of the same response label it. The site's numbers differ."
        )
    )
    type: str | None = Field(
        None,
        description=(
            "`F` textual amendment (words inserted, substituted, omitted, or the provision"
            " repealed); `C` modification, application or exclusion that leaves the text as it"
            " is; `I` commencement: when and by what it came into force; `M` marginal citation"
            " (not an amendment); `E` extent information; `P` subordinate legislation made under"
            " it; `X` editorial information, such as a caveat that the text is not up to date."
        ),
    )
    text: str = Field(description="The note as plain text, with its dates and citations.")
    citations: list[Citation] = Field(
        default_factory=list,
        description=(
            "What the note cites, in order. For an `F` or `C` note: the provision affected, the"
            " amending item and its provisions, then what brought the change into force."
        ),
    )


class Provision(BaseModel):
    """A provision of a document, from the parsed document."""

    document: Summary
    uri: str | None = Field(None, description="Its `/id/` URI, which `uri=` takes.")
    url: str | None = Field(None, description="The provision on legislation.gov.uk.")
    kind: str = Field(
        description="What it is: `part`, `chapter`, `crossheading`, `schedule`, `provision`..."
    )
    level: int | None = Field(None, description="1 to 7 for a numbered provision.")
    number: str | None = None
    heading: str | None = None
    page: int | None = Field(
        None, description="In a copy made from a PDF: its page there, for `/legislation/original`."
    )
    breadcrumb: list[str] = Field(default_factory=list, description="The headings above it.")
    extent: list[str] | None = Field(
        None,
        description=(
            "Regions it extends to (`E`, `W`, `S`, `N.I.`); null is unknown, not UK-wide. It is"
            " where the law extends, not where it applies; E and W are one jurisdiction."
        ),
    )
    variant: str | None = Field(
        None,
        description=(
            "For one of several concurrent versions of a provision, which differ by extent and"
            " share a URI: the suffix that selects it, such as `scotland`. `url` ends with it."
        ),
    )
    status: list[str] = Field(default_factory=list, description=_STATUS)
    start: dt.date | None = Field(None, description=_START)
    end: dt.date | None = Field(None, description=_END)
    in_force: bool | None = Field(None, description=_IN_FORCE.format(dots=_DOTS))
    confers_power: bool = Field(False, description="Whether it confers a power to legislate.")
    format: Literal["text", "markdown", "html"] = Field("text", description="The format of `text`.")
    text: str | None = Field(
        None,
        description=(
            "The text, with that of its sub-provisions unless `children` is false. `text` format"
            " has no amendment notes, brackets or footnotes: use `markdown` or `commentaries`."
        ),
    )
    commentaries: list[Commentary] | None = Field(
        None,
        description=(
            "The notes the text cites: how, when and by what it was amended, commenced or"
            " modified, in order of appearance, with those of its sub-provisions unless"
            " `children` is false. Null if `commentaries=false` was asked for."
        ),
    )
    children: list[ChildRef] = Field(
        default_factory=list, description="The sub-provisions, by URI; read each by `uri=`."
    )


class Definition(BaseModel):
    """A defined term, as the markup of the document marks it."""

    term: str
    text: str = Field(
        description="The paragraph that holds the term; sub-paragraphs are in the provision's text."
    )
    uri: str | None = Field(None, description="The provision it is in.")
    number: str | None = None
    heading: str | None = None


class InterpretationRef(BaseModel):
    """A provision that is headed as interpretation, definitions or an index of defined terms."""

    uri: str | None = None
    number: str | None = None
    heading: str | None = None


class Definitions(BaseModel):
    """The terms that a document defines in its markup."""

    document: Summary
    term: str | None = Field(None, description="The term asked for.")
    match: Literal["exact", "partial"] | None = Field(
        None,
        description=(
            "With `term`: `exact` if entries define the term itself, `partial` if only longer"
            " terms that contain it were found, absent if none."
        ),
    )
    total: int = Field(description="How many entries match, before `limit`.")
    definitions: list[Definition]
    interpretation: list[InterpretationRef] = Field(
        default_factory=list,
        description=(
            "Where the item's interpretation provisions and indexes of defined terms are, given"
            " when no entry defines the term asked for or the list is empty: a term that is not"
            " listed may still be defined there."
        ),
    )
    detail: str | None = Field(
        None, description="Says that the item has no text here and where to read it."
    )


class ExplanatoryNoteFilters(Filters):
    """The filters of a notes search: those of the item, and those of the note."""

    note_kinds: list[NoteKind] | None = Field(
        None,
        description=(
            "`explanatory_note` (of Acts and Measures, and the note printed in an instrument),"
            " `explanatory_memorandum` (statutory instruments and Orders), `policy_note` or"
            " `executive_note` (Scottish instruments), `earlier_orders_note` (printed in a"
            " commencement order)."
        ),
    )
    forms: list[NoteForm] | None = Field(
        None,
        description=(
            "What the note was read from: `en_xml`, `en_html`, `pdf_text`, `pdf_raw` (a PDF"
            " with no usable text layer, found by its title only), `no_english` (a note the site"
            " has only in Welsh, found by its title only), or `instrument` (printed in the"
            " instrument itself)."
        ),
    )
    has_text: bool | None = Field(
        None,
        description=(
            "`true` for the passages of notes that have text, `false` for the notes that have"
            " none, which are found by their title."
        ),
    )


class ExplanatoryNoteSearch(SearchBase):
    """A search for the passages of notes, and for notes by their title."""

    filters: ExplanatoryNoteFilters = Field(
        default_factory=ExplanatoryNoteFilters, description=_FILTERS
    )


class ExplanatoryNoteRef(BaseModel):
    """What identifies a note in a result."""

    note: str = Field(description="The identity of the note, which the other endpoints take.")
    kind: str | None = Field(None, description="`explanatory_note`, `explanatory_memorandum`...")
    form: str | None = Field(
        None,
        description="`en_xml`, `en_html`, `pdf_text`, `pdf_raw`, `no_english` or `instrument`.",
    )
    title: str | None = None


class ExplanatoryNoteInfo(ExplanatoryNoteRef):
    """A note of an item, from its record in the index."""

    date: dt.date | None = Field(
        None, description="The date the source gives; not reliably the publication date."
    )
    has_text: bool = Field(
        description="False for a note with no text: a PDF with no text layer or a Welsh note."
    )
    ocr_layer: bool | None = Field(
        None, description="For a PDF: whether its text is a recognition layer over page images."
    )
    urls: list[str] = Field(
        default_factory=list,
        description="The addresses on legislation.gov.uk of what it was read from.",
    )
    files: int = Field(
        0,
        description=(
            "How many files are held. `GET /legislation/notes/original` returns the file when"
            " there is one and the note is not HTML, and otherwise lists `urls`."
        ),
    )
    passages: int | None = Field(None, description="How many passages it has.")
    joined: int | None = Field(
        None, description="How many of its passages are linked to a provision of the item."
    )
    text_url: str | None = Field(None, description="Where to read the whole text, if it has text.")
    original_url: str | None = Field(None, description="Where to read the file it was made from.")


class ExplanatoryNotes(BaseModel):
    """The notes that an item has."""

    item: str
    document: Summary
    notes: list[ExplanatoryNoteInfo] = Field(description="Empty if the item has no notes.")


class ExplanatoryNotePassage(BaseModel):
    """A passage of a note: the text under one heading, with its numbered paragraphs."""

    key: str = Field(description="Its key in the note, which `/legislation/notes/passage` takes.")
    heading: str | None = None
    breadcrumb: list[str] = Field(default_factory=list, description="The headings above it.")
    paragraphs: list[str] = Field(
        default_factory=list, description="The numbers of its numbered paragraphs."
    )
    page: int | None = Field(None, description="In a PDF: the page where it starts.")
    join: str | None = Field(
        None,
        description=(
            "How it is linked to the item: `explicit` (the note cites a provision), `heading`"
            " (its heading names one) or `item` (the item as a whole)."
        ),
    )
    match: Literal["title", "container", "mention"] | None = Field(
        None,
        description=(
            "For a provision: `title` if the heading of the passage names it, `container` if the"
            " heading names the part, chapter or schedule that holds it, `mention` if the text of"
            " the passage cites it. The first two explain it."
        ),
    )
    format: Literal["text", "markdown", "html"] = "text"
    text: str | None = None


class ExplanatoryNotePassages(BaseModel):
    """The passages of one note."""

    note: ExplanatoryNoteRef
    passages: list[ExplanatoryNotePassage]


class ProvisionExplanatoryNotes(BaseModel):
    """The passages of the notes that explain a provision."""

    document: Summary
    uri: str | None = None
    url: str | None = None
    number: str | None = None
    heading: str | None = None
    status: list[str] = Field(
        default_factory=list,
        description="The provision's own status today: `Repealed`, `Prospective`...",
    )
    start: dt.date | None = Field(None, description="The date its current text takes effect.")
    end: dt.date | None = Field(
        None, description="The date its current text ceases to have effect."
    )
    changes: list[str] = Field(
        default_factory=list,
        description=(
            "The amendments that insert, substitute, repeal or omit the provision as a whole, as"
            " legislation.gov.uk words them (`S. 417 omitted (1.10.2013) by ...`)."
        ),
    )
    notes: list[ExplanatoryNotePassages] = Field(default_factory=list, description="By note.")
    mentioned: int = Field(
        0, description="How many passages that only mention it are left out: see `mentions`."
    )
    hint: str | None = Field(
        None,
        description=(
            "Says if the provision has changed since the notes were written (repealed, omitted,"
            " inserted, substituted or amended), so that the notes do not describe it as it is"
            " now, and if the item has notes that are not linked to it."
        ),
    )


class PassageRead(ExplanatoryNotePassage):
    """One passage, whole."""

    document: Summary
    note: ExplanatoryNoteRef
    explains: list[str] = Field(
        default_factory=list, description="The URIs of the provisions and containers it names."
    )


class ExplanatoryNoteText(BaseModel):
    """The whole text of a note."""

    document: Summary
    note: ExplanatoryNoteRef
    format: Literal["text", "markdown", "html"] = "text"
    text: str


class ExplanatoryNoteFiles(BaseModel):
    """The addresses of a note's files, for a note that is not served as one file."""

    note: ExplanatoryNoteRef
    urls: list[str] = Field(description="The pages or file on legislation.gov.uk.")
    detail: str


class ExplanatoryNoteHit(BaseModel):
    """A passage of a note, or a note, found by a search."""

    document: Summary
    kind: Literal["passage", "note"] = Field(
        description="A note is found by its title and the item's, a passage by its text."
    )
    note: ExplanatoryNoteRef
    key: str | None = Field(
        None, description="The passage's key, for `/legislation/notes/passage`."
    )
    heading: str | None = None
    breadcrumb: list[str] = Field(default_factory=list, description="The headings above it.")
    paragraphs: list[str] = Field(
        default_factory=list, description="The numbers of its numbered paragraphs."
    )
    page: int | None = Field(None, description="In a PDF: the page where it starts.")
    join: str | None = Field(
        None, description="How it is linked to the item: `explicit`, `heading` or `item`."
    )
    explains: list[str] = Field(
        default_factory=list,
        description="The URIs of the provisions whose headings the passage names, at most 20.",
    )
    explains_total: int = Field(0, description="How many provisions the heading names in all.")
    text: str | None = Field(
        None,
        description=(
            "Plain text, cut at 2,000 characters. Notes are not law and describe the item as"
            " enacted: check the provision has not changed."
        ),
    )
    truncated: bool = Field(False, description="True if `text` was cut.")
    score: float | None = Field(None, description="Orders this list only; not comparable.")
    passage_url: str | None = Field(None, description="Where to read the whole passage.")
    text_url: str | None = Field(None, description="Where to read the whole note.")
