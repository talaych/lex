"""Conversion of the structural elements of CLML into the provision tree."""

from __future__ import annotations

from collections.abc import Mapping

from lxml.etree import _Element

from model.clml.context import ParseContext
from model.extent import Extent
from model.provision import Provision, ProvisionKind


# The kind of each structural CLML element, by element name. An element not listed here is
# converted with `ProvisionKind.OTHER` and reported to drift.
STRUCTURAL_KINDS: Mapping[str, ProvisionKind] = {}


def parse_class_container(container: _Element, ctx: ParseContext) -> list[Provision]:
    """The top-level provisions of a `Primary`, `Secondary` or `EURetained` element: prelims,
    body, schedules, appendices, explanatory notes and earlier orders, in document order."""
    raise NotImplementedError


def parse_provision(
    element: _Element, parent_extent: Extent | None, ctx: ParseContext
) -> Provision:
    """Convert a structural element and its descendants. Reads the fragment attributes
    (`RestrictExtent`, `RestrictStartDate`, `RestrictEndDate`, `Status`, `ConfersPower`,
    `BlanketAmendment`), resolves extent against `parent_extent`, and takes the heading from an
    enclosing `P1group` for the `P1` provisions inside it."""
    raise NotImplementedError


def parse_concurrent(element: _Element, ctx: ParseContext) -> list[Provision]:
    """The variants of a provision for other extents: the `Version` elements named in its
    `AltVersionRefs`, converted with the same rules as the main variant."""
    raise NotImplementedError
