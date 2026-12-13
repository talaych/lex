"""The legislation model: one version of one item of legislation.

`LegislationMetadata` holds everything about an item except its text, and `Legislation` adds the
provision tree and the notes that the text refers to. The other classes here are the pieces of
the metadata: classification, version, dates, related and associated documents, and EU-specific
data. The metadata mirrors the CLML metadata block; the field comments name the source of each
value.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, computed_field

from model.content import Block, Citation, Resource
from model.effects import Effect
from model.extent import Extent
from model.identity import LegislationId
from model.provision import Content, Provision, Status
from model.registry import Category


class SourceKind(StrEnum):
    """The kind of source that the body of a document was built from."""

    CLML = "clml"
    PDF_TEXT = "pdf_text"  # the text layer of a PDF, read directly
    PDF_VISION = "pdf_vision"  # a transcription of the PDF's page images by a vision model

    @property
    def rank(self) -> int:
        """Returns how far the kind is to be trusted: CLML above a transcription above a layer."""
        return _RANK[self]

    def supersedes(self, other: SourceKind) -> bool:
        """Reports whether a body from this kind replaces one from `other`.

        A kind replaces a lower-ranked one, and itself, but never a higher-ranked one, so a
        body from a vision model is not replaced by one built from the text layer.

        Args:
            other: The kind of the body that is already held.

        Returns:
            True if this kind may replace `other`.
        """
        return self.rank >= other.rank


_RANK = {SourceKind.PDF_TEXT: 0, SourceKind.PDF_VISION: 1, SourceKind.CLML: 2}


class Source(BaseModel):
    """Where a document's body came from.

    It records enough to tell whether the source has changed (`content_hash`) and how far the
    body can be trusted (`kind`, `ocr_layer`, `transcriber`).
    """

    model_config = ConfigDict(frozen=True)

    kind: SourceKind
    url: str
    retrieved_at: dt.datetime | None = None
    content_hash: str | None = None  # of the raw source bytes
    schema_version: str | None = None  # CLML `SchemaVersion`
    # `PDF_TEXT` only: whether the text layer is character recognition laid over page images, as
    # in a scanned print, and so liable to recognition errors. False for a PDF made from a word
    # processor or typesetter.
    ocr_layer: bool | None = None
    # `PDF_VISION` only: the identifier of the model that transcribed the pages.
    transcriber: str | None = None


class DocumentStatus(StrEnum):
    """Whether the document is the item as made or enacted, a revised version, or a draft.

    The values are those of the CLML `DocumentStatus` attribute.
    """

    FINAL = "final"
    REVISED = "revised"
    DRAFT = "draft"
    PROPOSED = "proposed"


class MinorType(StrEnum):
    """The subclass of a piece of secondary legislation.

    The values are those of the CLML `DocumentMinorType` attribute.
    """

    ORDER = "order"
    REGULATION = "regulation"
    RULE = "rule"
    SCHEME = "scheme"
    RESOLUTION = "resolution"
    UNKNOWN = "unknown"


class Classification(BaseModel):
    """The classification of a document: its category, main type, minor type and status.

    A field is None when the source gives no value, or gives one that is not a known value. An
    unknown value is reported as drift. The exception is `main_type`, which keeps any value that
    the source gives.
    """

    model_config = ConfigDict(frozen=True)

    category: Category | None = None
    # CLML `DocumentMainType` as written, e.g. "UnitedKingdomPublicGeneralAct". It is kept even
    # when the registry does not know it; `model.registry.type_for_clml` maps it to a registered
    # type.
    main_type: str | None = None
    minor_type: MinorType | None = None  # secondary legislation only
    status: DocumentStatus | None = None


class AlternativeNumber(BaseModel):
    """A number that the item has in another series.

    The series can be regnal, commencement, legal, Scottish, N.I. or Welsh.
    """

    model_config = ConfigDict(frozen=True)

    category: str  # CLML `Category`: Regnal, C, L, S, NI, W
    value: str


class VersionInfo(BaseModel):
    """The version of the item that this document is."""

    model_config = ConfigDict(frozen=True)

    # The original version is "enacted" (primary), "made" (secondary) or "adopted" (EU). A revised
    # version is labelled by its start date, and a version with no start date "latest".
    label: str
    valid_from: dt.date | None = None  # `dct:valid`, else the root `RestrictStartDate`
    # The root `RestrictEndDate`, else the date of the `isReplacedBy` link when it is after
    # `valid_from`. None does not imply the latest version.
    valid_to: dt.date | None = None
    replaces: str | None = None  # label of the previous version
    replaced_by: str | None = None


class Moment(BaseModel):
    """A date with an optional time of day, as recorded in the metadata."""

    model_config = ConfigDict(frozen=True)

    date: dt.date
    time: dt.time | None = None


class LaidBefore(StrEnum):
    """The body that a document is laid before.

    The values are those of the CLML `Laid/@Class` attribute.
    """

    UK_PARLIAMENT = "UnitedKingdomParliament"
    SCOTTISH_PARLIAMENT = "ScottishParliament"
    WELSH_PARLIAMENT = "WelshParliament"
    WELSH_ASSEMBLY = "WelshAssembly"  # the Welsh Parliament's predecessor
    NORTHERN_IRELAND_ASSEMBLY = "NorthernIrelandAssembly"


class Laid(BaseModel):
    """One laying of the document before a legislature."""

    model_config = ConfigDict(frozen=True)

    moment: Moment
    laid_before: LaidBefore | None = None


class Dates(BaseModel):
    """The dates recorded in the metadata."""

    model_config = ConfigDict(frozen=True)

    enacted: dt.date | None = None  # primary legislation; EU adoption
    made: Moment | None = None  # secondary legislation
    laid: list[Laid] = Field(default_factory=list)
    coming_into_force: list[Moment] = Field(default_factory=list)
    # What an instrument prints about its coming into force when that is not one date: words that
    # give none (`Coming into force in accordance with article 1(2)`), or dates that apply to
    # different provisions, as printed. `coming_into_force` holds the dates that are given.
    coming_into_force_text: str | None = None
    sifted: Moment | None = None
    resolution: dt.date | None = None
    royal_presence: dt.date | None = None
    # The dates were read from the front page of the item's PDF, as its metadata has none
    # (`model.legislation.pdf.dates`); legislation.gov.uk does not record them for the item.
    printed: bool = False


class Relation(StrEnum):
    """How another item relates to this one."""

    SUPERSEDES = "supersedes"
    SUPERSEDED_BY = "superseded_by"
    CORRECTS = "corrects"
    CORRECTED_BY = "corrected_by"


class Related(BaseModel):
    """A link from this item to another item.

    The link says whether the other item supersedes or is superseded by this one, or corrects or
    is corrected by it. It names the other item by `uri` and, where given, by type, year, number
    and title.
    """

    model_config = ConfigDict(frozen=True)

    relation: Relation
    uri: str | None = None
    doc_type: str | None = None
    year: str | None = None
    number: str | None = None
    isbn: str | None = None
    title: str | None = None
    alt_numbers: list[AlternativeNumber] = Field(default_factory=list)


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
    """A document that is linked to the item.

    It can be an explanatory note, impact assessment, PDF rendition, correction slip or other
    document. `kind` says which, and `attached_to` says whether it accompanies the item or its
    explanatory note.
    """

    model_config = ConfigDict(frozen=True)

    kind: AssociatedKind
    attached_to: AttachedTo = AttachedTo.ITEM
    uri: str
    title: str | None = None
    date: dt.date | None = None
    revised: dt.date | None = None  # for revised PDFs: date of the latest amendment included
    size: int | None = None  # the file size in bytes, as the metadata gives it
    bilingual: bool = False  # the one document holds English and Welsh text
    print_version: bool | None = None  # PDF alternatives: print-ready, or not; None if not stated
    # Impact assessments: the stage of the legislation it relates to, the department that made it,
    # and its own year and number.
    stage: str | None = None
    department: str | None = None
    year: str | None = None
    number: str | None = None
    # `Type` of an `OtherDocument`, as written. The schema does not define it. It is `signlang`
    # for a video in British Sign Language.
    type: str | None = None

    @property
    def is_file(self) -> bool:
        """Returns whether `uri` names a file, such as a PDF, and not a resource of the site.

        The last segment of a file's address has an extension.
        """
        return "." in self.uri.rsplit("/", 1)[-1]

    @property
    def has_xml(self) -> bool:
        """Returns whether this is an explanatory notes resource that has an XML form.

        The metadata lists the notes resource of an item with the `DocumentURI` of the notes when
        the site serves them as XML, and with only the `IdURI` otherwise, as for a stub that points
        to a PDF or for notes in HTML. The parser keeps the `DocumentURI` in preference, so the
        two are told apart by the `/id/` segment that only an `IdURI` has. The result is derived
        from `uri`, not stored, so it adds nothing to the model's JSON or to a fingerprint.
        """
        return (
            self.kind is AssociatedKind.EXPLANATORY_NOTE
            and self.attached_to is AttachedTo.ITEM
            and not self.is_file
            and "/id/" not in self.uri
        )


class CommentaryType(StrEnum):
    """The type of a commentary, as in the CLML `Commentary/@Type` attribute."""

    F = "F"  # amendment, with authority to change the text
    I = "I"  # coming into force  # noqa: E741
    C = "C"  # change in application without a change to the text
    M = "M"  # year and number of an Act or instrument mentioned in the text
    E = "E"  # geographical extent
    P = "P"  # power exercised
    X = "X"  # other information


class Commentary(BaseModel):
    """An editorial note on a provision.

    It is held once, in `Legislation.commentaries`, and referred to by id from the text.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    type: CommentaryType | None = None  # None if the source gives no readable `Type`
    raw_type: str | None = None  # the `Type` as written, when it is not a `CommentaryType`
    source: str | None = None  # CLML `Source`: where the note comes from, e.g. "EU"
    content: list[Block] = Field(default_factory=list)
    # The attributes that any element may have and that have no field here (`lang`, `space`,
    # `base`, `AltVersionRefs`), as written.
    attrs: dict[str, str] = Field(default_factory=dict)


class Footnote(BaseModel):
    """A footnote, held once in `Legislation.footnotes` and referred to by id from the text.

    Its content is blocks. A `Division` that it holds, which the schema allows, is a provision.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    number: str | None = None
    content: list[Content] = Field(default_factory=list)
    attrs: dict[str, str] = Field(default_factory=dict)  # as for `Commentary.attrs`


class MarginNote(BaseModel):
    """A note printed in the margin of an enacted text, usually a citation.

    It is held once, in `Legislation.margin_notes`, and referred to by id from the text.
    """

    model_config = ConfigDict(frozen=True)

    id: str
    content: list[Block] = Field(default_factory=list)
    attrs: dict[str, str] = Field(default_factory=dict)  # as for `Commentary.attrs`


class InForceStatus(StrEnum):
    """Whether an EU item is in force, and by which legislation it was repealed if not.

    The values are those of the CLML `DocumentCurrentStatus/InForce` attribute.
    """

    IN_FORCE = "true"
    UK_REPEALED = "UKRepealed"
    EU_REPEALED = "EURepealed"
    UK_EU_REPEALED = "UKEURepealed"


class CurrentStatus(BaseModel):
    """The `DocumentCurrentStatus` of an item.

    It says whether UK legislation has amended the item and whether the item is in force. A field
    is None when the source does not state it. A `uk_amended` of false is stated by the source
    and is never inferred.
    """

    model_config = ConfigDict(frozen=True)

    uk_amended: bool | None = None
    in_force: InForceStatus | None = None


class AlternativeName(BaseModel):
    """A name by which a treaty is also known.

    The `slug` is the form of the name that the site accepts in a URL, such as
    `treaty-of-maastricht`.
    """

    model_config = ConfigDict(frozen=True)

    slug: str  # CLML `AlternativeName/@Value`
    name: str | None = None  # CLML `AlternativeName/@Name`: the name as written, e.g. "TEU"


class Treaty(BaseModel):
    """A treaty under which the EU made an item, as listed in the EUR-Lex authority table."""

    model_config = ConfigDict(frozen=True)

    title: str | None = None
    code: str | None = None  # the entry in the authority table, e.g. "TFEU_2008"


class Creator(BaseModel):
    """An institution that created an EU item, as listed in the EUR-Lex authority table."""

    model_config = ConfigDict(frozen=True)

    label: str | None = None
    uri: str | None = None


class Subject(BaseModel):
    """A subject classification of an EU item.

    `scheme` is `EuroVoc`, `SubjectMatter` or `DirectoryCode`. The same label can occur under
    several schemes.
    """

    model_config = ConfigDict(frozen=True)

    label: str | None = None
    uri: str | None = None
    scheme: str | None = None


class EUMetadata(BaseModel):
    """The metadata that only EU-origin documents have."""

    model_config = ConfigDict(frozen=True)

    celex: str | None = None
    eli: str | None = None
    cellar: str | None = None
    official_journal: str | None = None
    alternative_names: list[AlternativeName] = Field(default_factory=list)  # treaties only
    treaties: list[Treaty] = Field(default_factory=list)
    created_by: list[Creator] = Field(default_factory=list)
    subjects: list[Subject] = Field(default_factory=list)
    eurlex_modified: dt.datetime | None = None
    alternative_title: str | None = None  # the short form of the title, e.g. without the subject
    raw_notice_xml: str | None = None  # the EUR-Lex document notice, unparsed


class CitingItem(BaseModel):
    """An item that cites this one, with the commentaries that say how.

    The site adds this to the metadata of an item that it does not hold, to list the items that
    cite it. A `Commentary` here has its `Ref` as `id` and holds no `source`.
    """

    model_config = ConfigDict(frozen=True)

    uri: str  # CLML `Citation/@URI`
    title: str  # CLML `Citation/@Title`
    commentaries: list[Commentary] = Field(default_factory=list)


class ProvisionLink(BaseModel):
    """A provision that the metadata lists by URI, with its title when the metadata gives one."""

    model_config = ConfigDict(frozen=True)

    uri: str  # the `/id/` URI of the provision
    title: str | None = None


class LegislationMetadata(BaseModel):
    """Everything about a document except its text.

    It is available even when the source has no text, in which case `has_text` is false.
    """

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    classification: Classification = Field(
        description=(
            "`category` (`primary`, `secondary`, `euretained`) and `status`: `final` is the"
            " item as made or enacted, `revised` has the site's later changes applied."
        )
    )
    # The year in the metadata, which for an item with a regnal-year id is still a calendar year.
    # None when the metadata gives none that is valid and the id has none either.
    year: int | None = Field(None, description="The calendar year, also for a regnal-era Act.")
    number: str
    alt_numbers: list[AlternativeNumber] = Field(
        default_factory=list, description="Numbers in other series, such as `W. 2` or `S. 59`."
    )
    isbn: str | None = None
    # CLML `DepartmentCode`: the department's domestic serial number, printed on the first page
    # of secondary legislation.
    department_code: str | None = None

    title: str
    description: str | None = Field(None, description="The long title.")
    subjects: list[str] = Field(default_factory=list)
    language: str = "en"

    version: VersionInfo = Field(
        description=(
            "The version held, which is the latest: `label` is `enacted`, `made` or `adopted` for"
            " the original, else the date the current text is valid from."
        )
    )
    dates: Dates = Field(
        default_factory=Dates,
        description="`enacted` or `made`, `laid` and `coming_into_force`, as the source has them.",
    )
    # The document's overall extent.
    extent: Extent | None = Field(
        None,
        description=(
            "Where the item as a whole extends, the union of its provisions' extents: read a"
            " provision's own `extent`. Null is unknown, not UK-wide."
        ),
    )
    # CLML root `Status`: why the document as a whole is not in force, e.g. repealed. Empty when
    # the root states none. It is not the `DocumentStatus` of the classification. Written to JSON
    # in sorted order.
    status: Annotated[frozenset[Status], PlainSerializer(sorted, when_used="json")] = Field(
        frozenset(),
        description=(
            "Why the whole text is not in force (`Repealed`...), if the source says: empty does"
            " not show that it is in force. See `currency`."
        ),
    )
    # The territories it applies in, if stated.
    territorial_application: Extent | None = Field(
        None, description="Where the item applies, if stated: not the same as `extent`."
    )
    modified: dt.date | None = Field(
        None, description="When legislation.gov.uk last changed its record."
    )
    related: list[Related] = Field(default_factory=list)
    associated: list[AssociatedDocument] = Field(default_factory=list)
    unapplied_effects: list[Effect] = Field(default_factory=list)
    eu: EUMetadata | None = None
    current_status: CurrentStatus | None = None  # CLML `DocumentCurrentStatus`
    # CLML Dublin Core elements (`dc:`, `dct:`) not read into another field, such as `publisher`,
    # `creator`, `contributor`, `date`, `source`, `rights`, `type` and `format`: texts by local name.
    dublin_core: dict[str, list[str]] = Field(default_factory=dict)
    # CLML `Citations`: the items that cite this one, which the site lists for an item that it does
    # not hold.
    cited_by: list[CitingItem] = Field(default_factory=list)
    # CLML `ConfersPower` and `BlanketAmendment`: the provisions that confer power to make
    # secondary legislation and that make a blanket amendment. The provisions carry the same flags.
    confers_power: list[ProvisionLink] = Field(default_factory=list)
    blanket_amendments: list[ProvisionLink] = Field(default_factory=list)
    # Attributes of the root element, and of the elements that hold the text and the notes, that
    # have no field here, as written. The root's are by name (`AltDates`, `ValidDates`,
    # `ConfersPower`, `BlanketAmendment`, `AltVersionRefs`, `id`, `space`, `base`). The others
    # have the name of the element in front, such as `Primary.id` or `Footnotes.lang`.
    attrs: dict[str, str] = Field(default_factory=dict)

    source: Source = Field(
        description=(
            "What the text was made from: `kind` `clml`, `pdf_text` or `pdf_vision` (a model's"
            " transcription; `transcriber`), `retrieved_at`, and for a PDF `ocr_layer`, whether"
            " its text is recognition over scanned images. A PDF copy has no extent, dates,"
            " status or notes and may contain errors."
        )
    )
    # False when the source holds metadata only (e.g. a PDF-only item).
    has_text: bool = Field(
        description="False if the source holds metadata only: the item has no text here."
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def revised(self) -> bool | None:
        """Whether the text is a revised version, with the changes made since the item was made.

        False for the original version (`classification.status` `final`): its text is as enacted,
        made or adopted, and no later amendment, repeal or revocation is applied to it. The
        `unapplied_effects` may still list the changes that have been recorded. None if the
        source does not say.
        """
        match self.classification.status:
            case DocumentStatus.REVISED:
                return True
            case DocumentStatus.FINAL:
                return False
            case _:
                return None


class Legislation(LegislationMetadata):
    """One version of an item of legislation, with its text.

    It adds to the metadata the provision tree (`body`) and the commentaries, footnotes, margin
    notes, resources and citation lists that the text refers to by id.
    """

    # Top-level provisions in document order (prelims, body, schedules, appendices, notes).
    body: list[Provision] = Field(default_factory=list)
    commentaries: dict[str, Commentary] = Field(default_factory=dict)
    footnotes: dict[str, Footnote] = Field(default_factory=dict)
    margin_notes: dict[str, MarginNote] = Field(default_factory=dict)
    # The files that images and included documents in the text refer to, by id.
    resources: dict[str, Resource] = Field(default_factory=dict)
    # The lists of citations (`CitationList`) by id. They come from the `CitationLists` block,
    # which the schema keeps although the guide calls it defunct. A run in the text that holds
    # `Ref` to a list is a `Marked` run with the mark `citationlistref`.
    citation_lists: dict[str, list[Citation]] = Field(default_factory=dict)

    def walk(self, *, variants: bool = True) -> Iterator[Provision]:
        """Yields every provision of the document in document order.

        Args:
            variants: Whether to include concurrent variants; see `Provision.walk`.

        Yields:
            Each provision of each top-level provision's subtree.
        """
        for provision in self.body:
            yield from provision.walk(variants=variants)

    def find(self, uri: str) -> Provision | None:
        """Returns the provision with the given `/id/` URI, or None if there is none.

        Concurrent variants are not searched, so where variants share a URI the main variant is
        the one returned.

        Args:
            uri: The `/id/` URI of the provision, as held in `Provision.uri`.

        Returns:
            The matching provision, or None.
        """
        return next((p for p in self.walk(variants=False) if p.uri == uri), None)
