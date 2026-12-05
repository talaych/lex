"""`Scraper`, which runs the stages.

Discovery finds the items and marks those that need fetching in the state. The fetch, transcribe,
parse, explanatory notes fetch, explanatory notes parse, index and explanatory notes index stages
each claim the items whose work is pending in batches, and hand them to a pool of
`Settings.workers` threads. The stages of an item's legislation text are in
`scraper.legislation.stages`, those of its explanatory notes in `scraper.explanatory_notes.stages`,
and what they share (the run, the pool, the failure records) in `scraper.runner`. The three
explanatory notes stages work on an item's explanatory notes, with state and a lease of their own,
so an explanatory notes failure never demotes the item's other stages.

`Scraper` derives from both areas' stages and holds what spans them: discovery, which reads the
listing feeds and the publication log for the items and their notes, and `run`, which calls the
stages inside one run, so they share a context and the report covers all of them.
"""

from __future__ import annotations

import datetime as dt
import logging
from concurrent.futures import ThreadPoolExecutor

from index.writer import Index
from scraper.config import Mode, Scope, Settings
from scraper.explanatory_notes.stages import _EXPLANATORY_NOTES_CURSOR, ExplanatoryNoteStages
from scraper.feeds.listing import iter_listing
from scraper.feeds.publication_log import Event, iter_publication_log
from scraper.feeds.snapshot import Snapshot, take_snapshot
from scraper.http import Fetcher
from scraper.legislation.stages import LegislationStages
from scraper.legislation.vision import VisionTranscriber
from scraper.report import RunReport
from scraper.runner import _now, _RunContext
from scraper.store.state import State
from utils.blobs import RawStore

log = logging.getLogger(__name__)

_PUBLICATION_CURSOR = "publication-log"


class Scraper(LegislationStages, ExplanatoryNoteStages):
    """Runs the discover, fetch, transcribe, parse, explanatory notes and index stages.

    There are two index stages, one for each collection: `index` for the provisions and
    `index_explanatory_notes` for the explanatory notes.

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
        explanatory_notes_index: The explanatory notes collection, which
            `index_explanatory_notes` writes to, with the same conditions.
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
        explanatory_notes_index: Index | None = None,
    ) -> None:
        super().__init__(settings, state, raw, fetcher)
        self._index = index
        self._explanatory_notes_index = explanatory_notes_index
        self._vision = vision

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
          when it has finished. It also reads the log of associated documents the same way, from
          a cursor of its own, and for each event that concerns an item's notes (published or
          withdrawn) marks the item for a fetch and its notes for a notes fetch, whether or not
          the metadata's list of notes has changed.
          A listing walk sets that cursor, if there is none, to the time the walk began, so that
          the first update pass after a bulk load reads the log from before the load.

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

    def run(self, scope: Scope, mode: Mode, *, limit: int | None = None) -> RunReport:
        """Runs discovery, then takes each item through fetch, transcribe and parse in turn.

        Each worker fetches an item and parses it at once, so there is no wait between the stages,
        except for an item with a PDF, which waits for the transcribe stage. Then the PDFs are
        read or transcribed, and the items that are waiting for a parse are parsed. The explanatory
        notes follow, once the items they are joined to are parsed: they are fetched, and then
        parsed. If the scraper has an index, the items that are pending there are then indexed, and
        if it has an explanatory notes index, the items whose notes are pending there are then
        indexed. The explanatory notes index stage goes last, after the explanatory notes parse and
        the provisions index, because it reads each item's `ExplanatoryNote` models with its parsed
        model.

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
            self.fetch_explanatory_notes(scope)
            self.parse_explanatory_notes(scope)
            if self._index is not None:
                self.index(scope)
            if self._explanatory_notes_index is not None:
                self.index_explanatory_notes(scope)
        return run.report()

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
        # The logs are read, by a later update pass of the same scope, from before the walk began.
        started = _now().isoformat()
        for name in (_PUBLICATION_CURSOR, _EXPLANATORY_NOTES_CURSOR):
            self._state.set_cursor_if_absent(f"{name}/{scope.key}", started)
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
        """Marks the items that the publication log names as published since the last pass.

        The pass reads the log from its cursor less `Settings.update_lookback_days`. The cursor is
        kept for each scope (`Scope.key`), so it covers what that scope's own passes have read. A
        listing walk of a scope that has no cursor sets it to the time the walk began, so that the
        first update pass of that scope after a bulk load reads the log from before the load. Only
        an update pass of a scope that has never been walked or updated has no cursor, and then
        reads from the lookback before its own start. A walk of another scope does not set it.
        """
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
        self._state.set_cursor(cursor, started.isoformat())
        with_explanatory_notes = self._discover_explanatory_note_updates(scope, started)
        run.marked = len(named | with_explanatory_notes)
        run.notes_marked = len(with_explanatory_notes)
