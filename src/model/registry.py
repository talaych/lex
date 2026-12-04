"""Registry of document types: what each legislation.gov.uk type code means.

Codes and names come from legislation.gov.uk's type listing; the legislature, citation style and
category, and whether a type is legislation at all, are curated here.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Mapping

from pydantic import BaseModel, ConfigDict


class Category(StrEnum):
    """Primary, secondary or EU-derived legislation; values as in CLML `DocumentCategory`."""

    PRIMARY = "primary"
    SECONDARY = "secondary"
    EU_RETAINED = "euretained"


class Legislature(StrEnum):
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
    """How items of a type are cited."""

    REGNAL_CHAPTER = "regnal-chapter"  # regnal year + chapter, before 1963
    CALENDAR_CHAPTER = "calendar-chapter"  # calendar year + chapter
    ROMAN_CHAPTER = "roman-chapter"  # local acts: roman-numeral chapter
    SERIAL_NUMBER = "serial-number"  # S.I., S.S.I., S.R., W.S.I. year/number
    MEASURE_NUMBER = "measure-number"
    OTHER = "other"


class DocumentType(BaseModel):
    """One type of document on legislation.gov.uk."""

    model_config = ConfigDict(frozen=True)

    code: str  # e.g. "ukpga"
    name: str  # the site's long name, e.g. "UK Public General Acts"
    clml_main_type: str  # value of `DocumentMainType`, e.g. "UnitedKingdomPublicGeneralAct"
    legislature: Legislature
    category: Category
    citation: CitationStyle
    is_legislation: bool = True  # false for associated kinds of document, e.g. impact assessments
    first_year: int | None = None
    last_year: int | None = None


class UnknownDocumentType(KeyError):
    """A type code or `DocumentMainType` value that is not in the registry."""


# One entry per type code.
REGISTRY: Mapping[str, DocumentType] = {}


def get_type(code: str) -> DocumentType:
    """The type for a feed code. Raises `UnknownDocumentType` for an unregistered code."""
    raise NotImplementedError


def type_for_clml(main_type: str) -> DocumentType:
    """The type for a CLML `DocumentMainType` value. Raises `UnknownDocumentType` if unknown."""
    raise NotImplementedError
