"""The publication log, which records every publication, republication and withdrawal.

An entry names the exact resource published, including which version, its format and language,
and whether it is new or a republication. Content types are `legislation`, `associated-documents`,
`changes` and `draft`. The log starts on 5 July 2023, so it serves updates only. The CDN caches a
page for five minutes at most, so a read is at most that stale. The `next` link of a first page is
malformed (it appends `?page=2` to a URL that already has a query, and following it returns the
first page again), so pages are built here, not followed.

The log is walked newest first, from its start, and the walk ends at the first entry older than
the time asked for. The date in the path of the feed is not used to select the time: it selects
the events of that one day, not those from that day on.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections.abc import Iterator
from enum import StrEnum
from itertools import takewhile

from lxml.etree import _Element
from pydantic import BaseModel, ConfigDict

from model.clml.drift import Drift
from model.clml.xml import ATOM, DC, child_text
from model.identity import LegislationId
from scraper.feeds.atom import child_timestamp, fetch_feed, has_next_page, parse_feed
from scraper.http import Fetcher

log = logging.getLogger(__name__)

# The namespace of the tags that are the log's own, such as `ContentType` and `Event`.
PBL = "{http://www.legislation.gov.uk/namespaces/publication-log}"

# `_PDF_CODE` matches the code that starts the file name of a PDF of an associated document, such
# as `uksiem` in `/.../uksiem_...pdf`, and captures it. The codes of explanatory notes end in one
# of `_EXPLANATORY_NOTES_CODE_ENDINGS`: `em` (`uksiem`, a memorandum), `en` (`ssien` and `ukpgaen`,
# an executive note and a note) and `pn` (`ssipn`, a policy note).
_PDF_CODE = re.compile(r"/([a-z]+)_[^/]*\.pdf$", re.IGNORECASE)
_EXPLANATORY_NOTES_CODE_ENDINGS = ("em", "en", "pn")


class ContentType(StrEnum):
    """The content types of the log."""

    LEGISLATION = "legislation"
    ASSOCIATED_DOCUMENTS = "associated-documents"
    CHANGES = "changes"
    DRAFT = "draft"


class Event(StrEnum):
    """What happened to the resource."""

    PUBLISHED = "published"
    WITHDRAWN = "withdrawn"


class PublicationEntry(BaseModel):
    """One event in the publication log."""

    model_config = ConfigDict(frozen=True)

    item: LegislationId  # the legislation the resource belongs to
    # The URI of the exact resource: a version (`.../2019-09-10/data.xml`), a PDF, an association
    # or, for `changes`, the URI of the item's effects feed.
    resource: str
    content_type: ContentType
    event: Event
    format: str | None = None  # `xml`, `pdf`, `html5`
    language: str | None = None
    new: bool = False
    republished: bool = False
    timestamp: dt.datetime  # when the event happened


def publication_log_url(
    *,
    content_type: ContentType | None = None,
    event: Event | None = None,
    page: int = 1,
) -> str:
    """Builds the URL of a page of the publication log, newest events first.

    Args:
        content_type: Only this content type.
        event: Only this event.
        page: The 1-based page number. Pages hold 20 entries.

    Returns:
        The URL, relative to the site, such as
        `/update/legislation/data.feed?sort=date&sortorder=descending&page=2`.
        The first page has no `page` parameter.
    """
    path = "/update"
    if content_type is not None:
        path += f"/{content_type.value}"
    query = ["sort=date", "sortorder=descending"]
    if event is not None:
        query.append(f"event={event.value}")
    if page > 1:
        query.append(f"page={page}")
    return f"{path}/data.feed?{'&'.join(query)}"


def parse_publication_log(xml: bytes) -> tuple[list[PublicationEntry], bool]:
    """Parses a page of the publication log.

    An entry with an unfamiliar content type or event, no readable timestamp or no readable item
    is skipped with a warning.

    Args:
        xml: The bytes of the feed.

    Returns:
        The entries, in the order of the feed, and whether a walk goes on after this page: it has
        a `rel="next"` link and at least one entry.

    Raises:
        ValueError: If the bytes are not an Atom feed.
    """
    feed = parse_feed(xml)
    drift = Drift()
    entries = [
        e for node in feed.findall(ATOM + "entry") if (e := _log_entry(node, drift)) is not None
    ]
    return entries, has_next_page(feed)


def _log_entry(node: _Element, drift: Drift) -> PublicationEntry | None:
    """Reads an entry, or returns None, with a warning, if it cannot be read as an event."""
    raw_id = child_text(node, ATOM + "id") or ""
    try:
        content_type = ContentType(child_text(node, PBL + "ContentType"))
        event = Event(child_text(node, PBL + "Event"))
    except ValueError:
        log.warning("publication log entry skipped: unfamiliar content type or event: %s", raw_id)
        return None
    when = child_timestamp(node, "updated", drift)
    if when is None:
        log.warning("publication log entry skipped: no readable time: %s", raw_id)
        return None
    identifier = child_text(node, DC + "identifier")
    try:
        item = LegislationId.parse(identifier or "")
    except ValueError:
        log.warning("publication log entry skipped: no readable item: %r (%s)", identifier, raw_id)
        return None
    # A published or withdrawn file is named by its own element. An entry for `changes` has none,
    # and its id is the URI of the resource followed by `/{event}/{timestamp}`, so dropping the
    # last two segments leaves the resource.
    resource = (
        child_text(node, PBL + "Item_Published")
        or child_text(node, PBL + "Item_Withdrawn")
        or raw_id.rsplit("/", 2)[0]
    )
    return PublicationEntry(
        item=item,
        resource=resource,
        content_type=content_type,
        event=event,
        format=child_text(node, PBL + "Format"),
        language=child_text(node, DC + "language"),
        new=child_text(node, PBL + "New") == "true",
        republished=child_text(node, PBL + "Republished") == "true",
        timestamp=when,
    )


def iter_publication_log(
    fetcher: Fetcher,
    since: dt.datetime,
    *,
    content_types: frozenset[ContentType] = frozenset({ContentType.LEGISLATION}),
) -> Iterator[PublicationEntry]:
    """Walks the events since a time.

    Each content type is walked on its own, from its first page, in the order of `ContentType`,
    and stops at the first entry older than `since` or at the last page. An event published while
    a walk is under way moves later entries onto the next page, so an entry can be yielded twice,
    and never missed.

    Args:
        fetcher: The client.
        since: Only events from this time on. A time with no zone is taken as UTC.
        content_types: The content types to read.

    Yields:
        Each matching entry, newest first within its content type.

    Raises:
        FetchError: If a page cannot be fetched or its status is not 200.
        ValueError: If a page is not an Atom feed.
    """
    if since.tzinfo is None:
        since = since.replace(tzinfo=dt.UTC)
    for content_type in (c for c in ContentType if c in content_types):
        page = 1
        while True:
            url = publication_log_url(content_type=content_type, page=page)
            entries, has_next = parse_publication_log(fetch_feed(fetcher, url))
            # Entries are newest first, so those wanted are a prefix of the page.
            recent = list(takewhile(lambda entry: entry.timestamp >= since, entries))
            yield from recent
            if len(recent) < len(entries) or not has_next:
                break
            page += 1


def concerns_explanatory_notes(entry: PublicationEntry) -> bool:
    """Reports whether an event of the log is about the explanatory notes of its item.

    An `associated-documents` event is one if it names the XML or HTML of the notes (an address
    under `/notes`, in English) or a PDF whose file name starts with the code of a note
    (`uksiem`, `ssipn`, `ukpgaen`). Impact assessments, correction slips and other documents are
    not.

    Args:
        entry: The entry.

    Returns:
        True if it is.
    """
    if entry.content_type is not ContentType.ASSOCIATED_DOCUMENTS or entry.language not in (
        None,
        "en",
    ):
        return False
    if entry.format in ("xml", "html5"):
        return "/notes" in entry.resource and "/notes/welsh" not in entry.resource
    if entry.format == "pdf":
        match = _PDF_CODE.search(entry.resource)
        return bool(match) and match.group(1).lower().endswith(_EXPLANATORY_NOTES_CODE_ENDINGS)
    return False
