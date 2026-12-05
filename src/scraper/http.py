"""The HTTP client for legislation.gov.uk.

Every request, including each redirect hop, goes through one limiter, so a process stays under
`Settings.requests_per_second`. The site answers a first request for an uncached resource with a
transient server error now and then, and its error pages are HTML with a success-looking status in
some cases, so the client retries server errors and reports the content type for the caller to
check. `get_pdf` downloads a PDF that an item's metadata lists, for the stages of both legislation
and explanatory notes.
"""

from __future__ import annotations

import datetime as dt
import email.utils
import itertools
import logging
import random
import threading
import time
from typing import TYPE_CHECKING, Self
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict

from model.identity import normalise_uri
from model.legislation import AssociatedDocument

if TYPE_CHECKING:
    from scraper.config import Settings

logger = logging.getLogger(__name__)

SITE = "https://www.legislation.gov.uk"  # the address that the site's own URLs are given under
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_MAX_REDIRECTS = 10
_MAX_RETRY_AFTER = 60.0  # seconds; a longer `Retry-After` is clamped to this
_JITTER = 0.1  # the retry delay grows by up to this fraction, at random
_PDF_MAGIC = b"%PDF"


class FetchError(Exception):
    """A request that did not give a usable response.

    It is a network error or repeated server errors after the retries, or a response with a status
    that the caller cannot use.
    """


class Response(BaseModel):
    """The final response to a request, after redirects.

    A 404 is a response, not an error: it means the resource does not exist. The caller must check
    `content_type` and the root element of the body as well as the status, because an error page
    is HTML.
    """

    model_config = ConfigDict(frozen=True)

    url: str  # the URL of the final response
    status: int
    content_type: str
    body: bytes


class Fetcher:
    """A rate-limited, retrying HTTP client.

    One instance is safe to share between threads. A lock-protected clock spaces the starts of all
    requests, whichever thread makes them, by `1 / Settings.requests_per_second`; a thread that
    has to wait sleeps outside the lock. The connection pool is sized for `Settings.workers`.
    It can be used as a context manager, which closes it.

    Args:
        settings: The base URL, user agent, rate, retry and timeout settings.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._interval = 1.0 / settings.requests_per_second
        self._next_start = 0.0  # on the monotonic clock
        self._clock_lock = threading.Lock()
        self._client = httpx.Client(
            headers={"User-Agent": settings.user_agent, "Accept-Encoding": "gzip"},
            timeout=settings.timeout_seconds,
            follow_redirects=False,
            limits=httpx.Limits(
                max_connections=settings.workers, max_keepalive_connections=settings.workers
            ),
        )

    def get(self, url: str) -> Response:
        """Fetches a URL, following redirects.

        Redirects are followed by hand so that each hop is limited, up to `_MAX_REDIRECTS` hops.
        Server errors, rate responses (429) and request failures (network errors, a body that
        cannot be decoded) are retried with a growing delay, up to `Settings.max_retries` times per
        hop; a `Retry-After` header on a 429 or 503 sets the delay instead, up to
        `_MAX_RETRY_AFTER` seconds. A 429 or 503 also holds back the requests of every other
        thread for the delay. Other statuses, including 404, are returned. A URL that cannot be
        parsed fails at once, without retries.

        Args:
            url: The URL, absolute or relative to `Settings.base_url`.

        Returns:
            The final response.

        Raises:
            FetchError: If the request still failed after its retries, the URL cannot be parsed,
                or the redirects exceed `_MAX_REDIRECTS` hops.
        """
        requested = _join(self._settings.base_url, url)
        current = requested
        hops = 0
        while True:
            response = self._request(current)
            location = response.headers.get("Location")
            if response.status_code not in _REDIRECT_STATUSES or not location:
                break
            if hops == _MAX_REDIRECTS:
                raise FetchError(f"more than {_MAX_REDIRECTS} redirects from {requested}")
            hops += 1
            current = _join(current, location)
        return Response(
            url=current,
            status=response.status_code,
            content_type=response.headers.get("Content-Type", ""),
            body=response.content,
        )

    def close(self) -> None:
        """Releases the connections."""
        self._client.close()

    def __enter__(self) -> Self:
        """Returns the fetcher, to be closed on leaving the `with` block."""
        return self

    def __exit__(self, *exc: object) -> None:
        """Closes the fetcher."""
        self.close()

    def _wait_for_turn(self) -> None:
        """Blocks until this request may start, and reserves the slot after it for the next."""
        with self._clock_lock:
            now = time.monotonic()
            start = max(now, self._next_start)
            self._next_start = start + self._interval
        if start > now:
            time.sleep(start - now)

    def _hold_off(self, seconds: float) -> None:
        """Delays the start of every request, on any thread, by at least `seconds` from now."""
        with self._clock_lock:
            self._next_start = max(self._next_start, time.monotonic() + seconds)

    def _request(self, url: str) -> httpx.Response:
        """Makes one request, retrying a transient failure.

        Args:
            url: The absolute URL.

        Returns:
            The response, of any status other than 429 or 5xx.

        Raises:
            FetchError: If the retries are used up, or the URL cannot be parsed.
        """
        for attempt in itertools.count():
            self._wait_for_turn()
            retry_after: float | None = None
            limited = False
            try:
                response = self._client.get(url)
            except httpx.InvalidURL as e:
                raise FetchError(f"{url}: {e}") from e
            except httpx.RequestError as e:
                failure = f"{type(e).__name__}: {e}"
            else:
                status = response.status_code
                if status != 429 and status < 500:
                    return response
                failure = f"HTTP {status}"
                limited = status in (429, 503)
                if limited:
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
            if attempt == self._settings.max_retries:
                raise FetchError(f"{url}: {failure} after {attempt + 1} attempts")
            delay = retry_after
            if delay is None:
                delay = self._settings.backoff_seconds * 2**attempt
            delay *= 1 + random.uniform(0, _JITTER)
            logger.warning("%s: %s; retrying in %.1fs", url, failure, delay)
            if limited:
                self._hold_off(delay)
            time.sleep(delay)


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


def _join(base: str, url: str) -> str:
    """Resolves a URL against a base, as `urljoin`; a bad URL is a `FetchError`."""
    try:
        return urljoin(base, url)
    except ValueError as e:
        raise FetchError(f"{url!r}: {e}") from e


def _parse_retry_after(value: str | None) -> float | None:
    """Reads a `Retry-After` header, as a number of seconds or an HTTP date.

    Args:
        value: The header value, if there is one.

    Returns:
        The delay in seconds, clamped to the range 0 to `_MAX_RETRY_AFTER`, or None if the header is
        absent or unreadable.
    """
    if value is None:
        return None
    value = value.strip()
    if value.isdigit():
        return min(float(value), _MAX_RETRY_AFTER)
    when = _parse_http_date(value)
    if when is None:
        return None
    return min(max((when - dt.datetime.now(dt.UTC)).total_seconds(), 0.0), _MAX_RETRY_AFTER)


def _parse_http_date(value: str | None) -> dt.datetime | None:
    """Reads an HTTP date header.

    Args:
        value: The header value, if there is one.

    Returns:
        The time in UTC, or None if absent or unreadable.
    """
    if not value:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)
