"""Request and response models of the API."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from index.reader import POOL
from model.explanatory_notes.explanatory_note import ExplanatoryNoteForm, ExplanatoryNoteKind
from model.extent import Region
from model.legislation.legislation import CommentaryType, SourceKind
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


class ProvisionFilters(Filters):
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
        description="Leaves out provisions with any of these statuses: `Repealed`, `Prospective`.",
    )
    confers_power: bool | None = Field(
        None, description="Provisions that, or whose sub-provisions, confer a power."
    )
    commentary_types: list[CommentaryCode] | None = Field(
        None,
        description=(
            "Provisions with a note of any of these types: `F` (amendment), `I` (commencement),"
            " `C` (modification), `M` (mode of amendment), `E` (editorial), `P` (subordinate"
            " legislation made), `X` (extent)."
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

    filters: Filters = Field(default_factory=Filters)


class ContentSearch(SearchBase):
    """A search for documents by what their provisions say."""

    filters: Filters = Field(default_factory=Filters)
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
    status: list[str] = Field(default_factory=list)
    start: dt.datetime | None = None
    end: dt.datetime | None = None
    text: str | None = Field(None, description="The text, cut at 2,000 characters.")
    truncated: bool = False
    score: float | None = None


class LegislationHit(BaseModel):
    """A document found by a search, with the provisions that matched in it."""

    document: Summary
    description: str | None = Field(
        None, description="The long title. In a content search, only if the item's record matched."
    )
    status: str | None = Field(None, description="`final`, `revised`, ...: the item's status.")
    score: float | None = Field(None, description="Orders this list only; not comparable.")
    provisions: list[ProvisionHit] = Field(
        default_factory=list, description="The best matching provisions, for a content search."
    )


class Node(BaseModel):
    """A part of a document's structure."""

    uri: str | None = None
    kind: str
    number: str | None = None
    heading: str | None = None
    extent: list[str] | None = None
    status: list[str] = Field(default_factory=list)
    children: list[Node] = Field(default_factory=list)


class Contents(BaseModel):
    """The structure of a document."""

    document: Summary
    contents: list[Node]


class Text(BaseModel):
    """The text of a document."""

    document: Summary
    format: Literal["text", "markdown", "html"] = "text"
    text: str


class ChildRef(BaseModel):
    """A provision below another, by its URI."""

    uri: str | None = None
    number: str | None = None
    heading: str | None = None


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
    status: list[str] = Field(default_factory=list)
    start: dt.date | None = None
    end: dt.date | None = None
    confers_power: bool = False
    format: Literal["text", "markdown", "html"] = Field(
        "text", description="The format of `text`: plain text, Markdown or an HTML fragment."
    )
    text: str | None = None
    children: list[ChildRef] = Field(default_factory=list)


class Definition(BaseModel):
    """A defined term, as the markup of the document marks it."""

    term: str
    text: str = Field(description="The paragraph that holds the term and its definition.")
    uri: str | None = Field(None, description="The provision it is in.")
    number: str | None = None
    heading: str | None = None


class Definitions(BaseModel):
    """The terms that a document defines in its markup."""

    document: Summary
    definitions: list[Definition]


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
