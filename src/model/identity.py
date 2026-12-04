"""Identifiers for legislation and for provisions within it."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class LegislationId(BaseModel):
    """Canonical identity of an item of legislation (independent of version and language).

    `year` is the path segment(s) as they appear in the `/id/` URI: a calendar year (`2018`),
    or a regnal form for early Acts (`Geo5/22-23`). `number` is the chapter or registered number.
    """

    model_config = ConfigDict(frozen=True)

    type: str
    year: str
    number: str

    @classmethod
    def parse(cls, value: str) -> LegislationId:
        """Parse an `/id/` URI, a document URI or a path. Any version, language, format or
        provision suffix is ignored."""
        raise NotImplementedError

    @property
    def path(self) -> str:
        """`type/year/number`, e.g. `ukpga/2018/12` or `ukpga/Geo5/22-23/4`."""
        raise NotImplementedError

    @property
    def id_uri(self) -> str:
        """The stable identifier URI, e.g. `http://www.legislation.gov.uk/id/ukpga/2018/12`."""
        raise NotImplementedError

    @property
    def is_regnal(self) -> bool:
        """Whether the year is a regnal-year form."""
        raise NotImplementedError


def provision_uri(work: LegislationId, element_id: str) -> str:
    """Best-effort `/id/` URI of a provision from its CLML element id (`section-19-2` becomes
    `.../section/19/2`), for elements that do not carry an `IdURI`."""
    raise NotImplementedError
