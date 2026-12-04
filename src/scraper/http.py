"""The HTTP client for legislation.gov.uk.

Every request, including each redirect hop, goes through one limiter, so a process stays under
`Settings.requests_per_second`. The site answers a first request for an uncached resource with a
transient server error now and then, and its error pages are HTML with a success-looking status in
some cases, so the client retries server errors and reports the content type for the caller to
check.
"""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict

from scraper.config import Settings


class FetchError(Exception):
    """A request that failed after its retries: a network error or repeated server errors."""


class Response(BaseModel):
    """The final response to a request, after redirects.

    A 404 is a response, not an error: it means the resource does not exist. The caller must check
    `content_type` and the root element of the body as well as the status, because an error page
    is HTML.
    """

    model_config = ConfigDict(frozen=True)

    url: str  # the URL of the final response
    requested_url: str
    redirects: list[str]  # the URLs passed through, in order
    status: int
    content_type: str
    body: bytes
    last_modified: dt.datetime | None = None  # day-level only; not a reliable change check


class Fetcher:
    """A rate-limited, retrying HTTP client."""

    def __init__(self, settings: Settings) -> None:
        raise NotImplementedError

    def get(self, url: str, *, cache_bust: bool = False) -> Response:
        """Fetches a URL, following redirects.

        Redirects are followed by hand so that each hop is limited. Server errors and rate
        responses (429) are retried with a growing delay, up to `Settings.max_retries`. Other
        statuses, including 404, are returned.

        Args:
            url: The URL, absolute or relative to `Settings.base_url`.
            cache_bust: Whether to add a throwaway query parameter with a unique value. The CDN
                includes the query string in its cache key, so this makes it generate the
                response afresh. It is for update passes over feeds, which are cached for up to
                an hour. A request-side `Cache-Control: no-cache` has no effect.

        Returns:
            The final response.

        Raises:
            FetchError: If the request still failed after its retries.
        """
        raise NotImplementedError

    def close(self) -> None:
        """Releases the connections."""
        raise NotImplementedError
