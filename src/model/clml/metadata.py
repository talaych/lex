"""Conversion of the metadata of a CLML document.

The `ukm:Metadata` block mixes Dublin Core elements (`dc:`, `dct:`) and Atom links with `ukm:`
elements. The `ukm:` elements are found in three places:

* Directly in `Metadata`: supersession and the lists of associated documents.
* In one class element (`PrimaryMetadata`, `SecondaryMetadata` or `EUMetadata`):
  classification, numbers, dates, unapplied effects and EU identifiers.
* For secondary legislation, corrections, in either of the above.

`MetadataParser` reads these, together with the attributes of the root element that describe
the item, into the parts of a `LegislationMetadata`. The module also holds the small helpers
`class_metadata` and `ukm_value`, which the parser uses to find the class element and read values
from it.
"""

from __future__ import annotations

import datetime as dt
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
from model.effects import Effect, InForce
from model.extent import Extent
from model.legislation import (
    AlternativeNumber,
    AssociatedDocument,
    AssociatedKind,
    AttachedTo,
    Classification,
    Dates,
    DocumentStatus,
    EUMetadata,
    Laid,
    LaidBefore,
    MinorType,
    Moment,
    Related,
    Relation,
    VersionInfo,
)
from model.registry import Category, UnknownDocumentType, type_for_clml

if TYPE_CHECKING:
    from model.clml.parser import Parser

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
_METADATA_KNOWN = {
    *_CLASS_ELEMENTS,
    *_ASSOCIATED_KINDS,
    "Notes",
    "Supersedes",
    "SupersededBy",
    "Correction",
    "ConfersPower",  # per-provision flags, also carried on the provisions themselves
    "BlanketAmendment",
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
    "DepartmentCode",
    "Citations",  # commentary on citations, duplicated in the Commentaries block
    "DocumentCurrentStatus",  # derived from the effects
    "EURLexIdentifiers",
    "EURLexModified",
    "EURLexExtracted",
    "XMLGenerated",
    "XMLImported",
    "EURLexMetadata",
    "Treaty",
    "CreatedBy",
    "Subject",
}

# Version labels of the original (not revised) form of an item, as the last segment of its URI.
_ORIGINAL_LABELS = {"enacted", "made", "adopted"}
# The label of a `final` document whose URI does not name the version, by category. Any other
# category is labelled `enacted`.
_FINAL_LABELS: dict[Category | None, str] = {
    Category.SECONDARY: "made",
    Category.EU_RETAINED: "adopted",
}


_SUPERSEDED_CHILDREN = {"title", "DocumentMainType", "Year", "Number", "ISBN", "AlternativeNumber"}

# Attributes of an associated document that are read. `TitleWelsh`, the Welsh title, is left out.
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

# Attributes of `UnappliedEffect` that are read (`_EFFECT_READ`) and that are left out on purpose
# (`_EFFECT_SKIPPED`). The class, year and number of each item are parts of its URI. `URI` is an
# obsolete effect id. `Row` and `Index` locate the effect in the spreadsheet it was loaded from.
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
    "Created",
    "Modified",
    "AppliedModified",
    "WelshAppliedModified",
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
_SECTION_ATTRIBUTES = {"Ref", "URI", "FoundRef", "Missing"}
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
        `DocumentStatus`. A value outside the known set is reported to drift and read as None.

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
                main_type = None
        return Classification(
            category=member(Category, "DocumentCategory"),
            main_type=main_type,
            minor_type=member(MinorType, "DocumentMinorType"),
            status=member(DocumentStatus, "DocumentStatus"),
        )

    def parse_version(
        self, root: _Element, metadata: _Element, classification: Classification
    ) -> VersionInfo:
        """Parses which version of the item the document is, and the interval it covers.

        The interval starts at the root `RestrictStartDate`, or at `dct:valid` if the root has
        none. It ends at the root `RestrictEndDate`. The links to the neighbouring versions come
        from the `replaces` and `isReplacedBy` Atom links.

        The label is chosen by the first rule that applies:

        1. The last segment of `DocumentURI`, if it is `enacted`, `made` or `adopted`.
        2. For a `final` document, `made` for secondary legislation, `adopted` for retained EU
           legislation and `enacted` otherwise.
        3. The date on which the version starts.
        4. `latest`.

        The date in the `DocumentURI` of a dated version is the date that was requested. It can
        fall inside a longer version, so it is not used.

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
        valid_from = start or valid

        suffix = last_segment(root.get("DocumentURI"))
        if suffix in _ORIGINAL_LABELS:
            label = suffix
        elif classification.status is DocumentStatus.FINAL:
            label = _FINAL_LABELS.get(classification.category, "enacted")
        elif valid_from is not None:
            label = valid_from.isoformat()
        else:
            label = "latest"
        return VersionInfo(
            label=label,
            valid_from=valid_from,
            valid_to=end,
            replaces=_link_label(metadata, "replaces"),
            replaced_by=_link_label(metadata, "isReplacedBy"),
        )

    def parse_dates(self, class_element: _Element | None) -> Dates:
        """Parses the dates in the class element.

        These are the dates of enactment, making, laying, commencement, sifting, resolution and
        royal presence. A date that is missing or unreadable is left out.

        Args:
            class_element: The class element, or None.

        Returns:
            The dates. All its fields are empty if there is no class element.
        """
        if class_element is None:
            return Dates()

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
            laid=laid,
            coming_into_force=in_force,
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
        Attributes and children that are not read are reported to drift.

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
            related.append(
                Related(
                    relation=kind,
                    uri=child_text(node, DC + "identifier"),
                    doc_type=node.get("Class") or ukm_value(node, "DocumentMainType"),
                    year=node.get("Year") or ukm_value(node, "Year"),
                    number=node.get("Number") or ukm_value(node, "Number"),
                    isbn=node.get("ISBN"),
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
        * The `Notes` element itself only says that notes exist, so it is not listed.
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
                    if local(inner) == "Alternatives":
                        collect(inner, AssociatedKind.EXPLANATORY_NOTE, AttachedTo.ITEM)
                    elif local(inner) == "CorrectionSlips":
                        collect(inner, AssociatedKind.CORRECTION_SLIP, AttachedTo.EXPLANATORY_NOTE)
            elif name in _ASSOCIATED_KINDS:
                collect(container, _ASSOCIATED_KINDS[name], AttachedTo.ITEM)
            elif name not in _METADATA_KNOWN and _is_document_list(container):
                collect(container, AssociatedKind.OTHER, AttachedTo.ITEM)
        return documents

    def parse_unapplied_effects(self, class_element: _Element | None) -> list[Effect]:
        """Parses the effects that have not yet been applied to the text.

        Each `UnappliedEffect` in the class element's `UnappliedEffects` becomes an `Effect`. Its
        id is the `EffectId`, or else the last segment of its `URI`. An element with no id, or
        with no affecting or affected `URI`, is reported to drift and skipped. Attributes and
        children that are not read are also reported.

        An `AffectingEffectsExtent` of "Same as affected" is read as a flag, not as an extent.

        Args:
            class_element: The class element, or None.

        Returns:
            The effects, in document order.
        """
        if class_element is None:
            return []
        effects = []
        for node in class_element.iterfind(f"{UKM}UnappliedEffects/{UKM}UnappliedEffect"):
            effect_id = node.get("EffectId") or last_segment(node.get("URI"))
            affected, affecting = node.get("AffectedURI"), node.get("AffectingURI")
            if not (effect_id and affected and affecting):
                self.drift.bad_value("UnappliedEffect", "EffectId", effect_id or "")
                continue
            check_attributes(node, _EFFECT_READ | _EFFECT_SKIPPED, self.drift)
            check_children(node, _EFFECT_CHILDREN, self.drift)

            affecting_effects_extent, same_as_affected = self._read_effects_extent(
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
                    affected_title=_read_title(node, "AffectedTitle"),
                    affected_provisions=node.get("AffectedProvisions") or "",
                    affected_provision_uris=self._read_provision_uris(node, "AffectedProvisions"),
                    affecting_uri=affecting,
                    affecting_title=_read_title(node, "AffectingTitle"),
                    affecting_provisions=node.get("AffectingProvisions") or "",
                    affecting_provision_uris=self._read_provision_uris(node, "AffectingProvisions"),
                    affected_extent=self._read_extent(node, "AffectedExtent"),
                    affected_effects_extent=self._read_extent(node, "AffectedEffectsExtent"),
                    affected_territorial_application=self._read_extent(
                        node, "AffectedTerritorialApplication"
                    ),
                    affecting_extent=self._read_extent(node, "AffectingExtent"),
                    affecting_effects_extent=affecting_effects_extent,
                    affecting_effects_same_as_affected=same_as_affected,
                    affecting_territorial_application=self._read_extent(
                        node, "AffectingTerritorialApplication"
                    ),
                    in_force=[
                        self._parse_in_force(item)
                        for item in node.iterfind(f"{UKM}InForceDates/{UKM}InForce")
                    ],
                    commencement_authority=self._read_provision_uris(node, "CommencementAuthority"),
                    savings=self._read_provision_uris(node, "Savings"),
                    notes=node.get("Notes") or None,
                    comments=node.get("Comments") or None,
                    type_notes=node.get("TypeNotes") or None,
                    appended_commentary=node.get("AppendedCommentary") or None,
                    created=self._read_timestamp(node, "Created"),
                    modified=self._read_timestamp(node, "Modified"),
                    applied_modified=self._read_timestamp(node, "AppliedModified"),
                    welsh_applied_modified=self._read_timestamp(node, "WelshAppliedModified"),
                )
            )
        return effects

    def parse_eu(self, metadata: _Element) -> EUMetadata | None:
        """Parses the metadata that is specific to EU legislation.

        The EUR-Lex notice uses its own unprefixed vocabulary, so it is kept as an XML string.

        Args:
            metadata: The `ukm:Metadata` element.

        Returns:
            The EU metadata, or None if the document is not of EU origin.
        """
        block = metadata.find(UKM + "EUMetadata")
        if block is None:
            return None
        identifiers = block.find(UKM + "EURLexIdentifiers")
        notice = block.find(UKM + "EURLexMetadata")
        modified = block.find(UKM + "EURLexModified")
        return EUMetadata(
            alternative_title=child_text(metadata, DCT + "alternative"),
            celex=ukm_value(identifiers, "CELEX"),
            eli=ukm_value(identifiers, "ELI"),
            cellar=ukm_value(identifiers, "Cellar"),
            official_journal=ukm_value(identifiers, "OfficialJournal"),
            treaties=[
                title
                for node in block.iterchildren(UKM + "Treaty")
                if (title := node.get("Title") or node.get("Code"))
            ],
            created_by=[
                label
                for node in block.iterchildren(UKM + "CreatedBy")
                if (label := node.get("Label"))
            ],
            subjects=[
                label
                for node in block.iterchildren(UKM + "Subject")
                if (label := node.get("Label"))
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
        check_attributes(node, _DOCUMENT_READ | {"TitleWelsh"}, self.drift)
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
        )

    def _read_effects_extent(self, node: _Element, attribute: str) -> tuple[Extent | None, bool]:
        """Reads an `...EffectsExtent` attribute.

        The text "Same as affected" is stored with its letters joined by `+`, like an extent. It
        is recognised and returned as a flag, with no extent.

        Returns:
            The extent, and whether the attribute says "same as affected".
        """
        raw = node.get(attribute)
        if raw is not None and raw.replace("+", "").replace(" ", "").lower() == "sameasaffected":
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

    def _read_provision_uris(self, effect: _Element, name: str) -> list[str]:
        """Returns the `URI` of every `Section` in the child `name` of an effect or in-force item.

        The two ends of a `SectionRange` are included. Other content is reported to drift.
        """
        uris = []
        for parent in effect.iterchildren(UKM + name):
            check_children(parent, {"Section", "SectionRange"}, self.drift)
            for item in children(parent):
                if local(item) == "Section":
                    check_attributes(item, _SECTION_ATTRIBUTES, self.drift)
                elif local(item) == "SectionRange":
                    check_attributes(item, _RANGE_ATTRIBUTES, self.drift)
                    for end in item.iterchildren(UKM + "Section"):
                        check_attributes(end, _SECTION_ATTRIBUTES, self.drift)
            uris += [s.get("URI") or "" for s in parent.iter(UKM + "Section") if s.get("URI")]
        return uris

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
            commencing_provisions=self._read_provision_uris(item, "CommencingProvisions"),
            commencing_savings=self._read_provision_uris(item, "CommencingSavings"),
        )


def class_metadata(metadata: _Element) -> _Element | None:
    """Returns the `PrimaryMetadata`, `SecondaryMetadata` or `EUMetadata` child, or None."""
    return find_first(metadata, UKM, _CLASS_ELEMENTS)


def ukm_value(parent: _Element | None, name: str) -> str | None:
    """Returns the `Value` attribute of the `ukm:` child `name`.

    Returns None if `parent` is None, the child is absent or it has no `Value`.
    """
    if parent is None:
        return None
    child = parent.find(UKM + name)
    return None if child is None else child.get("Value")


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


def _read_title(effect: _Element, name: str) -> str | None:
    """Returns the English text of the child `name`, or None.

    The titles (`AffectedTitle` and `AffectingTitle`) are repeated for each language, and the
    Welsh one is skipped.
    """
    for node in effect.iterchildren(UKM + name):
        if node.get(_XML_LANG) != "cy" and (text := element_text(node)):
            return text
    return None
