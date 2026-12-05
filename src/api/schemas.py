"""Request and response models of the API."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Fusion = Literal["dbsf", "rrf"]
Mode = Literal["hybrid", "sparse"]


class Filters(BaseModel):
    """Conditions that a search puts on documents and provisions. Every one that is set holds."""

    types: list[str] | None = Field(None, description="Type codes, such as `ukpga` or `uksi`.")
    categories: list[str] | None = Field(None, description="`primary`, `secondary` or `eu`.")
    legislatures: list[str] | None = Field(None, description="The body that made the item.")
    year_from: int | None = None
    year_to: int | None = None
    items: list[str] | None = Field(None, description="Paths such as `ukpga/2018/12`.")
    source_kinds: list[str] | None = Field(
        None,
        description=(
            "What the text was made from: `clml`, `pdf_text` or `pdf_vision`. Leave out the PDF"
            " kinds for items that have full extent, dates and status."
        ),
    )


class ProvisionFilters(Filters):
    """The filters of a provision search: those of a document, and those of a provision."""

    extent: list[str] | None = Field(
        None, description="Provisions that extend to any of these: `E`, `W`, `S`, `N.I.`."
    )
    exclude_status: list[str] | None = Field(
        None,
        description="Leaves out provisions with any of these statuses: `Repealed`, `Prospective`.",
    )
    confers_power: bool | None = Field(
        None, description="Provisions that, or whose sub-provisions, confer a power."
    )
    commentary_types: list[str] | None = Field(
        None,
        description=(
            "Provisions with a note of any of these types: `F` (amendment), `I` (commencement),"
            " `C` (modification), `M` (mode of amendment), `E` (editorial), `P` (subordinate"
            " legislation made), `X` (extent)."
        ),
    )
    parts: list[str] | None = Field(
        None, description="Where in the document: `body`, `schedule`, `preamble`, ..."
    )
    ancestor: str | None = Field(None, description="Only provisions below this container's URI.")


class SearchBase(BaseModel):
    """What every search takes."""

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] = Field(
        description="What to look for, in words."
    )
    limit: int = Field(10, ge=1, le=100)
    offset: int = Field(0, ge=0)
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
