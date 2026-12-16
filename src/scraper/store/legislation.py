"""The stages of an item's legislation in the state database.

It has the claims of the fetch, transcribe, parse and index stages, and what each stage records:

    fetch       `stale` is set: the item is new, discovery marked it, or its last fetch failed
    transcribe  the item has a PDF that the stage has not decided how to read as it is now
    parse       `source_hash` differs from `parsed_hash`, or `parsed_with` is not the current parse
                version
    index       for a target (an index collection), the item's `fingerprint` differs from the one
                stored for that target, the target's stored embedding spec differs from the
                current one, or the target was written with another `BUILD_VERSION`

What an index target holds of an item is one row per item and target (`IndexedRecord`), not
columns of the item, because there is one collection per embedding spec and a new one is filled
while the old one serves. The row holds the fingerprint and the parsed model's hash that the target
was written for, and an item is pending for the target until both match the item's. The stored
digest is the token of the item's records (`index.spec.item_token`): the fingerprint's digest
followed by the build version, so raising `BUILD_VERSION` makes every item pending once, in the
same collection, with no change to the tables.

The items that a stage has done far outnumber those it has to do, so a claim never walks the items
in claim order, which would read every done item before the first pending one. The transcribe and
parse claims read a small partial index of the items whose source is new. The index claim lists the
pending items as a set, from two covering indexes, and leases the first of them.
"""

from __future__ import annotations

from collections.abc import Iterable

from index.spec import BUILD_SUFFIX, item_token
from model.fingerprint import Fingerprint
from model.identity import LegislationId
from scraper.config import Scope
from scraper.store.base import StateBase, _scope_sql
from scraper.store.records import IndexedRecord, ItemRecord

# The condition that makes an item pending for the index stage: it has a parsed model and the
# target has no record of it with the same spec, fingerprint and build version. Its placeholders
# are the target, the spec and the build suffix of the stored digest (`BUILD_SUFFIX`).
_INDEX_PENDING = (
    "model_hash IS NOT NULL AND NOT EXISTS (SELECT 1 FROM indexed x"
    " WHERE x.path = item.path AND x.target = %s AND x.spec = %s"
    " AND x.digest IS NOT DISTINCT FROM (item.fingerprint_digest || %s)"
    " AND x.model_hash IS NOT DISTINCT FROM item.model_hash)"
)

# How many pending items `claim_index` reads for a claim, as a multiple of the claim's limit. It
# leaves room for items that another claimer holds, and the claim reads more if they run out.
_INDEX_CANDIDATES = 4


# The condition that makes an item pending for the fetch stage.
_FETCH_PENDING = "stale"

# The conditions of the parse stage: the item has a source that is ready to parse (an item with a
# PDF waits for the transcribe stage), and either the source is new or the parse version is.
# `_PARSE_NEW_VERSION` has the parse version as its placeholder.
_PARSE_READY = "source_hash IS NOT NULL AND (pdf_hash IS NULL OR transcribed_hash = pdf_hash)"
_PARSE_NEW_SOURCE = "parsed_hash IS DISTINCT FROM source_hash"
_PARSE_NEW_VERSION = (
    "parsed_hash IS NOT DISTINCT FROM source_hash AND parsed_with IS DISTINCT FROM %s"
)

# The conditions of the transcribe stage: the item has a PDF, and either the PDF is not the one
# that was transcribed, or the policy it was transcribed under is not the current one. Each of
# `_TRANSCRIBE_NEW_POLICY` and `_TRANSCRIBE_PENDING` has the policy as its placeholder.
_TRANSCRIBE_NEW_PDF = "pdf_hash IS NOT NULL AND transcribed_hash IS DISTINCT FROM pdf_hash"
_TRANSCRIBE_NEW_POLICY = (
    "pdf_hash IS NOT NULL AND transcribed_hash IS NOT DISTINCT FROM pdf_hash"
    " AND transcribed_with IS DISTINCT FROM %s"
)
_TRANSCRIBE_PENDING = (
    "pdf_hash IS NOT NULL AND (transcribed_hash IS DISTINCT FROM pdf_hash"
    " OR transcribed_with IS DISTINCT FROM %s)"
)


class LegislationState(StateBase):
    """The stages of an item's legislation, as the state database records them."""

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
        return self._claim(_FETCH_PENDING, [], "discovered_at", scope, limit)

    def count_fetch_pending(self, scope: Scope) -> int:
        """Counts the items that `claim_fetch` would claim, leased or not.

        Args:
            scope: Only items in scope.
        """
        return self._count(_FETCH_PENDING, [], scope)

    def claim_parse(self, scope: Scope, parse_version: str, limit: int) -> list[ItemRecord]:
        """Claims fetched items whose parse is pending.

        An item is pending if its `source_hash` is not the one that was parsed, or it was parsed
        with another version. An item with a PDF waits until the transcribe stage has decided how
        the PDF is read. The items whose source is new are claimed first, from a small index, and
        those that only need the new version after them. The items are leased until `release`, or
        until the lease runs out.

        Args:
            scope: Only items in scope.
            parse_version: The current parse version.
            limit: The most items to claim.

        Returns:
            The claimed records, in each of the two groups those that have failed least first and
            then the oldest fetched.
        """
        claimed = self._claim(
            f"{_PARSE_READY} AND {_PARSE_NEW_SOURCE}",
            [],
            "fetched_at",
            scope,
            limit,
        )
        if len(claimed) < limit:
            claimed += self._claim(
                f"{_PARSE_READY} AND {_PARSE_NEW_VERSION}",
                [parse_version],
                "fetched_at",
                scope,
                limit - len(claimed),
            )
        return claimed

    def count_parse_pending(self, scope: Scope, parse_version: str) -> int:
        """Counts the items that `claim_parse` would claim, leased or not.

        Args:
            scope: Only items in scope.
            parse_version: The current parse version.
        """
        condition = f"{_PARSE_READY} AND ({_PARSE_NEW_SOURCE} OR {_PARSE_NEW_VERSION})"
        return self._count(condition, [parse_version], scope)

    def claim_transcribe(
        self, scope: Scope, policy: str, limit: int, *, redo_for: str | None = None
    ) -> list[ItemRecord]:
        """Claims fetched items with a PDF that the transcribe stage has not yet seen as it is now.

        An item is pending if its PDF is not the one that the stage last decided on, or that was
        decided under another policy. The items with a new PDF are claimed first, from a small
        index, and those that only need the new policy after them. The items are leased until
        `release`, or until the lease runs out.

        Args:
            scope: Only items in scope.
            policy: The current `TranscriptionPolicy`, by value.
            limit: The most items to claim.
            redo_for: A transcriber identity. If it is set, the items claimed are instead those
                that have a transcript that another identity made.

        Returns:
            The claimed records, in each of the two groups those that have failed least first and
            then the oldest fetched.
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
        claimed = self._claim(_TRANSCRIBE_NEW_PDF, [], "fetched_at", scope, limit)
        if len(claimed) < limit:
            claimed += self._claim(
                _TRANSCRIBE_NEW_POLICY, [policy], "fetched_at", scope, limit - len(claimed)
            )
        return claimed

    def count_transcribe_pending(self, scope: Scope, policy: str) -> int:
        """Counts the items that `claim_transcribe` would claim without `redo_for`, leased or not.

        Args:
            scope: Only items in scope.
            policy: The current `TranscriptionPolicy`, by value.
        """
        return self._count(_TRANSCRIBE_PENDING, [policy], scope)

    def claim_index(self, target: str, spec: str, scope: Scope, limit: int) -> list[ItemRecord]:
        """Claims parsed items that a target does not yet hold as they are now.

        An item is pending if it has a parsed model and the target has no record of it, or the
        record's fingerprint, spec or build version differs. The pending items are found as a set
        and the first of them are leased until `release`, or until the lease runs out.

        Args:
            target: The collection.
            spec: The current embedding spec id, or an empty string if embedding is off.
            scope: Only items in scope.
            limit: The most items to claim.

        Returns:
            The claimed records, those that have failed least first and then the least
            recently parsed.
        """
        claimed: list[ItemRecord] = []
        count = _INDEX_CANDIDATES * limit
        while True:
            paths = self._index_pending_paths(target, spec, scope, count)
            if paths:
                claimed += self._claim(
                    "path = ANY(%s)", [paths], "parsed_at", scope, limit - len(claimed)
                )
            if len(claimed) >= limit or len(paths) < count:
                return claimed
            count *= 2

    def _index_pending_paths(self, target: str, spec: str, scope: Scope, count: int) -> list[str]:
        """Lists the first items that a target does not yet hold as they are now, leased or not.

        The pending items are computed as a whole, which the covering indexes
        `item_index_candidates` and `indexed_current` answer without reading the item rows, and
        then ordered. Asking for the first of them in claim order instead makes the optimiser walk
        the items in that order, which reads and probes every item that is done before it reaches a
        pending one.

        Args:
            target: The collection.
            spec: The current embedding spec id, or an empty string if embedding is off.
            scope: Only items in scope.
            count: The most paths to list.

        Returns:
            The paths, those that have failed least first and then the least recently parsed.
        """
        in_scope, scope_params = _scope_sql(scope)
        with self._pool.connection() as conn:
            rows = conn.execute(
                "WITH pending AS MATERIALIZED (SELECT path, failures, parsed_at FROM item"
                f" WHERE {_INDEX_PENDING} AND {in_scope})"
                " SELECT path FROM pending ORDER BY failures, parsed_at, path LIMIT %s",
                [target, spec, BUILD_SUFFIX, *scope_params, count],
            ).fetchall()
        return [row["path"] for row in rows]

    def count_index_pending(self, target: str, spec: str, scope: Scope) -> int:
        """Counts the parsed items that a target does not yet hold as they are now.

        Args:
            target: The collection.
            spec: The current embedding spec id.
            scope: Only items in scope.

        Returns:
            The number of items `claim_index` would claim, whether or not they are leased.
        """
        return self._count(_INDEX_PENDING, [target, spec, BUILD_SUFFIX], scope)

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
        `fetched_at`, the hashes, `transcript_hash`, `pdf_marker`, `dc_modified`, `version_label`,
        `failures` and `last_error`) are stored as they are, so the caller says whether the fetch
        succeeded or the item is gone; the other fields of a known item are left alone. Each alias
        is recorded as pointing at the item, and any item that was held under the alias's own id
        is removed, with what an index target holds of it, since it is the same item. An alias
        equal to the item's id is ignored.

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

        The digest is stored with the current build version. The item's failure count is cleared.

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
                    item_token(indexed.fingerprint.digest),
                    indexed.model_hash,
                    indexed.spec,
                    indexed.indexed_at,
                ),
            )
            conn.execute(
                "UPDATE item SET failures = 0, last_error = NULL WHERE path = %s",
                (indexed.id.path,),
            )

    def retire(self, id: LegislationId, digests: Iterable[str | None]) -> list[str]:
        """Sets aside the stored files of an item's legislation that a stage replaced.

        An index target's records of the item point at its parsed model, and the model at the raw
        files that it was parsed from, so while a target holds the item the files that it may point
        at are kept, until `release_retired` finds every target holding the item as it now is.

        Args:
            id: The item.
            digests: The replaced raw files, transcripts or parsed models; None is skipped.

        Returns:
            The files to delete now: all of them if no target holds the item, otherwise none.
        """
        return self._retire(
            id, "legislation", digests, "SELECT 1 FROM indexed WHERE path = %s LIMIT 1"
        )

    def release_retired(self, id: LegislationId) -> list[str]:
        """Drops an item's retired legislation files once no index target can point at them.

        That is once the item's model is parsed from its current source and every target holds
        that model.

        Args:
            id: The item.

        Returns:
            The files to delete. A retired file that the item uses again is dropped from the
            retired files and kept in the store.
        """
        return self._release_retired(
            id,
            "legislation",
            "i.parsed_hash IS NOT DISTINCT FROM i.source_hash AND NOT EXISTS (SELECT 1 FROM"
            " indexed x WHERE x.path = i.path AND x.model_hash IS DISTINCT FROM i.model_hash)",
            [],
            "r.digest IN (i.xml_hash, i.pdf_hash, i.transcript_hash, i.model_hash)",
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
