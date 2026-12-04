"""Territorial extent: the UK jurisdictions in which a provision is law.

`Extent` is a set of `Region` values with the text that it was parsed from. It reads and writes
the `+`-joined form that legislation.gov.uk uses (`E+W+S+N.I.`) and gives the form used in the
site's URLs.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Region(StrEnum):
    """A jurisdiction recorded by legislation.gov.uk.

    The values are the codes that the site uses. England and Wales are separate members, but
    together they form one legal jurisdiction, so they usually occur together.
    """

    ENGLAND = "E"
    WALES = "W"
    SCOTLAND = "S"
    NORTHERN_IRELAND = "N.I."


# Canonical order of the regions, and the names the website uses for them in URLs.
_ORDER = (Region.ENGLAND, Region.WALES, Region.SCOTLAND, Region.NORTHERN_IRELAND)
_SLUGS = {
    Region.ENGLAND: "england",
    Region.WALES: "wales",
    Region.SCOTLAND: "scotland",
    Region.NORTHERN_IRELAND: "northern-ireland",
}
_NI = re.compile(r"N\.?\s*I\.?", re.IGNORECASE)
_SEPARATORS = re.compile(r"[+.,\s]+")


class Extent(BaseModel):
    """The set of regions that a provision extends to.

    `raw` is the text that the extent was parsed from, when there is one.
    """

    model_config = ConfigDict(frozen=True)

    regions: frozenset[Region]
    raw: str | None = None

    @classmethod
    def parse(cls, raw: str, *, on_unrecognised: Callable[[str], None] | None = None) -> Extent:
        """Parses a `+`-joined value such as `E+W+S` into an extent.

        Spelling variants such as `S.`, `E.W.` and `N I` are accepted. Commas, full stops and
        whitespace also separate regions. A token that is not a region is skipped.

        Args:
            raw: The text to parse. It is kept as `raw` on the result.
            on_unrecognised: Called with each token that is not a region, so that the caller
                can report it. By default such tokens are skipped silently.

        Returns:
            The extent. It has no regions if no token was recognised.
        """
        regions: set[Region] = set()
        for token in _SEPARATORS.split(_NI.sub("NI", raw)):
            if not token:
                continue
            code = "N.I." if token.upper() == "NI" else token.upper()
            try:
                regions.add(Region(code))
            except ValueError:
                if on_unrecognised is not None:
                    on_unrecognised(token)
        return cls(regions=frozenset(regions), raw=raw)

    @classmethod
    def all_regions(cls) -> Extent:
        """Returns the extent that covers every region.

        The website displays it as "UK". `raw` is the canonical form, `E+W+S+N.I.`.
        """
        extent = cls(regions=frozenset(_ORDER))
        return extent.model_copy(update={"raw": str(extent)})

    def applies_to(self, region: Region) -> bool:
        """Returns whether the extent includes a region.

        Args:
            region: The region to look for.
        """
        return region in self.regions

    @property
    def slug(self) -> str:
        """The extent qualifier used in website URLs, such as `england+wales`."""
        return "+".join(_SLUGS[r] for r in _ORDER if r in self.regions)

    def __str__(self) -> str:
        """Returns the canonical `+`-joined form, such as `E+W+S+N.I.`.

        The regions are always in the order England, Wales, Scotland, Northern Ireland.
        """
        return "+".join(r.value for r in _ORDER if r in self.regions)
