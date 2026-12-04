"""`Scraper`, which runs the stages."""

from __future__ import annotations

from scraper.config import Mode, Scope, Settings
from scraper.http import Fetcher
from scraper.report import RunReport
from scraper.store.raw import RawStore
from scraper.store.state import State


class Scraper:
    """Runs the discover, fetch, parse and index stages.

    Each stage method does the pending work of that stage for the items in scope and returns a
    report of what it did. Every method is safe to repeat and safe to interrupt: what it did so
    far is in the state, and the next call carries on from there.

    Args:
        settings: The settings.
        state: The state database.
        raw: The raw store.
        fetcher: The HTTP client.
    """

    def __init__(
        self,
        settings: Settings,
        state: State,
        raw: RawStore,
        fetcher: Fetcher,
    ) -> None:
        raise NotImplementedError

    def discover(self, scope: Scope, mode: Mode) -> RunReport:
        """Finds the items to process and marks those that need fetching.

        * `Mode.FULL` and `Mode.LISTING` walk the listing feeds of the types and years in scope,
          from the snapshot of types. The page reached in each feed is a cursor, so an
          interrupted walk resumes. Types in the snapshot that the registry does not know are
          reported and skipped.
        * `Mode.UPDATE` reads the publication log from its cursor less
          `Settings.update_lookback_days` (and `sort=modified` listings for the types in scope),
          with cache-busting, and marks the items it names.

        Args:
            scope: The items to cover.
            mode: How to decide which need fetching.

        Returns:
            The report, with the number of items marked.
        """
        raise NotImplementedError

    def fetch(
        self, scope: Scope, *, limit: int | None = None, refresh_pdf: bool = False
    ) -> RunReport:
        """Fetches the items that are marked as needing it.

        Args:
            scope: Only items in scope.
            limit: The most items to fetch, or None for all that are pending.
            refresh_pdf: Whether to download PDFs even if their markers are unchanged.

        Returns:
            The report. Items that failed stay marked and are tried again next time.
        """
        raise NotImplementedError

    def parse(self, scope: Scope, *, limit: int | None = None) -> RunReport:
        """Parses the items whose raw files, or whose parse version, are newer than their parse.

        Args:
            scope: Only items in scope.
            limit: The most items to parse, or None for all that are pending.

        Returns:
            The report, with each item's change recorded.
        """
        raise NotImplementedError

    def index(self, scope: Scope, *, limit: int | None = None) -> RunReport:
        """Brings the index up to date with what has been parsed.

        Each pending item's parsed model is read from the raw store, compared with the
        fingerprint that the target last indexed, and handed to the index package, which embeds
        what needs it. That package is not yet part of the scraper.

        Args:
            scope: Only items in scope.
            limit: The most items to index, or None for all that are pending.

        Returns:
            The report.
        """
        raise NotImplementedError

    def run(self, scope: Scope, mode: Mode, *, limit: int | None = None) -> RunReport:
        """Runs every stage, taking each item through fetch, parse and index in turn.

        Args:
            scope: The items to cover.
            mode: How discovery decides which need fetching.
            limit: The most items to fetch.

        Returns:
            The report of the whole run.
        """
        raise NotImplementedError
