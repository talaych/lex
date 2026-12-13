"""Conversion of the metadata of a CLML document.

The `ukm:Metadata` block mixes Dublin Core elements (`dc:`, `dct:`) and Atom links with `ukm:`
elements. The `ukm:` elements are found in three places:

* Directly in `Metadata`: supersession and the lists of associated documents.
* In one class element (`PrimaryMetadata`, `SecondaryMetadata` or `EUMetadata`):
  classification, numbers, department code, dates, unapplied effects, current status and EU
  identifiers.
* For secondary legislation, corrections, in either of the above.

`MetadataParser` reads these, together with the attributes of the root element that describe
the item, into the parts of a `LegislationMetadata`. The module also holds the small helpers
`class_metadata`, `ukm_value` and `english_text`, which the parser uses to find the class element
and read values from it.
"""

from __future__ import annotations

import datetime as dt
import re
from enum import Enum
from typing import TYPE_CHECKING, TypeVar

from lxml import etree
from lxml.etree import _Element

from model.clml.xml import (
    ATOM,
    DC,
    DCT,
    UKM,
    check_attributes,
    check_children,
    child_text,
    children,
    element_text,
    find_first,
    flag,
    last_segment,
    local,
    parse_date,
    parse_extent,
    parse_value,
)
from model.effects import Effect, InForce, ProvisionRef, RefKind
from model.extent import Extent
from model.identity import LegislationId, normalise_uri
from model.legislation import (
    AlternativeName,
    AlternativeNumber,
    AssociatedDocument,
    AssociatedKind,
    AttachedTo,
    CitingItem,
    Classification,
    Creator,
    CurrentStatus,
    Dates,
    DocumentStatus,
    EUMetadata,
    InForceStatus,
    Laid,
    LaidBefore,
    MinorType,
    Moment,
    ProvisionLink,
    Related,
    Relation,
    Subject,
    Treaty,
    VersionInfo,
)
from model.legislation.clml.prelims import long_title, printed_dates, real_text
from model.provision import Status
from model.registry import Category, UnknownDocumentType, type_for_clml

if TYPE_CHECKING:
    from model.legislation.clml.parser import Parser

_DCT_REL = "http://purl.org/dc/terms/"
_E = TypeVar("_E", bound=Enum)

_CLASS_ELEMENTS = ("PrimaryMetadata", "SecondaryMetadata", "EUMetadata")

# `ukm:` children of `Metadata` that hold lists of associated documents, and what each lists.
_ASSOCIATED_KINDS = {
    "Alternatives": AssociatedKind.ALTERNATIVE,
    "CorrectionSlips": AssociatedKind.CORRECTION_SLIP,
    "ImpactAssessments": AssociatedKind.IMPACT_ASSESSMENT,
    "ExplanatoryDocuments": AssociatedKind.EXPLANATORY_DOCUMENT,
    "TranspositionNotes": AssociatedKind.TRANSPOSITION_NOTE,
    "TablesOfOrigins": AssociatedKind.TABLE_OF_ORIGINS,
    "TablesOfDestinations": AssociatedKind.TABLE_OF_DESTINATIONS,
    "PolicyEqualityStatements": AssociatedKind.POLICY_EQUALITY_STATEMENT,
    "UKRPCOpinions": AssociatedKind.UKRPC_OPINION,
    "OrdersInCouncil": AssociatedKind.ORDER_IN_COUNCIL,
    "CodesOfPractice": AssociatedKind.CODE_OF_PRACTICE,
    "CodesOfConduct": AssociatedKind.CODE_OF_CONDUCT,
    "OtherDocuments": AssociatedKind.OTHER,
}

# The `ukm:` names that are read, or deliberately not modelled, in `Metadata` (`_METADATA_KNOWN`)
# and in the class element (`_CLASS_KNOWN`). `check_vocabulary` reports any other `ukm:` child to
# drift. The Dublin Core and Atom vocabularies are not checked.
#
# Of the Dublin Core elements, `dc:title`, `dc:description`, `dc:subject`, `dc:language`,
# `dc:modified`, `dc:identifier`, `dct:valid` and `dct:alternative` are read into fields of their
# own (`_DUBLIN_CORE_READ`), and `parse_dublin_core` collects every other one. Of the Atom links,
# `replaces` and `isReplacedBy` are read. The rest are not modelled: the links to other versions
# (one version of each item is kept), to the formats of the document and to its navigation pages
# (which follow from the identity).
_METADATA_KNOWN = {
    *_CLASS_ELEMENTS,
    *_ASSOCIATED_KINDS,
    "Notes",
    "Supersedes",
    "SupersededBy",
    "Correction",
    "ConfersPower",  # the provisions that confer power
    "BlanketAmendment",  # the provisions that make a blanket amendment
    "Statistics",  # counts that the site derives from the text
}
_CLASS_KNOWN = {
    "DocumentClassification",
    "Year",
    "Number",
    "ISBN",
    "AlternativeNumber",
    "EnactmentDate",
    "Made",
    "Laid",
    "ComingIntoForce",
    "Sifted",
    "Resolution",
    "RoyalPresence",
    "UnappliedEffects",
    "Correction",
    "Citations",
    "DepartmentCode",
    "DocumentCurrentStatus",
    "EURLexIdentifiers",
    "EURLexModified",
    # When the site downloaded, converted and imported an EU document. They change whenever the
    # document is imported again and say nothing about the item.
    "EURLexExtracted",
    "XMLGenerated",
    "XMLImported",
    "EURLexMetadata",
    "Name",  # the slug of a treaty, which is the number of its id
    "AlternativeName",
    "Treaty",
    "CreatedBy",
    "Subject",
}

# The label of the original (`final`) version of an item, by CLML category.
_ORIGINAL_LABELS = {
    Category.PRIMARY: "enacted",
    Category.SECONDARY: "made",
    Category.EU_RETAINED: "adopted",
}
# The label for each last segment of `DocumentURI` that names the original version. It is used only
# when the category is unreadable. `created` is the segment for ministerial orders and church
# instruments, which are secondary legislation.
_URI_ORIGINAL_LABELS = {
    "enacted": "enacted",
    "made": "made",
    "created": "made",
    "adopted": "adopted",
}
# The attributes of a `Note` that are read.
_NOTE_READ = {"IdURI", "DocumentURI"}
# The identifiers that the EUR-Lex identifiers element can hold.
_EU_IDENTIFIERS = {"CELEX", "ELI", "Cellar", "OfficialJournal"}
# The letters of "same as affected", the value that an effects extent can take instead of regions.
_DUBLIN_CORE_READ = {
    DC + name for name in ("title", "description", "subject", "language", "identifier", "modified")
} | {DCT + name for name in ("valid", "alternative")}
_NOT_LETTERS = re.compile(r"[^a-z]")
_SAME_AS_AFFECTED = "sameasaffected"


_SUPERSEDED_CHILDREN = {"title", "DocumentMainType", "Year", "Number", "ISBN", "AlternativeNumber"}

# Attributes of an associated document that are read. `TitleWelsh`, the Welsh title, is left out.
# An `OtherDocument` may also have a `Type`, which the schema does not define.
_DOCUMENT_READ = {
    "URI",
    "Title",
    "Date",
    "Revised",
    "Size",
    "Language",
    "Print",
    "Stage",
    "Department",
    "Year",
    "Number",
}

_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
_WELSH = "cy"

# Attributes of `UnappliedEffect` that are read (`_EFFECT_READ`) and that are left out on purpose
# (`_EFFECT_SKIPPED`). The class, year and number of each item are parts of its URI. `URI` holds
# an earlier effect id and is not the identifier of the effect. `Row` and `Index` locate the
# effect in the spreadsheet it was loaded from. `Affected` and `Affecting` hold the message that
# the site gives when it cannot name an item. The schema defines `Affected` in the error
# namespace, but documents write both without a prefix.
_EFFECT_READ = {
    "EffectId",
    "Type",
    "TypeNotes",
    "RequiresApplied",
    "RequiresWelshApplied",
    "AffectedURI",
    "AffectedProvisions",
    "AffectedExtent",
    "AffectedEffectsExtent",
    "AffectedTerritorialApplication",
    "AffectingURI",
    "AffectingProvisions",
    "AffectingExtent",
    "AffectingEffectsExtent",
    "AffectingTerritorialApplication",
    "Notes",
    "Comments",
    "AppendedCommentary",
    "SuggestedCommentary",
    "affectingLegislation",
    "Affected",
    "Affecting",
    "AffectingRoyalAssent",
    "AffectingCommencementSections",
    "AffectedExtentSections",
    "AffectingExtentSections",
    "Created",
    "Modified",
    "AppliedModified",
    "WelshAppliedModified",
    "New",
    "NewRandomSeq",
}
_EFFECT_SKIPPED = {
    "URI",
    "Row",
    "Index",
    "AffectedClass",
    "AffectedYear",
    "AffectedNumber",
    "AffectingClass",
    "AffectingYear",
    "AffectingNumber",
}
_EFFECT_CHILDREN = {
    "AffectedProvisions",
    "AffectingProvisions",
    "Commenced",
    "AffectedTitle",
    "AffectingTitle",
    "Savings",
    "CommencementAuthority",
    "InForceDates",
}
_IN_FORCE_READ = {
    "Date",
    "Prospective",
    "Applied",
    "WelshApplied",
    "Qualification",
    "OtherQualification",
    "Comments",
    "Notes",
    "AppendedCommentary",
    "CommencingURI",
}
_IN_FORCE_SKIPPED = {"CommencingClass", "CommencingYear", "CommencingNumber", "AffectingClass"}
# Attributes of a `Section` that are read. `Ref` is the hyphenated form of the last part of the
# `URI`. The attributes in the error namespace, which share the names `Ref`, `Start` and `End`,
# hold the message "Section missing in legislation" and always go with `Missing`.
_SECTION_ATTRIBUTES = {
    "Ref",
    "URI",
    "FoundRef",
    "Missing",
    "Extent",
    "ExtentStatus",
    "StartDate",
    "StartDateStatus",
}
# Attributes of a `SectionRange` that are read. `Start`, `End`, `URI` and `UpTo` repeat the `Ref`
# and `URI` of its two sections, which are read instead.
_RANGE_ATTRIBUTES = {
    "Start",
    "End",
    "URI",
    "UpTo",
    "FoundStart",
    "FoundEnd",
    "MissingStart",
    "MissingEnd",
    "Missing",
}
# Attributes of a `Citation` in an effect that are read. `Class`, `Year` and `Number` are parts of
# its `URI`.
_CITATION_ATTRIBUTES = {"URI", "Title", "Class", "Year", "Number"}


class MetadataParser:
    """Converts the `ukm:Metadata` block of a CLML document into the parts of its metadata.

    The `Parser` calls these methods to assemble a `LegislationMetadata`. Most take the class
    element (`PrimaryMetadata`, `SecondaryMetadata` or `EUMetadata`), which `class_metadata`
    finds and which is None when the document has none. In that case they return empty results.

    Anything that is unfamiliar or unreadable is reported to drift and left out.

    Attributes:
        parser: The parser that owns this converter.
        drift: The collector that receives unfamiliar content. It is the parser's.
    """

    def __init__(self, parser: Parser) -> None:
        """Creates the converter.

        Args:
            parser: The parser that owns it.
        """
        self.parser = parser
        self.drift = parser.drift

    def check_vocabulary(self, metadata: _Element, class_element: _Element | None) -> None:
        """Reports `ukm:` elements that the conversion neither reads nor knowingly skips.

        Both `Metadata` and the class element are checked. Dublin Core, Atom and the content of
        the EUR-Lex notice are not, since they are large vocabularies that are only partly used.

        Args:
            metadata: The `ukm:Metadata` element.
            class_element: The class element, or None if the document has none.
        """
        for child in children(metadata):
            if child.tag.startswith(UKM) and local(child) not in _METADATA_KNOWN:
                self.drift.unknown_element(local(child), "Metadata")
        if class_element is not None:
            for child in children(class_element):
                if child.tag.startswith(UKM) and local(child) not in _CLASS_KNOWN:
                    self.drift.unknown_element(local(child), local(class_element))

    def parse_classification(self, class_element: _Element | None) -> Classification:
        """Parses the `DocumentClassification` of the class element.

        This reads the `DocumentCategory`, `DocumentMainType`, `DocumentMinorType` and
        `DocumentStatus`. A category, minor type or status outside the known set is reported to
        drift and read as None. A main type that the registry does not know is reported and kept
        as written.

        Args:
            class_element: The class element, or None.

        Returns:
            The classification. All its fields are None if there is no class element.
        """
        node = None if class_element is None else class_element.find(UKM + "DocumentClassification")

        def member(enum: type[_E], name: str) -> _E | None:
            return parse_value(enum, ukm_value(node, name), name, "Value", self.drift)

        main_type = ukm_value(node, "DocumentMainType")
        if main_type is not None:
            try:
                type_for_clml(main_type)
            except UnknownDocumentType:
                self.drift.bad_value("DocumentMainType", "Value", main_type)
        return Classification(
            category=member(Category, "DocumentCategory"),
            main_type=main_type,
            minor_type=member(MinorType, "DocumentMinorType"),
            status=member(DocumentStatus, "DocumentStatus"),
        )

    def parse_title(self, metadata: _Element) -> str:
        """Returns the English `dc:title`, or an empty string, reported to drift, if there is none.

        Args:
            metadata: The `ukm:Metadata` element.
        """
        title = english_text(metadata, DC + "title")
        if title is None:
            self.drift.bad_value("title", "text", "")
        return title or ""

    def parse_description(self, metadata: _Element, prelims: _Element | None) -> str | None:
        """Returns the long title of an Act, or the description of an instrument, or None.

        The long title is the prelims' `LongTitle`, which the site shows. The English
        `dc:description` is used when the prelims have none. Dots, which mark repealed text, do
        not count as a long title or a description.

        Args:
            metadata: The `ukm:Metadata` element.
            prelims: The prelims of the text, or None.
        """
        return long_title(prelims) or real_text(english_text(metadata, DC + "description"))

    def parse_dublin_core(self, metadata: _Element) -> dict[str, list[str]]:
        """Collects the Dublin Core elements that no other field holds.

        Every `dc:` and `dct:` child of `Metadata` is kept except those in `_DUBLIN_CORE_READ`
        and those tagged Welsh. A blank element is left out.

        Args:
            metadata: The `ukm:Metadata` element.

        Returns:
            The texts of the elements by local name, in document order, such as
            `{"publisher": ["Statute Law Database"]}`.
        """
        found: dict[str, list[str]] = {}
        for node in children(metadata):
            if not node.tag.startswith((DC, DCT)) or node.tag in _DUBLIN_CORE_READ:
                continue
            if node.get(_XML_LANG) != _WELSH and (text := element_text(node)):
                found.setdefault(local(node), []).append(text)
        return found

    def parse_status(self, raw: str | None, tag: str) -> frozenset[Status]:
        """Parses a `Status` attribute, which holds whitespace-separated values.

        Args:
            raw: The attribute value, or None if it is absent.
            tag: The name of the element that held it, for the drift report.

        Returns:
            The values that are known. Each other value is reported to drift and left out.
        """
        found = set()
        for token in (raw or "").split():
            try:
                found.add(Status(token))
            except ValueError:
                self.drift.bad_value(tag, "Status", token)
        return frozenset(found)

    def parse_cited_by(self, class_element: _Element | None) -> list[CitingItem]:
        """Parses the `Citations` of the class element: the items that cite this one.

        Each `Citation` keeps its `URI` and `Title` and the commentaries that it holds. A
        `Citation` without a `URI` is reported to drift and skipped, as is a child of `Citations`
        that is not a `Citation`.

        Args:
            class_element: The class element, or None.

        Returns:
            The citing items, in document order.
        """
        block = None if class_element is None else class_element.find(UKM + "Citations")
        if block is None:
            return []
        check_attributes(block, (), self.drift)
        out: list[CitingItem] = []
        for node in children(block):
            if local(node) != "Citation":
                self.drift.unknown_element(local(node), "Citations")
                continue
            check_attributes(node, ("URI", "Title"), self.drift)
            uri = node.get("URI")
            if not uri:
                self.drift.bad_value("Citation", "URI", "")
                continue
            commentaries = []
            for child in children(node):
                if local(child) == "Commentary" and child.tag.startswith(UKM):
                    commentaries.append(
                        self.parser.annotations.parse_commentary(child, {"Ref": "id"})
                    )
                else:
                    self.drift.unknown_element(local(child), "Citation")
            out.append(
                CitingItem(
                    uri=normalise_uri(uri), title=node.get("Title") or "", commentaries=commentaries
                )
            )
        return out

    def parse_provision_links(self, metadata: _Element, name: str) -> list[ProvisionLink]:
        """Parses the `ConfersPower` or `BlanketAmendment` elements of `Metadata`.

        Each names a provision by its `IdURI` and may give its `title`. One without an `IdURI` is
        reported to drift and skipped.

        Args:
            metadata: The `ukm:Metadata` element.
            name: The element name, `ConfersPower` or `BlanketAmendment`.

        Returns:
            The provisions, in document order.
        """
        out: list[ProvisionLink] = []
        for node in metadata.iterchildren(UKM + name):
            check_attributes(node, ("IdURI", "title"), self.drift)
            check_children(node, (), self.drift)
            uri = node.get("IdURI")
            if not uri:
                self.drift.bad_value(name, "IdURI", "")
                continue
            out.append(ProvisionLink(uri=normalise_uri(uri), title=node.get("title") or None))
        return out

    def parse_current_status(self, class_element: _Element | None) -> CurrentStatus | None:
        """Parses the `DocumentCurrentStatus` of the class element.

        Args:
            class_element: The class element, or None.

        Returns:
            The status, or None if the class element has no `DocumentCurrentStatus`.
        """
        node = None if class_element is None else class_element.find(UKM + "DocumentCurrentStatus")
        if node is None:
            return None
        check_children(node, {"UKAmended", "InForce"}, self.drift)
        return CurrentStatus(
            uk_amended=self._read_optional_flag(ukm_value(node, "UKAmended"), "UKAmended", "Value"),
            in_force=parse_value(
                InForceStatus, ukm_value(node, "InForce"), "InForce", "Value", self.drift
            ),
        )

    def parse_version(
        self, root: _Element, metadata: _Element, classification: Classification
    ) -> VersionInfo:
        """Parses which version of the item the document is, and the interval it covers.

        The interval starts at `dct:valid`, or at the root `RestrictStartDate` if there is no
        `dct:valid`. For an item that was revised in the Statute Law Database, the root dates are
        not updated when a provision is amended, so `dct:valid` is the more reliable of the two. It
        ends at the root `RestrictEndDate`, or else at the date of the `isReplacedBy` link if that
        is later than the start. A stale link, which a version that has not been replaced can
        carry, names an earlier date and is not used. The links to the neighbouring versions
        come from the `replaces` and `isReplacedBy` Atom links.

        The label of the original version is the same for every request of an item. It follows
        the category: `enacted` for primary legislation, `made` for secondary legislation and
        `adopted` for retained EU legislation. The version is original if the status is `final`.
        Where the status is unreadable, a `DocumentURI` that ends in `enacted`, `made`, `created`
        or `adopted` says that it is. Where the category is unreadable, that word gives the label
        (`created` gives `made`). Any other version is labelled with the date on which it starts,
        and `latest` if it has none. The date in the `DocumentURI` of a dated version is the date
        that was requested. It can fall inside a longer version, so it is not used.

        Args:
            root: The root `Legislation` element.
            metadata: The `ukm:Metadata` element.
            classification: The classification of the document, from `parse_classification`.

        Returns:
            The version label and interval.
        """
        start = parse_date(
            root.get("RestrictStartDate"), "Legislation", "RestrictStartDate", self.drift
        )
        end = parse_date(root.get("RestrictEndDate"), "Legislation", "RestrictEndDate", self.drift)
        valid = parse_date(child_text(metadata, DCT + "valid"), "valid", "text", self.drift)
        valid_from = valid or start
        replaced_by = _link_label(metadata, "isReplacedBy")
        replaces = _link_label(metadata, "replaces")
        return VersionInfo(
            label=self._version_label(root, classification, valid_from),
            valid_from=valid_from,
            valid_to=end or _date_after(replaced_by, valid_from),
            replaces=None if _is_date_on(replaces, valid_from, later=True) else replaces,
            replaced_by=None if _is_date_on(replaced_by, valid_from, later=False) else replaced_by,
        )

    def _version_label(
        self, root: _Element, classification: Classification, valid_from: dt.date | None
    ) -> str:
        """Returns the label of a version, by the rules in `parse_version`."""
        suffix = last_segment(root.get("DocumentURI"))
        status = classification.status
        if status is DocumentStatus.FINAL or (status is None and suffix in _URI_ORIGINAL_LABELS):
            category = classification.category
            label = _ORIGINAL_LABELS.get(category) if category else None
            label = label or _URI_ORIGINAL_LABELS.get(suffix)
            if label:
                return label
            self.drift.bad_value("DocumentCategory", "Value", "")
        return "latest" if valid_from is None else valid_from.isoformat()

    def parse_dates(self, class_element: _Element | None, prelims: _Element | None) -> Dates:
        """Parses the dates in the class element.

        These are the dates of enactment, making, laying, commencement, sifting, resolution and
        royal presence. A date that is missing or unreadable is left out. An instrument whose
        metadata gives no laying, or no coming into force, has it from the prelims where they
        print a date (`printed_dates`). What the prelims print about the coming into force that
        is not one date is kept as `coming_into_force_text`.

        Args:
            class_element: The class element, or None.
            prelims: The prelims of the text, or None.

        Returns:
            The dates. All its fields are empty if there is no class element and no prelims date.
        """
        printed = printed_dates(prelims)
        if class_element is None:
            return Dates(
                laid=printed.laid,
                coming_into_force=printed.coming_into_force,
                coming_into_force_text=printed.coming_into_force_text,
            )

        def moment(name: str) -> Moment | None:
            node = class_element.find(UKM + name)
            return None if node is None else self._read_moment(node)

        def day(name: str) -> dt.date | None:
            node = class_element.find(UKM + name)
            return None if node is None else parse_date(node.get("Date"), name, "Date", self.drift)

        laid = []
        for node in class_element.iterchildren(UKM + "Laid"):
            when = self._read_moment(node)
            if when is not None:
                laid_before = parse_value(
                    LaidBefore, node.get("Class"), "Laid", "Class", self.drift
                )
                laid.append(Laid(moment=when, laid_before=laid_before))
        in_force = []
        for node in class_element.iterfind(f"{UKM}ComingIntoForce/{UKM}DateTime"):
            when = self._read_moment(node)
            if when is not None:
                in_force.append(when)
        return Dates(
            enacted=day("EnactmentDate"),
            made=moment("Made"),
            laid=laid or printed.laid,
            coming_into_force=in_force or printed.coming_into_force,
            coming_into_force_text=printed.coming_into_force_text,
            sifted=moment("Sifted"),
            resolution=day("Resolution"),
            royal_presence=day("RoyalPresence"),
        )

    @staticmethod
    def parse_alt_numbers(class_element: _Element | None) -> list[AlternativeNumber]:
        """Parses the `AlternativeNumber` children of an element.

        An alternative number with no category or no value is skipped.

        Args:
            class_element: The element that holds the alternative numbers, which is the class
                element or a `Supersedes` element. It may be None.

        Returns:
            The alternative numbers, in document order.
        """
        if class_element is None:
            return []
        numbers = []
        for node in class_element.iterchildren(UKM + "AlternativeNumber"):
            category, value = node.get("Category"), node.get("Value")
            if category and value:
                numbers.append(AlternativeNumber(category=category, value=value))
        return numbers

    def parse_related(self, metadata: _Element, class_element: _Element | None) -> list[Related]:
        """Parses the links to other items: `Supersedes`, `SupersededBy` and `Correction`.

        `Correction` is declared inside the class element but occurs there or in `Metadata`, so
        both are searched. A correction with a missing or unknown `Type` is reported and skipped.
        Attributes and children that are not read are reported to drift. The `Class`, `Year` and
        `Number` (or `ISBN`) of a correction name the other item, so they give its `/id/` URI. The
        number is written without leading zeros there, and as written in `number`.

        Args:
            metadata: The `ukm:Metadata` element.
            class_element: The class element, or None.

        Returns:
            The links, with the supersession links first.
        """
        related = []
        for name, relation in (
            ("Supersedes", Relation.SUPERSEDES),
            ("SupersededBy", Relation.SUPERSEDED_BY),
        ):
            for node in metadata.iterchildren(UKM + name):
                check_attributes(node, {"URI"}, self.drift)
                check_children(node, _SUPERSEDED_CHILDREN, self.drift)
                related.append(
                    Related(
                        relation=relation,
                        uri=node.get("URI"),
                        doc_type=ukm_value(node, "DocumentMainType"),
                        year=ukm_value(node, "Year"),
                        number=ukm_value(node, "Number"),
                        isbn=ukm_value(node, "ISBN"),
                        title=child_text(node, DC + "title"),
                        alt_numbers=self.parse_alt_numbers(node),
                    )
                )
        # `Correction` is declared inside the class element but appears there or in `Metadata`.
        corrections = list(metadata.iterchildren(UKM + "Correction"))
        if class_element is not None:
            corrections += class_element.iterchildren(UKM + "Correction")
        kinds = {"corrects": Relation.CORRECTS, "correctedBy": Relation.CORRECTED_BY}
        for node in corrections:
            kind = kinds.get(node.get("Type") or "")
            if kind is None:
                self.drift.bad_value("Correction", "Type", node.get("Type") or "")
                continue
            check_attributes(node, {"Type", "Class", "Year", "Number", "ISBN"}, self.drift)
            check_children(node, {"identifier", "DocumentMainType", "Year", "Number"}, self.drift)
            doc_type = node.get("Class") or ukm_value(node, "DocumentMainType")
            year = node.get("Year") or ukm_value(node, "Year")
            number = node.get("Number") or ukm_value(node, "Number")
            isbn = node.get("ISBN")
            related.append(
                Related(
                    relation=kind,
                    uri=self._correction_uri(doc_type, year, number, isbn)
                    or child_text(node, DC + "identifier"),
                    doc_type=doc_type,
                    year=year,
                    number=number,
                    isbn=isbn,
                )
            )
        return related

    def parse_associated(self, metadata: _Element) -> list[AssociatedDocument]:
        """Parses the lists of associated documents in `Metadata`.

        The lists cover explanatory notes, correction slips, PDF alternatives, impact assessments
        and other documents. Each list becomes documents of the matching kind, with these
        exceptions:

        * Inside `Notes`, the alternatives are renditions of the explanatory note, so they have
          kind `EXPLANATORY_NOTE`, and the correction slips are attached to the note.
        * A `Note` is the notes resource of the item. It is listed as an explanatory note, with
          its `DocumentURI`, or its `IdURI` where it has no `DocumentURI`. Only notes that the
          site serves as XML have a `DocumentURI` (`AssociatedDocument.has_xml`).
        * A list under an unfamiliar name has kind `OTHER` if every entry has a `URI`.
          `check_vocabulary` reports the name.

        Welsh-language documents are skipped. A `Mixed` document holds both languages and is
        kept. Attributes that are not read are reported to drift.

        Args:
            metadata: The `ukm:Metadata` element.

        Returns:
            The documents, in document order.
        """
        documents: list[AssociatedDocument] = []

        def collect(container: _Element, kind: AssociatedKind, attached_to: AttachedTo) -> None:
            for node in children(container):
                if node.get("Language") == "Welsh":
                    continue
                document = self._parse_document(node, kind, attached_to)
                if document is not None:
                    documents.append(document)

        for container in children(metadata):
            if not container.tag.startswith(UKM):
                continue
            name = local(container)
            if name == "Notes":
                for inner in children(container):
                    if local(inner) == "Note":
                        note = self._parse_note(inner)
                        if note is not None:
                            documents.append(note)
                    elif local(inner) == "Alternatives":
                        collect(inner, AssociatedKind.EXPLANATORY_NOTE, AttachedTo.ITEM)
                    elif local(inner) == "CorrectionSlips":
                        collect(inner, AssociatedKind.CORRECTION_SLIP, AttachedTo.EXPLANATORY_NOTE)
                    else:
                        self.drift.unknown_element(local(inner), "Notes")
            elif name in _ASSOCIATED_KINDS:
                collect(container, _ASSOCIATED_KINDS[name], AttachedTo.ITEM)
            elif name not in _METADATA_KNOWN and _is_document_list(container):
                collect(container, AssociatedKind.OTHER, AttachedTo.ITEM)
        return documents

    def parse_unapplied_effects(self, class_element: _Element | None) -> list[Effect]:
        """Parses the effects that have not yet been applied to the text.

        Each `UnappliedEffect` in the class element's `UnappliedEffects` becomes an `Effect`. An
        element with no `EffectId`, or with no affecting or affected `URI`, is reported to drift
        and skipped. The `URI` attribute is not an identifier of the effect, so it is not a
        substitute for the `EffectId`. Attributes and children that are not read are also
        reported.

        An `AffectedEffectsExtent` or `AffectingEffectsExtent` of "Same as affected" is read as a
        flag, not as an extent. The provisions that an effect names are read as `ProvisionRef`s.

        Args:
            class_element: The class element, or None.

        Returns:
            The effects, in document order.
        """
        if class_element is None:
            return []
        effects = []
        for node in class_element.iterfind(f"{UKM}UnappliedEffects/{UKM}UnappliedEffect"):
            effect_id = node.get("EffectId")
            affected, affecting = node.get("AffectedURI"), node.get("AffectingURI")
            missing = [
                name
                for name, value in (
                    ("EffectId", effect_id),
                    ("AffectedURI", affected),
                    ("AffectingURI", affecting),
                )
                if not value
            ]
            if missing:
                for name in missing:
                    self.drift.bad_value("UnappliedEffect", name, "")
                continue
            check_attributes(node, _EFFECT_READ | _EFFECT_SKIPPED, self.drift)
            check_children(node, _EFFECT_CHILDREN, self.drift)

            affected_effects_extent, affected_same = self._read_effects_extent(
                node, "AffectedEffectsExtent"
            )
            affecting_effects_extent, affecting_same = self._read_effects_extent(
                node, "AffectingEffectsExtent"
            )
            effects.append(
                Effect(
                    effect_id=effect_id,
                    type=node.get("Type") or "",
                    required_applied=flag(
                        node.get("RequiresApplied"),
                        "UnappliedEffect",
                        "RequiresApplied",
                        self.drift,
                    ),
                    requires_welsh_applied=self._read_optional_flag(
                        node.get("RequiresWelshApplied"), "UnappliedEffect", "RequiresWelshApplied"
                    ),
                    affected_uri=affected,
                    affected_title=english_text(node, UKM + "AffectedTitle"),
                    affected_provisions=node.get("AffectedProvisions") or "",
                    affected_provision_refs=self._read_provisions(node, "AffectedProvisions"),
                    affecting_uri=affecting,
                    affecting_title=english_text(node, UKM + "AffectingTitle"),
                    affecting_provisions=node.get("AffectingProvisions") or "",
                    affecting_provision_refs=self._read_provisions(node, "AffectingProvisions"),
                    affecting_legislation=node.get("affectingLegislation") or None,
                    affected_error=node.get("Affected") or None,
                    affecting_error=node.get("Affecting") or None,
                    affecting_royal_assent=parse_date(
                        node.get("AffectingRoyalAssent"),
                        "UnappliedEffect",
                        "AffectingRoyalAssent",
                        self.drift,
                    ),
                    affecting_commencement_sections=node.get("AffectingCommencementSections")
                    or None,
                    affected_extent_sections=node.get("AffectedExtentSections") or None,
                    affecting_extent_sections=node.get("AffectingExtentSections") or None,
                    affected_extent=self._read_extent(node, "AffectedExtent"),
                    affected_effects_extent=affected_effects_extent,
                    affected_effects_same_as_affected=affected_same,
                    affected_territorial_application=self._read_extent(
                        node, "AffectedTerritorialApplication"
                    ),
                    affecting_extent=self._read_extent(node, "AffectingExtent"),
                    affecting_effects_extent=affecting_effects_extent,
                    affecting_effects_same_as_affected=affecting_same,
                    affecting_territorial_application=self._read_extent(
                        node, "AffectingTerritorialApplication"
                    ),
                    in_force=[
                        self._parse_in_force(item)
                        for item in node.iterfind(f"{UKM}InForceDates/{UKM}InForce")
                    ],
                    commenced=self._read_provisions(node, "Commenced"),
                    commencement_authority=self._read_provisions(node, "CommencementAuthority"),
                    savings=self._read_provisions(node, "Savings"),
                    notes=node.get("Notes") or None,
                    comments=node.get("Comments") or None,
                    type_notes=node.get("TypeNotes") or None,
                    appended_commentary=node.get("AppendedCommentary") or None,
                    suggested_commentary=node.get("SuggestedCommentary") or None,
                    created=self._read_timestamp(node, "Created"),
                    modified=self._read_timestamp(node, "Modified"),
                    applied_modified=self._read_timestamp(node, "AppliedModified"),
                    welsh_applied_modified=self._read_timestamp(node, "WelshAppliedModified"),
                    new=flag(node.get("New"), "UnappliedEffect", "New", self.drift),
                    new_random_seq=parse_value(
                        int, node.get("NewRandomSeq"), "UnappliedEffect", "NewRandomSeq", self.drift
                    ),
                )
            )
        return effects

    def parse_eu(self, metadata: _Element) -> EUMetadata | None:
        """Parses the metadata that is specific to EU legislation.

        An identifier that occurs more than once keeps its first value, and the later ones are
        reported to drift. The EUR-Lex notice uses its own unprefixed vocabulary, so it is kept as
        an XML string.

        Args:
            metadata: The `ukm:Metadata` element.

        Returns:
            The EU metadata, or None if the document is not of EU origin.
        """
        block = metadata.find(UKM + "EUMetadata")
        if block is None:
            return None
        notice = block.find(UKM + "EURLexMetadata")
        modified = block.find(UKM + "EURLexModified")
        identifiers = self._read_eu_identifiers(block.find(UKM + "EURLexIdentifiers"))
        name = ukm_value(block, "Name")
        if name is not None and name != self.parser.work.number:
            self.drift.bad_value("Name", "Value", name)
        return EUMetadata(
            alternative_title=child_text(metadata, DCT + "alternative"),
            celex=identifiers.get("CELEX"),
            eli=identifiers.get("ELI"),
            cellar=identifiers.get("Cellar"),
            official_journal=identifiers.get("OfficialJournal"),
            alternative_names=[
                AlternativeName(slug=slug, name=node.get("Name"))
                for node in self._eu_nodes(block, "AlternativeName", {"Value", "Name"})
                if (slug := _value(node))
            ],
            treaties=[
                Treaty(title=node.get("Title"), code=node.get("Code"))
                for node in self._eu_nodes(block, "Treaty", {"Title", "Code"})
            ],
            created_by=[
                Creator(label=node.get("Label"), uri=node.get("URI"))
                for node in self._eu_nodes(block, "CreatedBy", {"Label", "URI"})
            ],
            subjects=[
                Subject(label=node.get("Label"), uri=node.get("URI"), scheme=node.get("Scheme"))
                for node in self._eu_nodes(block, "Subject", {"Label", "URI", "Scheme"})
            ],
            eurlex_modified=(
                None
                if modified is None
                else parse_value(
                    dt.datetime.fromisoformat,
                    modified.get("Date"),
                    local(modified),
                    "Date",
                    self.drift,
                )
            ),
            raw_notice_xml=(
                None
                if notice is None
                else etree.tostring(notice, encoding="unicode", with_tail=False)
            ),
        )

    def _eu_nodes(self, block: _Element, name: str, known: set[str]) -> list[_Element]:
        """Returns the `ukm:` children `name` of the EU class element, checking their attributes."""
        nodes = list(block.iterchildren(UKM + name))
        for node in nodes:
            check_attributes(node, known, self.drift)
        return nodes

    def _read_eu_identifiers(self, identifiers: _Element | None) -> dict[str, str | None]:
        """Reads the `EURLexIdentifiers` element into the value of each identifier by name.

        Each name keeps its first value. A repeated name and a name that is not an identifier are
        reported to drift.
        """
        found: dict[str, str | None] = {}
        for node in () if identifiers is None else children(identifiers):
            name = local(node)
            if name not in _EU_IDENTIFIERS:
                self.drift.unknown_element(name, "EURLexIdentifiers")
            elif name in found:
                self.drift.bad_value(name, "Value", node.get("Value") or "")
            else:
                found[name] = _value(node)
        return found

    def _read_moment(self, element: _Element) -> Moment | None:
        """Reads the `Date` attribute of an element, with its optional `Time`, or returns None."""
        tag = local(element)
        date = parse_date(element.get("Date"), tag, "Date", self.drift)
        if date is None:
            return None
        return Moment(
            date=date,
            time=parse_value(dt.time.fromisoformat, element.get("Time"), tag, "Time", self.drift),
        )

    def _parse_document(
        self, node: _Element, kind: AssociatedKind, attached_to: AttachedTo
    ) -> AssociatedDocument | None:
        """Reads one associated document, or reports it and returns None if it has no `URI`."""
        tag = local(node)
        uri = node.get("URI")
        if not uri:
            self.drift.bad_value(tag, "URI", "")
            return None
        known = _DOCUMENT_READ | {"TitleWelsh"} | ({"Type"} if tag == "OtherDocument" else set())
        check_attributes(node, known, self.drift)
        language = node.get("Language")
        if language not in (None, "Mixed"):
            self.drift.bad_value(tag, "Language", language)
        return AssociatedDocument(
            kind=kind,
            attached_to=attached_to,
            uri=uri,
            title=node.get("Title"),
            date=parse_date(node.get("Date"), tag, "Date", self.drift),
            revised=parse_date(node.get("Revised"), tag, "Revised", self.drift),
            size=parse_value(int, node.get("Size"), tag, "Size", self.drift),
            bilingual=language == "Mixed",
            print_version=self._read_optional_flag(node.get("Print"), tag, "Print"),
            stage=node.get("Stage"),
            department=node.get("Department"),
            year=node.get("Year"),
            number=node.get("Number"),
            type=node.get("Type") if tag == "OtherDocument" else None,
        )

    def _parse_note(self, node: _Element) -> AssociatedDocument | None:
        """Reads a `Note` as an explanatory note, or reports it and returns None if it has no URI."""
        check_attributes(node, _NOTE_READ, self.drift)
        check_children(node, (), self.drift)
        uri = node.get("DocumentURI") or node.get("IdURI")
        if not uri:
            self.drift.bad_value("Note", "DocumentURI", "")
            return None
        return AssociatedDocument(kind=AssociatedKind.EXPLANATORY_NOTE, uri=uri)

    def _correction_uri(
        self, class_name: str | None, year: str | None, number: str | None, isbn: str | None
    ) -> str | None:
        """Returns the `/id/` URI of the item that a correction names, or None.

        The registry gives the type code of the class. A class that it does not know is reported
        to drift. A number is written without leading zeros, as in the URI of the item. An ISBN
        stands in for the number, as written.
        """
        if number and number.isdecimal():
            number = number.lstrip("0") or "0"
        identifier = number or isbn
        if not (class_name and year and identifier):
            return None
        try:
            code = type_for_clml(class_name).code
        except UnknownDocumentType:
            self.drift.bad_value("Correction", "Class", class_name)
            return None
        return LegislationId(type=code, year=year, number=identifier).id_uri

    def _read_effects_extent(self, node: _Element, attribute: str) -> tuple[Extent | None, bool]:
        """Reads an `AffectedEffectsExtent` or `AffectingEffectsExtent` attribute.

        Both attributes can hold the text "Same as affected" instead of an extent. Real data has
        it with its letters joined by `+`, like an extent, so the letters would read as regions.
        The text is recognised by its letters alone, whatever the spacing and punctuation, and is
        returned as a flag with no extent.

        Returns:
            The extent, and whether the attribute says "same as affected".
        """
        raw = node.get(attribute)
        if raw is not None and _NOT_LETTERS.sub("", raw.lower()) == _SAME_AS_AFFECTED:
            return None, True
        return self._read_extent(node, attribute), False

    def _read_extent(self, node: _Element, attribute: str) -> Extent | None:
        """Reads an extent attribute, or returns None if it is absent."""
        return parse_extent(node.get(attribute), local(node), attribute, self.drift)

    def _read_optional_flag(self, raw: str | None, tag: str, attribute: str) -> bool | None:
        """Reads a `true` or `false` attribute, or returns None if it is absent."""
        return None if raw is None else flag(raw, tag, attribute, self.drift)

    def _read_timestamp(self, node: _Element, attribute: str) -> dt.datetime | None:
        """Reads an ISO date and time attribute, or returns None if it is absent or unreadable."""
        return parse_value(
            dt.datetime.fromisoformat, node.get(attribute), local(node), attribute, self.drift
        )

    def _read_provisions(self, parent: _Element, name: str) -> list[ProvisionRef]:
        """Reads the references in the child `name` of an effect or in-force item.

        The child holds `Section`, `SectionRange` and `Citation` elements in a mixed text. The
        text is not read. A `SectionRange` becomes the references of its two sections, as the
        range start and the range end. An element with no `URI` is reported to drift and left
        out, as is any other child.
        """
        refs = []
        for container in parent.iterchildren(UKM + name):
            check_children(container, {"Section", "SectionRange", "Citation"}, self.drift)
            for item in children(container):
                kind = local(item)
                if kind == "Section":
                    refs += self._read_section(item, RefKind.SECTION)
                elif kind == "SectionRange":
                    refs += self._read_range(item)
                elif kind == "Citation":
                    refs += self._read_citation(item)
        return refs

    def _read_range(self, node: _Element) -> list[ProvisionRef]:
        """Reads a `SectionRange` as its two sections, which are its start and its end.

        The range's `MissingStart`, `MissingEnd` and `Missing`, and its `FoundStart` and
        `FoundEnd`, are taken as the `missing` and `found_ref` of the section that they describe.
        A range without exactly two sections is reported to drift and read as plain sections.
        """
        check_attributes(node, _RANGE_ATTRIBUTES, self.drift)
        check_children(node, {"Section"}, self.drift)
        ends = list(node.iterchildren(UKM + "Section"))
        if len(ends) != 2:
            self.drift.bad_value("SectionRange", "Section", str(len(ends)))
            return [ref for end in ends for ref in self._read_section(end, RefKind.SECTION)]
        refs = []
        for end, kind, edge in zip(
            ends, (RefKind.RANGE_START, RefKind.RANGE_END), ("Start", "End"), strict=True
        ):
            missing = flag(node.get("Missing"), "SectionRange", "Missing", self.drift) or flag(
                node.get("Missing" + edge), "SectionRange", "Missing" + edge, self.drift
            )
            refs += self._read_section(end, kind, missing, node.get("Found" + edge))
        return refs

    def _read_section(
        self, node: _Element, kind: RefKind, missing: bool = False, found_ref: str | None = None
    ) -> list[ProvisionRef]:
        """Reads a `Section` as a reference, or as nothing if it has no `URI`.

        Args:
            node: The `Section`.
            kind: What the reference stands for.
            missing: Whether the range that the section ends says that it is missing.
            found_ref: The `FoundStart` or `FoundEnd` of the range that the section ends, used
                when the section has no `FoundRef` of its own.
        """
        check_attributes(node, _SECTION_ATTRIBUTES, self.drift)
        uri = node.get("URI")
        if not uri:
            self.drift.bad_value("Section", "URI", "")
            return []
        return [
            ProvisionRef(
                kind=kind,
                uri=uri,
                missing=flag(node.get("Missing"), "Section", "Missing", self.drift) or missing,
                found_ref=node.get("FoundRef") or found_ref or None,
                extent=self._read_extent(node, "Extent"),
                extent_status=node.get("ExtentStatus") or None,
                start_date=parse_date(node.get("StartDate"), "Section", "StartDate", self.drift),
                start_date_status=node.get("StartDateStatus") or None,
            )
        ]

    def _read_citation(self, node: _Element) -> list[ProvisionRef]:
        """Reads a `Citation` as a reference, or as nothing if it has no `URI`."""
        check_attributes(node, _CITATION_ATTRIBUTES, self.drift)
        uri = node.get("URI")
        if not uri:
            self.drift.bad_value("Citation", "URI", "")
            return []
        text = "".join(node.itertext()).strip()
        return [
            ProvisionRef(
                kind=RefKind.CITATION, uri=uri, title=node.get("Title") or None, text=text or None
            )
        ]

    def _parse_in_force(self, item: _Element) -> InForce:
        """Reads one `InForce` element of an unapplied effect."""
        check_attributes(item, _IN_FORCE_READ | _IN_FORCE_SKIPPED, self.drift)
        check_children(item, {"CommencingProvisions", "CommencingSavings"}, self.drift)
        return InForce(
            date=parse_date(item.get("Date"), "InForce", "Date", self.drift),
            prospective=flag(item.get("Prospective"), "InForce", "Prospective", self.drift),
            applied=flag(item.get("Applied"), "InForce", "Applied", self.drift),
            welsh_applied=self._read_optional_flag(
                item.get("WelshApplied"), "InForce", "WelshApplied"
            ),
            qualification=item.get("Qualification") or None,
            other_qualification=item.get("OtherQualification") or None,
            comments=item.get("Comments") or None,
            notes=item.get("Notes") or None,
            appended_commentary=item.get("AppendedCommentary") or None,
            commencing_uri=item.get("CommencingURI") or None,
            commencing_provisions=self._read_provisions(item, "CommencingProvisions"),
            commencing_savings=self._read_provisions(item, "CommencingSavings"),
        )


def class_metadata(metadata: _Element) -> _Element | None:
    """Returns the `PrimaryMetadata`, `SecondaryMetadata` or `EUMetadata` child, or None."""
    return find_first(metadata, UKM, _CLASS_ELEMENTS)


def ukm_value(parent: _Element | None, name: str) -> str | None:
    """Returns the `Value` attribute of the `ukm:` child `name`, stripped of surrounding spaces.

    Returns None if `parent` is None, the child is absent or it has no `Value` or a blank one.
    """
    if parent is None:
        return None
    child = parent.find(UKM + name)
    return None if child is None else _value(child)


def _value(element: _Element) -> str | None:
    """Returns the stripped `Value` attribute of an element, or None if it is absent or blank."""
    return (element.get("Value") or "").strip() or None


def _link_label(metadata: _Element, relation: str) -> str | None:
    """Returns the version label named by the Atom link `dct:{relation}`, or None.

    The label is the title of the link, else the last path segment of its address.
    """
    link = metadata.find(f"{ATOM}link[@rel='{_DCT_REL}{relation}']")
    if link is None:
        return None
    return link.get("title") or last_segment(link.get("href")) or None


def _is_document_list(node: _Element) -> bool:
    """Reports whether `node` has children and every one is a document reference with a `URI`."""
    kids = list(children(node))
    return bool(kids) and all(child.get("URI") for child in kids)


def english_text(parent: _Element, tag: str) -> str | None:
    """Returns the text of the first child `tag` that is not tagged Welsh, or None.

    Some elements are repeated for each language. The English one is untagged and the Welsh one is
    tagged `cy`, in either order.

    Args:
        parent: The element that holds the children.
        tag: The qualified name of the children, such as `DC + "title"`.
    """
    for node in parent.iterchildren(tag):
        if node.get(_XML_LANG) != _WELSH and (text := element_text(node)):
            return text
    return None


def _is_date_on(label: str | None, start: dt.date | None, *, later: bool) -> bool:
    """Reports whether `label` reads as a date on the wrong side of `start`.

    With `later` true the date is wrong if it is not before `start`; with it false, if it is not
    after. A label that is not a date, or no start, is never wrong.
    """
    if label is None or start is None:
        return False
    try:
        date = dt.date.fromisoformat(label)
    except ValueError:
        return False
    return date >= start if later else date <= start


def _date_after(label: str | None, start: dt.date | None) -> dt.date | None:
    """Returns the date that `label` reads as, if it is later than `start`, else None."""
    if label is None or start is None:
        return None
    try:
        date = dt.date.fromisoformat(label)
    except ValueError:
        return None
    return date if date > start else None
