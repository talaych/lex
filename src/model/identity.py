"""Identifiers for legislation and for provisions within it.

`LegislationId` is the identity of an item (type, year and number, or type and name) and can be
read from a legislation.gov.uk URI. The module also holds the functions that put URIs into their
canonical form and that build the URI of a provision.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

from model.registry import REGISTRY

_HOST = re.compile(r"^(?:https?://)?(?:www\.)?legislation\.gov\.uk", re.IGNORECASE)
_SITE = re.compile(r"^(?:https?://)?(?:www\.)?legislation\.gov\.uk(?=[/?#]|$)", re.IGNORECASE)
_YEAR = re.compile(r"^\d{4}$")
# The segments of an identity are tested by position. After the type comes either a calendar year
# or a regnal reign, then (for a reign) a regnal-year range, then the number. A reign is any word
# that starts with a letter, so it can carry a session (`Cha2Sess4`) or join two monarchs
# (`Edw8and1Geo6`, or `Edw8&1Geo6` in the Acts of the Parliament of Northern Ireland, which a feed
# can give as `Edw8&amp;1Geo6`). A regnal-year range is one or more numbers joined by hyphens (`22-23`, and
# `12-13-14` for a session that spanned three regnal years).
_REIGN = re.compile(r"^[A-Za-z][A-Za-z0-9&]*$")
_REGNAL_YEARS = re.compile(r"^\d+(?:-\d+)*$")
# An Act of the Old Scottish Parliament carries a session between its calendar year and its number
# (`aosp/1540/SessDec3/10`): the word `Sess`, the month and the day the session began.
_SESSION = re.compile(r"^Sess[A-Za-z]+\d+$")
# A number is letters and digits (`12`, `xxvii`, `011079768X`). A name is a word that starts with a
# letter and may be hyphenated (`teu`, `eea-agreement`).
_NUMBER = re.compile(r"^[A-Za-z0-9]+$")
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9-]*$")
# The first token of an id that is a path in the document. Each token is also a path segment of
# provision URIs. Ids that start otherwise are generated (`p00150`, `t00012`) or are not paths
# in this document.
_STRUCTURAL_ID = re.compile(
    r"^(?:group|title|part|chapter|section|article|regulation|rule|schedule|annex|appendix"
    r"|crossheading|paragraph|division)(?:-|$)"
)


class LegislationId(BaseModel):
    """The canonical identity of an item of legislation.

    It is the same for every version and language of the item.

    `year` is the path segment or segments as they appear in the `/id/` URI. It is a calendar
    year (`2018`), a calendar year and a session (`1540/SessDec3`), or for early Acts a regnal
    form (`Geo5/22-23`). `number` is the chapter or registered number.

    An item of a type that the registry marks as identified by name (the EU treaties) has no year
    and no number. Its `year` is empty and its `number` holds the name, as in `eut/teu`.
    """

    model_config = ConfigDict(frozen=True)

    type: str
    year: str = ""
    number: str

    @classmethod
    def parse(cls, value: str) -> LegislationId:
        """Parses an `/id/` URI, a document URI or a path into an identity.

        Any host, version, language, format or provision suffix is ignored, as are a query string
        and a fragment. The first segment must be a registered type code. What follows is a
        calendar year and a number, a calendar year, a session and a number, a reign, a
        regnal-year range and a number, or (for a type identified by name) a name.

        Args:
            value: A URI or path such as `http://www.legislation.gov.uk/id/ukpga/2018/12`,
                `ukpga/2018/12/section/3` or `eut/teu`.

        Returns:
            The identity of the item.

        Raises:
            ValueError: If no identity can be read from `value`.
        """
        path = _HOST.sub("", value.strip().replace("&amp;", "&")).split("?")[0].split("#")[0]
        parts = [p for p in path.split("/") if p]
        if parts and parts[0] == "id":
            parts = parts[1:]
        if parts and parts[0] in REGISTRY:
            code, rest = parts[0], parts[1:]
            if REGISTRY[code].slug_id and rest and _NAME.match(rest[0]):
                return cls(type=code, number=rest[0])
            if (
                len(rest) >= 3
                and _YEAR.match(rest[0])
                and _SESSION.match(rest[1])
                and _NUMBER.match(rest[2])
            ):
                return cls(type=code, year=f"{rest[0]}/{rest[1]}", number=rest[2])
            if (
                len(rest) >= 2
                and _YEAR.match(rest[0])
                and _NUMBER.match(rest[1])
                and not _SESSION.match(rest[1])
            ):
                return cls(type=code, year=rest[0], number=rest[1])
            if (
                len(rest) >= 3
                and _REIGN.match(rest[0])
                and _REGNAL_YEARS.match(rest[1])
                and _NUMBER.match(rest[2])
            ):
                return cls(type=code, year=f"{rest[0]}/{rest[1]}", number=rest[2])
        raise ValueError(f"not a legislation identifier: {value!r}")

    @property
    def path(self) -> str:
        """The path form, such as `ukpga/2018/12`, `ukpga/Geo5/22-23/4` or `eut/teu`."""
        return (
            f"{self.type}/{self.year}/{self.number}" if self.year else f"{self.type}/{self.number}"
        )

    @property
    def id_uri(self) -> str:
        """The stable identifier URI, such as `http://www.legislation.gov.uk/id/ukpga/2018/12`."""
        return f"http://www.legislation.gov.uk/id/{self.path}"

    @property
    def is_regnal(self) -> bool:
        """Returns whether the year is in the regnal form rather than a calendar year.

        An identity with no year is not regnal.
        """
        return bool(self.year) and not _YEAR.match(self.year)

    @property
    def calendar_year(self) -> int | None:
        """The year as a number, or None if the identity is regnal or has no year."""
        return int(self.year) if _YEAR.match(self.year) else None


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


def provision_uri(work: LegislationId, element_id: str) -> str | None:
    """Returns the `/id/` URI of a provision, derived from its CLML element id.

    It is for elements that do not carry an `IdURI`. An id that begins with a structural token
    (`section`, `schedule`, `part` and the rest) is a path with hyphens for slashes, so
    `section-19-2` gives `.../section/19/2`. Any other id, such as the generated `p00150`, names
    no provision and gives None.

    Args:
        work: The item that holds the provision.
        element_id: The `id` attribute of the CLML element.

    Returns:
        The URI of the provision, or None if the id cannot be turned into one.
    """
    if not _STRUCTURAL_ID.match(element_id):
        return None
    # A cross-heading's id ends in a slug of its title, whose hyphens are not path separators; an
    # underscore ends the slug and starts the rest of the path.
    segments = []
    for piece in element_id.split("_"):
        head, marker, slug = piece.partition("crossheading-")
        segments.append(head.replace("-", "/") + (f"crossheading/{slug}" if marker else ""))
    return f"{work.id_uri}/{'/'.join(segments)}"
