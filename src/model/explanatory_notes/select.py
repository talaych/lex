"""Choice of which documents of an item are explanatory notes to fetch, and by which route.

The metadata of an item lists its explanatory notes in one of two shapes. The notes resource
(`ukm:Note`) has only an address, and says nothing about the form that the notes take: the site
serves it as XML (`AssociatedDocument.has_xml`), as static HTML pages, or as a stub that points to
a PDF. The PDF renditions (`ukm:Alternatives` under `ukm:Notes`) are files, with a date, a size
and a title. `choose_explanatory_notes` picks the documents, `routes` says how to try each, and
`is_fallback` says which PDFs are used only when the resource gave nothing.

The choice is made from the metadata alone, so it needs no request. A document can still turn out
to have no text on the site (an XML note can be a stub, an HTML probe can be a 404), and the
caller then goes on to the next route.
"""

from __future__ import annotations

import re
from enum import StrEnum

from model.explanatory_notes.explanatory_note import ExplanatoryNoteKind
from model.legislation import AssociatedDocument, AssociatedKind, AttachedTo, LegislationMetadata
from model.registry import Category, UnknownDocumentType, get_type

# The language that a PDF's file name ends in: `_en`, `_cy` (Welsh) or `_mi` (both), with an
# optional `_001` for a second file of the same kind.
_LANGUAGE = re.compile(r"_([a-z]{2})(?:_\d+)?\.pdf$", re.IGNORECASE)
# The code that starts the file name of a PDF, which says what kind of document it is
# (`uksiem` in `.../uksiem_20201055_en.pdf`), and the kind that each code means.
_CODE = re.compile(r"/([a-z]+)_[^/]*$", re.IGNORECASE)
_CODES = {
    "uksiem": ExplanatoryNoteKind.EXPLANATORY_MEMORANDUM,
    "nisrem": ExplanatoryNoteKind.EXPLANATORY_MEMORANDUM,
    "ssien": ExplanatoryNoteKind.EXECUTIVE_NOTE,
    "ssipn": ExplanatoryNoteKind.POLICY_NOTE,
    "ssirpn": ExplanatoryNoteKind.POLICY_NOTE,
}
# Words in the title of a document, and the kind that each means, in the order they are tried.
_TITLES = (
    ("memorandum", ExplanatoryNoteKind.EXPLANATORY_MEMORANDUM),
    ("policy note", ExplanatoryNoteKind.POLICY_NOTE),
    ("executive note", ExplanatoryNoteKind.EXECUTIVE_NOTE),
)


class ExplanatoryNoteRoute(StrEnum):
    """A way of obtaining the text of an explanatory note."""

    XML = "xml"  # `<notes>/data.xml`, the XML of the whole note
    HTML = "html"  # `<notes>/division/<k>/index.htm`, the pages of its divisions
    PDF = "pdf"  # the PDF that the metadata lists


def choose_explanatory_notes(metadata: LegislationMetadata) -> list[AssociatedDocument]:
    """Chooses the documents of an item that are its explanatory notes.

    A document is a candidate if it is of kind `EXPLANATORY_NOTE` and attached to the item (a
    correction slip to a note is not), and is either the notes resource or a PDF. The notes are
    English only. A document that holds Welsh text is left out: one that the metadata lists as
    bilingual (`Mixed`), or whose file name ends in the code of Welsh or of both languages
    (`_cy`, `_mi`). The metadata already leaves out the Welsh-only documents. A bilingual PDF is
    left out even if no English one is listed beside it, and its item then has no note of that
    kind.

    Args:
        metadata: The metadata of the item.

    Returns:
        The documents, in the order the metadata lists them, with a repeated address once.
    """
    chosen: dict[str, AssociatedDocument] = {}
    for document in metadata.associated:
        if (
            document.kind is AssociatedKind.EXPLANATORY_NOTE
            and document.attached_to is AttachedTo.ITEM
            and (not document.is_file or document.uri.lower().endswith(".pdf"))
            and not _welsh(document)
        ):
            chosen.setdefault(document.uri, document)
    return list(chosen.values())


def routes(
    metadata: LegislationMetadata, document: AssociatedDocument
) -> tuple[ExplanatoryNoteRoute, ...]:
    """Returns the routes to try for a chosen document, in order.

    A PDF has the one route, the PDF. A notes resource has XML if the metadata gives it a
    `DocumentURI`, then HTML if the item is primary legislation. A resource of any other item is
    a stub that points to a PDF and has no route of its own. The caller finds out whether an XML
    note is a stub, or a request for HTML finds no page, and then goes on to the next route.

    Args:
        metadata: The metadata of the item.
        document: One of the documents that `choose_explanatory_notes` returned.

    Returns:
        The routes, possibly none.
    """
    if document.is_file:
        return (ExplanatoryNoteRoute.PDF,)
    found = [ExplanatoryNoteRoute.XML] if document.has_xml else []
    if _category(metadata) is Category.PRIMARY:
        found.append(ExplanatoryNoteRoute.HTML)
    return tuple(found)


def is_fallback(metadata: LegislationMetadata, document: AssociatedDocument) -> bool:
    """Returns whether a chosen document is to be used only if the others give no note.

    It is true of a PDF where the item also lists a notes resource that has a route: the PDF of
    an Act's notes repeats the XML or HTML notes, and is wanted only when those yield nothing.
    A PDF is not a fallback where the resource has no route, as for a statutory instrument, whose
    memorandum or policy note is available only as the PDF.

    Args:
        metadata: The metadata of the item.
        document: One of the documents that `choose_explanatory_notes` returned.

    Returns:
        True if the document is a fallback.
    """
    return document.is_file and any(
        not other.is_file and routes(metadata, other)
        for other in choose_explanatory_notes(metadata)
    )


def explanatory_note_kind(
    metadata: LegislationMetadata, document: AssociatedDocument
) -> ExplanatoryNoteKind:
    """Returns the kind of explanatory note that a chosen document is.

    The kind is read from the code that starts a PDF's file name (`uksiem` for an explanatory
    memorandum, `ssipn` for a policy note), else from its title, else from the item: a memorandum
    for secondary legislation and a note for any other.

    Args:
        metadata: The metadata of the item.
        document: One of the documents that `choose_explanatory_notes` returned.

    Returns:
        The kind.
    """
    if (match := _CODE.search(document.uri)) and match.group(1).lower() in _CODES:
        return _CODES[match.group(1).lower()]
    title = (document.title or "").lower()
    for text, kind in _TITLES:
        if text in title:
            return kind
    if _category(metadata) is Category.SECONDARY:
        return ExplanatoryNoteKind.EXPLANATORY_MEMORANDUM
    return ExplanatoryNoteKind.EXPLANATORY_NOTE


def _welsh(document: AssociatedDocument) -> bool:
    """Returns whether the document holds Welsh text, by the metadata or by its file name."""
    if document.bilingual:
        return True
    match = _LANGUAGE.search(document.uri)
    return bool(match) and match.group(1).lower() in ("cy", "mi")


def _category(metadata: LegislationMetadata) -> Category | None:
    """Returns the category of the item's type, which the registry knows, or None."""
    try:
        return get_type(metadata.id.type).category
    except UnknownDocumentType:
        return None
