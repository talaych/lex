"""`ExplanatoryNoteStages`, the scraper stages of an item's explanatory notes.

`fetch_explanatory_notes` downloads the explanatory notes, memoranda and policy notes that an
item's metadata lists. `parse_explanatory_notes` converts them into `ExplanatoryNote` models.
`index_explanatory_notes` writes them, and the notes that the items print after their own text, to
the notes collection. The update discovery of notes reads the log of associated documents.

The work on one item's notes is in `scraper.explanatory_notes.fetch` and `parse`. The methods here
claim the pending items, run that work in the pool, and record the result in the notes columns of
the state database, which have a lease and failure count of their own. A stored file that a stage
replaces is kept while the notes index may point at it
(`ExplanatoryNoteStages._retire_explanatory_notes_files`).

Nothing here imports `scraper.legislation`.
"""

from __future__ import annotations

import datetime as dt
from concurrent.futures import ThreadPoolExecutor

from index.build_explanatory_notes import ExplanatoryNoteFiles, ItemExplanatoryNotes
from index.records import digest
from index.writer import Index, Plan
from model.identity import LegislationId
from scraper.config import Scope
from scraper.explanatory_notes.fetch import fetch_explanatory_notes_item
from scraper.explanatory_notes.parse import (
    EXPLANATORY_NOTES_PARSE_VERSION,
    load_explanatory_note,
    parse_explanatory_notes_item,
)
from scraper.feeds.publication_log import (
    ContentType,
    concerns_explanatory_notes,
    iter_publication_log,
)
from scraper.report import RunReport
from scraper.runner import Runner, _now
from scraper.source import load_model
from scraper.store.state import ExplanatoryNotesIndexedRecord, ItemRecord

# The name of the discovery cursor of the log of associated documents. The key of the scope is
# added to it, as for the cursor of the legislation log.
EXPLANATORY_NOTES_CURSOR = "notes-log"


class ExplanatoryNoteStages(Runner):
    """The explanatory notes stages: fetch, parse and index, and the discovery of note events.

    A scraper made with an `explanatory_notes_index` can run `index_explanatory_notes`;
    `Scraper` sets it.
    """

    _explanatory_notes_index: Index | None

    def fetch_explanatory_notes(
        self,
        scope: Scope,
        *,
        limit: int | None = None,
        dry_run: bool = False,
        older_than: dt.timedelta | None = None,
    ) -> RunReport:
        """Fetches the explanatory notes, memoranda and policy notes of the items that need it.

        An item is pending if its metadata lists notes that have not been fetched (or lists none
        and notes were), or if an event of the publication log marked its notes as stale. A stale
        item has every file requested again, PDFs included, even though their markers are
        unchanged. Otherwise a PDF is downloaded only when its marker changes. A note whose content
        hash is unchanged keeps its files and its parsed model. A note that the site no longer has
        is dropped with its files. An item that has no notes on the site has no notes, which is
        not a failure. A request that fails after its retries fails the item's notes only: its
        notes failure count goes up, the item's own `failures` stay as they are, and the notes
        stay pending.

        Args:
            scope: Only items in scope.
            limit: The most items to fetch, or None for all that are pending.
            dry_run: Whether to count only. Nothing is requested, stored or recorded; the report
                counts the note documents that the metadata of the pending items lists.
            older_than: If set, the items that list notes and whose notes were last fetched longer
                ago than this are pending too, and have every file requested again, PDFs
                included. This is a slow sweep that looks at every note again, so that a change
                the publication log did not report is found by its hash.

        Returns:
            The report.
        """
        cutoff = _now() - older_than if older_than is not None else None
        with self._run(None, scope) as run:

            def work(record: ItemRecord) -> bool:
                # A note that the log named, or that the sweep revisits, has every file requested
                # again, whatever its marker. Its hash is then compared to see whether it changed.
                force = record.notes_stale or (
                    cutoff is not None
                    and record.notes_fetched_at is not None
                    and record.notes_fetched_at < cutoff
                )
                result = fetch_explanatory_notes_item(
                    self._fetcher,
                    self._raw,
                    record,
                    self._state.get_explanatory_notes(record.id),
                    dry_run=dry_run,
                    force=force,
                )
                if result.error is not None:
                    self._record_failure(
                        run, record, "fetch notes", result.error, explanatory_notes=True
                    )
                    return False
                if dry_run:
                    run.record_explanatory_notes(planned=result.planned)
                    return False  # stays claimed until the pass ends
                self._state.record_explanatory_notes_fetch(result.record, result.explanatory_notes)
                self._retire_explanatory_notes_files(record.id, result.superseded)
                run.record_explanatory_notes(fetched=result.fetched, removed=result.removed)
                return True

            self._drain(
                "fetch notes",
                run,
                lambda n: self._state.claim_explanatory_notes_fetch(
                    scope, n, fetched_before=cutoff
                ),
                work,
                limit,
                explanatory_notes=True,
            )
        return run.report()

    def parse_explanatory_notes(
        self, scope: Scope, *, limit: int | None = None, dry_run: bool = False
    ) -> RunReport:
        """Parses the explanatory notes of the items whose notes, model or parse version changed.

        The links of an explanatory note to provisions are resolved against the item's parsed model,
        so an item's notes are parsed again when the item is parsed again. An item with no fetched
        notes is pending too, and its parse records the key only, since the notes that it prints
        are read from its model when they are indexed.

        Args:
            scope: Only items in scope.
            limit: The most items to parse, or None for all that are pending.
            dry_run: Whether to count only. Nothing is parsed or recorded; the report counts the
                note documents that would be parsed.

        Returns:
            The report.
        """
        with self._run(None, scope) as run:

            def work(record: ItemRecord) -> bool:
                stored = self._state.get_explanatory_notes(record.id)
                if dry_run:
                    run.record_explanatory_notes(planned=len(stored))
                    return False  # stays claimed until the pass ends
                result = parse_explanatory_notes_item(self._raw, record, stored)
                self._state.record_explanatory_notes_parse(result.record, result.explanatory_notes)
                self._retire_explanatory_notes_files(record.id, result.superseded)
                run.record_explanatory_notes(parsed=len(result.explanatory_notes))
                return True

            self._drain(
                "parse notes",
                run,
                lambda n: self._state.claim_explanatory_notes_parse(
                    scope, EXPLANATORY_NOTES_PARSE_VERSION, n
                ),
                work,
                limit,
                explanatory_notes=True,
            )
        return run.report()

    def index_explanatory_notes(
        self, scope: Scope, *, limit: int | None = None, dry_run: bool = False
    ) -> RunReport:
        """Brings the explanatory notes collection up to date with the parsed notes.

        The notes of an item are the parsed notes that its metadata lists and the notes that it
        prints after its own text, which are read from its parsed model. An item is pending if its
        notes are parsed as they are now and the collection has no record of them for the current
        `notes_parsed_key` and spec. An item that has no notes of either kind is pending too, and
        is written as no records, which deletes any that the collection held, so that it is not
        pending again.

        The key is made of the item's parsed model as well as its notes, so a new parse of the
        item is pending here. Writing it changes the links of the passages to the item's
        provisions, and no text is embedded again.

        Each item's notes are read from the raw store together with its parsed model, and compared
        with what the collection holds. The texts that need embedding are embedded together
        across the batch. The records of an item are written and replaced together. Each item that
        is written is recorded in the state. One that fails is recorded as failed, with the notes
        failure count, and left pending.

        Args:
            scope: Only items in scope.
            limit: The most items to index, or None for all that are pending.
            dry_run: Whether to compare only. Nothing is embedded, written or recorded, and the
                report counts the records and tokens that would be embedded.

        Returns:
            The report.

        Raises:
            ValueError: If the scraper was made without an explanatory notes index.
        """
        index = self._explanatory_notes_index
        if index is None:
            raise ValueError("there is no notes index to write to")
        target, spec = index.collection, index.spec.id
        with self._run(None, scope) as run:

            def prepare(record: ItemRecord) -> Plan | None:
                try:
                    explanatory_notes = []
                    for explanatory_note in self._state.get_explanatory_notes(record.id):
                        if explanatory_note.model_hash is None:
                            raise ValueError(f"{explanatory_note.uri} has no parsed model")
                        explanatory_notes.append(
                            ExplanatoryNoteFiles(
                                load_explanatory_note(self._raw, explanatory_note.model_hash),
                                explanatory_note.model_hash,
                                tuple(explanatory_note.raw_hashes),
                            )
                        )
                    source = ItemExplanatoryNotes(
                        load_model(self._raw, record), tuple(explanatory_notes)
                    )
                    return index.plan(source, digest(record.notes_parsed_key))
                except Exception as error:
                    self._fail(run, record, "index notes", error, explanatory_notes=True)
                    return None

            def handle(batch: list[ItemRecord], pool: ThreadPoolExecutor) -> list[bool]:
                plans = list(pool.map(prepare, batch))
                ready = [(r, p) for r, p in zip(batch, plans, strict=True) if p is not None]
                if dry_run:
                    for _, plan in ready:
                        run.record_explanatory_notes_indexed(
                            items=0, records=len(plan.embed), tokens=plan.tokens
                        )
                    return [False] * len(batch)  # stay claimed until the pass ends
                flags = {r.id: False for r in batch}
                results = index.apply_plans([p for _, p in ready]) if ready else []
                for (record, _), result in zip(ready, results, strict=True):
                    if isinstance(result, Exception):
                        self._fail(run, record, "index notes", result, explanatory_notes=True)
                        continue
                    self._state.record_explanatory_notes_indexed(
                        ExplanatoryNotesIndexedRecord(
                            id=record.id,
                            target=target,
                            digest=record.notes_parsed_key or "",
                            spec=spec,
                            indexed_at=_now(),
                        )
                    )
                    for stored in self._state.release_retired_explanatory_notes(
                        record.id, EXPLANATORY_NOTES_PARSE_VERSION
                    ):
                        self._raw.delete(stored)
                    run.record_explanatory_notes_indexed(
                        items=1, records=result.embedded, tokens=result.tokens
                    )
                    flags[record.id] = True
                return [flags[r.id] for r in batch]

            self._loop(
                "index notes",
                run,
                lambda n: self._state.claim_explanatory_notes_index(
                    target, spec, EXPLANATORY_NOTES_PARSE_VERSION, scope, n
                ),
                handle,
                limit,
                explanatory_notes=True,
            )
        return run.report()

    def _retire_explanatory_notes_files(self, id: LegislationId, digests: list[str]) -> None:
        """Deletes the notes files of an item that a stage replaced, or keeps them while indexed.

        A notes target that holds the item's notes points at their parsed models and raw files
        until the notes index stage writes the item again. So the files are kept in the store until
        every target holds the notes as they now are
        (`ExplanatoryNoteState.release_retired_explanatory_notes`, after the notes index stage has
        written the item), and deleted at once if no target holds them.
        """
        for stored in self._state.retire_explanatory_notes_files(id, digests):
            self._raw.delete(stored)

    def _discover_explanatory_note_updates(
        self, scope: Scope, started: dt.datetime
    ) -> set[LegislationId]:
        """Marks the items that the log of associated documents reports a note event for.

        It reads the same window of the log as the legislation discovery, but keeps its own cursor.
        An event about explanatory notes (`concerns_explanatory_notes`) does two things, whether it
        publishes a note or withdraws one. It marks the item as needing a fetch, so that the
        metadata that lists its notes is up to date. It also marks the item's notes as needing a
        notes fetch, which compares content hashes to find what changed. A withdrawal is not
        handled from the event itself: the notes fetch finds that the site no longer serves the
        note and drops it. The cursor moves only after the whole window has been read.

        Returns:
            The items named.
        """
        cursor = f"{EXPLANATORY_NOTES_CURSOR}/{scope.key}"
        stored = self._state.get_cursor(cursor)
        since = (dt.datetime.fromisoformat(stored) if stored else started) - dt.timedelta(
            days=self._settings.update_lookback_days
        )
        named = {
            entry.item
            for entry in iter_publication_log(
                self._fetcher, since, content_types=frozenset({ContentType.ASSOCIATED_DOCUMENTS})
            )
            if concerns_explanatory_notes(entry) and scope.admits_type(entry.item.type)
        }
        self._state.mark_stale(named)
        self._state.mark_explanatory_notes_stale(named)
        self._state.set_cursor(cursor, started.isoformat())
        return named
