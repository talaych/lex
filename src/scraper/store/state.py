"""The state database: what is known about each item, and where each stage has got to.

It is Postgres, so that several workers, in threads or processes, can share it. A stage claims
its work by setting a lease on the rows (`claimed_until`), choosing them with
`FOR UPDATE SKIP LOCKED`, so workers never take the same item. A lease that runs out, because a
worker died, makes the item claimable again.

One row per item holds the hashes that mark how far each stage has got. What is pending is a
comparison, not a queue:

    fetch   `stale` is set: the item is new, discovery marked it, or its last fetch failed
    parse   `source_hash` differs from `parsed_hash`, or `parsed_with` is not the current parse
            version
    index   for a target (an index collection), the item's `fingerprint` differs from the one
            stored for that target, or the target's stored embedding spec differs from the
            current one

Because the comparison is between stored values, a stage that is interrupted leaves the item
pending and nothing else to repair.

What an index target holds of an item is one row per item and target (`IndexedRecord`), not
columns of the item, because there is one collection per embedding spec and a new one is filled
while the old one serves. The row holds the fingerprint and the parsed model's hash that the target
was written for, and an item is pending for the target until both match the item's.

Other tables hold aliases (an id that redirects to another), discovery cursors, the snapshot of
types, runs and the changes of each run.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from collections.abc import Iterable, Iterator
from itertools import islice
from typing import Any, Self, TypeVar

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict

from model.fingerprint import Fingerprint
from model.identity import LegislationId
from model.legislation import SourceKind
from model.registry import REGISTRY
from scraper.config import Mode, Scope
from scraper.feeds.listing import ListingEntry
from scraper.feeds.snapshot import Snapshot
from scraper.report import ItemChange, RunReport
from scraper.store.schema import MIGRATIONS

log = logging.getLogger(__name__)

_T = TypeVar("_T")

_MAX_CONNECTIONS = 16
_BATCH = 1000  # rows to a statement when writing entries
_MIGRATION_LOCK = 7_210_452  # the advisory lock that serialises `migrate`


class ItemRecord(BaseModel):
    """The state of one item."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    listing_year: int | None  # the year of the listing feed the item was found under
    discovered_at: dt.datetime

    # What discovery last saw in the listing. `dc_modified`, `version_label` and `version_hint`
    # are kept so that a later full crawl can measure whether the listing shortcut
    # (`Mode.LISTING`) would have caught each change.
    listing_updated: dt.datetime | None = None
    version_hint: str | None = None

    # Fetch.
    stale: bool = True  # a fetch is pending: new, named by discovery, or its last fetch failed
    fetched_at: dt.datetime | None = None
    xml_hash: str | None = None  # the CLML, or the metadata-only document of a PDF-only item
    pdf_hash: str | None = None
    # What a parse reads: the `xml_hash`, followed by `+` and the `pdf_hash` for an item whose
    # source is a PDF, and by `+` and the `transcript_hash` if there is one.
    source_hash: str | None = None
    # The date and size that the metadata gave for the PDF, which say whether it changed.
    pdf_marker: str | None = None
    # A vision model's transcript of the PDF, as gzipped JSON in the raw store. It is kept for as
    # long as the PDF is, and is part of what a parse reads.
    transcript_hash: str | None = None
    dc_modified: dt.date | None = None  # the document's `dc:modified`
    version_label: str | None = None

    # Transcription: the `pdf_hash` that the stage has decided how to read, and the `TranscriptionPolicy` that
    # it decided under. A PDF is read from its text layer unless it has a transcript.
    transcribed_hash: str | None = None
    transcribed_with: str | None = None
    transcribed_by: str | None = None  # the `VisionTranscriber.identity` that made the transcript

    # Parse.
    parsed_hash: str | None = None  # the `source_hash` that was parsed
    parsed_with: str | None = None  # `PARSE_VERSION` at the time
    # The kind of source the last parse used: CLML if the item has CLML text, otherwise
    # PDF_TEXT (the item's source is its PDF, read from the text layer) or PDF_VISION (read from
    # a vision-model transcription of its pages).
    parsed_source: SourceKind | None = None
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
    model_hash: str | None = None  # of the parsed model that the document record points to
    spec: str  # the embedding spec id, or empty if embedding was off
    indexed_at: dt.datetime


# The fields of `ItemRecord` that are columns of `item` of the same name, which `_record` copies
# as they are. `id` is rebuilt from the type, year and number columns, and `fingerprint` is
# stored compressed.
_COPIED_FIELDS = tuple(
    name for name in ItemRecord.model_fields if name not in ("id", "fingerprint")
)


# The condition that makes an item pending for the index stage: it has a parsed model and the
# target has no record of it with the same spec and fingerprint. Its placeholders are the target
# and the spec.
_INDEX_PENDING = (
    "model_hash IS NOT NULL AND NOT EXISTS (SELECT 1 FROM indexed x"
    " WHERE x.path = item.path AND x.target = %s AND x.spec = %s"
    " AND x.digest IS NOT DISTINCT FROM item.fingerprint_digest"
    " AND x.model_hash IS NOT DISTINCT FROM item.model_hash)"
)

# `State.note_listing`: creates the items, and marks existing ones as needing a fetch, taking the
# entry's listing fields; `coalesce` keeps the stored year when the entry gives none.
_NOTE_LISTING = (
    "INSERT INTO item (path, type, year, number, listing_year, discovered_at,"
    " listing_updated, version_hint)"
    " SELECT p, t, y, n, ly, now(), u, h"
    " FROM unnest(%s::text[], %s::text[], %s::text[], %s::text[], %s::int[],"
    " %s::timestamptz[], %s::text[]) AS e(p, t, y, n, ly, u, h)"
    " ON CONFLICT (path) DO UPDATE SET stale = true,"
    " listing_year = coalesce(EXCLUDED.listing_year, item.listing_year),"
    " listing_updated = EXCLUDED.listing_updated, version_hint = EXCLUDED.version_hint"
)
# The same, but an existing item is marked only if its listing `<updated>` has moved.
_NOTE_LISTING_CHANGED = (
    _NOTE_LISTING + " WHERE item.listing_updated IS DISTINCT FROM EXCLUDED.listing_updated"
)


class State:
    """The state database.

    Args:
        dsn: The Postgres connection string. Connections are pooled, up to 16, so one instance
            is safe to share between threads.
        lease: How long a claim lasts before another worker may take the item.
    """

    def __init__(self, dsn: str, *, lease: dt.timedelta = dt.timedelta(hours=1)) -> None:
        self._lease = lease
        self._pool = ConnectionPool(
            dsn,
            min_size=1,
            max_size=_MAX_CONNECTIONS,
            kwargs={"row_factory": dict_row, "options": "-c timezone=UTC"},
            open=False,
        )
        self._pool.open(wait=True, timeout=30)

    def __enter__(self) -> Self:
        """Returns the state, to be closed on leaving the `with` block."""
        return self

    def __exit__(self, *exc: object) -> None:
        """Closes the connections."""
        self.close()

    def close(self) -> None:
        """Closes the connections."""
        self._pool.close()

    def migrate(self) -> None:
        """Creates the schema, or brings an existing one up to date.

        The migrations are applied in one transaction under an advisory lock, so concurrent
        callers wait for each other and each migration is applied once.
        """
        with self._pool.connection() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATION_LOCK,))
            conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version integer NOT NULL)")
            row = conn.execute("SELECT coalesce(max(version), 0) AS version FROM schema_version")
            current = row.fetchone()["version"]
            for version, sql in enumerate(MIGRATIONS[current:], start=current + 1):
                conn.execute(sql)
                conn.execute("INSERT INTO schema_version (version) VALUES (%s)", (version,))
            log.debug("schema at version %d", len(MIGRATIONS))

    # Items.

    def get(self, id: LegislationId) -> ItemRecord | None:
        """Reads an item's record.

        Args:
            id: A canonical id, or an alias of one.

        Returns:
            The record, or None if the item is not known.
        """
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT * FROM item WHERE path = %(p)s"
                " OR path = (SELECT canonical FROM alias WHERE alias = %(p)s)"
                " ORDER BY path = %(p)s DESC LIMIT 1",
                {"p": id.path},
            ).fetchone()
        return _record(row) if row else None

    def note_listing(self, entries: Iterable[ListingEntry], *, mode: Mode) -> int:
        """Records what discovery saw, creating records for new items.

        `listing_updated` and `version_hint` hold what the listing said when the item was last
        marked as needing a fetch. They are written only together with that mark (and when the
        item is created), never alone, so a stored `<updated>` that differs from what the site
        holds always has a pending fetch behind it. A `Mode.LISTING` pass compares the entry
        with that value; an item that is already pending and whose entry has moved again is
        marked once more and takes the newer values. `record_fetch` leaves the two fields as they
        are.

        Entries are written `_BATCH` to a statement. An item's `listing_year` is the entry's year,
        or the calendar year of its id if the entry has none; an item that is already known keeps
        its stored year when the entry gives neither.

        Args:
            entries: The listing entries.
            mode: In `Mode.FULL` every item named is marked as needing a fetch. In `Mode.LISTING`
                only items that are new, or whose listing `<updated>` differs from the stored
                one, are.

        Returns:
            The number of items marked as needing a fetch, or created.
        """
        sql = _NOTE_LISTING if mode is Mode.FULL else _NOTE_LISTING_CHANGED
        marked = 0
        with self._pool.connection() as conn:
            for chunk in _chunks(entries, _BATCH):
                rows = list({e.id.path: e for e in chunk}.values())
                cur = conn.execute(
                    sql,
                    (
                        [e.id.path for e in rows],
                        [e.id.type for e in rows],
                        [e.id.year for e in rows],
                        [e.id.number for e in rows],
                        [e.year if e.year is not None else e.id.calendar_year for e in rows],
                        [e.updated for e in rows],
                        [e.version_hint for e in rows],
                    ),
                )
                marked += cur.rowcount
        return marked

    def mark_stale(self, ids: Iterable[LegislationId]) -> None:
        """Marks items as needing a fetch, creating records for ones not yet known.

        A new item's `listing_year` is the calendar year of its id (none for a regnal year); a
        known item keeps its own. An id that is an alias marks the item it redirects to.

        Args:
            ids: The items, as named by the publication log.
        """
        with self._pool.connection() as conn:
            for chunk in _chunks(ids, _BATCH):
                rows = list({i.path: i for i in chunk}.values())
                conn.execute(
                    "INSERT INTO item (path, type, year, number, listing_year, discovered_at)"
                    " SELECT p, t, y, n, ly, now()"
                    " FROM unnest(%s::text[], %s::text[], %s::text[], %s::text[], %s::int[])"
                    " AS e(p, t, y, n, ly)"
                    " WHERE NOT EXISTS (SELECT 1 FROM alias WHERE alias = e.p)"
                    " ON CONFLICT (path) DO UPDATE SET stale = true",
                    (
                        [i.path for i in rows],
                        [i.type for i in rows],
                        [i.year for i in rows],
                        [i.number for i in rows],
                        [i.calendar_year for i in rows],
                    ),
                )
                conn.execute(
                    "UPDATE item SET stale = true FROM alias"
                    " WHERE alias.alias = ANY(%s) AND item.path = alias.canonical",
                    ([i.path for i in rows],),
                )

    def claim_fetch(self, scope: Scope, limit: int) -> list[ItemRecord]:
        """Claims items whose fetch is pending.

        The items are leased until `release`, or until the lease runs out.

        Args:
            scope: Only items in scope.
            limit: The most items to claim.

        Returns:
            The claimed records, those that have failed least first and then the oldest
            discovered.
        """
        return self._claim("stale", [], "discovered_at", scope, limit)

    def claim_parse(self, scope: Scope, parse_version: str, limit: int) -> list[ItemRecord]:
        """Claims fetched items whose parse is pending.

        An item is pending if its `source_hash` is not the one that was parsed, or it was parsed
        with another version. An item with a PDF waits until the transcribe stage has decided how
        the PDF is read. The items are leased until `release`, or until the lease runs out.

        Args:
            scope: Only items in scope.
            parse_version: The current parse version.
            limit: The most items to claim.

        Returns:
            The claimed records, those that have failed least first and then the oldest fetched.
        """
        return self._claim(
            "source_hash IS NOT NULL AND (pdf_hash IS NULL OR transcribed_hash = pdf_hash)"
            " AND (parsed_hash IS DISTINCT FROM source_hash OR parsed_with IS DISTINCT FROM %s)",
            [parse_version],
            "fetched_at",
            scope,
            limit,
        )

    def claim_transcribe(
        self, scope: Scope, policy: str, limit: int, *, redo_for: str | None = None
    ) -> list[ItemRecord]:
        """Claims fetched items with a PDF that the transcribe stage has not yet seen as it is now.

        An item is pending if its PDF is not the one that the stage last decided on, or that was
        decided under another policy. The items are leased until `release`, or until the lease
        runs out.

        Args:
            scope: Only items in scope.
            policy: The current `TranscriptionPolicy`, by value.
            limit: The most items to claim.
            redo_for: A transcriber identity. If it is set, the items claimed are instead those
                that have a transcript that another identity made.

        Returns:
            The claimed records, those that have failed least first and then the oldest fetched.
        """
        if redo_for is not None:
            return self._claim(
                "pdf_hash IS NOT NULL AND transcript_hash IS NOT NULL"
                " AND transcribed_by IS DISTINCT FROM %s",
                [redo_for],
                "fetched_at",
                scope,
                limit,
            )
        return self._claim(
            "pdf_hash IS NOT NULL AND (transcribed_hash IS DISTINCT FROM pdf_hash"
            " OR transcribed_with IS DISTINCT FROM %s)",
            [policy],
            "fetched_at",
            scope,
            limit,
        )

    def claim_index(self, target: str, spec: str, scope: Scope, limit: int) -> list[ItemRecord]:
        """Claims parsed items that a target does not yet hold as they are now.

        An item is pending if it has a parsed model and the target has no record of it, or the
        record's fingerprint or spec differs. The items are leased until `release`, or until the
        lease runs out.

        Args:
            target: The collection.
            spec: The current embedding spec id, or an empty string if embedding is off.
            scope: Only items in scope.
            limit: The most items to claim.

        Returns:
            The claimed records, those that have failed least first and then the least
            recently parsed.
        """
        return self._claim(_INDEX_PENDING, [target, spec], "parsed_at", scope, limit)

    def count_index_pending(self, target: str, spec: str, scope: Scope) -> int:
        """Counts the parsed items that a target does not yet hold as they are now.

        Args:
            target: The collection.
            spec: The current embedding spec id.
            scope: Only items in scope.

        Returns:
            The number of items `claim_index` would claim, whether or not they are leased.
        """
        in_scope, scope_params = _scope_sql(scope)
        with self._pool.connection() as conn:
            row = conn.execute(
                f"SELECT count(*) AS n FROM item WHERE {_INDEX_PENDING} AND {in_scope}",
                [target, spec, *scope_params],
            ).fetchone()
        return row["n"]

    def get_indexed(self, id: LegislationId, target: str) -> IndexedRecord | None:
        """Reads what a target holds of an item.

        Args:
            id: The item.
            target: The collection.

        Returns:
            The record, or None if the target holds nothing of the item.
        """
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT i.type, i.year, i.number, x.target, x.fingerprint, x.model_hash, x.spec,"
                " x.indexed_at"
                " FROM indexed x JOIN item i USING (path) WHERE x.path = %s AND x.target = %s",
                (id.path, target),
            ).fetchone()
        if row is None:
            return None
        return IndexedRecord(
            id=LegislationId(type=row["type"], year=row["year"], number=row["number"]),
            target=row["target"],
            fingerprint=Fingerprint.loads(row["fingerprint"]),
            model_hash=row["model_hash"],
            spec=row["spec"],
            indexed_at=row["indexed_at"],
        )

    def record_fetch(self, record: ItemRecord, *, aliases: Iterable[LegislationId] = ()) -> None:
        """Stores the result of a fetch, and the ids that redirect to the item.

        The item is created if it is not known, which is the case when the fetch followed a
        redirect to an id that discovery had not seen. The record's fetch fields (`stale`,
        `fetched_at`, the hashes, `transcript_hash`, `pdf_marker`, `dc_modified`, `version_label`, `failures` and
        `last_error`) are stored as they are, so the caller says whether the fetch succeeded or
        the item is gone; the other fields of a known item are left alone. Each alias is recorded
        as pointing at the item, and any item that was held under the alias's own id is removed,
        with what an index target holds of it, since it is the same item. An alias equal to the
        item's id is ignored.

        Args:
            record: The record with its fetch fields set.
            aliases: Other ids that redirected to this item.
        """
        params = record.model_dump(exclude={"id", "fingerprint"}) | {
            "path": record.id.path,
            "type": record.id.type,
            "year": record.id.year,
            "number": record.id.number,
        }
        others = sorted({a.path: a for a in aliases if a.path != record.id.path})
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO item (path, type, year, number, listing_year, discovered_at,"
                " listing_updated, version_hint)"
                " VALUES (%(path)s, %(type)s, %(year)s, %(number)s, %(listing_year)s,"
                " %(discovered_at)s, %(listing_updated)s, %(version_hint)s)"
                " ON CONFLICT (path) DO NOTHING",
                params,
            )
            conn.execute(
                "UPDATE item SET stale = %(stale)s, fetched_at = %(fetched_at)s,"
                " xml_hash = %(xml_hash)s, pdf_hash = %(pdf_hash)s,"
                " transcript_hash = %(transcript_hash)s,"
                " source_hash = %(source_hash)s, pdf_marker = %(pdf_marker)s,"
                " dc_modified = %(dc_modified)s, version_label = %(version_label)s,"
                " failures = %(failures)s, last_error = %(last_error)s"
                " WHERE path = %(path)s",
                params,
            )
            conn.execute("DELETE FROM alias WHERE alias = %s", (record.id.path,))
            if others:
                conn.execute("DELETE FROM item WHERE path = ANY(%s)", (others,))
                conn.execute(
                    "INSERT INTO alias (alias, canonical)"
                    " SELECT a, %s FROM unnest(%s::text[]) AS e(a)"
                    " ON CONFLICT (alias) DO UPDATE SET canonical = EXCLUDED.canonical",
                    (record.id.path, others),
                )

    def record_transcribe(self, record: ItemRecord) -> None:
        """Stores the result of the transcribe stage, and clears the item's failure count.

        Args:
            record: The record with its transcription fields set: `transcript_hash`,
                `transcribed_hash`, `transcribed_with`, `transcribed_by` and the `source_hash`
                that follows from them.

        Raises:
            KeyError: If the item is not known.
        """
        with self._pool.connection() as conn:
            cur = conn.execute(
                "UPDATE item SET transcript_hash = %(transcript_hash)s,"
                " transcribed_hash = %(transcribed_hash)s,"
                " transcribed_with = %(transcribed_with)s, transcribed_by = %(transcribed_by)s,"
                " source_hash = %(source_hash)s,"
                " failures = 0, last_error = NULL WHERE path = %(path)s",
                record.model_dump(
                    include={
                        "transcript_hash",
                        "transcribed_hash",
                        "transcribed_with",
                        "transcribed_by",
                        "source_hash",
                    }
                )
                | {"path": record.id.path},
            )
        if cur.rowcount == 0:
            raise KeyError(record.id.path)

    def record_parse(self, record: ItemRecord) -> None:
        """Stores the result of a parse, and clears the item's failure count.

        Args:
            record: The record with its parse fields set: `parsed_hash`, `parsed_with`,
                `parsed_source`, `model_hash` and `fingerprint`.

        Raises:
            KeyError: If the item is not known.
        """
        fingerprint = record.fingerprint
        with self._pool.connection() as conn:
            cur = conn.execute(
                "UPDATE item SET parsed_hash = %(parsed_hash)s, parsed_with = %(parsed_with)s,"
                " parsed_source = %(parsed_source)s, model_hash = %(model_hash)s,"
                " fingerprint = %(fingerprint)s, fingerprint_digest = %(digest)s,"
                " parsed_at = now(), failures = 0, last_error = NULL WHERE path = %(path)s",
                record.model_dump(
                    include={"parsed_hash", "parsed_with", "parsed_source", "model_hash"}
                )
                | {
                    "path": record.id.path,
                    "fingerprint": fingerprint.dumps() if fingerprint else None,
                    "digest": fingerprint.digest if fingerprint else None,
                },
            )
        if cur.rowcount == 0:
            raise KeyError(record.id.path)

    def record_indexed(self, indexed: IndexedRecord) -> None:
        """Stores that a target holds an item as fingerprinted, replacing any earlier record.

        The item's failure count is cleared.

        Args:
            indexed: What the target now holds.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO indexed (path, target, fingerprint, digest, model_hash, spec,"
                " indexed_at) VALUES (%s, %s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (path, target) DO UPDATE SET fingerprint = EXCLUDED.fingerprint,"
                " digest = EXCLUDED.digest, model_hash = EXCLUDED.model_hash,"
                " spec = EXCLUDED.spec, indexed_at = EXCLUDED.indexed_at",
                (
                    indexed.id.path,
                    indexed.target,
                    indexed.fingerprint.dumps(),
                    indexed.fingerprint.digest,
                    indexed.model_hash,
                    indexed.spec,
                    indexed.indexed_at,
                ),
            )
            conn.execute(
                "UPDATE item SET failures = 0, last_error = NULL WHERE path = %s",
                (indexed.id.path,),
            )

    def record_failure(self, id: LegislationId, error: str) -> None:
        """Records that a stage failed on an item, leaving it pending.

        The failure count goes up and the message is kept. Nothing else changes: a failed fetch
        leaves the item marked as needing a fetch, and a failed parse or index leaves the stored
        hashes and fingerprints as they were.

        Args:
            id: The item.
            error: A message.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "UPDATE item SET failures = failures + 1, last_error = %s WHERE path = %s",
                (error, id.path),
            )

    def release(self, ids: Iterable[LegislationId]) -> None:
        """Releases claimed items. Releasing an item that is not claimed is not an error.

        Args:
            ids: The items.
        """
        paths = [i.path for i in ids]
        with self._pool.connection() as conn:
            conn.execute("UPDATE item SET claimed_until = NULL WHERE path = ANY(%s)", (paths,))

    # Cursors, snapshot, runs.

    def get_cursor(self, name: str) -> str | None:
        """Reads a discovery cursor, such as the page reached in `listing/ukpga/1988`.

        Args:
            name: The cursor.

        Returns:
            Its value, or None if it is not set.
        """
        with self._pool.connection() as conn:
            row = conn.execute("SELECT value FROM cursor WHERE name = %s", (name,)).fetchone()
        return row["value"] if row else None

    def set_cursor(self, name: str, value: str) -> None:
        """Stores a discovery cursor.

        Args:
            name: The cursor.
            value: The value.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO cursor (name, value) VALUES (%s, %s)"
                " ON CONFLICT (name) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
                (name, value),
            )

    def save_snapshot(self, snapshot: Snapshot) -> None:
        """Stores a snapshot of the site's types, replacing the last.

        Args:
            snapshot: The snapshot.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO snapshot (data) VALUES (%s::json)"
                " ON CONFLICT (id) DO UPDATE SET data = EXCLUDED.data, saved_at = now()",
                (snapshot.model_dump_json(),),
            )

    def load_snapshot(self) -> Snapshot | None:
        """Reads the stored snapshot.

        Returns:
            The snapshot, or None if none has been taken.
        """
        with self._pool.connection() as conn:
            row = conn.execute("SELECT data::text AS data FROM snapshot").fetchone()
        return Snapshot.model_validate_json(row["data"]) if row else None

    def start_run(self, mode: Mode | None, scope: Scope) -> int:
        """Records the start of a run.

        Args:
            mode: The discovery mode, or None for a run of stages that did no discovery.
            scope: The scope.

        Returns:
            The run's id.
        """
        with self._pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO run (mode, scope) VALUES (%s, %s::jsonb) RETURNING id",
                (mode, scope.model_dump_json()),
            ).fetchone()
        return row["id"]

    def record_change(self, run_id: int, change: ItemChange) -> None:
        """Records what a run did to an item.

        Args:
            run_id: The run.
            change: The change.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO change (run_id, path, kind, delta, source_before, source_after, note)"
                " VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s)",
                (
                    run_id,
                    change.id.path,
                    change.kind.value,
                    change.delta.model_dump_json() if change.delta else None,
                    change.source_before,
                    change.source_after,
                    change.note,
                ),
            )

    def finish_run(self, report: RunReport) -> None:
        """Records the end of a run and its counts.

        Args:
            report: The report.
        """
        counts = {kind.value: n for kind, n in report.counts.items()}
        with self._pool.connection() as conn:
            conn.execute(
                "UPDATE run SET finished_at = now(), counts = %s::jsonb,"
                " provisions_to_embed = %s, parsed_from_pdf = %s, unknown_types = %s,"
                " indexed = %s, records_embedded = %s, tokens_embedded = %s,"
                " transcribed = %s, transcribed_pages = %s WHERE id = %s",
                (
                    json.dumps(counts),
                    report.provisions_to_embed,
                    report.parsed_from_pdf,
                    report.unknown_types,
                    report.indexed,
                    report.records_embedded,
                    report.tokens_embedded,
                    report.transcribed,
                    report.transcribed_pages,
                    report.run_id,
                ),
            )

    # Claiming.

    def _claim(
        self, condition: str, params: list[Any], order: str, scope: Scope, limit: int
    ) -> list[ItemRecord]:
        """Leases up to `limit` unleased items in scope that satisfy a condition.

        The rows are chosen and leased by one statement, so concurrent claimers, in threads or
        processes, skip each other's rows. Items with a lease that has run out are available
        again. The placeholders of `condition`, then those of the scope, then the limit and the
        lease are filled in that order.

        Args:
            condition: The SQL condition that makes an item pending for the stage.
            params: The values of the placeholders in `condition`.
            order: The timestamp column to order by after the failure count.
            scope: Only items in scope.
            limit: The most items to claim.

        Returns:
            The claimed records, in the claim order.
        """
        in_scope, scope_params = _scope_sql(scope)
        with self._pool.connection() as conn:
            rows = conn.execute(
                f"WITH picked AS (SELECT path FROM item WHERE {condition} AND {in_scope}"
                " AND (claimed_until IS NULL OR claimed_until <= now())"
                f" ORDER BY failures, {order}, path LIMIT %s FOR UPDATE SKIP LOCKED),"
                " claimed AS (UPDATE item SET claimed_until = now() + %s FROM picked"
                " WHERE item.path = picked.path RETURNING item.*)"
                f" SELECT * FROM claimed ORDER BY failures, {order}, path",
                [*params, *scope_params, limit, self._lease],
            ).fetchall()
        return [_record(row) for row in rows]


def _scope_sql(scope: Scope) -> tuple[str, list[Any]]:
    """Expresses a scope as a SQL condition on `item`.

    It is the condition of `Scope.admits`: an `ids` list stands alone; otherwise the type must be
    admitted and the listing year within the limits, where a missing year satisfies no limit.

    Args:
        scope: The scope.

    Returns:
        The condition, and the values of its placeholders.
    """
    if scope.ids is not None:
        return "path = ANY(%s)", [[i.path for i in scope.ids]]
    clauses = ["type = ANY(%s)"]
    params: list[Any] = [[code for code in REGISTRY if scope.admits_type(code)]]
    if scope.first_year is not None:
        clauses.append("listing_year >= %s")
        params.append(scope.first_year)
    if scope.last_year is not None:
        clauses.append("listing_year <= %s")
        params.append(scope.last_year)
    return " AND ".join(clauses), params


def _record(row: dict[str, Any]) -> ItemRecord:
    """Builds an `ItemRecord` from a row of `item`.

    Args:
        row: The row.

    Returns:
        The record. Its id is rebuilt from the stored type, year and number.
    """
    fingerprint = row["fingerprint"]
    return ItemRecord(
        id=LegislationId(type=row["type"], year=row["year"], number=row["number"]),
        fingerprint=Fingerprint.loads(fingerprint) if fingerprint is not None else None,
        **{name: row[name] for name in _COPIED_FIELDS},
    )


def _chunks(items: Iterable[_T], size: int) -> Iterator[list[_T]]:
    """Splits an iterable into lists of at most `size` items."""
    it = iter(items)
    while chunk := list(islice(it, size)):
        yield chunk
