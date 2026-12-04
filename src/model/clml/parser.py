"""Entry point of the CLML conversion.

`Parser` converts a whole CLML document into a `Legislation`, converts only its metadata, or
reports whether it has any legislative text. It creates the converter for each layer of the
document and holds the state that they share while a document is converted. The layers are
described in the `model.clml` package docstring.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from lxml import etree
from lxml.etree import _Element

from model.clml.annotations import AnnotationParser
from model.clml.blocks import BlockParser
from model.clml.drift import Drift
from model.clml.inline import InlineParser
from model.clml.metadata import MetadataParser, class_metadata, ukm_value
from model.clml.provisions import CLASS_CONTAINERS, ProvisionParser
from model.clml.xml import (
    DC,
    LEGISLATION,
    UKM,
    check_attributes,
    child_text,
    children,
    element_text,
    find_first,
    local,
    parse_date,
    parse_extent,
    parse_value,
)
from model.extent import Extent
from model.identity import LegislationId
from model.legislation import Legislation, LegislationMetadata, Source, SourceKind

_YEAR = re.compile(r"\d{4}")

# Children of the root other than the metadata and the class container that are known. Any other
# child is reported to drift. `_ROOT_CHILD_READ` holds those that the conversion reads.
_ROOT_CHILD_READ = {
    "Commentaries",  # the notes that amendment markers refer to
    "Footnotes",  # the footnotes that `FootnoteRef` runs refer to
    "MarginNotes",  # the margin notes that `MarginNoteRef` runs refer to
    "Versions",  # alternative versions of provisions, which hold the concurrent variants
}
# Known children that are not converted.
_ROOT_CHILD_SKIPPED = {
    "Contents",  # a table of contents, generated from the structure
    "Resources",  # images and other attached files
}

# Attributes of the root `Legislation` element that are known. Any other attribute is reported to
# drift. `_ROOT_ATTR_READ` holds those that the conversion reads.
_ROOT_ATTR_READ = {
    "DocumentURI",  # the URI of the version served; its last segment labels the version
    "IdURI",  # the stable identifier of the item, which gives the work id
    "SchemaVersion",  # the version of the CLML schema the document was written to
    "RestrictExtent",  # the extent of the version as a whole
    "RestrictStartDate",  # the date the version starts applying
    "RestrictEndDate",  # the date the version stops applying; absent on the latest version
    "TerritorialApplication",  # the territorial application of the version as a whole
}
# Known attributes that are left out on purpose.
_ROOT_ATTR_SKIPPED = {
    "NumberOfProvisions",  # a count that the site derives from the text
    "schemaLocation",  # the namespace of the schema
    "lang",  # the language comes from `dc:language`
}


class Parser:
    """Converts CLML documents into the legislation model.

    A parser creates one converter for each layer of a document and shares its state with them.
    Each layer reaches the others through the parser.

    The state of the document being converted is reset whenever a document is opened. One parser
    can therefore convert any number of documents in turn. Its `drift` accumulates across all of
    them.

    Attributes:
        source: The source that the converted documents are attributed to.
        drift: Collects the elements, attributes and values that the conversion does not
            understand.
        metadata: Converts the metadata block and the root attributes.
        provisions: Converts the structural tree.
        blocks: Converts block content.
        inline: Converts inline content.
        annotations: Converts the commentaries, footnotes and margin notes.
        work: The identity of the document being converted. It is read from the root `IdURI`,
            else from the metadata `dc:identifier`.
        root_extent: The overall extent of the document, from the root `RestrictExtent`.
        versions: The `Versions/Version` elements of the document, by id. They are used to
            resolve `AltVersionRefs` on concurrent provisions.
        resolving: The ids of the `Version` elements being converted. A version that refers to
            itself is not expanded again.
        note_refs: Every reference to a note met so far, as a pair of kind (`commentary`,
            `footnote` or `margin`) and id. They are checked against the note blocks once
            those have been read.
    """

    work: LegislationId
    root_extent: Extent | None
    versions: dict[str, _Element]
    resolving: set[str]
    note_refs: list[tuple[str, str]]

    def __init__(self, source: Source, drift: Drift | None = None) -> None:
        """Creates a parser and one converter for each layer.

        Args:
            source: Where the converted documents come from (CLML, pdf_text, pdf_ocr). It is
                attached to the metadata of each result. When it is a CLML source without a schema
                version, the version of the document is filled in.
            drift: The collector for unfamiliar content. A new one is created when omitted. Pass
                one in to share it between parsers.
        """
        self.source = source
        self.drift = drift if drift is not None else Drift()
        self.metadata = MetadataParser(self)
        self.provisions = ProvisionParser(self)
        self.blocks = BlockParser(self)
        self.inline = InlineParser(self)
        self.annotations = AnnotationParser(self)

    def parse(self, xml: bytes) -> Legislation:
        """Converts the CLML of one version of an item into a `Legislation`.

        The steps are:

        1. Open the document and reset the per-document state.
        2. Read the metadata, and report unknown attributes and children of the root.
        3. Return the metadata alone if the document has no class container (`Primary`,
           `Secondary` or `EURetained`).
        4. Index the `Versions` block.
        5. Convert the class container into the provision tree.
        6. Read the commentaries, footnotes and margin notes.
        7. Report every note reference met on the way that names a note that was not read.
        8. Assemble the `Legislation`.

        Unrecognised elements, attributes and values are reported to `drift`. They are kept as
        fallback nodes where possible and never raise.

        Args:
            xml: The bytes of a CLML document.

        Returns:
            The legislation. When the document has no text, its body is empty and
            `has_text` is false.

        Raises:
            ValueError: If `xml` is not parseable XML, its root is not `Legislation`, it has no
                `ukm:Metadata`, or it has no readable identity.
        """
        root = self._open(xml)
        metadata = self._parse_metadata_block(root)
        self._check_root(root)
        container = _find_class_container(root)
        if container is None:
            return Legislation(**dict(metadata))
        self._index_versions(root)
        body = self.provisions.parse_class_container(container)
        commentaries = self.annotations.parse_commentaries(root)
        footnotes = self.annotations.parse_footnotes(root)
        margin_notes = self.annotations.parse_margin_notes(root)
        self._check_references(
            {"commentary": commentaries, "footnote": footnotes, "margin": margin_notes}
        )
        return Legislation(
            **dict(metadata),
            body=body,
            commentaries=commentaries,
            footnotes=footnotes,
            margin_notes=margin_notes,
        )

    def parse_metadata(self, xml: bytes) -> LegislationMetadata:
        """Converts only the metadata of a CLML document.

        This also serves documents that have no text, such as an item that exists only as a PDF.

        Args:
            xml: The bytes of a CLML document.

        Returns:
            The metadata, in the same form as on a `Legislation` from `parse`.

        Raises:
            ValueError: As for `parse`.
        """
        return self._parse_metadata_block(self._open(xml))

    @staticmethod
    def has_text(xml: bytes) -> bool:
        """Reports whether a document contains legislative text rather than metadata only.

        Args:
            xml: The bytes of a CLML document.

        Returns:
            True if the document has a class container (`Primary`, `Secondary` or `EURetained`).

        Raises:
            ValueError: If `xml` is not parseable XML or its root is not `Legislation`.
        """
        return _find_class_container(_load(xml)) is not None

    def _open(self, xml: bytes) -> _Element:
        """Loads `xml` and resets the per-document state for it.

        The work id is read from the root `IdURI`, else from the metadata `dc:identifier`. The
        overall extent is read from the root `RestrictExtent`. Raises `ValueError` if the
        document cannot be loaded or has no readable identity.
        """
        root = _load(xml)
        identity = root.get("IdURI")
        if not identity:
            identifier = root.find(f"{UKM}Metadata/{DC}identifier")
            identity = "" if identifier is None else identifier.text or ""
        self.work = LegislationId.parse(identity)
        self.root_extent = parse_extent(
            root.get("RestrictExtent"), "Legislation", "RestrictExtent", self.drift
        )
        self.versions = {}
        self.resolving = set()
        self.note_refs = []
        return root

    def _parse_metadata_block(self, root: _Element) -> LegislationMetadata:
        """Assembles the metadata of an opened document.

        Unfamiliar content is reported to `drift` and left out. A CLML source that has no schema
        version gains the `SchemaVersion` of the document. Raises `ValueError` if there is no
        `ukm:Metadata`.
        """
        block = root.find(f"{UKM}Metadata")
        if block is None:
            raise ValueError("document has no ukm:Metadata")
        metadata = self.metadata
        source = self.source
        check_attributes(root, _ROOT_ATTR_READ | _ROOT_ATTR_SKIPPED, self.drift)
        class_block = class_metadata(block)
        metadata.check_vocabulary(block, class_block)
        classification = metadata.parse_classification(class_block)
        if source.kind is SourceKind.CLML and source.schema_version is None:
            source = source.model_copy(update={"schema_version": root.get("SchemaVersion")})
        return LegislationMetadata(
            id=self.work,
            classification=classification,
            year=self._read_year(class_block),
            number=ukm_value(class_block, "Number") or self.work.number,
            alt_numbers=metadata.parse_alt_numbers(class_block),
            isbn=ukm_value(class_block, "ISBN"),
            title=child_text(block, DC + "title") or "",
            description=child_text(block, DC + "description"),
            subjects=[t for e in block.iterchildren(DC + "subject") if (t := element_text(e))],
            language=child_text(block, DC + "language") or "en",
            version=metadata.parse_version(root, block, classification),
            dates=metadata.parse_dates(class_block),
            extent=self.root_extent,
            territorial_application=parse_extent(
                root.get("TerritorialApplication"),
                "Legislation",
                "TerritorialApplication",
                self.drift,
            ),
            modified=parse_date(child_text(block, DC + "modified"), "modified", "text", self.drift),
            related=metadata.parse_related(block, class_block),
            associated=metadata.parse_associated(block),
            unapplied_effects=metadata.parse_unapplied_effects(class_block),
            eu=metadata.parse_eu(block),
            source=source,
            has_text=_find_class_container(root) is not None,
        )

    def _read_year(self, class_block: _Element | None) -> int | None:
        """Reads the metadata `Year`.

        If it is missing or not a four-digit year, the problem is reported to drift and the year
        in the id is used instead. An id in regnal form has no year, so the result is then None.
        """
        raw = ukm_value(class_block, "Year")
        year = parse_value(_calendar_year, raw, "Year", "Value", self.drift)
        if year is not None:
            return year
        if raw is None or not raw.strip():
            self.drift.bad_value("Year", "Value", "")
        return None if self.work.is_regnal else int(self.work.year)

    def _check_root(self, root: _Element) -> None:
        """Reports children of the root that are not the metadata, the text or a known block."""
        for child in children(root):
            name = local(child)
            if (
                child.tag.startswith(LEGISLATION)
                and name not in CLASS_CONTAINERS | _ROOT_CHILD_READ | _ROOT_CHILD_SKIPPED
            ):
                self.drift.unknown_element(name, "Legislation")

    def _index_versions(self, root: _Element) -> None:
        """Indexes the `Versions/Version` elements by id, for `AltVersionRefs` to refer to."""
        versions = root.find(LEGISLATION + "Versions")
        if versions is None:
            return
        for version in children(versions):
            if ident := version.get("id"):
                self.versions[ident] = version

    def _check_references(self, notes: Mapping[str, Mapping[str, Any]]) -> None:
        """Reports references in `note_refs` to notes that the document does not hold.

        Args:
            notes: The notes that were read, by kind (`commentary`, `footnote` or `margin`) and
                then by id.
        """
        for note, ref in self.note_refs:
            if ref not in notes[note]:
                self.drift.dangling_reference("margin note" if note == "margin" else note)


def _load(xml: bytes) -> _Element:
    """Parses `xml` and returns its root element.

    The input is downloaded data, so entities are not resolved, DTDs are not loaded and the
    network is not used. Raises `ValueError` if `xml` is not well-formed (empty, truncated or not
    UTF-8, say) or its root is not `Legislation`.
    """
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        root = etree.fromstring(xml, parser)
    except etree.LxmlError as e:
        raise ValueError(f"not parseable XML: {e}") from e
    if root.tag != LEGISLATION + "Legislation":
        raise ValueError(f"not a CLML document: root element is {root.tag}")
    return root


def _find_class_container(root: _Element) -> _Element | None:
    """Returns the `Primary`, `Secondary` or `EURetained` child of the root, or None."""
    return find_first(root, LEGISLATION, CLASS_CONTAINERS)


def _calendar_year(raw: str) -> int:
    """Converts a four-digit year, raising `ValueError` for anything else."""
    if not _YEAR.fullmatch(raw.strip()):
        raise ValueError(raw)
    return int(raw)
