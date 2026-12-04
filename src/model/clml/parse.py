"""Conversion of a CLML document into the legislation model."""

from __future__ import annotations

from model.clml.drift import Drift
from model.legislation import Legislation, LegislationMetadata, Source


def parse(xml: bytes, *, source: Source, drift: Drift | None = None) -> Legislation:
    """Convert the CLML of one version of an item into a `Legislation`.

    Steps: read the metadata; index the `Versions` block in the context; convert the class
    container (`Primary`, `Secondary` or `EURetained`) into the provision tree; read the
    commentaries and footnotes; assemble the result. When there is no class container,
    `has_text` is false and the body is empty. Unrecognised elements, attributes and values are
    reported to `drift` and kept as fallback nodes where possible; they never raise. The layers
    and their modules are described in the package docstring.
    """
    raise NotImplementedError


def parse_metadata(
    xml: bytes, *, source: Source, drift: Drift | None = None
) -> LegislationMetadata:
    """Convert only the metadata of a CLML document (also valid for metadata-only documents)."""
    raise NotImplementedError


def has_text(xml: bytes) -> bool:
    """Whether the document contains legislative text, as opposed to metadata only."""
    raise NotImplementedError
