"""`Scraper`, which runs the stages.

Discovery finds the items and marks those that need fetching in the state. The fetch, transcribe,
parse and index stages each claim the items whose work is pending (`State.claim_*`) in batches, and hand
them to a pool of `Settings.workers` threads. Fetching is limited by the HTTP client's rate, so
threads serve to keep requests in flight; parsing shares the interpreter's lock, so it gains only
where it overlaps with waiting.

Whatever a stage does is part of a run, which has a row in the state and a `_RunContext` that its
threads add their results to. A stage called on its own is a run by itself; `Scraper.run` calls
the stages inside one run, so they share a context and the report covers all of them.

An item that fails is recorded and left pending. It keeps its claim until its stage's pass ends, so
the pass does not take it again, and the next pass tries it afresh.
"""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from index.writer import Index, Plan
from model.identity import LegislationId
from model.legislation import SourceKind
from scraper.config import Mode, Scope, Settings
from scraper.feeds.listing import iter_listing
from scraper.feeds.publication_log import Event, iter_publication_log
from scraper.feeds.snapshot import Snapshot, take_snapshot
from scraper.fetch import Outcome, fetch_item
from scraper.http import Fetcher
from scraper.parse import PARSE_VERSION, load_model, parse_item
from scraper.report import ChangeKind, ItemChange, RunReport
from scraper.store.state import IndexedRecord, ItemRecord, State
from scraper.transcribe import transcribe_item
from scraper.vision import VisionTranscriber
from utils.blobs import RawStore

log = logging.getLogger(__name__)

# Items claimed for each worker at a time.
_BATCH_PER_WORKER = 8
_PUBLICATION_CURSOR = "publication-log"


class _RunContext:
    """The context of one run, which its stages and their worker threads share.

    It holds the run's id in the state, and what the run has done so far: the counts of changes,
    which it adds to under a lock, and the changes themselves, which it stores in the state.
    """

    def __init__(self, state: State, run_id: int) -> None:
        self.id = run_id
        self.unknown_types: list[str] = []
        self.marked = 0  # items that discovery marked as needing a fetch
        self._state = state
        self._lock = threading.Lock()
        self._counts: Counter[ChangeKind] = Counter()
        self._to_embed = 0
        self._from_pdf = 0
        self._indexed = 0
        self._records_embedded = 0
        self._tokens_embedded = 0
        self._transcribed = 0
        self._transcribed_pages = 0

    def record(self, change: ItemChange) -> None:
        """Counts a change and stores it, unless the item was unchanged."""
        with self._lock:
            self._counts[change.kind] += 1
            if change.delta is not None:
                self._to_embed += len(change.delta.to_embed)
            if change.source_after in (SourceKind.PDF_TEXT, SourceKind.PDF_VISION):
                self._from_pdf += 1
        if change.kind is not ChangeKind.UNCHANGED:
            self._state.record_change(self.id, change)

    def record_indexed(self, *, items: int, records: int, tokens: int) -> None:
        """Counts items that the index stage has written, or planned in a dry run."""
        with self._lock:
            self._indexed += items
            self._records_embedded += records
            self._tokens_embedded += tokens

    def record_transcribed(self, *, items: int, pages: int) -> None:
        """Counts items that the transcribe stage has sent to the vision model, or planned to."""
        with self._lock:
            self._transcribed += items
            self._transcribed_pages += pages

    def report(self) -> RunReport:
        """Returns what the run has done so far."""
        with self._lock:
            return RunReport(
                run_id=self.id,
                counts=dict(self._counts),
                marked=self.marked,
                provisions_to_embed=self._to_embed,
                parsed_from_pdf=self._from_pdf,
                indexed=self._indexed,
                records_embedded=self._records_embedded,
                tokens_embedded=self._tokens_embedded,
                transcribed=self._transcribed,
                transcribed_pages=self._transcribed_pages,
                unknown_types=self.unknown_types,
            )


class Scraper:
    """Runs the discover, fetch, transcribe, parse and index stages.

    Each stage method does the pending work of that stage for the items in scope and returns a
    report of what it did. Every method is safe to repeat and safe to interrupt: what it did so
    far is in the state, and the next call carries on from there. A scraper runs one stage at a
    time.

    Args:
        settings: The settings.
        state: The state database.
        raw: The raw store.
        fetcher: The HTTP client.
        index: The index that the index stage writes to. Without one the stage cannot run, and
            `run` leaves it out.
        vision: The model that the transcribe stage has read PDFs with. Without one, an item whose
            PDF is to be read by a model fails in that stage and stays pending.
    """

    def __init__(
        self,
        settings: Settings,
        state: State,
        raw: RawStore,
        fetcher: Fetcher,
        index: Index | None = None,
        vision: VisionTranscriber | None = None,
    ) -> None:
        self._settings = settings
        self._state = state
        self._raw = raw
        self._fetcher = fetcher
        self._index = index
        self._vision = vision
        self._active: _RunContext | None = None  # the run in progress, which a stage joins

    def discover(self, scope: Scope, mode: Mode) -> RunReport:
        """Finds the items to process and marks those that need fetching.

        * `Mode.FULL` and `Mode.LISTING` walk the listing feeds of the types and years in scope,
          from the snapshot of types, which is taken if there is none. Types in the snapshot that
          the registry does not know are reported and skipped. Nothing is kept of a walk that is
          interrupted, so it starts again, and the marks already made stand.
        * `Mode.UPDATE` reads the publication log from its cursor less
          `Settings.update_lookback_days`, and marks the items of the types in scope that it
          names as published. The log is ordered by time, not by year, so the scope's years are
          not used. The cursor, which is kept for each scope, moves to the time the pass began
          when it has finished.

        An item whose ids are given in `scope.ids` is marked without reading any feed.

        Args:
            scope: The items to cover.
            mode: How to decide which need fetching.

        Returns:
            The report, with the number of items marked.

        Raises:
            ValueError: If `mode` is `Mode.UPDATE` and the scope has a range of years.
        """
        if mode is Mode.UPDATE and (scope.first_year is not None or scope.last_year is not None):
            raise ValueError("an update pass is limited by time, not by year")
        with self._run(mode, scope) as run:
            if scope.ids is not None:
                self._state.mark_stale(scope.ids)
                run.marked = len(scope.ids)
            elif mode is Mode.UPDATE:
                self._discover_updates(run, scope)
            else:
                self._discover_listings(run, scope, mode)
            log.info("discovery marked %d items for fetching", run.marked)
        return run.report()

    def fetch(
        self,
        scope: Scope,
        *,
        limit: int | None = None,
        refresh_pdf: bool = False,
        parse: bool = False,
    ) -> RunReport:
        """Fetches the items that are marked as needing it.

        Args:
            scope: Only items in scope.
            limit: The most items to fetch, or None for all that are pending.
            refresh_pdf: Whether to download PDFs even if their markers are unchanged.
            parse: Whether to parse each item as soon as it is fetched, in the same thread, if
                what it holds has not been parsed. An item with a PDF is parsed only if the
                transcribe stage has already decided how the PDF is read.

        Returns:
            The report. Items that failed stay marked and are tried again next time.
        """
        with self._run(None, scope) as run:

            def fetch_and_parse(record: ItemRecord) -> bool:
                fetched = self._fetch_one(run, record, refresh_pdf=refresh_pdf)
                if fetched is None:
                    return False
                if (
                    parse
                    and (fetched.pdf_hash is None or fetched.transcribed_hash == fetched.pdf_hash)
                    and (
                        fetched.source_hash != fetched.parsed_hash
                        or fetched.parsed_with != PARSE_VERSION
                    )
                ):
                    self._parse_one(run, fetched)
                return True

            self._drain(
                "fetch",
                run,
                lambda n: self._state.claim_fetch(scope, n),
                fetch_and_parse,
                limit,
            )
        return run.report()

    def transcribe(
        self,
        scope: Scope,
        *,
        limit: int | None = None,
        dry_run: bool = False,
        redo: bool = False,
    ) -> RunReport:
        """Decides how each item's PDF is read, and has a vision model transcribe those it reads.

        An item is pending if its PDF, or the policy (`Settings.transcription_policy`), is not what the stage
        last decided on. A failed transcription leaves the item pending; the pages that were done
        are kept by the model's page cache, so the next attempt pays only for the rest.

        Args:
            scope: Only items in scope.
            limit: The most items to decide on, or None for all that are pending.
            dry_run: Whether to decide and count only. The model is not called and nothing is
                recorded; the report counts the items that would be transcribed and their pages.
            redo: Whether to transcribe again the items whose transcript another model, effort or
                prompt made, in place of the pending work. It needs the model.

        Returns:
            The report.

        Raises:
            ValueError: If `redo` is set and the scraper was made without a vision model.
        """
        policy = self._settings.transcription_policy
        if redo and self._vision is None:
            raise ValueError("there is no vision model to transcribe with")
        redo_for = self._vision.identity if redo and self._vision else None
        with self._run(None, scope) as run:

            def work(record: ItemRecord) -> bool:
                result = transcribe_item(
                    self._raw, record, policy, self._vision, dry_run=dry_run, redo=redo
                )
                if result.pages:
                    run.record_transcribed(items=0 if dry_run else 1, pages=result.pages)
                if dry_run:
                    return False  # stays claimed until the pass ends
                self._state.record_transcribe(result.record)
                if result.superseded is not None:
                    self._raw.delete(result.superseded)
                return True

            self._drain(
                "transcribe",
                run,
                lambda n: self._state.claim_transcribe(scope, policy.value, n, redo_for=redo_for),
                work,
                limit,
            )
        return run.report()

    def parse(self, scope: Scope, *, limit: int | None = None) -> RunReport:
        """Parses the items whose raw files, or whose parse version, are newer than their parse.

        Args:
            scope: Only items in scope.
            limit: The most items to parse, or None for all that are pending.

        Returns:
            The report, with each item's change recorded.
        """
        with self._run(None, scope) as run:
            self._drain(
                "parse",
                run,
                lambda n: self._state.claim_parse(scope, PARSE_VERSION, n),
                lambda record: self._parse_one(run, record),
                limit,
            )
        return run.report()

    def index(self, scope: Scope, *, limit: int | None = None, dry_run: bool = False) -> RunReport:
        """Brings the index up to date with what has been parsed.

        An item is pending if the index's collection has no record of it with the current
        fingerprint and spec. Each batch of pending items is read from the raw store and compared
        with what the collection holds, and then the texts that need embedding are embedded
        together across the batch, so that the embedding requests are full however small the
        items are. Each item that is written is recorded in the state; one that fails is recorded
        as failed and left pending.

        Args:
            scope: Only items in scope.
            limit: The most items to index, or None for all that are pending.
            dry_run: Whether to compare only. Nothing is embedded, written or recorded, and the
                report counts the records and tokens that would be embedded.

        Returns:
            The report.

        Raises:
            ValueError: If the scraper was made without an index.
        """
        index = self._index
        if index is None:
            raise ValueError("there is no index to write to")
        target, spec = index.collection, index.spec.id
        with self._run(None, scope) as run:

            def prepare(record: ItemRecord) -> Plan | None:
                try:
                    token = record.fingerprint.digest if record.fingerprint else None
                    return index.plan(load_model(self._raw, record), token, record.model_hash)
                except Exception as error:
                    self._fail(run, record, "index", error)
                    return None

            def handle(batch: list[ItemRecord], pool: ThreadPoolExecutor) -> list[bool]:
                plans = list(pool.map(prepare, batch))
                ready = [(r, p) for r, p in zip(batch, plans, strict=True) if p is not None]
                if dry_run:
                    for _, plan in ready:
                        run.record_indexed(items=0, records=len(plan.embed), tokens=plan.tokens)
                    return [False] * len(batch)  # stay claimed until the pass ends
                results = dict(
                    zip(
                        (r.id for r, _ in ready),
                        index.apply_plans([p for _, p in ready]),
                        strict=True,
                    )
                )
                flags = []
                for record, plan in zip(batch, plans, strict=True):
                    result = results.get(record.id)
                    if result is None:
                        flags.append(False)  # its failure was recorded by `prepare`
                    elif isinstance(result, Exception):
                        self._fail(run, record, "index", result)
                        flags.append(False)
                    else:
                        assert record.fingerprint is not None
                        self._state.record_indexed(
                            IndexedRecord(
                                id=record.id,
                                target=target,
                                fingerprint=record.fingerprint,
                                model_hash=record.model_hash,
                                spec=spec,
                                indexed_at=_now(),
                            )
                        )
                        run.record_indexed(items=1, records=result.embedded, tokens=result.tokens)
                        flags.append(True)
                return flags

            self._loop(
                "index",
                run,
                lambda n: self._state.claim_index(target, spec, scope, n),
                handle,
                limit,
            )
        return run.report()

    def run(self, scope: Scope, mode: Mode, *, limit: int | None = None) -> RunReport:
        """Runs discovery, then takes each item through fetch, transcribe and parse in turn.

        Each worker fetches an item and parses it at once, so there is no wait between the stages,
        except for an item with a PDF, which waits for the transcribe stage. Then the PDFs are
        read or transcribed, and the items that are waiting for a parse are parsed. If the scraper
        has an index, the items that are pending there are then indexed.

        Args:
            scope: The items to cover.
            mode: How discovery decides which need fetching.
            limit: The most items to fetch.

        Returns:
            The report of the whole run.
        """
        with self._run(mode, scope) as run:
            self.discover(scope, mode)
            self.fetch(scope, limit=limit, parse=True)
            self.transcribe(scope)
            self.parse(scope)
            if self._index is not None:
                self.index(scope)
        return run.report()

    @contextmanager
    def _run(self, mode: Mode | None, scope: Scope) -> Iterator[_RunContext]:
        """Starts a run, or joins the one in progress, and ends it when its starter leaves."""
        if self._active is not None:
            yield self._active
            return
        run = self._active = _RunContext(self._state, self._state.start_run(mode, scope))
        try:
            yield run
        finally:
            self._active = None
            report = run.report()
            self._state.finish_run(report)
            log.info("run %d finished: %s", report.run_id, report.summary())

    # Discovery.

    def _snapshot(self) -> Snapshot:
        """Returns the stored snapshot of the site's types, taking one if there is none."""
        snapshot = self._state.load_snapshot()
        if snapshot is None:
            snapshot = take_snapshot(self._fetcher)
            self._state.save_snapshot(snapshot)
        return snapshot

    def _discover_listings(self, run: _RunContext, scope: Scope, mode: Mode) -> None:
        """Marks the items of the listing feeds of every type and year in scope."""
        snapshot = self._snapshot()
        run.unknown_types = snapshot.unregistered()
        for code in run.unknown_types:
            log.warning("the site lists type %s, which is not in the registry; skipped", code)
        feeds: list[tuple[str, int | None]] = []
        for code in snapshot.types:
            if not scope.admits_type(code):
                continue
            years = snapshot.types[code].years
            if years:
                feeds.extend((code, y) for y in years if scope.admits_year(y))
            elif scope.admits_year(None):
                feeds.append((code, None))

        def walk(feed: tuple[str, int | None]) -> int:
            marked = 0
            for page in iter_listing(
                self._fetcher, *feed, results_count=self._settings.results_count
            ):
                entries = [e for e in page.entries if scope.admits(e.id, e.year)]
                marked += self._state.note_listing(entries, mode=mode)
            return marked

        with ThreadPoolExecutor(self._settings.workers) as pool:
            run.marked = sum(pool.map(walk, feeds))

    def _discover_updates(self, run: _RunContext, scope: Scope) -> None:
        """Marks the items that the publication log names as published since the last pass."""
        started = _now()
        cursor = f"{_PUBLICATION_CURSOR}/{scope.key}"
        stored = self._state.get_cursor(cursor)
        since = (dt.datetime.fromisoformat(stored) if stored else started) - dt.timedelta(
            days=self._settings.update_lookback_days
        )
        named = {
            entry.item
            for entry in iter_publication_log(self._fetcher, since)
            if entry.event is Event.PUBLISHED
            and entry.language in (None, "en")
            and scope.admits_type(entry.item.type)
        }
        self._state.mark_stale(named)
        run.marked = len(named)
        self._state.set_cursor(cursor, started.isoformat())

    # Items.

    def _fetch_one(
        self, run: _RunContext, record: ItemRecord, *, refresh_pdf: bool
    ) -> ItemRecord | None:
        """Fetches one item and stores the result.

        A file that the new fetch replaces is deleted once the state refers to the new one.

        Returns:
            The record as stored, or None if the fetch did not yield an item.
        """
        result = fetch_item(self._fetcher, self._raw, record, refresh_pdf=refresh_pdf)
        if result.outcome is Outcome.FAILED:
            self._state.record_failure(record.id, result.error or "fetch failed")
            run.record(ItemChange(id=record.id, kind=ChangeKind.FAILED, note=result.error))
            return None

        fetched = result.record
        if result.outcome in (Outcome.NOT_FOUND, Outcome.NOT_LEGISLATION):
            log.warning("%s: %s", record.id.path, fetched.last_error)
            self._state.record_fetch(fetched)
            run.record(ItemChange(id=record.id, kind=ChangeKind.GONE, note=fetched.last_error))
            return None

        # A redirect to another id means the requested id is an alias of the one fetched.
        aliases = [record.id] if fetched.id != record.id else []
        self._state.record_fetch(fetched, aliases=aliases)
        for before, after in (
            (record.xml_hash, fetched.xml_hash),
            (record.pdf_hash, fetched.pdf_hash),
            (record.transcript_hash, fetched.transcript_hash),
        ):
            if before is not None and before != after:
                self._raw.delete(before)
        if fetched.xml_hash == record.xml_hash and fetched.pdf_hash == record.pdf_hash:
            run.record(ItemChange(id=fetched.id, kind=ChangeKind.UNCHANGED))
        return fetched

    def _parse_one(self, run: _RunContext, record: ItemRecord) -> None:
        """Parses one item and stores the result.

        The model file that the new parse replaces is deleted once the state refers to the new
        one.
        """
        result = parse_item(self._raw, record)
        self._state.record_parse(result.record)
        if result.superseded is not None:
            self._raw.delete(result.superseded)
        run.record(result.change)

    # Workers.

    def _fail(self, run: _RunContext, record: ItemRecord, stage: str, error: Exception) -> None:
        """Logs a failure of a stage on an item, and records it in the state and the run."""
        log.error("%s of %s failed: %s", stage, record.id.path, error, exc_info=error)
        note = f"{type(error).__name__}: {error}"
        self._state.record_failure(record.id, note)
        run.record(ItemChange(id=record.id, kind=ChangeKind.FAILED, note=note))

    def _drain(
        self,
        stage: str,
        run: _RunContext,
        claim: Callable[[int], list[ItemRecord]],
        work: Callable[[ItemRecord], bool | None],
        limit: int | None,
    ) -> None:
        """Claims batches of items and works on each item in the pool until none are pending.

        `work` returns False for an item that failed and is to stay pending. An item that fails,
        by that return or by raising, keeps its claim until the pass ends, which stops the pass
        from claiming it again.
        """

        def guarded(record: ItemRecord) -> bool:
            try:
                return work(record) is not False
            except Exception as error:
                self._fail(run, record, stage, error)
                return False

        self._loop(
            stage,
            run,
            claim,
            lambda batch, pool: list(pool.map(guarded, batch)),
            limit,
        )

    def _loop(
        self,
        stage: str,
        run: _RunContext,
        claim: Callable[[int], list[ItemRecord]],
        handle: Callable[[list[ItemRecord], ThreadPoolExecutor], list[bool]],
        limit: int | None,
    ) -> None:
        """Claims batches of items and hands each to `handle` until none are pending.

        `handle` returns a flag for each item of the batch, False for an item that is to stay
        pending. Such an item keeps its claim until the pass ends, which stops the pass from
        claiming it again, and `handle` records why it failed. The pass ends when nothing is
        left to claim or `limit` items have been claimed.
        """
        workers = self._settings.workers
        started = time.monotonic()
        done = 0
        held: list[LegislationId] = []
        try:
            with ThreadPoolExecutor(workers) as pool:
                while limit is None or done < limit:
                    size = _BATCH_PER_WORKER * workers
                    batch = claim(size if limit is None else min(size, limit - done))
                    if not batch:
                        break
                    finished = []
                    for record, ok in zip(batch, handle(batch, pool), strict=True):
                        (finished if ok else held).append(record.id)
                    self._state.release(finished)
                    done += len(batch)
                    log.info(
                        "%s: %d items (%.1f/s), %d failed",
                        stage,
                        done,
                        done / (time.monotonic() - started),
                        len(held),
                    )
        finally:
            self._state.release(held)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)
