"""The listing feeds, which list items of legislation by type and year.

An entry says that an item exists and carries its title, dates and links, but not whether CLML is
available for it. There is no last-page link and `leg:morePages` is not a page count, so a walk
stops at the first page that has no `next` link or no entries.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Iterator
from urllib.parse import urlsplit

from lxml.etree import _Element
from pydantic import BaseModel, ConfigDict

from model.clml.drift import Drift
from model.clml.xml import ATOM, UKM, child_text, parse_date
from model.identity import LegislationId
from scraper.feeds.atom import child_timestamp, fetch_feed, has_next_page, parse_feed
from scraper.http import Fetcher

log = logging.getLogger(__name__)


class ListingEntry(BaseModel):
    """One item in a listing feed."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId  # from the entry's `/id/` URI, which is the canonical (regnal) form
    title: str
    # The year of the feed the entry was listed under, a calendar year. None for an entry of the
    # feed of a whole type, which is not listed by year.
    year: int | None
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

    entries: list[ListingEntry]
    has_next: bool  # whether a walk goes on: a `rel="next"` link and at least one entry


def listing_url(
    type_code: str,
    year: int | None = None,
    *,
    page: int = 1,
    results_count: int = 1000,
) -> str:
    """Builds the URL of a page of a listing feed.

    Args:
        type_code: A type code such as `ukpga`.
        year: The year, or None for the feed of the whole type.
        page: The 1-based page number.
        results_count: The number of entries per page.

    Returns:
        The URL, relative to the site, such as `/ukpga/1985/data.feed?results-count=1000&page=2`.
        The first page has no `page` parameter.
    """
    query = [f"results-count={results_count}"]
    if page > 1:
        query.append(f"page={page}")
    path = f"/{type_code}/{year}" if year is not None else f"/{type_code}"
    return f"{path}/data.feed?{'&'.join(query)}"


def parse_listing(xml: bytes, *, year: int | None) -> ListingPage:
    """Parses a page of a listing feed.

    An entry with an unfamiliar type code, an unreadable id or no readable `updated` is skipped
    with a warning, not fatal.

    Args:
        xml: The bytes of the feed.
        year: The year of the feed, which is attached to each entry, or None for the feed of a
            whole type.

    Returns:
        The page.

    Raises:
        ValueError: If the bytes are not an Atom feed.
    """
    feed = parse_feed(xml)
    drift = Drift()
    nodes = feed.findall(ATOM + "entry")
    entries = [e for node in nodes if (e := _listing_entry(node, year, drift)) is not None]
    return ListingPage(entries=entries, has_next=has_next_page(feed))


def _listing_entry(node: _Element, year: int | None, drift: Drift) -> ListingEntry | None:
    """Reads an entry, or returns None, with a warning, if it has no readable id or `updated`."""
    raw_id = child_text(node, ATOM + "id")
    try:
        id = LegislationId.parse(raw_id or "")
    except ValueError:
        log.warning("listing entry skipped: unreadable or unfamiliar id %r", raw_id)
        return None
    updated = child_timestamp(node, "updated", drift)
    if updated is None:
        log.warning("listing entry skipped: no readable updated time for %s", id.path)
        return None
    creation = node.find(UKM + "CreationDate")
    # The default link is the one with no `rel`; it points at the latest version.
    default = next((a for a in node.findall(ATOM + "link") if a.get("rel") is None), None)
    return ListingEntry(
        id=id,
        title=child_text(node, ATOM + "title") or "",
        year=year,
        updated=updated,
        published=child_timestamp(node, "published", drift),
        creation_date=parse_date(
            None if creation is None else creation.get("Date"), "CreationDate", "Date", drift
        ),
        version_hint=_version_hint(id, None if default is None else default.get("href")),
    )


def _version_hint(id: LegislationId, href: str | None) -> str | None:
    """Returns the version segment of an entry's default link, or None if it has none.

    The link is the item's address followed by the version; a link that is only the address (or
    that is not under the item's address) has no version, and its last segment is not one.
    """
    if href is None:
        return None
    prefix = f"/{id.path}/"
    path = urlsplit(href).path
    if not path.startswith(prefix):
        return None
    return path[len(prefix) :].strip("/") or None


def iter_listing(
    fetcher: Fetcher,
    type_code: str,
    year: int | None = None,
    *,
    results_count: int = 1000,
) -> Iterator[ListingPage]:
    """Walks the pages of a listing feed from the first.

    Pages are built from `page=N` and the `next` links are not followed. A page is yielded before
    the next one is fetched, so a caller that stops reading fetches no more pages.

    Args:
        fetcher: The client.
        type_code: A type code such as `ukpga`.
        year: The year, or None for the whole type.
        results_count: The number of entries per page.

    Yields:
        Each page, up to and including the first with no `next` link or no entries.

    Raises:
        FetchError: If a page cannot be fetched or its status is not 200.
        ValueError: If a page is not an Atom feed. A walk never stops silently on a bad page,
            because the items after it would be lost.
    """
    page = 1
    while True:
        url = listing_url(type_code, year, page=page, results_count=results_count)
        result = parse_listing(fetch_feed(fetcher, url), year=year)
        yield result
        if not result.has_next:
            return
        page += 1
