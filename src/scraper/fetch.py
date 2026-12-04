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
"""

from __future__ import annotations

import datetime as dt
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from model.identity import LegislationId
from scraper.http import Fetcher
from scraper.store.raw import BlobRef, RawStore
from scraper.store.state import ItemRecord


class Outcome(StrEnum):
    """What a fetch found."""

    CLML = "clml"  # CLML with text
    METADATA_ONLY = "metadata_only"  # CLML with no text; the PDF is the source
    NOT_LEGISLATION = "not_legislation"  # the root is not `Legislation`
    NOT_FOUND = "not_found"
    FAILED = "failed"  # the request or the response could not be used


class FetchResult(BaseModel):
    """The result of fetching one item."""

    model_config = ConfigDict(frozen=True)

    requested: LegislationId
    outcome: Outcome
    canonical: LegislationId | None = None  # differs from `requested` if it redirected
    xml: BlobRef | None = None
    pdf: BlobRef | None = None
    pdf_marker: str | None = None  # the date and size the metadata gave for the PDF
    # The download of the PDF was skipped because its marker equals the one already stored. The
    # stored PDF stands.
    pdf_skipped: bool = False
    retrieved_at: dt.datetime
    dc_modified: dt.date | None = None
    version_label: str | None = None
    error: str | None = None


def fetch_item(
    fetcher: Fetcher,
    store: RawStore,
    id: LegislationId,
    *,
    previous: ItemRecord | None = None,
    refresh_pdf: bool = False,
) -> FetchResult:
    """Fetches an item and stores its raw files.

    The XML is stored under its content hash. For a metadata-only item the PDF is chosen from the
    metadata with `model.pdf.choose_pdf` and fetched too, unless `previous` holds a PDF whose
    marker (the date and size in the metadata) equals the new one.

    Args:
        fetcher: The client.
        store: Where to put the files.
        id: The item to fetch.
        previous: The item's record from an earlier fetch, if any.
        refresh_pdf: Whether to download the PDF even if its marker is unchanged.

    Returns:
        The result. A failure to fetch is a result with outcome `FAILED`, not an exception.
    """
    raise NotImplementedError


def classify_response(body: bytes, content_type: str, status: int) -> Outcome:
    """Decides what a response is, from its status, content type and root element.

    Args:
        body: The response body.
        content_type: Its `Content-Type`.
        status: Its status.

    Returns:
        `CLML` or `METADATA_ONLY` for a `Legislation` document, with or without text;
        `NOT_LEGISLATION` for another XML root; `NOT_FOUND` for a 404; otherwise `FAILED`.
    """
    raise NotImplementedError
