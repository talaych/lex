"""The state database: what is known about each item, and where each stage has got to.

It is Postgres, so that several workers, in threads or processes, can share it. A stage claims
its work by setting a lease on the rows (`claimed_until`), choosing them with
`FOR UPDATE SKIP LOCKED`, so workers never take the same item. A lease that runs out, because a
worker died, makes the item claimable again.

One row per item holds the hashes that mark how far each stage has got. What is pending is a
comparison, not a queue, and because the comparison is between stored values, a stage that is
interrupted leaves the item pending and nothing else to repair.

`State` is assembled from these parts, which are modules of `scraper.store`:

    `StateBase`               the connections, the migration and the lease (`base`)
    `LegislationState`        the fetch, transcribe, parse and index stages of an item's
                              legislation, and what each target holds of it (`legislation`)
    `ExplanatoryNoteState`    the stages of an item's explanatory notes, a separate track with its
                              own columns, failure count and lease (`explanatory_notes`)

and has discovery, which creates and marks items for both, the discovery cursors, the snapshot of
types, the runs and the changes of each run. The records that the methods take and return are in
`records` and are re-exported here. Other tables hold aliases (an id that redirects to another).
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterable, Iterator
from itertools import islice
from typing import Any, TypeVar

from model.identity import LegislationId
from scraper.config import Mode, Scope
from scraper.feeds.listing import ListingEntry
from scraper.feeds.snapshot import Snapshot
from scraper.report import ItemChange, RunReport
from scraper.store.base import _scope_sql
from scraper.store.explanatory_notes import ExplanatoryNoteState
from scraper.store.legislation import LegislationState
from scraper.store.records import (
    ExplanatoryNoteRecord,
    ExplanatoryNotesIndexedRecord,
    IndexedRecord,
    ItemRecord,
    _record,
    explanatory_notes_parse_key,
)

__all__ = [
    "ExplanatoryNoteRecord",
    "ExplanatoryNotesIndexedRecord",
    "IndexedRecord",
    "ItemRecord",
    "State",
    "explanatory_notes_parse_key",
]

_T = TypeVar("_T")

_BATCH = 1000  # rows to a statement when writing entries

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


class State(LegislationState, ExplanatoryNoteState):
    """The state database.

    The stages of an item's legislation are in `LegislationState` and those of its explanatory
    notes in `ExplanatoryNoteState`; discovery, the cursors, the snapshot and the runs, which
    span both, are here.

    Args:
        dsn: The Postgres connection string. Connections are pooled, up to 16, so one instance
            is safe to share between threads.
        lease: How long a claim lasts before another worker may take the item.
    """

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

    def count_items(self, scope: Scope) -> int:
        """Counts the known items in scope.

        Args:
            scope: Only items in scope.
        """
        return self._count("true", [], scope)

    def list_failures(self, scope: Scope) -> list[ItemRecord]:
        """Lists the items in scope whose last attempt of a stage failed.

        An item is listed if it has failures in the legislation stages (`failures`) or in the notes
        stages (`notes_failures`).

        Args:
            scope: Only items in scope.

        Returns:
            The records, in the order of their paths.
        """
        in_scope, scope_params = _scope_sql(scope)
        with self._pool.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM item WHERE (failures > 0 OR notes_failures > 0) AND {in_scope}"
                " ORDER BY path",
                scope_params,
            ).fetchall()
        return [_record(row) for row in rows]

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

    def list_cursors(self) -> list[tuple[str, str, dt.datetime]]:
        """Lists every discovery cursor.

        Returns:
            Each cursor's name, value and the time it was last set, in the order of the names.
        """
        with self._pool.connection() as conn:
            rows = conn.execute("SELECT name, value, updated_at FROM cursor ORDER BY name")
            return [(r["name"], r["value"], r["updated_at"]) for r in rows.fetchall()]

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

    def set_cursor_if_absent(self, name: str, value: str) -> bool:
        """Stores a discovery cursor unless it is already set.

        Args:
            name: The cursor.
            value: The value.

        Returns:
            Whether the cursor was set by this call.
        """
        with self._pool.connection() as conn:
            cur = conn.execute(
                "INSERT INTO cursor (name, value) VALUES (%s, %s) ON CONFLICT (name) DO NOTHING",
                (name, value),
            )
        return cur.rowcount == 1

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

    def list_runs(self, limit: int) -> list[dict[str, Any]]:
        """Lists the latest runs.

        Args:
            limit: The most runs to list.

        Returns:
            The rows of `run` (its id, mode, scope, times, counts and per-stage totals), the
            latest first. A run that has not finished has no `finished_at`.
        """
        with self._pool.connection() as conn:
            return conn.execute("SELECT * FROM run ORDER BY id DESC LIMIT %s", (limit,)).fetchall()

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
                " transcribed = %s, transcribed_pages = %s, notes_fetched = %s,"
                " notes_parsed = %s, notes_removed = %s, notes_planned = %s, notes_indexed = %s,"
                " notes_records_embedded = %s, notes_tokens_embedded = %s WHERE id = %s",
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
                    report.notes_fetched,
                    report.notes_parsed,
                    report.notes_removed,
                    report.notes_planned,
                    report.notes_indexed,
                    report.notes_records_embedded,
                    report.notes_tokens_embedded,
                    report.run_id,
                ),
            )


def _chunks(items: Iterable[_T], size: int) -> Iterator[list[_T]]:
    """Splits an iterable into lists of at most `size` items."""
    it = iter(items)
    while chunk := list(islice(it, size)):
        yield chunk
