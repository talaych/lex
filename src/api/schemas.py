"""Request and response models of the API."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from index.reader import POOL
from model.explanatory_notes.explanatory_note import ExplanatoryNoteForm, ExplanatoryNoteKind
from model.extent import Region
from model.effects import Effect
from model.legislation.enabling import made_under_value
from model.legislation.legislation import CommentaryType, LegislationMetadata, SourceKind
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
    "The status that the source states for the provision, or for its heading group: `Prospective`"
    " (not yet in force; the site also gives it to some provisions that have since been omitted,"
    " which then have no text), `Repealed`, and the rare `Dead` and"
    " `Discarded`. Empty means that the source states none, not that the provision is in force:"
    " a repealed provision often has no status and only an `end` date or the dots of its repeal."
    " `in_force` takes all of these into account."
)
_START = (
    "The date on which the provision's current text took effect (the source's"
    " `RestrictStartDate`). It is the start of this version of the text, which an amendment or a"
    " commencement sets, so it is not the date on which the provision first came into force; for"
    " a repealed provision it is the date of the repeal. Null if the source gives none: a"
    " provision unchanged since enactment, and every provision of an item made from a PDF."
)
_END = (
    "The date from which the provision's text no longer has effect (the source's"
    " `RestrictEndDate`): it was repealed, substituted or expired on that day, and is not in"
    " force on it or after. Null if the source gives none, which does not show that the provision"
    " is in force."
)
_IN_FORCE = (
    "Whether the provision is in force today, from its `status`, `start` and `end`. False if it"
    " has a status, has ended (`end` is today or earlier) or has not started (`start` is after"
    " today){dots}. True if none of these holds and the item is a revised CLML item, whose changes"
    " the site tracks. Null if none holds but the item is as made or as enacted, or is a copy of a"
    " PDF, whose later changes are not tracked: whether it is in force is then not known. Partial"
    " commencement (`in force for specified purposes`) is in the notes, not here."
)
_DOTS = ", or if its text is only the dots of a repeal"


class Filters(BaseModel):
    """Conditions that a search puts on documents and provisions. Every one that is set holds."""

    model_config = ConfigDict(extra="forbid")

    types: list[TypeCode] | None = Field(
        None,
        description="Type codes, such as `ukpga` or `uksi`; `/legislation/coverage` lists them.",
    )
    categories: list[CategoryName] | None = Field(
        None, description="`primary`, `secondary` or `euretained` (EU law kept in the UK)."
    )
    legislatures: list[LegislatureName] | None = Field(
        None,
        description=(
            "The body that made the item: `uk-parliament`, `scottish-parliament`,"
            " `welsh-parliament`, `ni-assembly`, `ni-parliament`, `gb-parliament`,"
            " `old-scottish-parliament`, `irish-parliament`, `church` or `eu`."
        ),
    )
    year_from: int | None = None
    year_to: int | None = None
    items: list[str] | None = Field(None, description="Paths such as `ukpga/2018/12`.")
    source_kinds: list[SourceName] | None = Field(
        None,
        description=(
            "What the text was made from: `clml`, `pdf_text` or `pdf_vision`. Leave out the PDF"
            " kinds for items that have full extent, dates and status."
        ),
    )


class InForce(BaseModel):
    """The filters on whether a provision is in force."""

    in_force: bool | None = Field(
        None,
        description=(
            "`true` keeps the provisions that are not known to be out of force on `in_force_on`"
            " (today if it is absent): those with no status, no `end` on or before the date and"
            " no `start` after it. A provision with no dates passes, as does every provision of"
            " an item made from a PDF; its `in_force` is null in the result. `false` keeps the"
            " provisions that are known to be out of force. As the index holds only the latest"
            " text of each provision, a past date asks whether the current text was in force on"
            " it, so a provision amended since is not found. An item's own record has no dates"
            " and always passes."
        ),
    )
    in_force_on: dt.date | None = Field(
        None, description="The date for `in_force`. On its own it is the same as `in_force: true`."
    )


class ItemFilters(Filters):
    """The filters of a search of the items' own records and provisions."""

    made_under: list[str] | None = Field(
        None,
        description=(
            "Instruments made under any of these powers, from what their enacting text says. Each"
            " is an item, such as `ukpga/2017/30` (an Act, or an instrument such as"
            " `uksi/2016/765`), which matches instruments made under any provision of it, or a"
            " section, article, regulation, rule or schedule of one, such as"
            " `ukpga/2017/30/section/108` or its legislation.gov.uk address, which matches those"
            " that name that provision (a subsection is read as its section). Not available for"
            " an instrument that is revoked in whole, whose preamble the site blanks, or for most"
            " Northern Ireland Orders in Council, which have no enacting formula."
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
            "Provisions that extend to any of these regions: `E`, `W`, `S`, `N.I.`. That is those"
            " whose extent includes one of them, and those whose extent is not known (a `null`"
            " `extent` in a result) whose item's legislature can legislate for it: for `E`, the"
            " UK, English and GB Parliaments, the Church and the EU; for `W`, those and the Senedd"
            " in place of the Church; for `S`, the UK, old Scottish and GB Parliaments, the Scottish"
            " Parliament and the EU; for `N.I.`, the UK and Irish Parliaments, the NI Parliament"
            " and Assembly and the EU. So an item with no stated extent is not left out."
        ),
    )
    exclude_status: list[StatusName] | None = Field(
        None,
        description=(
            "Leaves out provisions whose `status` has any of these: `Prospective`, `Repealed`,"
            " `Dead`, `Discarded`. It tests the status that the source states and nothing else,"
            " and the source often states none for a provision that has ended or been repealed:"
            " use `in_force` to leave those out too."
        ),
    )
    confers_power: bool | None = Field(
        None, description="Provisions that, or whose sub-provisions, confer a power."
    )
    commentary_types: list[CommentaryCode] | None = Field(
        None,
        description=(
            "Provisions with a note of any of these types: `F` (textual amendment, repeal or"
            " omission), `I` (commencement), `C` (modification that leaves the text as it is),"
            " `M` (marginal citation: the year and number of an Act or instrument that the text"
            " names), `E` (extent information), `P` (subordinate legislation made under the"
            " provision) and `X` (editorial information)."
        ),
    )
    parts: list[PartName] | None = Field(
        None, description="Where in the document: `body`, `schedule`, `preamble`, ..."
    )
    ancestor: str | None = Field(None, description="Only provisions below this container's URI.")


class SearchBase(BaseModel):
    """What every search takes. A field that is not listed is refused, not ignored."""

    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] = Field(
        description="What to look for, in words."
    )
    limit: int = Field(10, ge=1, le=100)
    offset: int = Field(
        0,
        ge=0,
        description=(
            "How many results to skip. A `hybrid` search ranks its best"
            f" {POOL} results, so `offset` plus `limit` may be at most {POOL}, or a 422 says so."
            " A search by content ranks the items of those results, so its list can end sooner."
        ),
    )
    mode: Mode = Field(
        "hybrid",
        description=(
            "`hybrid` joins a search by meaning with one by words. `sparse` is by words only,"
            " for an exact phrase or a citation."
        ),
    )
    fusion: Fusion = Field("dbsf", description="How the two ranks of `hybrid` are joined.")


class ProvisionSearch(SearchBase):
    """A search for provisions."""

    filters: ProvisionFilters = Field(default_factory=ProvisionFilters)


class LegislationSearch(SearchBase):
    """A search for documents by their title, long title and subjects."""

    filters: ItemFilters = Field(default_factory=ItemFilters)


class ContentFilters(ItemFilters, InForce):
    """The filters of a search by content: those of a document, and the currency of provisions."""


class ContentSearch(SearchBase):
    """A search for documents by what their provisions say."""

    filters: ContentFilters = Field(default_factory=ContentFilters)
    provisions: int = Field(3, ge=0, le=10, description="The best provisions to show per item.")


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
    type: str | None = None
    year: int | None = None
    number: str | None = None
    category: str | None = None
    source: str | None = Field(
        None,
        description=(
            "What the text was made from: `clml`, or for an item that has no CLML text `pdf_text`"
            " (the PDF's text layer) or `pdf_vision` (a model's transcription of its pages). A"
            " copy made from a PDF has the text and its numbers and headings, but no extent,"
            " dates, status or notes. `GET /legislation/original` returns the file."
        ),
    )
    in_force: bool | None = Field(
        None,
        description=(
            "False if the title says that the item has been repealed, revoked or has expired,"
            " as legislation.gov.uk adds to the title of such an item. Null if it does not,"
            " which does not show that the item is in force: `GET /legislation` says so from"
            " the item's provisions."
        ),
    )
    url: str = Field(description="The item on legislation.gov.uk.")


class ProvisionHit(BaseModel):
    """A provision found by a search."""

    document: Summary
    uri: str | None = None
    url: str | None = None
    unit: str | None = Field(None, description="What the provision is: `provision`, `schedule`...")
    number: str | None = None
    heading: str | None = None
    page: int | None = Field(None, description="In a copy made from a PDF: its page there.")
    breadcrumb: list[str] = Field(default_factory=list, description="The headings above it.")
    extent: list[str] | None = None
    status: list[str] = Field(default_factory=list, description=_STATUS)
    start: dt.date | None = Field(None, description=_START)
    end: dt.date | None = Field(None, description=_END)
    in_force: bool | None = Field(None, description=_IN_FORCE.format(dots=""))
    text: str | None = Field(None, description="The text, cut at 2,000 characters.")
    truncated: bool = False
    score: float | None = None


class LegislationHit(BaseModel):
    """A document found by a search, with the provisions that matched in it."""

    document: Summary
    description: str | None = Field(
        None, description="The long title. In a content search, only if the item's record matched."
    )
    status: str | None = Field(
        None,
        description=(
            "The kind of version held: `revised` (changes are applied to the text, as the site"
            " tracks them), `final` (as made or as enacted: later changes are not applied), ..."
            " It is not whether the item is in force: see `document.in_force`."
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

    uri: str | None = None
    kind: str
    number: str | None = None
    heading: str | None = None
    extent: list[str] | None = None
    variant: str | None = Field(
        None,
        exclude_if=lambda value: value is None,
        description=(
            "For one of several concurrent versions of a provision, which differ by extent and"
            " share a URI: the address suffix of this one on legislation.gov.uk, such as"
            " `scotland` or `england+wales`, which `uri=` and `item=` accept after the URI."
            " Absent for a node that has no variants."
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
            " which is so of an item that is repealed in part (see the counts); null if that is"
            " not known, as for an item that is as made or as enacted, or a copy of a PDF, whose"
            " later changes the site does not track and the title does not show."
        ),
    )
    ended: dt.date | None = Field(
        None,
        description=(
            "When an item that is not in force ended: the `end` of the whole text, or the date of"
            " the repeal that the title gives, or the latest date on which its last provision"
            " ended. Null if that is not known, or if the item is in force."
        ),
    )
    basis: Literal["item", "title", "provisions"] | None = Field(
        None,
        description=(
            "Where `in_force` is read from: `item`, the status or `end` that the source gives the"
            " whole text; `title`, the `(repealed ...)`, `(revoked)` or `(expired)` that the site"
            " adds to the title of an item that it knows has ended; `provisions`, the provisions"
            " themselves. Null if `in_force` is null."
        ),
    )
    provisions: int = Field(
        0,
        description="The numbered provisions that were counted: sections, articles, rules and the"
        " paragraphs of schedules.",
    )
    provisions_not_in_force: int = Field(
        0,
        description=(
            "How many of them are known not to be in force today: with a status, ended, not yet"
            " started, or only the dots of a repeal."
        ),
    )


class ItemMetadata(LegislationMetadata):
    """Everything about an item except its text, with whether it is in force.

    Its unapplied effects are given only on request, and for secondary legislation it has the
    powers it is made under.
    """

    unapplied_effects: list[Effect] | None = Field(  # type: ignore[assignment]
        None,
        description="The effects not yet applied to the text, if `effects=true` was asked for.",
    )
    unapplied_effects_count: int = Field(
        0, description="How many unapplied effects the item has; `effects=true` lists them."
    )
    made_under: list[MadeUnder] = Field(
        default_factory=list,
        description=(
            "For secondary legislation: the Acts and instruments that the enacting text names as"
            " the source of its powers, read from the text when asked for. Empty if it names none,"
            " if the site blanks the preamble of an instrument revoked in whole, or if the item has"
            " none."
        ),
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
        description=(
            "The `/id/` URI of the cited provision, or of the cited item if the citation names"
            " only that, as the markup gives it. Null if the markup gives no URI. A provision's"
            " URI is as `GET /legislation/provisions` takes it."
        ),
    )
    item: str | None = Field(
        None, description="The path of the cited item, such as `ukpga/2025/18`, from `uri`."
    )
    operative: bool = Field(
        False,
        description=(
            "The markup marks it as the provision of an amending item that makes the change, as"
            " opposed to one that brings it into force or only gives it a context."
        ),
    )


class Commentary(BaseModel):
    """A note that legislation.gov.uk prints with a provision: an amendment, a commencement..."""

    id: str = Field(description="The note's identity in the item. It is the same in every format.")
    label: str = Field(
        description=(
            "Its type and its number among the notes of that type in this response, such as"
            " `F3`, which is how the Markdown and HTML renderings of the same response label it."
            " The site numbers the notes of a whole item, so its numbers differ."
        )
    )
    type: str | None = Field(
        None,
        description=(
            "`F` textual amendment (words inserted, substituted or omitted, or the provision"
            " repealed), by an enactment that the note cites; `C` modification, application or"
            " exclusion that leaves the text as it is; `I` commencement: when, and by what, the"
            " provision came into force; `M` marginal citation, the year and number of an Act or"
            " instrument that the text names (not an amendment); `E` extent information; `P`"
            " subordinate legislation made under the provision; `X` editorial information, such"
            " as a caveat that the text is not up to date. Null if the source gives none."
        ),
    )
    text: str = Field(description="The note as plain text, with its dates and citations.")
    citations: list[Citation] = Field(
        default_factory=list,
        description=(
            "What the note cites, in order. For an `F` or `C` note that is the provision that is"
            " affected, then the amending item, its provisions and the instrument that brought"
            " the change into force."
        ),
    )


class Provision(BaseModel):
    """A provision of a document, from the parsed document."""

    document: Summary
    uri: str | None = None
    url: str | None = None
    kind: str
    level: int | None = Field(None, description="1 to 7 for a numbered provision.")
    number: str | None = None
    heading: str | None = None
    page: int | None = Field(None, description="In a copy made from a PDF: its page there.")
    breadcrumb: list[str] = Field(default_factory=list)
    extent: list[str] | None = None
    variant: str | None = Field(
        None,
        description=(
            "For one of several concurrent versions of a provision, which differ by extent and"
            " share a URI: the suffix that selects it, such as `scotland` or `england+wales`."
            " `url` ends with it, and `uri=` accepts it after the URI."
        ),
    )
    status: list[str] = Field(default_factory=list, description=_STATUS)
    start: dt.date | None = Field(None, description=_START)
    end: dt.date | None = Field(None, description=_END)
    in_force: bool | None = Field(None, description=_IN_FORCE.format(dots=_DOTS))
    confers_power: bool = False
    format: Literal["text", "markdown", "html"] = Field(
        "text", description="The format of `text`: plain text, Markdown or an HTML fragment."
    )
    text: str | None = None
    commentaries: list[Commentary] | None = Field(
        None,
        description=(
            "The notes that the provision's text cites, which are its amendments, commencement,"
            " modifications and the like, in the order they appear: those of its sub-provisions"
            " too, unless `children` is false. Null if `commentaries` is false in the request."
        ),
    )
    children: list[ChildRef] = Field(default_factory=list)


class Definition(BaseModel):
    """A defined term, as the markup of the document marks it."""

    term: str
    text: str = Field(description="The paragraph that holds the term and its definition.")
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
            "With `term`: `exact` if some entries define the term itself, `partial` if only"
            " longer terms that contain it are listed, and nothing if none is."
        ),
    )
    total: int = Field(description="How many entries match, before `limit`.")
    definitions: list[Definition]
    interpretation: list[InterpretationRef] = Field(
        default_factory=list,
        description=(
            "Where the item's own interpretation provisions and indexes of defined terms are,"
            " given when the term asked for is not listed as such, or the list is empty."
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
            " with no usable text layer, found by its title only), or `instrument` (printed in"
            " the instrument itself)."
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

    filters: ExplanatoryNoteFilters = Field(default_factory=ExplanatoryNoteFilters)


class ExplanatoryNoteRef(BaseModel):
    """What identifies a note in a result."""

    note: str = Field(description="The identity of the note, which the other endpoints take.")
    kind: str | None = Field(None, description="`explanatory_note`, `explanatory_memorandum`...")
    form: str | None = Field(
        None, description="`en_xml`, `en_html`, `pdf_text`, `pdf_raw` or `instrument`."
    )
    title: str | None = None


class ExplanatoryNoteInfo(ExplanatoryNoteRef):
    """A note of an item, from its record in the index."""

    date: dt.date | None = Field(
        None, description="When the note was published, as the source says."
    )
    has_text: bool = Field(description="False for a PDF with no usable text layer: a file only.")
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
    original_url: str | None = None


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
    key: str | None = None
    heading: str | None = None
    breadcrumb: list[str] = Field(default_factory=list)
    paragraphs: list[str] = Field(default_factory=list)
    page: int | None = None
    join: str | None = None
    explains: list[str] = Field(
        default_factory=list,
        description="The URIs of the provisions whose headings the passage names, at most 20.",
    )
    explains_total: int = 0
    text: str | None = Field(None, description="Plain text, cut at 2,000 characters.")
    truncated: bool = False
    score: float | None = None
    passage_url: str | None = Field(None, description="Where to read the whole passage.")
    text_url: str | None = Field(None, description="Where to read the whole note.")
