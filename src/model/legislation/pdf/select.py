"""Choice of which PDF of an item to convert.

An item can list several PDFs in its metadata. `choose_pdf` picks the one to use.
"""

from __future__ import annotations

import datetime as dt

from model.legislation import AssociatedDocument, AssociatedKind, LegislationMetadata


def choose_pdf(metadata: LegislationMetadata) -> AssociatedDocument | None:
    """Chooses the PDF to convert from the item's `ALTERNATIVE` associated documents.

    Only documents of kind `ALTERNATIVE` whose address ends in `.pdf` are candidates. If any has
    a `revised` date the item is a revised one, and the candidate with the latest `revised` date
    is chosen. Otherwise the print versions are preferred when any is marked, and the latest
    `date` decides among the remaining candidates. A remaining tie goes to the first listed.

    Args:
        metadata: The metadata of the item.

    Returns:
        The chosen document, or None if the item lists no PDF.
    """
    candidates = [
        d
        for d in metadata.associated
        if d.kind is AssociatedKind.ALTERNATIVE and d.uri.lower().endswith(".pdf")
    ]
    pool = (
        [d for d in candidates if d.revised]
        or [d for d in candidates if d.print_version]
        or candidates
    )
    return max(pool, key=lambda d: (d.revised or dt.date.min, d.date or dt.date.min), default=None)
