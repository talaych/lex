"""`Runner`, the code that runs a stage, and the context of a run.

Whatever a stage does is part of a run. A run has a row in the state and a `_RunContext` that its
threads add their results to. A stage called on its own is a run by itself. A stage called inside
another (`Scraper.run`) joins the run in progress, so they share a context and the report covers
all of them.

A stage claims the items whose work is pending (`State.claim_*`) in batches, and hands them to a
pool of `Settings.workers` threads. `Runner._drain` works on one item at a time and
`Runner._loop` works on a batch. Fetching is limited by the HTTP client's rate, so threads serve
to keep requests in flight. Parsing shares the interpreter's lock, so it gains only where it
overlaps with waiting. An item that fails is recorded and left pending. It keeps its claim until
its stage's pass ends, so the pass does not take it again, and the next pass tries it afresh. A
failure that the register of known failures (`scraper.known_failures`) lists is counted in the
run as known, not as failed, and a listed item whose stage succeeds is reported in the run.

The stages themselves are in `scraper.legislation.stages` and `scraper.explanatory_notes.stages`,
which derive from `Runner`; this module imports neither.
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

from model.identity import LegislationId
from model.legislation import SourceKind
from scraper.config import Mode, Scope, Settings
from scraper.http import Fetcher
from scraper.known_failures import KnownFailures
from scraper.known_failures import load as known_failures_load
from scraper.report import ChangeKind, ItemChange, RunReport
from scraper.store.state import ItemRecord, State
from utils.blobs import RawStore

log = logging.getLogger(__name__)

# Items claimed for each worker at a time, and the fewest items claimed at a time. A claim has to
# pass over the items that are not pending, and that can take far longer than the work on a few
# dozen items, so a batch is large enough to make the wait for a claim small next to the work.
_BATCH_PER_WORKER = 8
_MIN_BATCH = 480


class _RunContext:
    """The context of one run, which its stages and their worker threads share.

    It holds the run's id in the state, and what the run has done so far: the counts of changes,
    which it adds to under a lock, and the changes themselves, which it stores in the state.
    """

    def __init__(self, state: State, run_id: int) -> None:
        self.id = run_id
        self.unknown_types: list[str] = []
        self.marked = 0  # items that discovery marked as needing a fetch
        self.notes_marked = 0  # items whose notes the publication log named
        self._state = state
        self._lock = threading.Lock()
        self._counts: Counter[ChangeKind] = Counter()
        self._to_embed = 0
        self._from_pdf = 0
        self._indexed = 0
        self._records_embedded = 0
        self._tokens_embedded = 0
        self._notes_indexed = 0
        self._notes_records_embedded = 0
        self._notes_tokens_embedded = 0
        self._transcribed = 0
        self._transcribed_pages = 0
        self._explanatory_notes = Counter[str]()
        self._fixed: list[str] = []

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

    def record_explanatory_notes_indexed(self, *, items: int, records: int, tokens: int) -> None:
        """Counts items whose notes the notes index stage has written, or planned in a dry run."""
        with self._lock:
            self._notes_indexed += items
            self._notes_records_embedded += records
            self._notes_tokens_embedded += tokens

    def record_transcribed(self, *, items: int, pages: int) -> None:
        """Counts items that the transcribe stage has sent to the vision model, or planned to."""
        with self._lock:
            self._transcribed += items
            self._transcribed_pages += pages

    def record_explanatory_notes(
        self, *, fetched: int = 0, parsed: int = 0, removed: int = 0, planned: int = 0
    ) -> None:
        """Counts note documents that the explanatory notes stages stored, parsed or dropped."""
        with self._lock:
            self._explanatory_notes.update(
                fetched=fetched, parsed=parsed, removed=removed, planned=planned
            )

    def record_fixed(self, id: LegislationId) -> None:
        """Notes an item that the register lists, and whose stage has now succeeded."""
        with self._lock:
            self._fixed.append(id.path)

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
                notes_fetched=self._explanatory_notes["fetched"],
                notes_parsed=self._explanatory_notes["parsed"],
                notes_removed=self._explanatory_notes["removed"],
                notes_planned=self._explanatory_notes["planned"],
                notes_marked=self.notes_marked,
                notes_indexed=self._notes_indexed,
                notes_records_embedded=self._notes_records_embedded,
                notes_tokens_embedded=self._notes_tokens_embedded,
                unknown_types=self.unknown_types,
                known_fixed=list(self._fixed),
            )


class Runner:
    """The base of the stage classes: it holds the objects they use and runs a stage in a pool.

    A stage is a method of a subclass. It opens a run with `_run`, and has `_drain` or `_loop`
    claim its pending items and work on them in the pool. A runner runs one stage at a time.
    """

    def __init__(
        self,
        settings: Settings,
        state: State,
        raw: RawStore,
        fetcher: Fetcher,
        known_failures: KnownFailures | None = None,
    ) -> None:
        self._known = known_failures if known_failures is not None else known_failures_load()
        self._settings = settings
        self._state = state
        self._raw = raw
        self._fetcher = fetcher
        self._active: _RunContext | None = None  # the run in progress, which a stage joins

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

    # Workers.

    def _fail(
        self,
        run: _RunContext,
        record: ItemRecord,
        stage: str,
        error: Exception,
        *,
        explanatory_notes: bool = False,
    ) -> None:
        """Logs a failure of a stage on an item, and records it in the state and the run."""
        note = f"{type(error).__name__}: {error}"
        if self._known.match(record.id, stage, note) is None:
            log.error("%s of %s failed: %s", stage, record.id.path, error, exc_info=error)
        self._record_failure(run, record, stage, note, explanatory_notes=explanatory_notes)

    def _record_failure(
        self,
        run: _RunContext,
        record: ItemRecord,
        stage: str,
        note: str,
        *,
        explanatory_notes: bool = False,
    ) -> None:
        """Records a failure in the state and the run.

        A failure of a notes stage raises the item's notes failure count and not its `failures`,
        and its note in the run's changes says that it is of the notes. A failure that the
        register of known failures lists is recorded in the state as any is, and is counted in the
        run as `ChangeKind.KNOWN`, which does not fail the run.
        """
        known = self._known.match(record.id, stage, note)
        if explanatory_notes:
            self._state.record_explanatory_notes_failure(record.id, note)
            note = f"notes: {note}"
        else:
            self._state.record_failure(record.id, note)
        if known is None:
            run.record(ItemChange(id=record.id, kind=ChangeKind.FAILED, note=note))
            return
        log.warning("%s of %s failed, as known: %s", stage, record.id.path, known.reason)
        run.record(ItemChange(id=record.id, kind=ChangeKind.KNOWN, note=note))

    def _drain(
        self,
        stage: str,
        run: _RunContext,
        claim: Callable[[int], list[ItemRecord]],
        work: Callable[[ItemRecord], bool | None],
        limit: int | None,
        *,
        explanatory_notes: bool = False,
    ) -> None:
        """Claims batches of items and works on each item in the pool until none are pending.

        `work` returns False for an item that failed and is to stay pending. An item that fails,
        by that return or by raising, keeps its claim until the pass ends, which stops the pass
        from claiming it again. `explanatory_notes` says that the stage is a notes stage, whose
        lease and failure count are the notes ones.
        """

        def guarded(record: ItemRecord) -> bool:
            try:
                return work(record) is not False
            except Exception as error:
                self._fail(run, record, stage, error, explanatory_notes=explanatory_notes)
                return False

        self._loop(
            stage,
            run,
            claim,
            lambda batch, pool: list(pool.map(guarded, batch)),
            limit,
            explanatory_notes=explanatory_notes,
        )

    def _loop(
        self,
        stage: str,
        run: _RunContext,
        claim: Callable[[int], list[ItemRecord]],
        handle: Callable[[list[ItemRecord], ThreadPoolExecutor], list[bool]],
        limit: int | None,
        *,
        explanatory_notes: bool = False,
    ) -> None:
        """Claims batches of items and hands each to `handle` until none are pending.

        `handle` returns a flag for each item of the batch, False for an item that is to stay
        pending. Such an item keeps its claim until the pass ends, which stops the pass from
        claiming it again, and `handle` records why it failed. The pass ends when nothing is
        left to claim or `limit` items have been claimed. `explanatory_notes` says that the claims
        are of a notes stage, so that they are released from the notes lease.
        """
        workers = self._settings.workers
        started = time.monotonic()
        done = 0
        held: list[LegislationId] = []
        try:
            with ThreadPoolExecutor(workers) as pool:
                while limit is None or done < limit:
                    size = max(_BATCH_PER_WORKER * workers, _MIN_BATCH)
                    batch = claim(size if limit is None else min(size, limit - done))
                    if not batch:
                        break
                    finished = []
                    for record, ok in zip(batch, handle(batch, pool), strict=True):
                        (finished if ok else held).append(record.id)
                        if ok and self._known.has(record.id, stage):
                            log.warning(
                                "%s of %s succeeded: remove it from the register of known failures",
                                stage,
                                record.id.path,
                            )
                            run.record_fixed(record.id)
                    self._state.release(finished, explanatory_notes=explanatory_notes)
                    done += len(batch)
                    log.info(
                        "%s: %d items (%.1f/s), %d failed",
                        stage,
                        done,
                        done / (time.monotonic() - started),
                        len(held),
                    )
        finally:
            self._state.release(held, explanatory_notes=explanatory_notes)


def _now() -> dt.datetime:
    """Returns the current time in UTC."""
    return dt.datetime.now(dt.UTC)
