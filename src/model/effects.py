"""Effects: records of one provision of legislation changing another."""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict


class InForce(BaseModel):
    """A date from which an effect is in force, with the commencement wording."""

    model_config = ConfigDict(frozen=True)

    date: dt.date | None = None
    applied: bool = False
    qualification: str | None = None  # e.g. "wholly in force", "for certain purposes"


class Effect(BaseModel):
    """A change made by one item of legislation (the affecting item) to another (the affected
    item), as listed in the changes feeds and in a document's unapplied effects."""

    model_config = ConfigDict(frozen=True)

    effect_id: str
    type: str  # e.g. "words inserted", "substituted", "repealed"
    applied: bool = False
    required_applied: bool = False

    affected_uri: str  # `/id/` URI of the affected item
    affected_provisions: str  # as written, e.g. "s. 17(6)"
    affected_provision_uris: list[str] = []
    affecting_uri: str
    affecting_provisions: str
    affecting_provision_uris: list[str] = []

    in_force: list[InForce] = []
    commencement_authority: list[str] = []  # provision URIs
    modified: str | None = None
