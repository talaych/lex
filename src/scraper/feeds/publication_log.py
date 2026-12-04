"""The publication log, which records every publication, republication and withdrawal.

An entry names the exact resource published, including which version, its format and language,
and whether it is new or a republication. Content types are `legislation`, `associated-documents`,
`changes` and `draft`. The log starts on 5 July 2023, so it serves updates only, and pages are
cached for five minutes at most. Its first page has a malformed `next` link, so pages are built
here, not followed.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from model.identity import LegislationId
from scraper.http import Fetcher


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

    item: LegislationId | None  # the legislation the resource belongs to, if it can be read
    resource: str  # the URI of the exact resource: a version, a PDF, an association
    content_type: ContentType
    event: Event
    format: str | None = None  # `xml`, `pdf`, `html5`
    language: str | None = None
    new: bool = False
    republished: bool = False
    timestamp: dt.datetime


class PublicationPage(BaseModel):
    """One page of the publication log."""

    model_config = ConfigDict(frozen=True)

    page: int
    entries: list[PublicationEntry]
    has_next: bool


def publication_log_url(
    since: dt.datetime | None = None,
    *,
    content_type: ContentType | None = None,
    event: Event | None = None,
    page: int = 1,
) -> str:
    """Builds the URL of a page of the publication log.

    Args:
        since: Only events from this time on. Dates are matched at day level by the site, so the
            caller filters entries again by `timestamp`.
        content_type: Only this content type.
        event: Only this event.
        page: The 1-based page number. Pages hold 20 entries.

    Returns:
        The URL, relative to the site.
    """
    raise NotImplementedError


def parse_publication_log(xml: bytes, *, page: int) -> PublicationPage:
    """Parses a page of the publication log.

    Args:
        xml: The bytes of the feed.
        page: The page number the feed was requested as.

    Returns:
        The page. An entry whose resource cannot be tied to an item has `item` of None.

    Raises:
        ValueError: If the bytes are not an Atom feed.
    """
    raise NotImplementedError


def iter_publication_log(
    fetcher: Fetcher,
    since: dt.datetime,
    *,
    content_types: frozenset[ContentType] = frozenset({ContentType.LEGISLATION}),
) -> Iterator[PublicationEntry]:
    """Walks the events since a time.

    The log is read with a cache-busting parameter only if it is older than its five-minute
    lifetime allows; callers that poll more often than that pass the time of their last read.

    Args:
        fetcher: The client.
        since: Only events from this time on.
        content_types: The content types to read.

    Yields:
        Each matching entry, newest first.
    """
    raise NotImplementedError
