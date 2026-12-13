"""`LegislationStages`, the scraper stages of an item's legislation text.

`fetch` downloads the items that are marked as needing it, `transcribe` decides how each PDF is
read and has a vision model transcribe those that need it, `parse` converts the raw source into the
`Legislation` model, and `index` writes the parsed items to the provisions collection. The work on
one item is in `scraper.legislation.fetch`, `transcribe` and `parse`; the methods here claim the
pending items, run that work in the pool, and record what it did in the state.

A stored file that a stage replaces is not deleted while the index may point at it: a reader
that follows a record of the index to the item's parsed model, and on to its raw files, finds them
until the index stage has written the item again (`LegislationStages._retire`).

Nothing here imports `scraper.explanatory_notes`.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from index.spec import item_token
from index.writer import Index, Plan
from scraper.config import Scope
from scraper.legislation.fetch import Outcome, fetch_item
from scraper.legislation.parse import PARSE_VERSION, parse_item
from scraper.legislation.transcribe import transcribe_item
from scraper.legislation.vision import VisionTranscriber
from scraper.report import ChangeKind, ItemChange, RunReport
from scraper.runner import Runner, _now, _RunContext
from scraper.source import load_model
from scraper.store.state import IndexedRecord, ItemRecord

log = logging.getLogger(__name__)


class LegislationStages(Runner):
    """The fetch, transcribe, parse and index stages of the items' legislation text.

    A scraper made with an `index` can run `index`, and one made with a `vision` model can
    transcribe the PDFs that a model is to read; `Scraper` sets both.
    """

    _index: Index | None
    _vision: VisionTranscriber | None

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

        An item is pending if its PDF, or the policy (`Settings.transcription_policy`), is not what
        the stage last decided on. A failed transcription leaves the item pending; the pages that
        were done are kept by the model's page cache, so the next attempt pays only for the rest.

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
                self._retire(record, [result.superseded])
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
        fingerprint, spec and `index.spec.BUILD_VERSION`. Each batch of pending items is read from
        the raw store and compared with what the collection holds, and then the texts that need
        embedding are embedded together across the batch, so that the embedding requests are full
        however small the items are. Each item that is written is recorded in the state; one that
        fails is recorded as failed and left pending.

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
                    token = item_token(record.fingerprint.digest) if record.fingerprint else None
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
                        for digest in self._state.release_retired(record.id):
                            self._raw.delete(digest)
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

    # Items.

    def _fetch_one(
        self, run: _RunContext, record: ItemRecord, *, refresh_pdf: bool
    ) -> ItemRecord | None:
        """Fetches one item and stores the result.

        A file that the new fetch replaces is retired once the state refers to the new one.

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
        self._retire(
            fetched,
            [
                before
                for before, after in (
                    (record.xml_hash, fetched.xml_hash),
                    (record.pdf_hash, fetched.pdf_hash),
                    (record.transcript_hash, fetched.transcript_hash),
                )
                if before != after
            ],
        )
        if fetched.xml_hash == record.xml_hash and fetched.pdf_hash == record.pdf_hash:
            run.record(ItemChange(id=fetched.id, kind=ChangeKind.UNCHANGED))
        return fetched

    def _parse_one(self, run: _RunContext, record: ItemRecord) -> None:
        """Parses one item and stores the result.

        The model file that the new parse replaces is retired once the state refers to the new
        one.
        """
        result = parse_item(self._raw, record)
        self._state.record_parse(result.record)
        self._retire(record, [result.superseded])
        run.record(result.change)

    def _retire(self, record: ItemRecord, digests: list[str | None]) -> None:
        """Deletes the files of an item that a stage replaced, or keeps them while it is indexed.

        An index target that holds the item points at its parsed model, and through it at the raw
        files, until the index stage writes the item again. So the files are kept in the store
        until every target holds the item as it now is (`LegislationState.release_retired`, after
        the index stage has written the item), and deleted at once if no target holds it.
        """
        for digest in self._state.retire(record.id, digests):
            self._raw.delete(digest)
