"""The fetch stage: one item to raw files.

An item is fetched with one request, `{path}/data.xml`, which answers with the latest revised
version (or the original one if there is no revision), and whose metadata already lists the
item's versions and associated documents. Redirects are followed: regnal-year paths, and a few
items filed under another type (`uksi` to `wsi`), arrive at the canonical address, and the
canonical id is read from the document's `IdURI`.

The response is classified before anything is stored, because the site answers with a success
status for documents that are not legislation text:

* CLML with text: the item's source.
* CLML with metadata only: the item exists only as a PDF, so its PDF is fetched as well.
* A root that is not `Legislation` (an impact assessment): not legislation, nothing is stored.
* An HTML error page, or a 404: nothing is stored.

The XML and the PDF are stored only after both have been fetched, so a failed fetch leaves no
orphan files. `fetch_item` never deletes: the caller deletes the files that the new ones replace.
A transcript of the PDF is dropped from the record when the PDF changes or goes, and the caller
deletes its file too.

The metadata is also read for the explanatory notes that it lists, whose marker
(`source.explanatory_notes_marker`) is set on the record. That costs no request: the notes
themselves are fetched by `fetch_explanatory_notes`.
"""

from __future__ import annotations

import datetime as dt
import io
import logging
from enum import StrEnum
from urllib.parse import urlsplit

from lxml import etree
from pydantic import BaseModel, ConfigDict

from model.clml.provisions import CLASS_CONTAINERS
from model.clml.xml import LEGISLATION
from model.identity import normalise_uri
from model.legislation import AssociatedDocument, Legislation, Source, SourceKind
from model.legislation.clml import Parser
from model.legislation.pdf.select import choose_pdf
from scraper.http import FetchError, Fetcher
from scraper.source import explanatory_notes_marker
from scraper.store.state import ItemRecord
from utils.blobs import RawStore

logger = logging.getLogger(__name__)

_PDF_MAGIC = b"%PDF"
_XML_TYPES = {"application/xml", "text/xml"}


class Outcome(StrEnum):
    """What a fetch found."""

    TEXT = "text"  # CLML with text
    METADATA_ONLY = "metadata_only"  # CLML with no text; the PDF is the source
    NOT_LEGISLATION = "not_legislation"  # the root is not `Legislation`
    NOT_FOUND = "not_found"
    FAILED = "failed"  # the request or the response could not be used


class FetchResult(BaseModel):
    """The result of fetching one item."""

    model_config = ConfigDict(frozen=True)

    outcome: Outcome
    # The record as it stands after the fetch. For `TEXT` and `METADATA_ONLY` it has the fetch
    # fields set and its `id` is the canonical id read from the document. For `NOT_FOUND` and
    # `NOT_LEGISLATION` it is the given record, settled with the reason in `last_error`. For
    # `FAILED` it is the given record unchanged.
    record: ItemRecord
    error: str | None = None  # set for `FAILED`


def fetch_item(
    fetcher: Fetcher, store: RawStore, record: ItemRecord, *, refresh_pdf: bool = False
) -> FetchResult:
    """Fetches an item and stores its raw files.

    The XML is stored under its content hash. For a metadata-only item the PDF is chosen from the
    metadata with `model.legislation.pdf.select.choose_pdf` and fetched too, unless the record holds
    a PDF whose marker equals the new one and whose file is still in the store.

    Args:
        fetcher: The client.
        store: Where to put the files.
        record: The item's record, which names the item and holds what an earlier fetch found.
        refresh_pdf: Whether to download the PDF even if its marker is unchanged.

    Returns:
        The result. A failure to fetch is a result with outcome `FAILED`, not an exception.
    """
    retrieved_at = dt.datetime.now(dt.UTC)
    try:
        response = fetcher.get(f"/{record.id.path}/data.xml")
        outcome = _classify_response(response.body, response.content_type, response.status)
        if outcome is Outcome.FAILED:
            return _failed(
                record,
                f"unusable response: status {response.status}, "
                f"content type {response.content_type!r}, {len(response.body)} bytes",
            )
        if outcome in (Outcome.NOT_FOUND, Outcome.NOT_LEGISLATION):
            reason = "not found" if outcome is Outcome.NOT_FOUND else "not legislation"
            settled = record.model_copy(
                update={
                    "stale": False,
                    "fetched_at": retrieved_at,
                    "failures": 0,
                    "last_error": reason,
                }
            )
            return FetchResult(outcome=outcome, record=settled)

        source = Source(kind=SourceKind.CLML, url=response.url, retrieved_at=retrieved_at)
        metadata = Parser(source).parse_metadata(response.body)
        pdf_marker = None
        pdf_bytes = None
        if outcome is Outcome.METADATA_ONLY:
            pdf_marker, pdf_bytes = _fetch_pdf(fetcher, store, record, metadata, refresh_pdf)
    except (FetchError, ValueError) as e:
        return _failed(record, str(e))

    xml_hash = store.put(response.body)
    if outcome is Outcome.TEXT:
        pdf_hash = None
    elif pdf_bytes is None:
        pdf_hash = record.pdf_hash  # the download was skipped; the stored PDF stands
    else:
        pdf_hash = store.put(pdf_bytes)
    transcript_hash = record.transcript_hash if pdf_hash == record.pdf_hash else None
    fetched = record.model_copy(
        update={
            "id": metadata.id,
            "stale": False,
            "failures": 0,
            "last_error": None,
            "fetched_at": retrieved_at,
            "xml_hash": xml_hash,
            "pdf_hash": pdf_hash,
            "pdf_marker": pdf_marker,
            "transcript_hash": transcript_hash,
            "source_hash": source_hash(xml_hash, pdf_hash, transcript_hash),
            "dc_modified": metadata.modified,
            "version_label": metadata.version.label,
            "notes_marker": explanatory_notes_marker(metadata),
        }
    )
    return FetchResult(outcome=outcome, record=fetched)


def _failed(record: ItemRecord, error: str) -> FetchResult:
    """Logs a failed fetch and returns its result, with the record unchanged."""
    logger.warning("fetch of %s failed: %s", record.id.path, error)
    return FetchResult(outcome=Outcome.FAILED, record=record, error=error)


def _classify_response(body: bytes, content_type: str, status: int) -> Outcome:
    """Decides what a response is, from its status, content type and root element.

    Only the start of the document is read: the root element, and whether one of its children is
    a class container (`Primary`, `Secondary` or `EURetained`), which holds the text.

    Args:
        body: The response body.
        content_type: Its `Content-Type`.
        status: Its status.

    Returns:
        `TEXT` or `METADATA_ONLY` for a `Legislation` document, with or without text;
        `NOT_LEGISLATION` for another XML root; `NOT_FOUND` for a 404; otherwise `FAILED`.
    """
    if status == 404:
        return Outcome.NOT_FOUND
    if status != 200 or content_type.split(";")[0].strip().lower() not in _XML_TYPES:
        return Outcome.FAILED
    try:
        root_tag, has_text = _scan(body)
    except etree.LxmlError:
        return Outcome.FAILED
    if root_tag != LEGISLATION + "Legislation":
        return Outcome.NOT_LEGISLATION
    return Outcome.TEXT if has_text else Outcome.METADATA_ONLY


def source_hash(xml_hash: str, pdf_hash: str | None, transcript_hash: str | None) -> str:
    """Returns what a parse reads: the files it is made from, so that a change to any is a change.

    Args:
        xml_hash: The hash of the CLML.
        pdf_hash: The hash of the PDF, for an item whose source is one.
        transcript_hash: The hash of the transcript of the PDF, if it has one.

    Returns:
        The hashes that are set, joined by `+`.
    """
    return "+".join(h for h in (xml_hash, pdf_hash, transcript_hash) if h)


def _fetch_pdf(
    fetcher: Fetcher,
    store: RawStore,
    record: ItemRecord,
    metadata: Legislation,
    refresh_pdf: bool,
) -> tuple[str | None, bytes | None]:
    """Chooses the PDF of a metadata-only item and downloads it unless the stored one stands.

    The stored PDF stands if `record` holds a PDF whose marker equals the marker of the chosen
    one, the marker is not None, the file is in the store, and `refresh_pdf` is false.

    Args:
        fetcher: The client.
        store: Where the stored PDF would be.
        record: The item's record.
        metadata: The item's metadata, from the document just fetched.
        refresh_pdf: Whether to download the PDF even if the stored one stands.

    Returns:
        The marker of the chosen PDF and its bytes. The bytes are None if the stored PDF stands, or
        if the site does not serve the PDF (then the marker is None too).

    Raises:
        ValueError: If the metadata lists no PDF, or the answer for it is not a PDF.
        FetchError: If the request failed.
    """
    document = choose_pdf(metadata)
    if document is None:
        raise ValueError("the item has no text and lists no PDF")
    marker = _pdf_marker(document)
    stands = (
        marker is not None
        and record.pdf_marker == marker
        and record.pdf_hash is not None
        and not refresh_pdf
        and store.exists(record.pdf_hash)
    )
    if stands:
        return marker, None
    body = get_pdf(fetcher, document)
    # A PDF that the site lists but does not serve has no marker, so every fetch tries it again.
    return (marker, body) if body is not None else (None, None)


def _scan(body: bytes) -> tuple[str, bool]:
    """Reads the start of an XML document.

    This answers what `Parser.has_text` does, and also gives the root tag, without reading the
    whole document: parsing stops at the first class container, so a large document is not read
    through.

    Returns:
        The tag of the root, and whether the root has a class container among its children.

    Raises:
        etree.LxmlError: If the document is not well-formed as far as it was read.
    """
    events = etree.iterparse(
        io.BytesIO(body),
        events=("start",),
        huge_tree=True,
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
    )
    root = None
    for _, element in events:
        if root is None:
            root = element
            if root.tag != LEGISLATION + "Legislation":
                return str(root.tag), False
        elif element.getparent() is root and etree.QName(element).localname in CLASS_CONTAINERS:
            return str(root.tag), True
    if root is None:
        raise etree.XMLSyntaxError("empty document", 0, 0, 0)
    return str(root.tag), False


def _pdf_marker(document: AssociatedDocument) -> str | None:
    """Returns the marker of a PDF: its address, date and size as the metadata gives them.

    The form is `<address>|<date>|<size>`, with an empty field for a value the metadata omits.
    The address is part of it because a revised version of an item is another file whose date and
    size can be the same. A PDF that states neither date nor size has no marker, because nothing
    would then show that it changed.
    """
    if document.date is None and document.size is None:
        return None
    date = "" if document.date is None else document.date.isoformat()
    size = "" if document.size is None else str(document.size)
    return f"{document.uri}|{date}|{size}"


def get_pdf(fetcher: Fetcher, document: AssociatedDocument) -> bytes | None:
    """Downloads a PDF named by the metadata, checking that it is one.

    Returns None, with a warning, if the site answers 404: some items list a PDF that it does not
    hold, and the item is then kept as metadata only.

    The request is made for the path of the document's address, so it goes to the site that the
    fetcher is set up for.

    Raises:
        ValueError: If the answer is not a PDF and not a 404.
        FetchError: If the request failed.
    """
    address = urlsplit(normalise_uri(document.uri))
    response = fetcher.get(f"{address.path}?{address.query}" if address.query else address.path)
    if response.status == 404:
        logger.warning("PDF %s is listed but not served", document.uri)
        return None
    if response.status != 200:
        raise ValueError(f"PDF {document.uri}: status {response.status}")
    if not response.body.startswith(_PDF_MAGIC):
        raise ValueError(f"PDF {document.uri}: not a PDF (content type {response.content_type!r})")
    if "pdf" not in response.content_type.lower():
        logger.warning("PDF %s served as %r", document.uri, response.content_type)
    return response.body
