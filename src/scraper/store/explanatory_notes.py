"""The stages of an item's explanatory notes in the state database.

The explanatory notes of an item (explanatory notes, memoranda and policy notes) have their own
columns, failure count and lease. So a notes stage does not block the item's other stages and is
not blocked by them, and a failing notes fetch never demotes the item's legislation.

The notes of an item are the documents that its metadata lists, which are fetched, and the notes
that the item prints after its own text, which are read from its parsed model when they are
indexed. So the parse and index stages concern every item that has a parsed model, whether or not
it has fetched notes. An item is pending for a notes stage when:

    fetch   `notes_stale` is set, or the marker of the notes that the metadata lists
            (`notes_marker`) is not the one at the last fetch (`notes_fetched_marker`)
    parse   the item has a parsed model, and `notes_parsed_key` is not made of the current
            `notes_hash` (empty if the item has no fetched notes), `model_hash` and notes parse
            version
    index   for a target (the notes collection), the item has a parsed model, its notes are parsed
            as they are now, and the target does not hold the item's `notes_parsed_key` for the
            current embedding spec. An item with no notes of either kind is indexed to no
            records, which deletes any that the target held.

One row of `note` for each document records what was fetched and where it is stored. What a notes
target holds of an item is one row of `notes_indexed` (`ExplanatoryNotesIndexedRecord`). The key of
a notes parse is made of the item's parsed model as well as the notes. A new parse of the item is
a new key, so the target is written again, which changes the links of the passages and not the
vectors.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable

from model.identity import LegislationId
from scraper.config import Scope
from scraper.store.base import StateBase
from scraper.store.records import (
    EXPLANATORY_NOTE_FIELDS,
    ExplanatoryNoteRecord,
    ExplanatoryNotesIndexedRecord,
    ItemRecord,
)

# The condition that makes an item's notes pending for the notes index stage: the notes are parsed
# as they are now (the key of the parse is made of the current notes, model and parse version, and
# no document lacks a model) and the target does not hold that key for the spec. An item with no
# notes at all is pending too, until the target holds the key, and its records are then none. Its
# placeholders are the parse version, the target and the spec.
_EXPLANATORY_NOTES_INDEX_PENDING = (
    "(model_hash IS NOT NULL"
    " AND notes_parsed_key = coalesce(notes_hash, '') || '+' || model_hash || '+' || %s"
    " AND NOT EXISTS (SELECT 1 FROM note WHERE note.path = item.path AND note.model_hash IS NULL)"
    " AND NOT EXISTS (SELECT 1 FROM notes_indexed x WHERE x.path = item.path AND x.target = %s"
    " AND x.spec = %s AND x.digest = item.notes_parsed_key))"
)

# The condition that makes an item's notes pending a fetch. It holds if its metadata lists notes
# that have not been fetched, if it lists none and notes were fetched, or if something has marked
# them. An item whose marker is not worked out yet is pending, and the stage works it out.
_EXPLANATORY_NOTES_FETCH_PENDING = (
    "xml_hash IS NOT NULL AND (notes_stale OR coalesce(notes_marker, '?')"
    " IS DISTINCT FROM coalesce(notes_fetched_marker, ''))"
)

# The condition that makes an item's notes pending a parse. Its placeholder is the parse version,
# which makes the key of the parse.
_EXPLANATORY_NOTES_PARSE_PENDING = (
    "model_hash IS NOT NULL AND ("
    " notes_parsed_key IS DISTINCT FROM coalesce(notes_hash, '') || '+' || model_hash"
    " || '+' || %s"
    " OR EXISTS (SELECT 1 FROM note WHERE note.path = item.path"
    " AND note.model_hash IS NULL))"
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
                " WHERE n.path = %(p)s"
                " OR n.path = (SELECT canonical FROM alias WHERE alias = %(p)s)"
                " ORDER BY n.uri",
                {"p": id.path},
            ).fetchall()
        return [
            ExplanatoryNoteRecord(
                id=LegislationId(type=row["type"], year=row["year"], number=row["number"]),
                **{name: row[name] for name in EXPLANATORY_NOTE_FIELDS},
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
                content hash shows whether it changed. It is a fixed time, so that an item that
                has just been fetched is not claimed again in the same pass.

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

    def count_explanatory_notes_fetch_pending(self, scope: Scope) -> int:
        """Counts the items that `claim_explanatory_notes_fetch` would claim, leased or not.

        It does not count the items that `fetched_before` adds.

        Args:
            scope: Only items in scope.
        """
        return self._count(_EXPLANATORY_NOTES_FETCH_PENDING, [], scope)

    def claim_explanatory_notes_parse(
        self, scope: Scope, parse_version: str, limit: int
    ) -> list[ItemRecord]:
        """Claims items whose notes are pending a parse.

        An item is pending if it has a parsed model and its `notes_parsed_key` is not the one
        that its fetched notes (none, if it has none), the model and `parse_version` now make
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
            _EXPLANATORY_NOTES_PARSE_PENDING,
            [parse_version],
            "notes_fetched_at",
            scope,
            limit,
            explanatory_notes=True,
        )

    def count_explanatory_notes_parse_pending(self, scope: Scope, parse_version: str) -> int:
        """Counts the items that `claim_explanatory_notes_parse` would claim, leased or not.

        Args:
            scope: Only items in scope.
            parse_version: The current notes parse version.
        """
        return self._count(_EXPLANATORY_NOTES_PARSE_PENDING, [parse_version], scope)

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
                    f"INSERT INTO note (path, {', '.join(EXPLANATORY_NOTE_FIELDS)})"
                    " VALUES (%(path)s, "
                    f"{', '.join(f'%({f})s' for f in EXPLANATORY_NOTE_FIELDS)})",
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
        them for this `notes_parsed_key` and spec. This holds for an item that has no notes too:
        indexing it deletes whatever records the target holds. An item whose notes are waiting for
        a parse is not claimed. The items are leased, with the lease of the notes stages, until
        `release` or until the lease runs out.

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
            [parse_version, target, spec],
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
        return self._count(_EXPLANATORY_NOTES_INDEX_PENDING, [parse_version, target, spec], scope)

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

    def retire_explanatory_notes_files(
        self, id: LegislationId, digests: Iterable[str | None]
    ) -> list[str]:
        """Sets aside the stored files of an item's notes that a stage replaced.

        A notes target's records point at the parsed notes and at their raw files, so while a
        target holds the item's notes the files that it may point at are kept, until
        `release_retired_explanatory_notes` finds every target holding the notes as they now are.

        Args:
            id: The item.
            digests: The replaced raw files or parsed notes; None is skipped.

        Returns:
            The files to delete now: all of them if no target holds the item's notes, otherwise
            none.
        """
        return self._retire(
            id, "notes", digests, "SELECT 1 FROM notes_indexed WHERE path = %s LIMIT 1"
        )

    def release_retired_explanatory_notes(self, id: LegislationId, parse_version: str) -> list[str]:
        """Drops an item's retired notes files once no notes target can point at them.

        That is once the notes are parsed as they now are (the condition of the notes index stage)
        and every target holds that parse.

        Args:
            id: The item.
            parse_version: The current notes parse version.

        Returns:
            The files to delete. A retired file that one of the item's notes uses again is
            dropped from the retired files and kept in the store.
        """
        return self._release_retired(
            id,
            "notes",
            "i.model_hash IS NOT NULL"
            " AND i.notes_parsed_key = coalesce(i.notes_hash, '') || '+' || i.model_hash || '+' || %s"
            " AND NOT EXISTS (SELECT 1 FROM note n WHERE n.path = i.path AND n.model_hash IS NULL)"
            " AND NOT EXISTS (SELECT 1 FROM notes_indexed x WHERE x.path = i.path"
            " AND x.digest IS DISTINCT FROM i.notes_parsed_key)",
            [parse_version],
            "EXISTS (SELECT 1 FROM note n WHERE n.path = i.path"
            " AND (n.model_hash = r.digest OR r.digest = ANY(n.raw_hashes)))",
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
