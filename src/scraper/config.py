"""Settings of the scraper and the scope of a run."""

from __future__ import annotations

import hashlib
import json
import os
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from model.identity import LegislationId
from model.legislation.pdf.route import TranscriptionPolicy
from model.registry import REGISTRY, Category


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

    @property
    def key(self) -> str:
        """A short string that names the scope, and is the same for equal scopes in any run.

        It is the first 12 hex characters of the SHA-256 of the scope's sorted types, years,
        `include_eu` and sorted item paths.
        """
        parts = {
            "types": sorted(self.types) if self.types is not None else None,
            "first_year": self.first_year,
            "last_year": self.last_year,
            "include_eu": self.include_eu,
            "ids": sorted(i.path for i in self.ids) if self.ids is not None else None,
        }
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:12]

    def admits_type(self, code: str) -> bool:
        """Reports whether a type is in scope.

        Args:
            code: A type code such as `ukpga`.

        Returns:
            True if the type is listed (or no types are listed) and, if the type is EU-derived,
            `include_eu` is set. A code that is not in the registry, or is of a type that is not
            legislation (an impact assessment), is not in scope.
        """
        registered = REGISTRY.get(code)
        if registered is None or not registered.is_legislation:
            return False
        if registered.category is Category.EU_RETAINED and not self.include_eu:
            return False
        return self.types is None or code in self.types

    def admits_year(self, year: int | None) -> bool:
        """Reports whether a listing year is in scope.

        Args:
            year: The year of a listing feed, or None for an item with no year (a treaty).

        Returns:
            True if the year lies within `first_year` and `last_year`. An item with no year is in
            scope unless a year limit is set.
        """
        if year is None:
            return self.first_year is None and self.last_year is None
        return (self.first_year is None or year >= self.first_year) and (
            self.last_year is None or year <= self.last_year
        )

    def admits(self, id: LegislationId, year: int | None) -> bool:
        """Reports whether an item is in scope.

        Args:
            id: The identity of the item.
            year: The year the item is listed under.

        Returns:
            True if `ids` is set and holds the item; otherwise whether its type and year are in
            scope.
        """
        if self.ids is not None:
            return id in self.ids
        return self.admits_type(id.type) and self.admits_year(year)


class Settings(BaseModel):
    """Settings that do not change between runs."""

    model_config = ConfigDict(frozen=True)

    base_url: str = "https://www.legislation.gov.uk"
    user_agent: str = "lex-scraper"
    # The most requests a second across all threads. The site limits a client to 1,500 requests
    # in 5 minutes, which is 5 a second; the default leaves a fifth of that for retries.
    requests_per_second: float = 4.0
    max_retries: int = 4  # for transient server errors, which are common on a first request
    backoff_seconds: float = 2.0  # the first retry delay; later ones double it
    timeout_seconds: float = 120.0
    # Threads that fetch, parse or index items at once. An uncached document can take several
    # seconds to arrive, so keeping the request rate up takes about as many threads as that.
    workers: int = Field(default=16, ge=1)
    results_count: int = Field(default=1000, ge=20)  # entries requested per listing page
    update_lookback_days: int = 7  # the floor under the publication-log cursor
    database_dsn: str  # the Postgres connection string
    raw_store: str  # a directory, or an `az://account/container` address
    # The index stage writes to this Qdrant server, to the alias `index_name`. Dense vectors need
    # `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` in the environment.
    qdrant_url: str = "http://localhost:6340"
    qdrant_api_key: str | None = None
    index_name: str = "lex_provisions"
    auxiliary_index_name: str = "lex_auxiliary"  # the alias of the notes collection
    embedding_cache: str | None = None  # a directory that keeps embedded vectors by text hash
    # How readily a vision model reads a PDF in place of its text layer. The model is reached with
    # the environment of the embeddings unless it has its own; see
    # `scraper.legislation.vision.VisionSettings`.
    transcription_policy: TranscriptionPolicy = TranscriptionPolicy.ALL_SCANNED

    @classmethod
    def from_env(cls) -> Settings:
        """Reads the settings from environment variables.

        Every field has a variable named `LEX_` and the field's name in capitals, such as
        `LEX_WORKERS`. `database_dsn` and `raw_store` are required; the variables for the others
        override their defaults.

        Returns:
            The settings, with defaults for the variables that are not set.

        Raises:
            ValueError: If a required variable is missing or a value is invalid.
        """
        fields = {
            name: os.environ[f"LEX_{name.upper()}"]
            for name in cls.model_fields
            if f"LEX_{name.upper()}" in os.environ
        }
        missing = [n for n in ("database_dsn", "raw_store") if n not in fields]
        if missing:
            raise ValueError(
                "missing environment variables: " + ", ".join(f"LEX_{n.upper()}" for n in missing)
            )
        return cls.model_validate(fields)
