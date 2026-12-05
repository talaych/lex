"""The explanatory notes fetch stage: one item's explanatory notes to raw files.

The explanatory notes are the notes of an Act, the memoranda of an instrument and the policy and
executive notes of a Scottish instrument. Which documents are an item's explanatory notes is a
function of its stored CLML metadata (`model.explanatory_notes.select.choose_explanatory_notes`), so
the stage reads the metadata from the raw store and the only requests are for the notes themselves.
For each chosen document the routes of `model.explanatory_notes.select.routes` are tried in order,
and a route that finds nothing is not an error:

* XML: `{path}/notes/data.xml`. A 404, and the metadata-only stub that the site answers for an item
  with no XML notes, are misses (`model.explanatory_notes.xml.has_body`). The Welsh variant lives
  at another address, `notes/welsh`, which is never requested.
* HTML: `{path}/notes/division/1/index.htm`. A 404 is a miss. A page is the first division, whose
  table of contents names the others (`model.explanatory_notes.html.division_urls`), and every
  division is then fetched, one request each, in order.
* PDF: the file that the metadata names, which for a statutory instrument or a Scottish notice is
  the note itself. The PDF of an Act's notes is a fallback, fetched only when the notes resource
  gave nothing (`model.explanatory_notes.select.is_fallback`). A PDF that the site lists but does
  not serve is left out with a warning.

An item whose documents all miss has no explanatory notes, which is a result and not a failure. A
failure is a request that still fails after its retries, or a response that cannot be used; it
leaves the item as it was, with its notes failure count raised by the caller.

Each explanatory note document has a hash of its content that decides whether it changed, never the
headers of a response: the hash of the bytes of an XML note or a PDF, and for HTML notes of the
text of the `article` of every page, so that a change to the furniture of the site does not count.
A document whose hash is unchanged keeps its stored files and its parsed model, and a PDF whose
marker (address, date and size in the metadata) is unchanged is not downloaded again, unless the
fetch is forced (the publication log named the note, or a sweep revisits it), when every file is
requested. The raw files are stored only once every request of the item has succeeded, so a failed
fetch leaves no orphan files. The stage never deletes: the files that the result replaces are in
`ExplanatoryNotesFetchResult.superseded`, for the caller to delete once the state refers to the
new ones.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

from model.explanatory_notes import html, xml
from model.explanatory_notes.explanatory_note import ExplanatoryNoteForm
from model.explanatory_notes.select import (
    ExplanatoryNoteRoute,
    choose_explanatory_notes,
    explanatory_note_kind,
    is_fallback,
    routes,
)
from model.identity import normalise_uri
from model.legislation import AssociatedDocument, LegislationMetadata
from scraper.fetch import get_pdf
from scraper.http import Fetcher, FetchError
from scraper.source import document_marker, explanatory_notes_marker, read_metadata
from scraper.store.state import ExplanatoryNoteRecord, ItemRecord
from utils.blobs import RawStore
from utils.hashing import content_hash

log = logging.getLogger(__name__)

_XML_TYPES = {"application/xml", "text/xml"}


class ExplanatoryNotesFetchResult(BaseModel):
    """The result of fetching one item's explanatory notes."""

    model_config = ConfigDict(frozen=True)

    # The record with the notes fetch fields set: `notes_marker`, `notes_fetched_marker`,
    # `notes_fetched_at`, `notes_hash` and the cleared `notes_stale`, `notes_failures` and
    # `notes_error`. It is the given record if the fetch failed or was a dry run.
    record: ItemRecord
    explanatory_notes: list[ExplanatoryNoteRecord] = Field(
        default_factory=list
    )  # every document the item has now
    # The hashes of the raw files and parsed models that the fetch replaces or drops. The caller
    # deletes them once the state refers to the new ones.
    superseded: list[str] = Field(default_factory=list)
    fetched: int = 0  # documents that are new, or whose content changed
    unchanged: int = 0  # documents whose content is the same as stored
    removed: int = 0  # documents the item had and no longer has
    planned: int = 0  # a dry run: the documents that the metadata lists
    error: str | None = None  # set if the fetch failed


@dataclass
class _Found:
    """An explanatory note document as it came off the site, before anything is stored."""

    document: AssociatedDocument
    uri: str
    form: ExplanatoryNoteForm
    urls: list[str]
    bodies: list[bytes]
    hash: str
    kept: ExplanatoryNoteRecord | None = None  # a stored PDF that stands, so `bodies` is empty


def fetch_explanatory_notes_item(
    fetcher: Fetcher,
    store: RawStore,
    record: ItemRecord,
    stored: list[ExplanatoryNoteRecord],
    *,
    dry_run: bool = False,
    force: bool = False,
) -> ExplanatoryNotesFetchResult:
    """Fetches the explanatory notes of an item and stores their raw files.

    Args:
        fetcher: The client.
        store: Where to put the files, and where the item's CLML is.
        record: The item's record, whose `xml_hash` names the CLML that lists the notes.
        stored: The note documents that an earlier fetch found, which a document is compared with.
        dry_run: Whether to decide and count only: nothing is requested or stored, and the result
            counts the documents that the metadata lists.
        force: Whether to request every file, including a PDF whose marker is unchanged. The
            content hash then decides whether the note changed, and an unchanged one is not stored
            again.

    Returns:
        The result. A failure to fetch is a result with `error` set, not an exception.
    """
    try:
        metadata = read_metadata(store, record)
    except (ValueError, KeyError) as error:
        return _failed(record, str(error))
    documents = choose_explanatory_notes(metadata)
    if dry_run:
        return ExplanatoryNotesFetchResult(
            record=record, explanatory_notes=stored, planned=len(documents)
        )

    retrieved_at = dt.datetime.now(dt.UTC)
    marker = explanatory_notes_marker(metadata)
    try:
        found = _find(fetcher, store, metadata, documents, {n.uri: n for n in stored}, force)
    except (FetchError, ValueError) as error:
        return _failed(record, str(error))

    previous = {n.uri: n for n in stored}
    explanatory_notes: list[ExplanatoryNoteRecord] = []
    fetched = unchanged = 0
    for item in found:
        old = previous.get(item.uri)
        explanatory_note = _describe(metadata, item, retrieved_at)
        if item.kept is not None:
            explanatory_note = explanatory_note.model_copy(update=_kept_fields(item.kept))
            unchanged += 1
        elif old is not None and old.hash == item.hash and all(map(store.exists, old.raw_hashes)):
            explanatory_note = explanatory_note.model_copy(update=_kept_fields(old))
            unchanged += 1
        else:
            explanatory_note = explanatory_note.model_copy(
                update={"raw_hashes": [store.put(b) for b in item.bodies]}
            )
            fetched += 1
        explanatory_notes.append(explanatory_note)

    kept_files = {h for n in explanatory_notes for h in (*n.raw_hashes, n.model_hash) if h}
    gone = [old for uri, old in previous.items() if uri not in {n.uri for n in explanatory_notes}]
    replaced = [
        old for n in explanatory_notes if (old := previous.get(n.uri)) and old.hash != n.hash
    ]
    superseded = sorted(
        {h for n in (*gone, *replaced) for h in (*n.raw_hashes, n.model_hash) if h} - kept_files
    )
    updated = record.model_copy(
        update={
            "notes_marker": marker,
            "notes_fetched_marker": marker,
            "notes_stale": False,
            "notes_fetched_at": retrieved_at,
            "notes_hash": explanatory_notes_hash(explanatory_notes),
            "notes_failures": 0,
            "notes_error": None,
        }
    )
    return ExplanatoryNotesFetchResult(
        record=updated,
        explanatory_notes=explanatory_notes,
        superseded=superseded,
        fetched=fetched,
        unchanged=unchanged,
        removed=len(gone),
    )


def explanatory_notes_hash(explanatory_notes: list[ExplanatoryNoteRecord]) -> str | None:
    """Returns the hash of an item's note documents' content, and what the metadata says of them.

    A change to a document's content, or to its kind, title, date or the fallback status that a
    parse reads from the metadata, is a change to the hash, so the notes are parsed again.

    Args:
        explanatory_notes: The note documents.

    Returns:
        The hash, or None if there are none.
    """
    if not explanatory_notes:
        return None
    lines = sorted(
        f"{n.uri}|{n.hash}|{n.kind}|{int(n.fallback)}|{n.title or ''}|{n.date or ''}"
        for n in explanatory_notes
    )
    return content_hash("\n".join(lines).encode())


def _failed(record: ItemRecord, error: str) -> ExplanatoryNotesFetchResult:
    """Logs a failed notes fetch and returns its result, with the record unchanged."""
    log.warning("notes fetch of %s failed: %s", record.id.path, error)
    return ExplanatoryNotesFetchResult(record=record, error=error)


def _find(
    fetcher: Fetcher,
    store: RawStore,
    metadata: LegislationMetadata,
    documents: list[AssociatedDocument],
    stored: dict[str, ExplanatoryNoteRecord],
    force: bool,
) -> list[_Found]:
    """Requests the item's notes, the notes resource first and then the PDFs.

    Raises:
        FetchError: If a request failed after its retries.
        ValueError: If an answer cannot be used.
    """
    path = metadata.id.path
    found: list[_Found] = []
    for document in (d for d in documents if not d.is_file):
        if "/welsh" in document.uri:
            continue
        for route in routes(metadata, document):
            item = (
                _get_xml(fetcher, path)
                if route is ExplanatoryNoteRoute.XML
                else _get_html(fetcher, path)
            )
            if item is not None:
                found.append(_found(document, *item))
                break
    resource_found = bool(found)
    for document in (d for d in documents if d.is_file):
        if is_fallback(metadata, document) and resource_found:
            continue
        uri = normalise_uri(document.uri)
        old = stored.get(uri)
        marker = document_marker(document)
        if (
            not force
            and old is not None
            and old.marker == marker
            and (document.date is not None or document.size is not None)
            and old.raw_hashes
            and all(map(store.exists, old.raw_hashes))
        ):
            found.append(_Found(document, uri, old.form, old.urls, [], old.hash, kept=old))
            continue
        body = get_pdf(fetcher, document)
        if body is not None:
            found.append(
                _Found(
                    document, uri, ExplanatoryNoteForm.PDF_RAW, [uri], [body], content_hash(body)
                )
            )
    return found


def _found(
    document: AssociatedDocument, form: ExplanatoryNoteForm, urls: list[str], bodies: list[bytes]
) -> _Found:
    """Describes the notes resource of an item as it was found, hashing what was fetched."""
    if form is ExplanatoryNoteForm.EN_HTML:
        digest = content_hash("\n".join(_page_hash(b) for b in bodies).encode("ascii"))
    else:
        digest = content_hash(bodies[0])
    return _Found(document, normalise_uri(document.uri), form, urls, bodies, digest)


def _page_hash(page: bytes) -> str:
    """Returns the hash of a page's text, as `html.parse_html` records it."""
    try:
        return html.article_hash(page)
    except html.NoArticleError:
        return content_hash(b"")


def _get_xml(
    fetcher: Fetcher, path: str
) -> tuple[ExplanatoryNoteForm, list[str], list[bytes]] | None:
    """Requests the XML of an item's notes.

    Returns:
        The form, the address and the bytes, or None if the site has no XML notes for the item: a
        404, or a document that is a stub with no text.

    Raises:
        FetchError: If the request failed after its retries.
        ValueError: If the answer is neither of those and is not XML.
    """
    response = fetcher.get(f"/{path}/notes/data.xml")
    if response.status == 404:
        return None
    if response.status != 200 or response.content_type.split(";")[0].strip().lower() not in (
        _XML_TYPES
    ):
        raise ValueError(
            f"notes XML of {path}: status {response.status}, content type {response.content_type!r}"
        )
    if not xml.has_body(response.body):
        return None
    return ExplanatoryNoteForm.EN_XML, [response.url], [response.body]


def _get_html(
    fetcher: Fetcher, path: str
) -> tuple[ExplanatoryNoteForm, list[str], list[bytes]] | None:
    """Requests the pages of an item's HTML notes: the first division, then each of the others.

    Returns:
        The form, the address of each page and the pages, or None if the site has no HTML notes
        for the item: a 404, or a first page that has no `article`.

    Raises:
        FetchError: If a request failed after its retries.
        ValueError: If a page is not answered with a 200.
    """
    first = fetcher.get(f"/{path}/notes/division/1/index.htm")
    if first.status == 404:
        return None
    if first.status != 200:
        raise ValueError(f"notes HTML of {path}: status {first.status}")
    try:
        html.article_hash(first.body)
    except html.NoArticleError:
        log.info("%s: the first division has no article, so there are no HTML notes", path)
        return None
    urls = html.division_urls(first.body, first.url)
    bodies = [first.body]
    for url in urls[1:]:
        page = fetcher.get(url)
        if page.status != 200:
            raise ValueError(f"notes HTML of {path}: {url}: status {page.status}")
        bodies.append(page.body)
    return ExplanatoryNoteForm.EN_HTML, urls, bodies


def _describe(
    metadata: LegislationMetadata, item: _Found, retrieved_at: dt.datetime
) -> ExplanatoryNoteRecord:
    """Makes the record of a note document found, with the files not yet stored."""
    document = item.document
    pdf = document.is_file
    return ExplanatoryNoteRecord(
        id=metadata.id,
        uri=item.uri,
        form=item.form,
        kind=explanatory_note_kind(metadata, document),
        title=document.title if pdf else None,
        date=document.date if pdf else None,
        fallback=is_fallback(metadata, document),
        marker=document_marker(document),
        hash=item.hash,
        urls=item.urls,
        raw_hashes=[],
        has_text=item.form in (ExplanatoryNoteForm.EN_XML, ExplanatoryNoteForm.EN_HTML),
        fetched_at=retrieved_at,
    )


def _kept_fields(old: ExplanatoryNoteRecord) -> dict[str, object]:
    """Returns what a document whose content is unchanged keeps of its stored record."""
    return {
        "form": old.form,
        "urls": old.urls,
        "raw_hashes": old.raw_hashes,
        "has_text": old.has_text,
        "model_hash": old.model_hash,
        "fetched_at": old.fetched_at,
    }
