"""The listing feeds, which list items of legislation by type and year.

An entry says that an item exists and carries its title, dates and links, but not whether CLML is
available for it. Pages are newest first, there is no last-page link, and `leg:morePages` is not a
page count, so a walk stops when a page has no `next` link or fewer entries than requested.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator

from pydantic import BaseModel, ConfigDict

from model.identity import LegislationId
from scraper.http import Fetcher


class ListingEntry(BaseModel):
    """One item in a listing feed."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId  # from the entry's `/id/` URI, which is the canonical (regnal) form
    title: str
    year: int | None  # the year of the feed it was listed under, which is a calendar year
    # The entry-level `<updated>`. It moves on editorial activity on the item, and sometimes for
    # housekeeping, so it is a trigger to look at an item, never proof that it changed.
    updated: dt.datetime
    published: dt.datetime | None = None
    creation_date: dt.date | None = None  # enactment or making date
    # The last segment of the entry's default link: `enacted`, `made`, `adopted`, `created`, or
    # the date of the latest point-in-time version. It does not move on editorial updates.
    version_hint: str | None = None


class ListingPage(BaseModel):
    """One page of a listing feed."""

    model_config = ConfigDict(frozen=True)

    page: int  # 1-based
    entries: list[ListingEntry]
    has_next: bool
    total_results: int | None  # present on year-level feeds only


def listing_url(
    type_code: str,
    year: int | None = None,
    *,
    page: int = 1,
    results_count: int = 1000,
    sort_modified: bool = False,
) -> str:
    """Builds the URL of a page of a listing feed.

    Args:
        type_code: A type code such as `ukpga`.
        year: The year, or None for the feed of the whole type.
        page: The 1-based page number.
        results_count: The number of entries per page.
        sort_modified: Whether to sort by `<updated>`, newest first, instead of by the default
            order. This is what an update pass reads.

    Returns:
        The URL, relative to the site.
    """
    raise NotImplementedError


def parse_listing(xml: bytes, *, page: int, year: int | None) -> ListingPage:
    """Parses a page of a listing feed.

    An entry with an unfamiliar type code or an unreadable id is skipped and reported, not
    fatal.

    Args:
        xml: The bytes of the feed.
        page: The page number the feed was requested as.
        year: The year of the feed, which is attached to each entry.

    Returns:
        The page.

    Raises:
        ValueError: If the bytes are not an Atom feed.
    """
    raise NotImplementedError


def iter_listing(
    fetcher: Fetcher,
    type_code: str,
    year: int | None = None,
    *,
    start_page: int = 1,
    results_count: int = 1000,
    sort_modified: bool = False,
    cache_bust: bool = False,
) -> Iterator[ListingPage]:
    """Walks the pages of a listing feed.

    Pages are yielded one at a time, so the caller can record `ListingPage.page` as a cursor and
    resume from the next page after an interruption.

    Args:
        fetcher: The client.
        type_code: A type code such as `ukpga`.
        year: The year, or None for the whole type.
        start_page: The page to begin at.
        results_count: The number of entries per page.
        sort_modified: Whether to read the feed sorted by `<updated>`, newest first.
        cache_bust: Whether to make the CDN generate each page afresh.

    Yields:
        Each page, until one has no next page.
    """
    raise NotImplementedError
