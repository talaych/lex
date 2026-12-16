"""The command line of the scraper.

    python -m scraper migrate                 create or update the state database
    python -m scraper snapshot                refresh the snapshot of the site's types
    python -m scraper discover|fetch|transcribe|parse|fetch-explanatory-notes|
        parse-explanatory-notes|index|index-explanatory-notes|run [options]
    python -m scraper publish [--explanatory-notes] [--no-dense] [--force]
        point the index alias at the collection

The stage commands and `run` take the scope (`--types`, `--years FIRST-LAST`, `--ids`,
`--include-eu`), `--limit` (not `discover`), and for `discover` and `run` the mode
(`--mode full|listing|update`). Settings come from the environment (`Settings.from_env`). Dense
vectors need `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY`. Each of these commands prints the
counts of its report.

Options of the stages:

* `fetch` takes `--refresh-pdf`.
* `transcribe` decides how each PDF is read (`LEX_TRANSCRIPTION_POLICY`, `only_unusable_text` or
  `all_scanned`) and has a vision model transcribe the ones that it reads. The model uses the
  endpoint and key of the embeddings, or `AZURE_OPENAI_PDF_ENDPOINT` and
  `AZURE_OPENAI_PDF_API_KEY` if it is on another resource. `--dry-run` counts the items and pages
  that would be sent. `--redo` transcribes again the PDFs whose transcript another model, effort
  or prompt made.
* `fetch-explanatory-notes` fetches the explanatory notes, memoranda and policy notes of the items.
  An item's notes are pending when its metadata lists notes that are not yet fetched, or when the
  publication log named them (`discover --mode update` reads the log). `--dry-run` counts the note
  documents that the pending items list. `--older-than DAYS` also takes the items whose notes were
  last fetched longer ago than that. This is a sweep that finds changes by the content hash.
* `parse-explanatory-notes` converts the fetched notes, resolving their links against the item's
  parsed model, and takes `--dry-run`. It covers every item that has a parsed model.
* `index` takes `--no-dense` (sparse vectors only) and `--dry-run` (count the records and tokens
  that would be embedded).
* `index-explanatory-notes` takes the same options for the explanatory notes collection
  (`LEX_AUXILIARY_INDEX_NAME`, by default `lex_auxiliary`). It indexes the notes that are parsed
  against the item's parsed model and the notes that the item prints after its own text, and an
  item that has no notes of either kind is left with no records.
* `run` fetches and parses the explanatory notes after the items. With `--index` it also runs the
  index stages, the provisions first and then the explanatory notes. It takes `--no-dense` too.

`publish` moves the alias that the API queries to the collection of the embedding spec, once
nothing is pending in it. With `--explanatory-notes` it does so for the explanatory notes
collection.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from collections.abc import Sequence
from contextlib import ExitStack
from pathlib import Path

from index.embed import OpenAIEmbedder
from index.schema import AUXILIARY, PROVISIONS
from index.writer import Index
from model.identity import LegislationId
from scraper.config import Mode, Scope, Settings
from scraper.explanatory_notes.parse import EXPLANATORY_NOTES_PARSE_VERSION
from scraper.feeds.snapshot import take_snapshot
from scraper.http import Fetcher
from scraper.legislation.vision import StorePageCache, VisionSettings, VisionTranscriber
from scraper.report import ChangeKind, RunReport
from scraper.scraper import Scraper
from scraper.store.state import State
from utils.blobs import open_raw_store

# The commands that take a scope.
_SCOPED_COMMANDS = (
    "discover",
    "fetch",
    "transcribe",
    "parse",
    "fetch-explanatory-notes",
    "parse-explanatory-notes",
    "index",
    "index-explanatory-notes",
    "run",
)


def main(argv: Sequence[str] | None = None) -> int:
    """Runs a command.

    Args:
        argv: The arguments, without the program name. Defaults to `sys.argv[1:]`.

    Returns:
        The exit status: 0 on success, 1 if any item failed (a failure that the register of
            known failures lists does not count), 2 for a usage error.
    """
    parser = _parser()
    try:
        args = parser.parse_args(argv)
        scope = _scope(args) if args.command in _SCOPED_COMMANDS else Scope()
        settings = Settings.from_env()
    except SystemExit as exit_:
        return int(exit_.code or 0)
    except ValueError as error:
        print(f"scraper: {error}", file=sys.stderr)
        return 2

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # The HTTP clients log every request at INFO, and the Azure SDK every header too.
    for name in ("httpx", "azure"):
        logging.getLogger(name).setLevel(logging.WARNING)

    if args.command == "migrate":
        _migrate(settings)
        return 0
    if args.command == "snapshot":
        _snapshot(settings)
        return 0
    if args.command == "publish":
        return _publish(settings, args)
    try:
        report = _execute(args, settings, scope)
    except ValueError as error:  # a bad scope
        print(f"scraper: {error}", file=sys.stderr)
        return 2
    print(f"run {report.run_id}: {report.summary()}")
    return 1 if report.counts.get(ChangeKind.FAILED) else 0


def _migrate(settings: Settings) -> None:
    """Creates the state database's schema, or brings it up to date."""
    with State(settings.database_dsn) as state:
        state.migrate()


def _open_index(settings: Settings, *, dense: bool, explanatory_notes: bool = False) -> Index:
    """Connects to the index: with dense vectors if `dense`, otherwise with sparse vectors only.

    Args:
        settings: The settings.
        dense: Whether the collection has dense vectors.
        explanatory_notes: Whether to connect to the explanatory notes collection and not the
            provisions one.
    """
    return Index.connect(
        settings.qdrant_url,
        settings.auxiliary_index_name if explanatory_notes else settings.index_name,
        api_key=settings.qdrant_api_key,
        embedder=OpenAIEmbedder.from_env() if dense else None,
        cache_dir=Path(settings.embedding_cache) if settings.embedding_cache else None,
        schema=AUXILIARY if explanatory_notes else PROVISIONS,
    )


def _open_vision(settings: Settings) -> VisionTranscriber | None:
    """Connects to the vision model, keeping finished pages in the raw store under `pages`.

    Returns:
        The transcriber, or None if the model's endpoint or key is not in the environment, in
        which case a PDF that needs the model fails in the transcribe stage and stays pending.
    """
    try:
        vision = VisionSettings.from_env()
    except ValueError as error:
        logging.getLogger(__name__).info("no vision model (%s)", error)
        return None
    return VisionTranscriber(
        vision, cache=StorePageCache(open_raw_store(settings.raw_store, "pages"))
    )


def _publish(settings: Settings, args: argparse.Namespace) -> int:
    """Points the alias at the collection of the current spec, if nothing is pending in it.

    Returns:
        0 if the alias was moved, 1 if items are pending and `--force` is not given.
    """
    index = _open_index(settings, dense=not args.no_dense, explanatory_notes=args.explanatory_notes)
    scope = Scope(include_eu=True)
    with State(settings.database_dsn) as state:
        if args.explanatory_notes:
            pending = state.count_explanatory_notes_index_pending(
                index.collection, index.spec.id, EXPLANATORY_NOTES_PARSE_VERSION, scope
            )
        else:
            pending = state.count_index_pending(index.collection, index.spec.id, scope)
    if pending and not args.force:
        print(
            f"scraper: {pending} items are not yet indexed in {index.collection}", file=sys.stderr
        )
        return 1
    index.publish()
    print(f"{index.name} now points to {index.collection}")
    return 0


def _snapshot(settings: Settings) -> None:
    """Takes a snapshot of the site's types and stores it, replacing the last."""
    with State(settings.database_dsn) as state, Fetcher(settings) as fetcher:
        state.save_snapshot(take_snapshot(fetcher))


def _execute(args: argparse.Namespace, settings: Settings, scope: Scope) -> RunReport:
    """Runs a stage command, or `run`, over a scope.

    Args:
        args: The parsed arguments of the command.
        settings: The settings.
        scope: The items to cover.

    Returns:
        The report of the run.
    """
    both = args.command == "run" and args.index
    index = (
        _open_index(settings, dense=not args.no_dense) if both or args.command == "index" else None
    )
    explanatory_notes_index = (
        _open_index(settings, dense=not args.no_dense, explanatory_notes=True)
        if both or args.command == "index-explanatory-notes"
        else None
    )
    with ExitStack() as stack:
        state = stack.enter_context(State(settings.database_dsn))
        fetcher = stack.enter_context(Fetcher(settings))
        vision = None
        if args.command in ("transcribe", "run"):
            if vision := _open_vision(settings):
                stack.enter_context(vision)
        scraper = Scraper(
            settings,
            state,
            open_raw_store(settings.raw_store),
            fetcher,
            index,
            vision,
            explanatory_notes_index,
        )
        match args.command:
            case "discover":
                return scraper.discover(scope, args.mode)
            case "fetch":
                return scraper.fetch(scope, limit=args.limit, refresh_pdf=args.refresh_pdf)
            case "transcribe":
                return scraper.transcribe(
                    scope, limit=args.limit, dry_run=args.dry_run, redo=args.redo
                )
            case "parse":
                return scraper.parse(scope, limit=args.limit)
            case "fetch-explanatory-notes":
                return scraper.fetch_explanatory_notes(
                    scope,
                    limit=args.limit,
                    dry_run=args.dry_run,
                    older_than=dt.timedelta(days=args.older_than) if args.older_than else None,
                )
            case "parse-explanatory-notes":
                return scraper.parse_explanatory_notes(
                    scope, limit=args.limit, dry_run=args.dry_run
                )
            case "index":
                return scraper.index(scope, limit=args.limit, dry_run=args.dry_run)
            case "index-explanatory-notes":
                return scraper.index_explanatory_notes(
                    scope, limit=args.limit, dry_run=args.dry_run
                )
            case "run":
                return scraper.run(scope, args.mode, limit=args.limit)
            case _:
                raise ValueError(f"not a stage command: {args.command}")


def _parser() -> argparse.ArgumentParser:
    """Builds the argument parser: a subcommand for each command, with the options it takes."""
    parser = argparse.ArgumentParser(prog="scraper", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or update the state database")
    commands.add_parser("snapshot", help="refresh the snapshot of the site's types")
    publish = commands.add_parser("publish", help="point the index alias at the collection")
    publish.add_argument(
        "--no-dense", action="store_true", help="the collection has no dense vectors"
    )
    publish.add_argument("--force", action="store_true", help="publish although items are pending")
    publish.add_argument(
        "--explanatory-notes",
        action="store_true",
        help="publish the explanatory notes collection, not the provisions",
    )
    for name in _SCOPED_COMMANDS:
        help_ = "run all the stages" if name == "run" else f"run the {name} stage"
        command = commands.add_parser(name, help=help_)
        command.add_argument("--types", help="type codes, separated by commas, such as ukpga,uksi")
        command.add_argument("--years", help="a year, or FIRST-LAST")
        command.add_argument("--ids", help="items, separated by commas, such as ukpga/2018/12")
        command.add_argument("--include-eu", action="store_true", help="include EU-derived types")
        if name != "discover":
            command.add_argument("--limit", type=int, help="the most items to process")
        if name in ("discover", "run"):
            command.add_argument(
                "--mode", type=Mode, choices=list(Mode), default=Mode.FULL, help="default: full"
            )
        if name == "fetch":
            command.add_argument("--refresh-pdf", action="store_true")
        if name in ("index", "index-explanatory-notes", "run"):
            command.add_argument("--no-dense", action="store_true", help="sparse vectors only")
        if name in (
            "transcribe",
            "fetch-explanatory-notes",
            "parse-explanatory-notes",
            "index",
            "index-explanatory-notes",
        ):
            command.add_argument("--dry-run", action="store_true", help="count, and write nothing")
        if name == "fetch-explanatory-notes":
            command.add_argument(
                "--older-than",
                type=float,
                metavar="DAYS",
                help="also fetch the explanatory notes last fetched more than DAYS days ago",
            )
        if name == "transcribe":
            command.add_argument(
                "--redo",
                action="store_true",
                help="transcribe again the PDFs that another model, effort or prompt transcribed",
            )
        if name == "run":
            command.add_argument("--index", action="store_true", help="include the index stage")
    return parser


def _scope(args: argparse.Namespace) -> Scope:
    """Builds the scope from the `--types`, `--years`, `--ids` and `--include-eu` options.

    Raises:
        ValueError: If `--years` or an id in `--ids` is not valid.
    """
    first_year = last_year = None
    if args.years:
        first, _, last = args.years.partition("-")
        first_year, last_year = int(first), int(last or first)
    return Scope(
        types=frozenset(args.types.split(",")) if args.types else None,
        first_year=first_year,
        last_year=last_year,
        ids=frozenset(LegislationId.parse(i) for i in args.ids.split(",")) if args.ids else None,
        include_eu=args.include_eu,
    )
