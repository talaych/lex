"""Effects: records of one item of legislation changing another.

An `Effect` is one change that an affecting item makes to an affected item, as listed in the
changes feeds and in a document's unapplied effects. Its `InForce` entries record when the change
comes into force.
"""

from __future__ import annotations

import datetime as dt
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from model.extent import Extent


class RefKind(StrEnum):
    """What a `ProvisionRef` stands for."""

    SECTION = "section"  # one provision
    RANGE_START = "range_start"  # the first provision of a range
    RANGE_END = "range_end"  # the last provision of a range
    CITATION = "citation"  # an item of legislation, rather than a provision of one


class ProvisionRef(BaseModel):
    """A reference to a provision, or to an item of legislation, in an effect.

    A range of provisions is two references, the `RANGE_START` and the `RANGE_END`, one after the
    other. The provisions between them are not listed. The extent and start date fields are set
    only on the sections that CLML gives them for, and describe the provision as the effect
    sees it.
    """

    model_config = ConfigDict(frozen=True)

    kind: RefKind
    uri: str  # `/id/` URI of the provision or item
    # The provision does not exist on the site: `Section@Missing`, or the `MissingStart` or
    # `MissingEnd` of the range that the section ends.
    missing: bool = False
    # The provision on the site that was found in place of one that is missing: `Section@FoundRef`,
    # or the `FoundStart` or `FoundEnd` of the range, as the identifier of the provision.
    found_ref: str | None = None
    extent: Extent | None = None  # `Section@Extent`
    extent_status: str | None = None  # `Section@ExtentStatus`, e.g. "Inherited"
    start_date: dt.date | None = None  # `Section@StartDate`: when the provision came into force
    start_date_status: str | None = None  # `Section@StartDateStatus`, e.g. "Inherited"
    title: str | None = None  # `Citation@Title`: the title of the item cited
    text: str | None = None  # the text of a `Citation`, e.g. "2015 c. 9 (N.I.)"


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
    commencing_provisions: list[ProvisionRef] = Field(default_factory=list)
    commencing_savings: list[ProvisionRef] = Field(default_factory=list)


class Effect(BaseModel):
    """A change made by one item of legislation to another.

    The item that makes the change is the affecting item and the item that is changed is the
    affected item. Each side gives its provisions, as written and as references.

    The extent fields are as follows:

    * `affected_extent` and `affecting_extent` are where the provisions extend.
    * `affected_effects_extent` and `affecting_effects_extent` are where the effect extends. The
      source can say "same as affected" instead of giving an extent. The matching
      `affected_effects_same_as_affected` or `affecting_effects_same_as_affected` is then true.
    * The `*_territorial_application` fields hold the same information for provisions that apply
      to a territory, rather than extend to it.
    """

    model_config = ConfigDict(frozen=True)

    effect_id: str
    type: str  # e.g. "words inserted", "substituted", "repealed"
    applied: bool = False  # always false in a document's unapplied effects, by definition
    required_applied: bool = False
    requires_welsh_applied: bool | None = None  # None for items that are not dual-language

    affected_uri: str  # `/id/` URI of the affected item
    affected_title: str | None = None
    affected_provisions: str  # as written, e.g. "s. 17(6)"
    affected_provision_refs: list[ProvisionRef] = Field(default_factory=list)
    affecting_uri: str
    affecting_title: str | None = None
    affecting_provisions: str
    affecting_provision_refs: list[ProvisionRef] = Field(default_factory=list)
    # The affecting item as free text, e.g. "1992 c. 012" or "1997 SI0135" (`affectingLegislation`).
    affecting_legislation: str | None = None
    # The message that the site gives when it cannot name the item on one side of the effect
    # (`Affected`, `Affecting`): "Affected legislation isn't present in database", "Affecting
    # legislation isn't present in database", or "More than one possible item of affected
    # legislation". None when the item is named.
    affected_error: str | None = None
    affecting_error: str | None = None
    # `AffectingRoyalAssent`: the date of royal assent of the affecting Act. It is no longer
    # given for new effects.
    affecting_royal_assent: dt.date | None = None
    # `AffectingCommencementSections`: the `/id/` URI of the provision of the affecting item that
    # gives authority for the in-force dates, as `commencement_authority` does for a provision
    # found in the effect's own `CommencementAuthority`.
    affecting_commencement_sections: str | None = None
    # `AffectedExtentSections` and `AffectingExtentSections`: the `/id/` URI of a provision of
    # the affected or affecting item, as written. The editorial system generated them when the
    # effects were loaded in bulk, and no longer uses them.
    affected_extent_sections: str | None = None
    affecting_extent_sections: str | None = None

    affected_extent: Extent | None = None
    affected_effects_extent: Extent | None = None
    affected_effects_same_as_affected: bool = False
    affected_territorial_application: Extent | None = None
    affecting_extent: Extent | None = None
    affecting_effects_extent: Extent | None = None
    affecting_effects_same_as_affected: bool = False
    affecting_territorial_application: Extent | None = None

    in_force: list[InForce] = Field(default_factory=list)
    # The item that the effect commences, when the effect is a commencement order (`Commenced`).
    commenced: list[ProvisionRef] = Field(default_factory=list)
    commencement_authority: list[ProvisionRef] = Field(default_factory=list)
    savings: list[ProvisionRef] = Field(default_factory=list)  # the saving provisions

    notes: str | None = None  # explains the effect to readers, e.g. why it is not applied
    comments: str | None = None  # guidance to the editor who applies the effect
    type_notes: str | None = None
    appended_commentary: str | None = None  # added to the commentary the site generates
    suggested_commentary: str | None = None  # the site uses it instead of generating a commentary

    created: dt.datetime | None = None
    modified: dt.datetime | None = None
    applied_modified: dt.datetime | None = None  # when `applied` last changed
    welsh_applied_modified: dt.datetime | None = None
    # `New`: set by the editorial system while it loads effects, to say that the effect is not yet
    # in its database and is to be left out of its update list. `NewRandomSeq`: an integer that
    # the schema describes as no longer in use.
    new: bool = False
    new_random_seq: int | None = None
