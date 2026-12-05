"""Helpers shared by the readers of the Atom feeds.

`fetch_feed` fetches a page and raises unless the status is 200, `parse_feed` reads the bytes of a
feed into its root element, `has_next_page` says whether a walk goes on, and `child_timestamp`
reads a timestamp from a child element of an entry.
"""

from __future__ import annotations

import datetime as dt

from lxml import etree
from lxml.etree import _Element

from model.clml.drift import Drift
from model.clml.xml import ATOM, child_text, parse_value
from scraper.http import FetchError, Fetcher

_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)


def fetch_feed(fetcher: Fetcher, url: str) -> bytes:
    """Fetches a feed.

    Args:
        fetcher: The client.
        url: The URL, relative to the site.

    Returns:
        The body of the response.

    Raises:
        FetchError: If the request failed or the status is not 200.
    """
    response = fetcher.get(url)
    if response.status != 200:
        raise FetchError(f"{url}: HTTP {response.status}")
    return response.body


def parse_feed(xml: bytes) -> _Element:
    """Reads an Atom feed.

    Args:
        xml: The bytes of the feed.

    Returns:
        The `feed` element.

    Raises:
        ValueError: If the bytes are not XML or the root element is not an Atom `feed`.
    """
    try:
        root = etree.fromstring(xml, _PARSER)
    except etree.LxmlError as error:
        raise ValueError(f"not an Atom feed: {error}") from error
    if root.tag != ATOM + "feed":
        raise ValueError(f"not an Atom feed: the root element is {root.tag}")
    return root


def has_next_page(feed: _Element) -> bool:
    """Reports whether a walk of a feed goes on after this page.

    Args:
        feed: The `feed` element of a page.

    Returns:
        True if the page has a `rel="next"` link and at least one entry.
    """
    has_link = any(link.get("rel") == "next" for link in feed.findall(ATOM + "link"))
    return has_link and feed.find(ATOM + "entry") is not None


def child_timestamp(node: _Element, name: str, drift: Drift) -> dt.datetime | None:
    """Reads the text of an Atom child element, such as `updated`, as a timestamp.

    Args:
        node: The parent element.
        name: The local name of the child element, in the Atom namespace.
        drift: The collector that receives an unreadable timestamp.

    Returns:
        The timestamp as an aware datetime, taking one with no zone as UTC, or None if the child
        is missing, blank or not a timestamp.
    """
    return parse_value(_timestamp, child_text(node, ATOM + name), name, "text", drift)


def _timestamp(raw: str) -> dt.datetime:
    """Reads an ISO 8601 timestamp as an aware datetime, taking a timestamp with no zone as UTC."""
    value = dt.datetime.fromisoformat(raw.strip())
    return value if value.tzinfo is not None else value.replace(tzinfo=dt.UTC)
