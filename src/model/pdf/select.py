"""Choosing which PDF of an item to convert."""

from __future__ import annotations

from model.legislation import AssociatedDocument, LegislationMetadata


def choose_pdf(metadata: LegislationMetadata) -> AssociatedDocument | None:
    """The PDF to convert, from the item's `ALTERNATIVE` associated documents: for a revised
    version the one whose `revised` date is latest, otherwise the print version. None if the
    item lists no PDF."""
    raise NotImplementedError
