"""What a run did: the change to each item, and the counts for the run.

The state database stores these. They answer "what was new from this scrape", which legislation
and which of its provisions, and they are for reporting; the stages decide what to do from the
item's stored hashes and fingerprints, not from these.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from model.fingerprint import Delta
from model.identity import LegislationId
from model.legislation import SourceKind


class ChangeKind(StrEnum):
    """What a run did to an item."""

    NEW = "new"  # no earlier parse; full processing
    CHANGED = "changed"  # the delta is not empty and says what
    UNCHANGED = "unchanged"  # fetched or parsed again, and the fingerprint is the same
    UPGRADED = "upgraded"  # the source kind went from a PDF to CLML; full replacement
    FAILED = "failed"  # the stage failed; the item stays pending
    GONE = "gone"  # the site no longer has the item


class ItemChange(BaseModel):
    """What one run did to one item."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    kind: ChangeKind
    delta: Delta | None = None  # set for CHANGED, and for NEW and UPGRADED
    source_before: SourceKind | None = None
    source_after: SourceKind | None = None
    note: str | None = None  # for FAILED: the error


class RunReport(BaseModel):
    """What a run did, in counts."""

    model_config = ConfigDict(frozen=True)

    run_id: int
    counts: dict[ChangeKind, int] = Field(default_factory=dict)
    provisions_to_embed: int = 0  # the sum of `Delta.to_embed` over the run's changes
    pdf_only: int = 0  # items parsed from a PDF
    unknown_types: list[str] = Field(default_factory=list)
