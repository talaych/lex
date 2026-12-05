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

    NEW = "new"  # parsed for the first time; the delta covers the whole item
    CHANGED = "changed"  # parsed again, and the delta is not empty
    UNCHANGED = "unchanged"  # fetched or parsed again, and the fingerprint is the same
    UPGRADED = "upgraded"  # the source went from a PDF to CLML; the delta covers the whole item
    FAILED = "failed"  # a stage failed on the item, which stays pending
    GONE = "gone"  # the site has no legislation at the item's address


class ItemChange(BaseModel):
    """What one run did to one item."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    kind: ChangeKind
    delta: Delta | None = None  # set for CHANGED, and for NEW and UPGRADED
    source_before: SourceKind | None = None  # the item's `parsed_source` before the run
    source_after: SourceKind | None = None  # and after it
    note: str | None = None  # for FAILED and GONE: the error


class RunReport(BaseModel):
    """The counts of one run: the changes by kind, and the work behind them."""

    model_config = ConfigDict(frozen=True)

    run_id: int
    counts: dict[ChangeKind, int] = Field(default_factory=dict)  # items by kind of change
    marked: int = 0  # items that discovery marked as needing a fetch
    provisions_to_embed: int = 0  # the sum of `Delta.to_embed` over the run's changes
    parsed_from_pdf: int = 0  # items parsed with a PDF as their source
    transcribed: int = (
        0  # items the transcribe stage sent to the vision model, or would in a dry run
    )
    transcribed_pages: int = 0  # the pages of those items
    indexed: int = 0  # items the index stage wrote
    records_embedded: int = 0  # records the index stage wrote with new text
    tokens_embedded: int = 0  # the tokens of those records' texts
    unknown_types: list[str] = Field(default_factory=list)  # listed types not in the registry

    def summary(self) -> str:
        """Returns the counts as one line, leaving out those that are zero.

        Returns:
            The counts by kind of change (`nothing done` if there are none), then the items
            marked, the provisions to embed, the items parsed from a PDF, the items transcribed
            with their pages, the items indexed with the records and tokens embedded, and the
            types not in the registry, separated by semicolons.
        """
        counts = ", ".join(f"{kind.value} {n}" for kind, n in sorted(self.counts.items()))
        parts = [counts or "nothing done"]
        if self.marked:
            parts.append(f"{self.marked} marked for fetching")
        if self.provisions_to_embed:
            parts.append(f"{self.provisions_to_embed} provisions to embed")
        if self.parsed_from_pdf:
            parts.append(f"{self.parsed_from_pdf} parsed from a PDF")
        if self.transcribed:
            parts.append(f"{self.transcribed} transcribed ({self.transcribed_pages} pages)")
        elif self.transcribed_pages:
            parts.append(f"{self.transcribed_pages} pages to transcribe")
        if self.indexed:
            parts.append(
                f"{self.indexed} indexed ({self.records_embedded} records, "
                f"{self.tokens_embedded} tokens embedded)"
            )
        elif self.records_embedded:
            parts.append(f"{self.records_embedded} records, {self.tokens_embedded} tokens to embed")
        if self.unknown_types:
            parts.append(f"types not in the registry: {', '.join(self.unknown_types)}")
        return "; ".join(parts)
