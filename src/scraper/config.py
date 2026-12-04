"""Settings of the scraper and the scope of a run."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from model.identity import LegislationId


class Mode(StrEnum):
    """How discovery decides which items to fetch."""

    # Every in-scope item is fetched, and the hashes decide whether anything changed. The
    # listings are used only to find the items.
    FULL = "full"
    # Only items that are new, or whose listing `<updated>` differs from the stored one, are
    # fetched. It is cheaper but can miss a change that does not move `<updated>`. The version
    # date is not a safe trigger, because editorial updates happen without a new version.
    LISTING = "listing"
    # The publication log is read from a stored cursor, less a lookback floor, and the items it
    # names are fetched.
    UPDATE = "update"


class Scope(BaseModel):
    """The items that a run covers.

    An unset field does not restrict. The years are those of the listing feeds, which for a
    regnal-form Act are the calendar year of the Act, so they are applied to the listing and not
    to the id. EU types (`eur`, `eudn`) are left out unless `include_eu` is set.
    """

    model_config = ConfigDict(frozen=True)

    types: frozenset[str] | None = None  # type codes, e.g. {"ukpga", "uksi"}
    first_year: int | None = None
    last_year: int | None = None
    ids: frozenset[LegislationId] | None = None  # only these items, whatever else is set
    include_eu: bool = False

    def admits_type(self, code: str) -> bool:
        """Reports whether a type is in scope.

        Args:
            code: A type code such as `ukpga`.

        Returns:
            True if the type is listed (or no types are listed) and, if the type is EU-derived,
            `include_eu` is set. A code that is not in the registry is not in scope.
        """
        raise NotImplementedError

    def admits_year(self, year: int | None) -> bool:
        """Reports whether a listing year is in scope.

        Args:
            year: The year of a listing feed, or None for an item with no year (a treaty).

        Returns:
            True if the year lies within `first_year` and `last_year`. An item with no year is in
            scope unless a year limit is set.
        """
        raise NotImplementedError

    def admits(self, id: LegislationId, year: int | None) -> bool:
        """Reports whether an item is in scope.

        Args:
            id: The identity of the item.
            year: The year the item is listed under.

        Returns:
            True if `ids` is set and holds the item; otherwise whether its type and year are in
            scope.
        """
        raise NotImplementedError


class Settings(BaseModel):
    """Settings that do not change between runs."""

    model_config = ConfigDict(frozen=True)

    base_url: str = "https://www.legislation.gov.uk"
    user_agent: str = "lex-scraper"
    # The ceiling that has been sustained without any sign of limiting is about 0.95 a second.
    requests_per_second: float = 0.95
    max_retries: int = 4  # for transient server errors, which are common on a first request
    backoff_seconds: float = 2.0  # the first retry delay; later ones double it
    timeout_seconds: float = 120.0
    results_count: int = Field(default=1000, ge=20)  # entries requested per listing page
    update_lookback_days: int = 7  # the floor under the publication-log cursor
    database_dsn: str  # the Postgres connection string
    raw_store: str  # a directory, or an `az://account/container` address

    @classmethod
    def from_env(cls) -> Settings:
        """Reads the settings from environment variables.

        Returns:
            The settings, with defaults for the variables that are not set.

        Raises:
            ValueError: If a required variable is missing or a value is invalid.
        """
        raise NotImplementedError
