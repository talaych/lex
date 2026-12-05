"""Territorial extent: the UK jurisdictions in which a provision is law.

`Extent` is a set of `Region` values with the text that it was parsed from. It reads and writes
the `+`-joined form that legislation.gov.uk uses (`E+W+S+N.I.`) and gives the form used in the
site's URLs.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, PlainSerializer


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
    Region.NORTHERN_IRELAND: "ni",
}
# The spellings of one term of an extent (the text between `+` signs). A term is matched after its
# full stops and spaces are removed and its letters are put in capitals, so `S.`, `n.i.` and `N I`
# are read like `S` and `N.I.`. `E.W.` names two regions in one term. `E.U.` is not listed: the
# schema once allowed it for the European Union, which is not a region of the model.
_PUNCTUATION = re.compile(r"[.\s]+")
_SPELLINGS = {
    "E": frozenset({Region.ENGLAND}),
    "W": frozenset({Region.WALES}),
    "S": frozenset({Region.SCOTLAND}),
    "NI": frozenset({Region.NORTHERN_IRELAND}),
    "EW": frozenset({Region.ENGLAND, Region.WALES}),
}


# Texts that the source writes in an extent attribute by mistake, and that are known to recur. Each
# is read as no extent and is not reported as unreadable.
_SOURCE_ERRORS = frozenset(
    {
        # "SAME AS AFFECTED" with its letters joined by `+`, as if they were an extent.
        "S+A+M+E+A+S+A+F+F+E+C+T+E+D",
    }
)


def is_source_error(raw: str) -> bool:
    """Returns whether a value is one of the known source errors, which are read as no extent."""
    return raw.strip() in _SOURCE_ERRORS


class Extent(BaseModel):
    """The set of regions that a provision extends to.

    `raw` is the text that the extent was parsed from, when there is one.
    """

    model_config = ConfigDict(frozen=True)

    # Written to JSON in the order of `_ORDER`, so that the same extent always gives the same text.
    regions: Annotated[
        frozenset[Region],
        PlainSerializer(lambda regions: [r for r in _ORDER if r in regions], when_used="json"),
    ]
    raw: str | None = None

    @classmethod
    def parse(cls, raw: str) -> Extent | None:
        """Parses a `+`-joined value such as `E+W+S` into an extent.

        The value is read all or nothing. Each term between the `+` signs is looked up in a table
        of spellings, which holds the four codes and the variants seen in data (`S.`, `E.W.`,
        `n.i.`, `N I`). A value wrapped in parentheses is read as its content. Empty terms are
        ignored. If any term is not in the table, no part of the value is read.

        Args:
            raw: The text to parse. It is kept as `raw` on the result.

        Returns:
            The extent, or None if the value is blank, is a known source error (see
            `is_source_error`) or has a term that is not in the table, such as `E.U.` or `UK`.
        """
        text = raw.strip()
        if text.startswith("(") and text.endswith(")"):
            text = text[1:-1]
        regions: set[Region] = set()
        for term in text.split("+"):
            if not term.strip():
                continue
            found = _SPELLINGS.get(_PUNCTUATION.sub("", term).upper())
            if found is None:
                return None
            regions |= found
        return cls(regions=frozenset(regions), raw=raw) if regions else None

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
