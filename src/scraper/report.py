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
    KNOWN = "known"  # a stage failed on the item as the register of known failures says it does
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
    notes_fetched: int = 0  # note documents the notes fetch stored, new or changed
    notes_parsed: int = 0  # note documents the notes parse converted
    notes_removed: int = 0  # note documents dropped because the item no longer has them
    notes_planned: int = 0  # note documents that a dry run of a notes stage would work on
    notes_marked: int = 0  # items whose notes the publication log named
    notes_indexed: int = 0  # items whose notes the notes index stage wrote or deleted
    notes_records_embedded: int = 0  # note records the notes index stage wrote with new text
    notes_tokens_embedded: int = 0  # the tokens of those records' texts
    indexed: int = 0  # items the index stage wrote
    records_embedded: int = 0  # records the index stage wrote with new text
    tokens_embedded: int = 0  # the tokens of those records' texts
    unknown_types: list[str] = Field(default_factory=list)  # listed types not in the registry
    # Items on the register of known failures whose stage succeeded in the run.
    known_fixed: list[str] = Field(default_factory=list)

    def summary(self) -> str:
        """Returns the counts as one line, leaving out those that are zero.

        Returns:
            The counts by kind of change (`nothing done` if there are none), then the items
            marked, the provisions to embed, the items parsed from a PDF, the items transcribed
            with their pages, the note documents fetched, parsed and removed (or, in a dry run, to
            be worked on), the items indexed with the records and tokens embedded, the same for the
            items whose notes were indexed, the types not in the registry, and the items of the
            register of known failures that have been fixed, separated by semicolons.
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
        if self.notes_marked:
            parts.append(f"{self.notes_marked} items with notes marked")
        for count, what in (
            (self.notes_fetched, "fetched"),
            (self.notes_parsed, "parsed"),
            (self.notes_removed, "removed"),
        ):
            if count:
                parts.append(f"{count} notes {what}")
        if self.notes_planned:
            parts.append(f"{self.notes_planned} notes to work on")
        if self.indexed:
            parts.append(
                f"{self.indexed} indexed ({self.records_embedded} records, "
                f"{self.tokens_embedded} tokens embedded)"
            )
        elif self.records_embedded:
            parts.append(f"{self.records_embedded} records, {self.tokens_embedded} tokens to embed")
        if self.notes_indexed:
            parts.append(
                f"{self.notes_indexed} items' notes indexed ({self.notes_records_embedded} "
                f"records, {self.notes_tokens_embedded} tokens embedded)"
            )
        elif self.notes_records_embedded:
            parts.append(
                f"{self.notes_records_embedded} note records, "
                f"{self.notes_tokens_embedded} tokens to embed"
            )
        if self.unknown_types:
            parts.append(f"types not in the registry: {', '.join(self.unknown_types)}")
        if self.known_fixed:
            parts.append(f"fixed, to remove from known failures: {', '.join(self.known_fixed)}")
        return "; ".join(parts)
