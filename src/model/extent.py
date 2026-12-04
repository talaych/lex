"""Territorial extent: the UK jurisdictions in which a provision is law."""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Region(StrEnum):
    """A jurisdiction recorded by legislation.gov.uk. England and Wales are separate members
    but together form one legal jurisdiction, so they usually occur together."""

    ENGLAND = "E"
    WALES = "W"
    SCOTLAND = "S"
    NORTHERN_IRELAND = "N.I."


class Extent(BaseModel):
    """The set of regions a provision extends to, with the text it was parsed from."""

    model_config = ConfigDict(frozen=True)

    regions: frozenset[Region]
    raw: str | None = None

    @classmethod
    def parse(cls, raw: str, *, on_unrecognised: Callable[[str], None] | None = None) -> Extent:
        """Parse a `+`-joined value such as `E+W+S`. Spelling variants (`S.`, `E.W.`) are
        normalised; tokens that cannot be read are passed to `on_unrecognised` and skipped."""
        raise NotImplementedError

    @classmethod
    def all_regions(cls) -> Extent:
        """The extent covering every region (displayed as "UK" on the website)."""
        raise NotImplementedError

    def applies_to(self, region: Region) -> bool:
        """Whether the provision extends to `region`."""
        raise NotImplementedError

    @property
    def slug(self) -> str:
        """The extent qualifier used in website URLs, e.g. `england+wales`."""
        raise NotImplementedError

    def __str__(self) -> str:
        """The canonical `+`-joined form, e.g. `E+W+S+N.I.`."""
        raise NotImplementedError
