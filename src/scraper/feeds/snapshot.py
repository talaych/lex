"""The types that the site lists and the years in which each has items.

`take_snapshot` reads the type facets of `/all/data.feed` and, for each type in the registry, the
year facets of the type's own feed. Only the first entry of a feed is requested, because the
facets do not depend on the page size. `Snapshot.unregistered` reports the types that the site
lists and `model.registry` does not.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict

from model.clml.xml import LEGISLATION
from model.registry import REGISTRY
from scraper.feeds.atom import fetch_feed, parse_feed
from scraper.http import Fetcher

log = logging.getLogger(__name__)

_TYPE_FEED_PATH = re.compile(r"^/([^/]+)/data\.feed$")


class TypeFacet(BaseModel):
    """One type as the site lists it."""

    model_config = ConfigDict(frozen=True)

    # The years in which the type has items, ascending. A type that is not listed by year, such
    # as the EU treaties, has none, and its items are read from the feed of the whole type. So
    # does a type that is not in the registry, whose years are not requested.
    years: list[int]


class Snapshot(BaseModel):
    """The types that the site lists."""

    model_config = ConfigDict(frozen=True)

    types: dict[str, TypeFacet]  # by code

    def unregistered(self) -> list[str]:
        """Returns the codes that the snapshot lists and `model.registry` does not.

        Returns:
            The codes, in the order of the snapshot.
        """
        return [code for code in self.types if code not in REGISTRY]


def take_snapshot(fetcher: Fetcher) -> Snapshot:
    """Reads the types and the years of each from the site.

    Facets of the form `Type|ukamended=true` are filters and are skipped, because they count the
    same items again.

    Args:
        fetcher: The client.

    Returns:
        The snapshot. The years of a type that is not in the registry are not requested.

    Raises:
        FetchError: If a feed cannot be fetched or its status is not 200.
        ValueError: If a feed is not an Atom feed.
    """
    feed = parse_feed(fetch_feed(fetcher, "/all/data.feed?results-count=1"))
    types: dict[str, TypeFacet] = {}
    for facet in feed.iter(LEGISLATION + "facetType"):
        if "|" in facet.get("type", ""):
            continue
        match = _TYPE_FEED_PATH.match(urlsplit(facet.get("href", "")).path)
        if match is None:
            log.warning("type facet skipped: unreadable %r", dict(facet.attrib))
            continue
        code = match.group(1)
        types[code] = TypeFacet(years=_years(fetcher, code) if code in REGISTRY else [])
    return Snapshot(types=types)


def _years(fetcher: Fetcher, code: str) -> list[int]:
    """Returns the years in the year facets of a type's feed, which are those with items."""
    feed = parse_feed(fetch_feed(fetcher, f"/{code}/data.feed?results-count=1"))
    years = (facet.get("year", "") for facet in feed.iter(LEGISLATION + "facetYear"))
    return sorted(int(year) for year in years if year.isdigit())
