"""Conversion of the `ukm:Metadata` block (and root attributes) of a CLML document."""

from __future__ import annotations

from lxml.etree import _Element

from model.clml.context import ParseContext
from model.legislation import (
    AlternativeNumber,
    AssociatedDocument,
    Classification,
    Dates,
    EUMetadata,
    Related,
    VersionInfo,
)
from model.effects import Effect


def parse_classification(metadata: _Element, ctx: ParseContext) -> Classification:
    """`DocumentCategory`, `DocumentMainType`, `DocumentMinorType` and `DocumentStatus`. A value
    outside the known set is reported to drift and becomes None."""
    raise NotImplementedError


def parse_version(root: _Element, metadata: _Element, ctx: ParseContext) -> VersionInfo:
    """The version label and interval: root `RestrictStartDate`/`RestrictEndDate` when present,
    else `dct:valid`, with the `replaces` and `isReplacedBy` links."""
    raise NotImplementedError


def parse_dates(metadata: _Element, ctx: ParseContext) -> Dates:
    raise NotImplementedError


def parse_alt_numbers(metadata: _Element, ctx: ParseContext) -> list[AlternativeNumber]:
    raise NotImplementedError


def parse_related(metadata: _Element, ctx: ParseContext) -> list[Related]:
    """`Supersedes`, `SupersededBy` and `Correction`."""
    raise NotImplementedError


def parse_associated(metadata: _Element, ctx: ParseContext) -> list[AssociatedDocument]:
    """Notes, correction slips, PDF alternatives, impact assessments and other documents."""
    raise NotImplementedError


def parse_unapplied_effects(metadata: _Element, ctx: ParseContext) -> list[Effect]:
    raise NotImplementedError


def parse_eu(metadata: _Element, ctx: ParseContext) -> EUMetadata | None:
    """EU metadata, or None for a document not of EU origin."""
    raise NotImplementedError
