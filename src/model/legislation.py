"""The legislation model: one version of one item of legislation."""

from __future__ import annotations

from collections.abc import Iterator
import datetime as dt
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from model.content import Block
from model.effects import Effect
from model.extent import Extent
from model.identity import LegislationId
from model.provision import Provision
from model.registry import Category


class SourceKind(StrEnum):
    """What the body of a document was built from."""

    CLML = "clml"
    PDF_TEXT = "pdf_text"  # a PDF with a machine-readable text layer
    PDF_OCR = "pdf_ocr"  # a PDF read by optical character recognition


class Source(BaseModel):
    """Where a document's body came from, for update detection and fidelity."""

    model_config = ConfigDict(frozen=True)

    kind: SourceKind
    url: str
    retrieved_at: dt.datetime | None = None
    content_hash: str | None = None  # of the raw source bytes
    schema_version: str | None = None  # CLML `SchemaVersion`
    confidence: float | None = None  # OCR: mean recognition confidence, 0..1


class DocumentStatus(StrEnum):
    """Whether the document is the item as made or enacted, a revised version, or a draft;
    values as in CLML `DocumentStatus`."""

    FINAL = "final"
    REVISED = "revised"
    DRAFT = "draft"
    PROPOSED = "proposed"


class MinorType(StrEnum):
    """The subclass of a piece of secondary legislation; values as in CLML `DocumentMinorType`."""

    ORDER = "order"
    REGULATION = "regulation"
    RULE = "rule"
    SCHEME = "scheme"
    RESOLUTION = "resolution"
    UNKNOWN = "unknown"


class Classification(BaseModel):
    """The document's classification. A value that is absent, or that is not one of the known
    values (reported as drift), is None."""

    model_config = ConfigDict(frozen=True)

    category: Category | None = None
    # CLML `DocumentMainType`, e.g. "UnitedKingdomPublicGeneralAct". The published schema does not
    # enumerate it; `model.registry.type_for_clml` maps it to a registered type.
    main_type: str | None = None
    minor_type: MinorType | None = None  # secondary legislation only
    status: DocumentStatus | None = None


class AlternativeNumber(BaseModel):
    """A number in another series: regnal, commencement, legal, Scottish, N.I. or Welsh."""

    model_config = ConfigDict(frozen=True)

    category: str  # CLML `Category`: Regnal, C, L, S, NI, W
    value: str


class VersionInfo(BaseModel):
    """Which version of the item this document is."""

    model_config = ConfigDict(frozen=True)

    label: str  # "enacted", "made", or the date of a revised version
    valid_from: dt.date | None = None
    valid_to: dt.date | None = None  # absent on the latest version
    replaces: str | None = None  # label of the previous version
    replaced_by: str | None = None


class Moment(BaseModel):
    """A date with an optional time of day, as recorded in the metadata."""

    model_config = ConfigDict(frozen=True)

    date: dt.date
    time: dt.time | None = None


class LaidBefore(StrEnum):
    """The body a document is laid before; values as in CLML `Laid/@Class`."""

    UK_PARLIAMENT = "UnitedKingdomParliament"
    SCOTTISH_PARLIAMENT = "ScottishParliament"
    WELSH_PARLIAMENT = "WelshParliament"
    WELSH_ASSEMBLY = "WelshAssembly"  # the Welsh Parliament's predecessor
    NORTHERN_IRELAND_ASSEMBLY = "NorthernIrelandAssembly"


class Laid(BaseModel):
    """A laying of the document before a legislature."""

    model_config = ConfigDict(frozen=True)

    moment: Moment
    laid_before: LaidBefore | None = None


class Dates(BaseModel):
    """Dates recorded in the metadata."""

    model_config = ConfigDict(frozen=True)

    enacted: dt.date | None = None  # primary legislation; EU adoption
    made: Moment | None = None  # secondary legislation
    laid: list[Laid] = []
    coming_into_force: list[Moment] = []
    sifted: Moment | None = None
    resolution: dt.date | None = None
    royal_presence: dt.date | None = None


class Relation(StrEnum):
    SUPERSEDES = "supersedes"
    SUPERSEDED_BY = "superseded_by"
    CORRECTS = "corrects"
    CORRECTED_BY = "corrected_by"


class Related(BaseModel):
    """A link from this item to another item: superseded or superseding, correcting or
    corrected."""

    model_config = ConfigDict(frozen=True)

    relation: Relation
    uri: str | None = None
    doc_type: str | None = None
    year: str | None = None
    number: str | None = None
    isbn: str | None = None
    title: str | None = None


class AssociatedKind(StrEnum):
    """The kinds of associated document listed in CLML metadata."""

    EXPLANATORY_NOTE = "explanatory_note"  # `Notes`: notes and memoranda, in any format
    CORRECTION_SLIP = "correction_slip"
    ALTERNATIVE = "alternative"  # another rendition of the item itself, e.g. its PDF
    IMPACT_ASSESSMENT = "impact_assessment"
    EXPLANATORY_DOCUMENT = "explanatory_document"
    TRANSPOSITION_NOTE = "transposition_note"
    TABLE_OF_ORIGINS = "table_of_origins"
    TABLE_OF_DESTINATIONS = "table_of_destinations"
    POLICY_EQUALITY_STATEMENT = "policy_equality_statement"
    UKRPC_OPINION = "ukrpc_opinion"
    ORDER_IN_COUNCIL = "order_in_council"
    CODE_OF_PRACTICE = "code_of_practice"
    CODE_OF_CONDUCT = "code_of_conduct"
    OTHER = "other"  # `OtherDocuments`, and fallback for any unlisted kind


class AttachedTo(StrEnum):
    """What an associated document accompanies."""

    ITEM = "item"
    EXPLANATORY_NOTE = "explanatory_note"  # e.g. a correction slip to the note


class AssociatedDocument(BaseModel):
    """A document linked to the item: an explanatory note, impact assessment, PDF rendition,
    correction slip or other document."""

    model_config = ConfigDict(frozen=True)

    kind: AssociatedKind
    attached_to: AttachedTo = AttachedTo.ITEM
    uri: str
    title: str | None = None
    date: dt.date | None = None
    revised: dt.date | None = None  # for revised PDFs: date of the latest amendment included
    size: int | None = None
    stage: str | None = None  # impact assessments


class CommentaryType(StrEnum):
    F = "F"  # amendment, with authority to change the text
    I = "I"  # coming into force  # noqa: E741
    C = "C"  # change in application without a change to the text
    M = "M"  # year and number of an Act or instrument mentioned in the text
    E = "E"  # geographical extent
    P = "P"  # power exercised
    X = "X"  # other information


class Commentary(BaseModel):
    """An editorial note on a provision, held once and referred to by id."""

    model_config = ConfigDict(frozen=True)

    id: str
    type: CommentaryType
    content: list[Block] = []


class Footnote(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    number: str | None = None
    content: list[Block] = []


class EUMetadata(BaseModel):
    """Metadata specific to EU-origin documents."""

    model_config = ConfigDict(frozen=True)

    celex: str | None = None
    eli: str | None = None
    cellar: str | None = None
    official_journal: str | None = None
    treaties: list[str] = []
    created_by: list[str] = []
    subjects: list[str] = []
    eurlex_modified: dt.datetime | None = None
    raw_notice_xml: str | None = None  # the EUR-Lex document notice, unparsed


class LegislationMetadata(BaseModel):
    """Everything about a document except its text. Available even when no text is."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    classification: Classification
    year: int
    number: str
    alt_numbers: list[AlternativeNumber] = []
    isbn: str | None = None

    title: str
    description: str | None = None  # the long title
    subjects: list[str] = []
    language: str = "en"

    version: VersionInfo
    dates: Dates = Dates()
    extent: Extent | None = None  # the document's overall extent
    related: list[Related] = []
    associated: list[AssociatedDocument] = []
    unapplied_effects: list[Effect] = []
    eu: EUMetadata | None = None

    source: Source
    has_text: bool  # false when the source holds metadata only (e.g. a PDF-only item)


class Legislation(LegislationMetadata):
    """A version of an item of legislation: metadata plus the provision tree."""

    # Top-level provisions in document order (prelims, body, schedules, appendices, notes).
    body: list[Provision] = Field(default_factory=list)
    commentaries: dict[str, Commentary] = {}
    footnotes: dict[str, Footnote] = {}

    def walk(self, *, variants: bool = True) -> Iterator[Provision]:
        """Every provision in document order."""
        raise NotImplementedError

    def find(self, uri: str) -> Provision | None:
        """The provision with the given `/id/` URI, if any."""
        raise NotImplementedError
