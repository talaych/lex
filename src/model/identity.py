"""Identifiers for legislation and for provisions within it.

`LegislationId` is the identity of an item (type, year and number) and can be read from a
legislation.gov.uk URI. The module also holds the functions that put URIs into their canonical
form and that build the URI of a provision.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

_HOST = re.compile(r"^(?:https?://)?(?:www\.)?legislation\.gov\.uk", re.IGNORECASE)
_SITE = re.compile(r"^(?:https?://)?(?:www\.)?legislation\.gov\.uk(?=[/?#]|$)", re.IGNORECASE)
_YEAR = re.compile(r"^\d{4}$")
# A regnal reign: a monarch's abbreviation with an optional number (`Geo5`, `Vict`, `Ann`),
# or two joined by `and` (`Edw8and1Geo6`, `WillandMar`). It starts with a capital, which keeps
# ordinary path segments (`effect`, `directive`) out. A regnal-year range follows, e.g. `22-23`.
_REIGN = re.compile(r"^[A-Z][a-z]+\d*(?:and\d*[A-Z][a-z]+\d*)?$")
_REGNAL_YEARS = re.compile(r"^\d+(?:-\d+)?$")


class LegislationId(BaseModel):
    """The canonical identity of an item of legislation.

    It is the same for every version and language of the item.

    `year` is the path segment or segments as they appear in the `/id/` URI. It is a calendar
    year (`2018`), or for early Acts a regnal form (`Geo5/22-23`). `number` is the chapter or
    registered number.
    """

    model_config = ConfigDict(frozen=True)

    type: str
    year: str
    number: str

    @classmethod
    def parse(cls, value: str) -> LegislationId:
        """Parses an `/id/` URI, a document URI or a path into an identity.

        Any host, version, language, format or provision suffix is ignored, as are a query string
        and a fragment.

        Args:
            value: A URI or path such as `http://www.legislation.gov.uk/id/ukpga/2018/12` or
                `ukpga/2018/12/section/3`.

        Returns:
            The identity of the item.

        Raises:
            ValueError: If no identity can be read from `value`.
        """
        path = _HOST.sub("", value.strip()).split("?")[0].split("#")[0]
        parts = [p for p in path.split("/") if p]
        if parts and parts[0] == "id":
            parts = parts[1:]
        if len(parts) >= 3 and _YEAR.match(parts[1]):
            return cls(type=parts[0], year=parts[1], number=parts[2])
        if len(parts) >= 4 and _REIGN.match(parts[1]) and _REGNAL_YEARS.match(parts[2]):
            return cls(type=parts[0], year=f"{parts[1]}/{parts[2]}", number=parts[3])
        raise ValueError(f"not a legislation identifier: {value!r}")

    @property
    def path(self) -> str:
        """The path form, `type/year/number`, such as `ukpga/2018/12` or `ukpga/Geo5/22-23/4`."""
        return f"{self.type}/{self.year}/{self.number}"

    @property
    def id_uri(self) -> str:
        """The stable identifier URI, such as `http://www.legislation.gov.uk/id/ukpga/2018/12`."""
        return f"http://www.legislation.gov.uk/id/{self.path}"

    @property
    def is_regnal(self) -> bool:
        """Returns whether the year is in the regnal form rather than a calendar year."""
        return not _YEAR.match(self.year)


def normalise_uri(uri: str) -> str:
    """Returns a legislation.gov.uk URI in its canonical scheme and host.

    The canonical form begins `http://www.legislation.gov.uk`. The same URI is written in places
    with `https`, or without `www`.

    Args:
        uri: The URI to normalise. Surrounding whitespace is removed.

    Returns:
        The URI with its scheme and host made canonical. A URI on another host is returned with
        only the whitespace removed.
    """
    return _SITE.sub("http://www.legislation.gov.uk", uri.strip(), count=1)


def provision_uri(work: LegislationId, element_id: str) -> str:
    """Returns a best-effort `/id/` URI for a provision, from its CLML element id.

    It is for elements that do not carry an `IdURI`. The hyphens of the id become path
    separators, so `section-19-2` gives `.../section/19/2`.

    Args:
        work: The item that holds the provision.
        element_id: The `id` attribute of the CLML element.

    Returns:
        The URI of the provision.
    """
    # A cross-heading's id ends in a slug of its title, whose hyphens are not path separators; an
    # underscore ends the slug and starts the rest of the path.
    segments = []
    for piece in element_id.split("_"):
        head, marker, slug = piece.partition("crossheading-")
        segments.append(head.replace("-", "/") + (f"crossheading/{slug}" if marker else ""))
    return f"{work.id_uri}/{'/'.join(segments)}"
