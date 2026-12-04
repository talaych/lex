"""The state database: what is known about each item, and where each stage has got to.

It is Postgres, so that several parse and index workers can share it. A stage claims its work
with `FOR UPDATE SKIP LOCKED`, so workers never take the same item.

One row per item holds the hashes that mark how far each stage has got. What is pending is a
comparison, not a queue:

    fetch   `stale` is set: the item is new, discovery marked it, or its last fetch failed
    parse   `xml_hash` (or `pdf_hash`) differs from `parsed_hash`, or `parsed_with` is not the
            current parse version
    index   for a target (an index collection), the item's `fingerprint` differs from the one
            stored for that target, or the target's stored embedding spec differs from the
            current one

Because the comparison is between stored values, a stage that is interrupted leaves the item
pending and nothing else to repair.

What an index target holds of an item is one row per item and target (`IndexedRecord`), not
columns of the item, because there is one collection per embedding spec and a new one is filled
while the old one serves.

Other tables hold aliases (an id that redirects to another), discovery cursors, the snapshot of
types, runs and the changes of each run.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from model.fingerprint import Fingerprint
from model.identity import LegislationId
from model.legislation import SourceKind
from scraper.report import ItemChange, RunReport
from scraper.config import Mode, Scope
from scraper.feeds.listing import ListingEntry
from scraper.feeds.snapshot import Snapshot


class Stage(StrEnum):
    """A stage of the pipeline."""

    FETCH = "fetch"
    PARSE = "parse"
    INDEX = "index"


class ItemRecord(BaseModel):
    """The state of one item."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    year: int | None  # the listing year
    discovered_at: dt.datetime

    # What discovery last saw in the listing.
    listing_updated: dt.datetime | None = None
    version_hint: str | None = None

    # Fetch.
    stale: bool = True  # a fetch is pending: new, named by discovery, or its last fetch failed
    source_kind: SourceKind | None = None
    fetched_at: dt.datetime | None = None
    xml_hash: str | None = None  # the CLML, or the metadata-only document of a PDF-only item
    pdf_hash: str | None = None
    # The date and size that the metadata gave for the PDF, which say whether it changed.
    pdf_marker: str | None = None
    dc_modified: dt.date | None = None
    version_label: str | None = None

    # Parse.
    parsed_hash: str | None = None  # the `xml_hash` or `pdf_hash` that was parsed
    parsed_with: str | None = None  # `PARSE_VERSION` at the time
    extraction_key: str | None = None  # the cached extraction a PDF parse used
    model_hash: str | None = None  # the parsed model, as gzipped JSON, in the raw store
    fingerprint: Fingerprint | None = None

    failures: int = 0
    last_error: str | None = None


class IndexedRecord(BaseModel):
    """What one index target holds of one item."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    target: str  # the collection
    fingerprint: Fingerprint  # of the item as it was indexed
    spec: str  # the embedding spec id, or empty if embedding was off
    indexed_at: dt.datetime


class State:
    """The state database."""

    def __init__(self, dsn: str) -> None:
        raise NotImplementedError

    def migrate(self) -> None:
        """Creates the schema, or brings an existing one up to date."""
        raise NotImplementedError

    # Items.

    def get(self, id: LegislationId) -> ItemRecord | None:
        """Reads an item's record.

        Args:
            id: A canonical id, or an alias of one.

        Returns:
            The record, or None if the item is not known.
        """
        raise NotImplementedError

    def note_listing(self, entries: Iterable[ListingEntry], *, mode: Mode) -> int:
        """Records what discovery saw, creating records for new items.

        Args:
            entries: The listing entries.
            mode: In `Mode.FULL` every item named is marked as needing a fetch. In `Mode.LISTING`
                only items that are new, or whose listing `<updated>` differs from the stored
                one, are.

        Returns:
            The number of items marked as needing a fetch.
        """
        raise NotImplementedError

    def mark_stale(self, ids: Iterable[LegislationId]) -> None:
        """Marks items as needing a fetch, creating records for ones not yet known.

        Args:
            ids: The items, as named by the publication log.
        """
        raise NotImplementedError

    def claim(self, stage: Stage, scope: Scope, limit: int) -> list[ItemRecord]:
        """Claims items whose fetch or parse is pending.

        The rows stay locked until `release`. A worker that dies releases them when its
        connection drops.

        Args:
            stage: `Stage.FETCH` or `Stage.PARSE`. The index stage has `claim_index`.
            scope: Only items in scope.
            limit: The most items to claim.

        Returns:
            The claimed records, with the oldest-pending first.

        Raises:
            ValueError: If `stage` is `Stage.INDEX`.
        """
        raise NotImplementedError

    def claim_index(self, target: str, spec: str, scope: Scope, limit: int) -> list[ItemRecord]:
        """Claims parsed items that a target does not yet hold as they are now.

        An item is pending if it has a parsed model and the target has no record of it, or the
        record's fingerprint or spec differs. The rows stay locked until `release`.

        Args:
            target: The collection.
            spec: The current embedding spec id, or an empty string if embedding is off.
            scope: Only items in scope.
            limit: The most items to claim.

        Returns:
            The claimed records, with the oldest-pending first.
        """
        raise NotImplementedError

    def get_indexed(self, id: LegislationId, target: str) -> IndexedRecord | None:
        """Reads what a target holds of an item.

        Args:
            id: The item.
            target: The collection.

        Returns:
            The record, or None if the target holds nothing of the item.
        """
        raise NotImplementedError

    def record_fetch(self, record: ItemRecord, *, aliases: Iterable[LegislationId] = ()) -> None:
        """Stores the result of a fetch, and the ids that redirect to the item.

        Args:
            record: The record with its fetch fields set.
            aliases: Other ids that redirected to this item.
        """
        raise NotImplementedError

    def record_parse(self, record: ItemRecord) -> None:
        """Stores the result of a parse.

        Args:
            record: The record with its parse fields set.
        """
        raise NotImplementedError

    def record_indexed(self, indexed: IndexedRecord) -> None:
        """Stores that a target holds an item as fingerprinted, replacing any earlier record.

        Args:
            indexed: What the target now holds.
        """
        raise NotImplementedError

    def record_failure(self, id: LegislationId, stage: Stage, error: str) -> None:
        """Records that a stage failed, leaving the item pending.

        Args:
            id: The item.
            stage: The stage that failed.
            error: A message.
        """
        raise NotImplementedError

    def release(self, ids: Iterable[LegislationId]) -> None:
        """Releases claimed items.

        Args:
            ids: The items.
        """
        raise NotImplementedError

    # Cursors, snapshot, runs.

    def get_cursor(self, name: str) -> str | None:
        """Reads a discovery cursor, such as the page reached in `listing/ukpga/1988`.

        Args:
            name: The cursor.

        Returns:
            Its value, or None if it is not set.
        """
        raise NotImplementedError

    def set_cursor(self, name: str, value: str) -> None:
        """Stores a discovery cursor.

        Args:
            name: The cursor.
            value: The value.
        """
        raise NotImplementedError

    def save_snapshot(self, snapshot: Snapshot) -> None:
        """Stores a snapshot of the site's types, replacing the last.

        Args:
            snapshot: The snapshot.
        """
        raise NotImplementedError

    def load_snapshot(self) -> Snapshot | None:
        """Reads the stored snapshot.

        Returns:
            The snapshot, or None if none has been taken.
        """
        raise NotImplementedError

    def start_run(self, mode: Mode, scope: Scope) -> int:
        """Records the start of a run.

        Args:
            mode: The discovery mode.
            scope: The scope.

        Returns:
            The run's id.
        """
        raise NotImplementedError

    def record_change(self, run_id: int, change: ItemChange) -> None:
        """Records what a run did to an item.

        Args:
            run_id: The run.
            change: The change.
        """
        raise NotImplementedError

    def finish_run(self, report: RunReport) -> None:
        """Records the end of a run and its counts.

        Args:
            report: The report.
        """
        raise NotImplementedError
