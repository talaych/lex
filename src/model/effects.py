"""Effects: records of one item of legislation changing another.

An `Effect` is one change that an affecting item makes to an affected item, as listed in the
changes feeds and in a document's unapplied effects. Its `InForce` entries record when the change
comes into force.
"""

from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from model.extent import Extent


class InForce(BaseModel):
    """One commencement entry of an effect.

    The entry gives the date from which the effect is in force, with the commencement wording,
    or states that it is prospective: not in force and not yet given a date.
    """

    model_config = ConfigDict(frozen=True)

    date: dt.date | None = None
    prospective: bool = False
    applied: bool = False  # applied to the text (the English text, for a dual-language item)
    welsh_applied: bool | None = None  # applied to the Welsh text; None for other items
    qualification: str | None = None  # e.g. "wholly in force", "for specified purposes"
    other_qualification: str | None = None  # the wording that goes with a qualification "Other"
    comments: str | None = None
    notes: str | None = None
    appended_commentary: str | None = None
    commencing_uri: str | None = None  # `/id/` URI of the instrument that brings it into force
    commencing_provisions: list[str] = Field(default_factory=list)  # provision URIs
    commencing_savings: list[str] = Field(default_factory=list)  # provision URIs


class Effect(BaseModel):
    """A change made by one item of legislation to another.

    The item that makes the change is the affecting item and the item that is changed is the
    affected item. Each side gives its provisions, as written and as URIs.

    The extent fields are as follows:

    * `affected_extent` and `affecting_extent` are where the provisions extend.
    * `affected_effects_extent` and `affecting_effects_extent` are where the effect extends. For
      the affecting side, `affecting_effects_same_as_affected` is true when the source says
      "same as affected" instead of giving an extent.
    * The `*_territorial_application` fields hold the same information for provisions that apply
      to a territory, rather than extend to it.
    """

    model_config = ConfigDict(frozen=True)

    effect_id: str
    type: str  # e.g. "words inserted", "substituted", "repealed"
    applied: bool = False
    required_applied: bool = False
    requires_welsh_applied: bool | None = None  # None for items that are not dual-language

    affected_uri: str  # `/id/` URI of the affected item
    affected_title: str | None = None
    affected_provisions: str  # as written, e.g. "s. 17(6)"
    affected_provision_uris: list[str] = Field(default_factory=list)
    affecting_uri: str
    affecting_title: str | None = None
    affecting_provisions: str
    affecting_provision_uris: list[str] = Field(default_factory=list)

    affected_extent: Extent | None = None
    affected_effects_extent: Extent | None = None
    affected_territorial_application: Extent | None = None
    affecting_extent: Extent | None = None
    affecting_effects_extent: Extent | None = None
    affecting_effects_same_as_affected: bool = False
    affecting_territorial_application: Extent | None = None

    in_force: list[InForce] = Field(default_factory=list)
    commencement_authority: list[str] = Field(default_factory=list)  # provision URIs
    savings: list[str] = Field(default_factory=list)  # provision URIs of the saving provisions

    notes: str | None = None  # explains the effect to readers, e.g. why it is not applied
    comments: str | None = None  # guidance to the editor who applies the effect
    type_notes: str | None = None
    appended_commentary: str | None = None  # added to the commentary the site generates

    created: dt.datetime | None = None
    modified: dt.datetime | None = None
    applied_modified: dt.datetime | None = None  # when `applied` last changed
    welsh_applied_modified: dt.datetime | None = None
