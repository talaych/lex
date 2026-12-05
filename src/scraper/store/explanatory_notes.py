"""The stages of an item's explanatory notes in the state database.

The explanatory notes of an item (explanatory notes, memoranda and policy notes) are a separate
track with their own columns, failure count and lease, so that an explanatory notes stage neither
blocks nor is blocked by the item's other stages, and a failing explanatory notes fetch never
demotes its legislation:

    fetch explanatory notes   `notes_stale` is set, or the marker of the notes that the metadata
                  lists (`notes_marker`) is not the one at the last fetch (`notes_fetched_marker`)
    parse explanatory notes   the item has notes and a parsed model, and `notes_parsed_key` is not
                  made of the current `notes_hash`, `model_hash` and explanatory notes parse
                  version
    index explanatory notes   for a target (the explanatory notes collection), the item's notes are
                  parsed as they are now and the target does not hold the item's
                  `notes_parsed_key` for the current embedding spec; or the item has no notes any
                  more and the target holds some

One row of `note` for each document records what was fetched and where it is stored. What an
explanatory notes target holds of an item is one row of `notes_indexed`
(`ExplanatoryNotesIndexedRecord`). The key of an explanatory notes parse is made of the item's
parsed model as well as the notes, so a new parse of the item is a new key, and the target is
written again, which changes the links of the passages and no vectors.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable

from model.identity import LegislationId
from scraper.config import Scope
from scraper.store.base import StateBase, _scope_sql
from scraper.store.records import (
    _EXPLANATORY_NOTE_FIELDS,
    ExplanatoryNoteRecord,
    ExplanatoryNotesIndexedRecord,
    ItemRecord,
)

# The condition that makes an item's notes pending for the notes index stage: they are parsed as
# they are now (the key of the parse is made of the current notes, model and parse version, and no
# document lacks a model) and the target does not hold that key for the spec; or the item has no
# notes and the target holds some, which are to be deleted. Its placeholders are the parse version,
# the target, the spec and the target.
_EXPLANATORY_NOTES_INDEX_PENDING = (
    "((notes_hash IS NOT NULL AND model_hash IS NOT NULL"
    " AND notes_parsed_key = notes_hash || '+' || model_hash || '+' || %s"
    " AND NOT EXISTS (SELECT 1 FROM note WHERE note.path = item.path AND note.model_hash IS NULL)"
    " AND NOT EXISTS (SELECT 1 FROM notes_indexed x WHERE x.path = item.path AND x.target = %s"
    " AND x.spec = %s AND x.digest = item.notes_parsed_key))"
    " OR (notes_hash IS NULL AND EXISTS (SELECT 1 FROM notes_indexed x"
    " WHERE x.path = item.path AND x.target = %s)))"
)

# The condition that makes an item's notes pending a fetch: its metadata lists notes that have not
# been fetched, lists none and notes were fetched, or something has marked them. An item whose
# marker is not worked out yet is pending, and the stage works it out.
_EXPLANATORY_NOTES_FETCH_PENDING = (
    "xml_hash IS NOT NULL AND (notes_stale OR coalesce(notes_marker, '?')"
    " IS DISTINCT FROM coalesce(notes_fetched_marker, ''))"
)


class ExplanatoryNoteState(StateBase):
    """The stages of an item's explanatory notes, as the state database records them."""

    def get_explanatory_notes(self, id: LegislationId) -> list[ExplanatoryNoteRecord]:
        """Reads the note documents of an item.

        Args:
            id: A canonical id, or an alias of one.

        Returns:
            The documents, in the order of their addresses; none if the item has none.
        """
        with self._pool.connection() as conn:
            rows = conn.execute(
                "SELECT i.type, i.year, i.number, n.* FROM note n JOIN item i USING (path)"
                " WHERE n.path = %(p)s OR n.path = (SELECT canonical FROM alias WHERE alias = %(p)s)"
                " ORDER BY n.uri",
                {"p": id.path},
            ).fetchall()
        return [
            ExplanatoryNoteRecord(
                id=LegislationId(type=row["type"], year=row["year"], number=row["number"]),
                **{name: row[name] for name in _EXPLANATORY_NOTE_FIELDS},
            )
            for row in rows
        ]

    def mark_explanatory_notes_stale(self, ids: Iterable[LegislationId]) -> None:
        """Marks the notes of items as needing a fetch, whether or not their markers have moved.

        An id that is an alias marks the item it redirects to. An item that is not known is left
        alone: `mark_stale` creates it first, and its notes are fetched after the item.

        Args:
            ids: The items, as named by the publication log.
        """
        paths = sorted({i.path for i in ids})
        with self._pool.connection() as conn:
            conn.execute(
                "UPDATE item SET notes_stale = true WHERE path = ANY(%(p)s)"
                " OR path IN (SELECT canonical FROM alias WHERE alias = ANY(%(p)s))",
                {"p": paths},
            )

    def claim_explanatory_notes_fetch(
        self, scope: Scope, limit: int, *, fetched_before: dt.datetime | None = None
    ) -> list[ItemRecord]:
        """Claims fetched items whose notes are pending a fetch.

        The items are leased, with the lease of the notes stages, until `release` or until the
        lease runs out.

        Args:
            scope: Only items in scope.
            limit: The most items to claim.
            fetched_before: If set, also the items that list notes and whose notes were last
                fetched before this time, so that a slow sweep looks at every note again and the
                content hash decides whether it changed. A fixed time, so that an item that has
                just been fetched is not claimed again in the same pass.

        Returns:
            The claimed records, those that have failed least first and then those whose notes
            were fetched longest ago, or never.
        """
        condition, params = _EXPLANATORY_NOTES_FETCH_PENDING, []
        if fetched_before is not None:
            condition = (
                f"({condition} OR (xml_hash IS NOT NULL AND notes_fetched_at < %s"
                " AND coalesce(notes_marker, '') <> ''))"
            )
            params = [fetched_before]
        return self._claim(
            condition, params, "notes_fetched_at NULLS FIRST", scope, limit, explanatory_notes=True
        )

    def claim_explanatory_notes_parse(
        self, scope: Scope, parse_version: str, limit: int
    ) -> list[ItemRecord]:
        """Claims items whose fetched notes are pending a parse.

        An item is pending if it has notes and a parsed model and its `notes_parsed_key` is not
        the one that the notes, the model and `parse_version` now make
        (`explanatory_notes_parse_key`), or a note document has no parsed model. The items are
        leased, with the lease of the notes stages, until `release` or until the lease runs out.

        Args:
            scope: Only items in scope.
            parse_version: The current notes parse version.
            limit: The most items to claim.

        Returns:
            The claimed records, those that have failed least first and then those whose notes
            were fetched longest ago.
        """
        return self._claim(
            "notes_hash IS NOT NULL AND model_hash IS NOT NULL AND ("
            " notes_parsed_key IS DISTINCT FROM notes_hash || '+' || model_hash || '+' || %s"
            " OR EXISTS (SELECT 1 FROM note WHERE note.path = item.path AND note.model_hash IS NULL))",
            [parse_version],
            "notes_fetched_at",
            scope,
            limit,
            explanatory_notes=True,
        )

    def record_explanatory_notes_fetch(
        self, record: ItemRecord, explanatory_notes: list[ExplanatoryNoteRecord]
    ) -> None:
        """Stores the result of a notes fetch, and clears the item's notes failure count.

        The item's notes are replaced by `explanatory_notes` as a whole, so a document that is no
        longer listed or served is dropped, and an empty list records that the item has no notes.
        The caller keeps the parsed model of a document that did not change
        (`ExplanatoryNoteRecord.model_hash`) and deletes the files that the new ones replace.

        Args:
            record: The record with its notes fetch fields set: `notes_marker`,
                `notes_fetched_marker`, `notes_fetched_at` and `notes_hash`.
            explanatory_notes: Every note document of the item after the fetch.

        Raises:
            KeyError: If the item is not known.
        """
        with self._pool.connection() as conn:
            cur = conn.execute(
                "UPDATE item SET notes_marker = %(notes_marker)s,"
                " notes_fetched_marker = %(notes_fetched_marker)s, notes_stale = false,"
                " notes_fetched_at = %(notes_fetched_at)s, notes_hash = %(notes_hash)s,"
                " notes_failures = 0, notes_error = NULL WHERE path = %(path)s",
                record.model_dump(
                    include={
                        "notes_marker",
                        "notes_fetched_marker",
                        "notes_fetched_at",
                        "notes_hash",
                    }
                )
                | {"path": record.id.path},
            )
            if cur.rowcount == 0:
                raise KeyError(record.id.path)
            conn.execute("DELETE FROM note WHERE path = %s", (record.id.path,))
            with conn.cursor() as cursor:
                cursor.executemany(
                    f"INSERT INTO note (path, {', '.join(_EXPLANATORY_NOTE_FIELDS)})"
                    " VALUES (%(path)s, "
                    f"{', '.join(f'%({f})s' for f in _EXPLANATORY_NOTE_FIELDS)})",
                    [n.model_dump() | {"path": record.id.path} for n in explanatory_notes],
                )

    def record_explanatory_notes_parse(
        self, record: ItemRecord, explanatory_notes: list[ExplanatoryNoteRecord]
    ) -> None:
        """Stores the result of a notes parse, and clears the item's notes failure count.

        Args:
            record: The record with `notes_parsed_key` set.
            explanatory_notes: The note documents with their `form`, `kind`, `has_text` and
                `model_hash` set.

        Raises:
            KeyError: If the item is not known.
        """
        with self._pool.connection() as conn:
            cur = conn.execute(
                "UPDATE item SET notes_parsed_key = %s, notes_parsed_at = now(),"
                " notes_failures = 0, notes_error = NULL WHERE path = %s",
                (record.notes_parsed_key, record.id.path),
            )
            if cur.rowcount == 0:
                raise KeyError(record.id.path)
            with conn.cursor() as cursor:
                cursor.executemany(
                    "UPDATE note SET form = %s, kind = %s, has_text = %s, model_hash = %s"
                    " WHERE path = %s AND uri = %s",
                    [
                        (n.form, n.kind, n.has_text, n.model_hash, record.id.path, n.uri)
                        for n in explanatory_notes
                    ],
                )

    def claim_explanatory_notes_index(
        self, target: str, spec: str, parse_version: str, scope: Scope, limit: int
    ) -> list[ItemRecord]:
        """Claims items whose notes a notes target does not yet hold as they are now.

        An item is pending if its notes are parsed as they are now and the target has no record of
        them for this `notes_parsed_key` and spec, or if it has no notes and the target holds some.
        An item whose notes are waiting for a parse is not claimed. The items are leased, with the
        lease of the notes stages, until `release` or until the lease runs out.

        Args:
            target: The notes collection.
            spec: The current embedding spec id, or an empty string if embedding is off.
            parse_version: The current notes parse version.
            scope: Only items in scope.
            limit: The most items to claim.

        Returns:
            The claimed records, those that have failed least first and then the least recently
            parsed.
        """
        return self._claim(
            _EXPLANATORY_NOTES_INDEX_PENDING,
            [parse_version, target, spec, target],
            "notes_parsed_at NULLS FIRST",
            scope,
            limit,
            explanatory_notes=True,
        )

    def count_explanatory_notes_index_pending(
        self, target: str, spec: str, parse_version: str, scope: Scope
    ) -> int:
        """Counts the items that `claim_explanatory_notes_index` would claim, leased or not.

        Args:
            target: The notes collection.
            spec: The current embedding spec id.
            parse_version: The current notes parse version.
            scope: Only items in scope.
        """
        in_scope, scope_params = _scope_sql(scope)
        with self._pool.connection() as conn:
            row = conn.execute(
                "SELECT count(*) AS n FROM item"
                f" WHERE {_EXPLANATORY_NOTES_INDEX_PENDING} AND {in_scope}",
                [parse_version, target, spec, target, *scope_params],
            ).fetchone()
        return row["n"]

    def record_explanatory_notes_indexed(self, indexed: ExplanatoryNotesIndexedRecord) -> None:
        """Stores that a target holds an item's notes as parsed, replacing any earlier record.

        The item's notes failure count is cleared.

        Args:
            indexed: What the target now holds.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO notes_indexed (path, target, digest, spec, indexed_at)"
                " VALUES (%s, %s, %s, %s, %s)"
                " ON CONFLICT (path, target) DO UPDATE SET digest = EXCLUDED.digest,"
                " spec = EXCLUDED.spec, indexed_at = EXCLUDED.indexed_at",
                (indexed.id.path, indexed.target, indexed.digest, indexed.spec, indexed.indexed_at),
            )
            conn.execute(
                "UPDATE item SET notes_failures = 0, notes_error = NULL WHERE path = %s",
                (indexed.id.path,),
            )

    def forget_explanatory_notes_indexed(self, id: LegislationId, target: str) -> None:
        """Stores that a target holds no notes of an item, after they have been deleted from it.

        The item's notes failure count is cleared.

        Args:
            id: The item.
            target: The notes collection.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "DELETE FROM notes_indexed WHERE path = %s AND target = %s", (id.path, target)
            )
            conn.execute(
                "UPDATE item SET notes_failures = 0, notes_error = NULL WHERE path = %s",
                (id.path,),
            )

    def record_explanatory_notes_failure(self, id: LegislationId, error: str) -> None:
        """Records that a notes stage failed on an item, leaving it pending.

        Only the notes failure count goes up; the item's own `failures` are not touched.

        Args:
            id: The item.
            error: A message.
        """
        with self._pool.connection() as conn:
            conn.execute(
                "UPDATE item SET notes_failures = notes_failures + 1, notes_error = %s"
                " WHERE path = %s",
                (error, id.path),
            )
