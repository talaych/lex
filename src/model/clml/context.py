"""State shared while converting one CLML document."""

from __future__ import annotations

from dataclasses import dataclass, field

from lxml.etree import _Element

from model.clml.drift import Drift
from model.extent import Extent
from model.identity import LegislationId


@dataclass
class ParseContext:
    work: LegislationId
    drift: Drift
    root_extent: Extent | None = None
    # `Versions/Version` elements by id, for resolving `AltVersionRefs` on concurrent provisions.
    versions: dict[str, _Element] = field(default_factory=dict)
