"""A snapshot of the types that the site lists, taken from the facets of `/all/data.feed`.

The facets give each type's code, long name and item count. The per-type feeds give the first and
last year. A snapshot is stored, so that a feed outage cannot block a run, and it is refreshed on
request. The curated registry in `model.registry` holds what the feeds do not say (legislature,
citation style, category); the snapshot is checked against it.
"""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict

from scraper.http import Fetcher


class TypeFacet(BaseModel):
    """One type as the site lists it."""

    model_config = ConfigDict(frozen=True)

    code: str
    name: str
    count: int
    first_year: int | None = None
    last_year: int | None = None


class Snapshot(BaseModel):
    """The types that the site listed at a time."""

    model_config = ConfigDict(frozen=True)

    taken_at: dt.datetime
    types: dict[str, TypeFacet]  # by code

    def unregistered(self) -> list[str]:
        """Returns the codes that the snapshot lists and `model.registry` does not.

        Returns:
            The codes, in the order of the snapshot. An unregistered code is a warning and is
            never ingested.
        """
        raise NotImplementedError

    def years(self, code: str) -> range:
        """Returns the years to walk for a type.

        Args:
            code: A type code.

        Returns:
            The range from the type's first to its last year, or an empty range for a type with
            no years.
        """
        raise NotImplementedError


def take_snapshot(fetcher: Fetcher) -> Snapshot:
    """Reads the facets and the year range of each type from the site.

    Facets of the form `Type|ukamended=true` are filters and are skipped, because they count the
    same items again.

    Args:
        fetcher: The client.

    Returns:
        The snapshot.
    """
    raise NotImplementedError
