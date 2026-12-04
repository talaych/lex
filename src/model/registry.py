"""Registry of document types: what each legislation.gov.uk type code means.

`REGISTRY` holds one `DocumentType` for each type code, and `get_type` and `type_for_clml` look
types up by code and by CLML `DocumentMainType`. The codes and names come from the type listing
of legislation.gov.uk. The legislature, citation style and category, and whether a type is
legislation at all, are set here.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Mapping

from pydantic import BaseModel, ConfigDict


class Category(StrEnum):
    """Whether legislation is primary, secondary or EU-derived.

    The values are those of the CLML `DocumentCategory` attribute.
    """

    PRIMARY = "primary"
    SECONDARY = "secondary"
    EU_RETAINED = "euretained"


class Legislature(StrEnum):
    """The body that makes a type of legislation.

    The bodies changed over time. They include the English and GB Parliaments that preceded the
    UK Parliament, the Parliament of Northern Ireland (1921 to 1972) and, from 1999, the devolved
    legislatures. The Church and the EU are also listed as legislatures.
    """

    ENGLISH_PARLIAMENT = "english-parliament"
    SCOTTISH_PARLIAMENT_OLD = "old-scottish-parliament"
    GB_PARLIAMENT = "gb-parliament"
    IRISH_PARLIAMENT = "irish-parliament"
    UK_PARLIAMENT = "uk-parliament"
    SCOTTISH_PARLIAMENT = "scottish-parliament"
    WELSH_PARLIAMENT = "welsh-parliament"
    NI_PARLIAMENT = "ni-parliament"
    NI_ASSEMBLY = "ni-assembly"
    CHURCH = "church"
    EU = "eu"


class CitationStyle(StrEnum):
    """The way in which items of a type are cited."""

    REGNAL_CHAPTER = "regnal-chapter"  # regnal year + chapter, before 1963
    CALENDAR_CHAPTER = "calendar-chapter"  # calendar year + chapter
    ROMAN_CHAPTER = "roman-chapter"  # local acts: roman-numeral chapter
    SERIAL_NUMBER = "serial-number"  # S.I., S.S.I., S.R., W.S.I. year/number
    MEASURE_NUMBER = "measure-number"
    OTHER = "other"


class DocumentType(BaseModel):
    """One type of document on legislation.gov.uk.

    The type is identified by its `code`. The other fields give its names, the legislature that
    makes it, its category and the way it is cited.
    """

    model_config = ConfigDict(frozen=True)

    code: str  # e.g. "ukpga"
    name: str  # the site's long name, e.g. "UK Public General Acts"
    clml_main_type: str  # value of `DocumentMainType`, e.g. "UnitedKingdomPublicGeneralAct"
    legislature: Legislature
    category: Category
    citation: CitationStyle
    is_legislation: bool = True  # false for associated kinds of document, e.g. impact assessments
    slug_id: bool = False  # items are identified by a name (`eut/teu`), with no year or number
    first_year: int | None = None
    last_year: int | None = None


class UnknownDocumentType(KeyError):
    """Raised when a type code or `DocumentMainType` value is not in the registry.

    The unknown value is the exception's argument.
    """


# Codes and main types come from the type facets of the `/all/data.feed` listing, where the facet
# label is the main type, and from the table of legislation types on `/developer/uris`, which also
# names the types that have no items (`gbppa`, `wdsi`). `first_year` and `last_year` are given
# only for types where the span is known. `ukpga` is cited by calendar year and chapter, but before
# 1963 by regnal year and chapter, which `LegislationId.is_regnal` tells apart. Types that
# accompany legislation without being legislation (impact assessments, draft instruments) have
# `is_legislation=False`. Types whose items are named, not numbered, have `slug_id=True`.
_TYPES = (
    DocumentType(
        code="aep",
        name="Acts of the English Parliament",
        clml_main_type="EnglandAct",
        legislature=Legislature.ENGLISH_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.REGNAL_CHAPTER,
    ),
    DocumentType(
        code="aosp",
        name="Acts of the Old Scottish Parliament",
        clml_main_type="ScottishOldAct",
        legislature=Legislature.SCOTTISH_PARLIAMENT_OLD,
        category=Category.PRIMARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="apgb",
        name="Acts of the Parliament of Great Britain",
        clml_main_type="GreatBritainAct",
        legislature=Legislature.GB_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.REGNAL_CHAPTER,
    ),
    DocumentType(
        code="gbla",
        name="Local Acts of the Parliament of Great Britain",
        clml_main_type="GreatBritainLocalAct",
        legislature=Legislature.GB_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="aip",
        name="Acts of the Old Irish Parliament",
        clml_main_type="IrelandAct",
        legislature=Legislature.IRISH_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="ukpga",
        name="UK Public General Acts",
        clml_main_type="UnitedKingdomPublicGeneralAct",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.CALENDAR_CHAPTER,
        first_year=1801,
        last_year=2026,
    ),
    DocumentType(
        code="gbppa",
        name="Private and Personal Acts of the Parliament of Great Britain",
        clml_main_type="GreatBritainPrivateOrPersonalAct",
        legislature=Legislature.GB_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="ukla",
        name="UK Local Acts",
        clml_main_type="UnitedKingdomLocalAct",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.ROMAN_CHAPTER,
    ),
    DocumentType(
        code="ukppa",
        name="UK Private and Personal Acts",
        clml_main_type="UnitedKingdomPrivateOrPersonalAct",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="uksi",
        name="UK Statutory Instruments",
        clml_main_type="UnitedKingdomStatutoryInstrument",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.SERIAL_NUMBER,
    ),
    DocumentType(
        code="uksro",
        name="UK Statutory Rules and Orders",
        clml_main_type="UnitedKingdomStatutoryRuleOrOrder",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.SERIAL_NUMBER,
    ),
    DocumentType(
        code="ukmo",
        name="UK Ministerial Orders",
        clml_main_type="UnitedKingdomMinisterialOrder",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="ukmd",
        name="UK Ministerial Directions",
        clml_main_type="UnitedKingdomMinisterialDirection",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="apni",
        name="Acts of the Parliament of Northern Ireland",
        clml_main_type="NorthernIrelandParliamentAct",
        legislature=Legislature.NI_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="nisro",
        name="Northern Ireland Statutory Rules and Orders",
        clml_main_type="NorthernIrelandStatutoryRuleOrOrder",
        legislature=Legislature.NI_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.SERIAL_NUMBER,
    ),
    DocumentType(
        code="mnia",
        name="Measures of the Northern Ireland Assembly",
        clml_main_type="NorthernIrelandAssemblyMeasure",
        legislature=Legislature.NI_ASSEMBLY,
        category=Category.PRIMARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="nia",
        name="Acts of the Northern Ireland Assembly",
        clml_main_type="NorthernIrelandAct",
        legislature=Legislature.NI_ASSEMBLY,
        category=Category.PRIMARY,
        citation=CitationStyle.CALENDAR_CHAPTER,
    ),
    DocumentType(
        code="nisi",
        name="Northern Ireland Orders in Council",
        clml_main_type="NorthernIrelandOrderInCouncil",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.SERIAL_NUMBER,
    ),
    DocumentType(
        code="nisr",
        name="Northern Ireland Statutory Rules",
        clml_main_type="NorthernIrelandStatutoryRule",
        legislature=Legislature.NI_ASSEMBLY,
        category=Category.SECONDARY,
        citation=CitationStyle.SERIAL_NUMBER,
    ),
    DocumentType(
        code="asp",
        name="Acts of the Scottish Parliament",
        clml_main_type="ScottishAct",
        legislature=Legislature.SCOTTISH_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.CALENDAR_CHAPTER,
    ),
    DocumentType(
        code="ssi",
        name="Scottish Statutory Instruments",
        clml_main_type="ScottishStatutoryInstrument",
        legislature=Legislature.SCOTTISH_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.SERIAL_NUMBER,
    ),
    DocumentType(
        code="mwa",
        name="Measures of the National Assembly for Wales",
        clml_main_type="WelshAssemblyMeasure",
        legislature=Legislature.WELSH_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.MEASURE_NUMBER,
    ),
    DocumentType(
        code="anaw",
        name="Acts of the National Assembly for Wales",
        clml_main_type="WelshNationalAssemblyAct",
        legislature=Legislature.WELSH_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.CALENDAR_CHAPTER,
    ),
    DocumentType(
        code="asc",
        name="Acts of Senedd Cymru",
        clml_main_type="WelshParliamentAct",
        legislature=Legislature.WELSH_PARLIAMENT,
        category=Category.PRIMARY,
        citation=CitationStyle.CALENDAR_CHAPTER,
    ),
    DocumentType(
        code="wsi",
        name="Welsh Statutory Instruments",
        clml_main_type="WelshStatutoryInstrument",
        legislature=Legislature.WELSH_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.SERIAL_NUMBER,
    ),
    DocumentType(
        code="ukcm",
        name="Church Measures",
        clml_main_type="UnitedKingdomChurchMeasure",
        legislature=Legislature.CHURCH,
        category=Category.PRIMARY,
        citation=CitationStyle.MEASURE_NUMBER,
    ),
    DocumentType(
        code="ukci",
        name="Church Instruments",
        clml_main_type="UnitedKingdomChurchInstrument",
        legislature=Legislature.CHURCH,
        category=Category.SECONDARY,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="eur",
        name="EU Regulations",
        clml_main_type="EuropeanUnionRegulation",
        legislature=Legislature.EU,
        category=Category.EU_RETAINED,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="eudn",
        name="EU Decisions",
        clml_main_type="EuropeanUnionDecision",
        legislature=Legislature.EU,
        category=Category.EU_RETAINED,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="eudr",
        name="EU Directives",
        clml_main_type="EuropeanUnionDirective",
        legislature=Legislature.EU,
        category=Category.EU_RETAINED,
        citation=CitationStyle.OTHER,
    ),
    DocumentType(
        code="eut",
        name="EU Treaties",
        clml_main_type="EuropeanUnionTreaty",
        legislature=Legislature.EU,
        category=Category.EU_RETAINED,
        citation=CitationStyle.OTHER,
        slug_id=True,
    ),
    DocumentType(
        code="ukia",
        name="UK Impact Assessments",
        clml_main_type="UnitedKingdomImpactAssessment",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.OTHER,
        is_legislation=False,
        first_year=2005,
        last_year=2027,
    ),
    DocumentType(
        code="ukdsi",
        name="UK Draft Statutory Instruments",
        clml_main_type="UnitedKingdomDraftStatutoryInstrument",
        legislature=Legislature.UK_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.OTHER,
        is_legislation=False,
    ),
    DocumentType(
        code="sdsi",
        name="Scottish Draft Statutory Instruments",
        clml_main_type="ScottishDraftStatutoryInstrument",
        legislature=Legislature.SCOTTISH_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.OTHER,
        is_legislation=False,
    ),
    DocumentType(
        code="wdsi",
        name="Welsh Draft Statutory Instruments",
        clml_main_type="WelshDraftStatutoryInstrument",
        legislature=Legislature.WELSH_PARLIAMENT,
        category=Category.SECONDARY,
        citation=CitationStyle.OTHER,
        is_legislation=False,
    ),
    DocumentType(
        code="nidsr",
        name="Northern Ireland Draft Statutory Rules",
        clml_main_type="NorthernIrelandDraftStatutoryRule",
        legislature=Legislature.NI_ASSEMBLY,
        category=Category.SECONDARY,
        citation=CitationStyle.OTHER,
        is_legislation=False,
    ),
)

# One entry per type code.
REGISTRY: Mapping[str, DocumentType] = {t.code: t for t in _TYPES}

# Other `DocumentMainType` values served under a registered code.
_MAIN_TYPE_ALIASES = {
    "EuropeanEconomicCommunityRegulation": "eur",
    "EuropeanEconomicCommunityDirective": "eudr",
    "EuropeanEconomicCommunityDecision": "eudn",
}
_BY_MAIN_TYPE = {t.clml_main_type: t for t in REGISTRY.values()}


def get_type(code: str) -> DocumentType:
    """Returns the type for a feed code.

    Args:
        code: A type code such as `ukpga`.

    Returns:
        The registered type.

    Raises:
        UnknownDocumentType: If the code is not registered.
    """
    try:
        return REGISTRY[code]
    except KeyError:
        raise UnknownDocumentType(code) from None


def type_for_clml(main_type: str) -> DocumentType:
    """Returns the type for a CLML `DocumentMainType` value.

    Args:
        main_type: The value, such as `UnitedKingdomPublicGeneralAct`. The older
            `EuropeanEconomicCommunity` forms of regulation, directive and decision are mapped
            to `eur`, `eudr` and `eudn`.

    Returns:
        The registered type.

    Raises:
        UnknownDocumentType: If the value is not registered.
    """
    if main_type in _MAIN_TYPE_ALIASES:
        return REGISTRY[_MAIN_TYPE_ALIASES[main_type]]
    try:
        return _BY_MAIN_TYPE[main_type]
    except KeyError:
        raise UnknownDocumentType(main_type) from None
