"""Choice of which PDF of an item to convert.

An item can list several PDFs in its metadata. `choose_pdf` picks the one to use.
"""

from __future__ import annotations

from model.legislation import AssociatedDocument, LegislationMetadata


def choose_pdf(metadata: LegislationMetadata) -> AssociatedDocument | None:
    """Chooses the PDF to convert from the item's `ALTERNATIVE` associated documents.

    For a revised version it chooses the PDF with the latest `revised` date. Otherwise it chooses
    the print version.

    Args:
        metadata: The metadata of the item.

    Returns:
        The chosen document, or None if the item lists no PDF.
    """
    raise NotImplementedError
