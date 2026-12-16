"""Reports the state of the scraper: pending work, failures, cursors, runs and the index.

Sections (all are shown unless some are named):

    pending    items awaiting each stage in scope, counted with the conditions that the stages
               claim by, so the numbers are what a run of the stage would take (leased items
               included)
    failures   items whose last attempt of a stage failed, with the error; those that the register
               of known failures (`scraper/known_failures.toml`) lists are marked and counted apart
    cursors    the discovery cursors and when each was set; the listing cursors are summarised
    runs       the latest runs, with their scope, duration and counts
    qdrant     the collections and aliases of the Qdrant server, with status and point counts;
               shown only if `LEX_QDRANT_URL` is set

Usage:

    uv run --env-file .env python scripts/check_status.py
    uv run --env-file .env python scripts/check_status.py pending failures --types ukpga,uksi
    uv run --env-file .env python scripts/check_status.py failures --all-failures
    uv run --env-file .env python scripts/check_status.py runs --runs 20
    uv run --env-file .env python scripts/check_status.py cursors --all-cursors
    uv run --env-file .env python scripts/check_status.py pending --include-eu --years 2020-2024

The scope options (`--types`, `--years`, `--ids`, `--include-eu`) are those of the scraper's
commands and apply to the pending counts and failures. Without `--include-eu` the EU-derived types
are left out, as they are from a run.

Points to note:

* It only reads. It needs `LEX_DATABASE_DSN` and `LEX_RAW_STORE`, like the scraper (the raw store
  is not opened).
* The index count is for the collection that the index stage would write: the alias
  `LEX_INDEX_NAME` and the embedding spec that follows from the environment. With
  `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_API_KEY` set the spec has dense vectors, as in a run;
  without them, or with `--no-dense`, it is the sparse-only spec, whose collection may not exist,
  so that every item is pending.
* The state records the last failure of an item, not the stage it failed in, so a failure is
  matched against the register entries of every stage of its area (legislation or notes).
* Each pending count scans the item table (about 200,000 items, 1.4 GB, for the full corpus), and
  there are seven, so `pending` takes seconds on a quiet database and minutes on a busy one; the
  other sections are quick. It writes nothing, but it adds load to the database it reads.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
import warnings
from collections import Counter

from qdrant_client import QdrantClient

from index.embed import OpenAIEmbedder
from index.schema import AUXILIARY, PROVISIONS
from index.writer import Index
from model.identity import LegislationId
from scraper import known_failures
from scraper.config import Scope, Settings
from scraper.explanatory_notes.parse import EXPLANATORY_NOTES_PARSE_VERSION
from scraper.legislation.parse import PARSE_VERSION
from scraper.store.state import State

SECTIONS = ("pending", "failures", "cursors", "runs", "qdrant")

# The stages whose failures are recorded in each of the two failure columns of an item.
_LEGISLATION_STAGES = ("fetch", "transcribe", "parse", "index")
_NOTES_STAGES = ("fetch notes", "parse notes", "index notes")

# A family of cursors (those with the same prefix) of more than this is summarised.
_FAMILY_LIMIT = 5


def main(argv: list[str] | None = None) -> int:
    """Prints the sections that were asked for.

    Returns:
        The exit status: 0, or 2 for a usage error.
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "sections",
        nargs="*",
        metavar="SECTION",
        help=f"any of {', '.join(SECTIONS)} (default: all)",
    )
    parser.add_argument("--types", help="type codes, separated by commas, such as ukpga,uksi")
    parser.add_argument("--years", help="a year, or FIRST-LAST")
    parser.add_argument("--ids", help="items, separated by commas, such as ukpga/2018/12")
    parser.add_argument("--include-eu", action="store_true", help="include EU-derived types")
    parser.add_argument("--no-dense", action="store_true", help="count index work for sparse only")
    parser.add_argument("--runs", type=int, default=5, help="the latest runs to list (default 5)")
    parser.add_argument(
        "--all-failures",
        action="store_true",
        help="list every failing item, known ones too, not the first 20 that are not known",
    )
    parser.add_argument(
        "--all-cursors", action="store_true", help="list every cursor, not a summary of each family"
    )
    args = parser.parse_args(argv)
    if unknown := [s for s in args.sections if s not in SECTIONS]:
        parser.error(f"unknown section {unknown[0]!r}; choose from {', '.join(SECTIONS)}")
    try:
        scope = _scope(args)
        settings = Settings.from_env()
    except ValueError as error:
        print(f"status: {error}", file=sys.stderr)
        return 2

    sections = args.sections or SECTIONS
    with State(settings.database_dsn) as state:
        blocks = []
        if "pending" in sections:
            blocks.append(_pending(state, settings, scope, dense=not args.no_dense))
        if "failures" in sections:
            blocks.append(_failures(state, scope, args.all_failures))
        if "cursors" in sections:
            blocks.append(_cursors(state, args.all_cursors))
        if "runs" in sections:
            blocks.append(_runs(state, args.runs))
    if "qdrant" in sections and os.environ.get("LEX_QDRANT_URL"):
        blocks.append(_qdrant(settings))
    print("\n\n".join(blocks))
    return 0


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


def _index(settings: Settings, *, dense: bool, notes: bool) -> tuple[Index, str]:
    """Makes the index that the index stage writes to, without connecting to the server.

    Returns:
        The index, and a remark on its spec (empty if it is the one a run uses).
    """
    embedder, remark = None, ""
    if dense:
        try:
            embedder = OpenAIEmbedder.from_env()
        except KeyError as missing:
            remark = f" (sparse spec: {missing.args[0]} is not set)"
    index = Index.connect(
        settings.qdrant_url,
        settings.auxiliary_index_name if notes else settings.index_name,
        embedder=embedder,
        schema=AUXILIARY if notes else PROVISIONS,
    )
    return index, remark


def _pending(state: State, settings: Settings, scope: Scope, *, dense: bool) -> str:
    """Counts the items pending for each stage."""
    provisions, remark = _index(settings, dense=dense, notes=False)
    notes, _ = _index(settings, dense=dense, notes=True)
    rows = [
        ("fetch", state.count_fetch_pending(scope)),
        (
            f"transcribe (policy {settings.transcription_policy.value})",
            state.count_transcribe_pending(scope, settings.transcription_policy.value),
        ),
        (f"parse (version {PARSE_VERSION})", state.count_parse_pending(scope, PARSE_VERSION)),
        (
            f"index {provisions.collection}",
            state.count_index_pending(provisions.collection, provisions.spec.id, scope),
        ),
        ("fetch notes", state.count_explanatory_notes_fetch_pending(scope)),
        (
            f"parse notes (version {EXPLANATORY_NOTES_PARSE_VERSION})",
            state.count_explanatory_notes_parse_pending(scope, EXPLANATORY_NOTES_PARSE_VERSION),
        ),
        (
            f"index notes {notes.collection}",
            state.count_explanatory_notes_index_pending(
                notes.collection, notes.spec.id, EXPLANATORY_NOTES_PARSE_VERSION, scope
            ),
        ),
    ]
    width = max(len(name) for name, _ in rows)
    specs = remark.strip(" ()") or "current specs"
    lines = [f"== pending (of {state.count_items(scope)} items in scope; {specs})"]
    lines += [f"{name:<{width}}  {n:>8}" for name, n in rows]
    return "\n".join(lines)


def _failures(state: State, scope: Scope, everything: bool) -> str:
    """Lists the failing items, marking those in the register of known failures."""
    register = known_failures.load()
    # A failure is (item, area, count, error, the stage of its register entry, or None).
    found = []
    for record in state.list_failures(scope):
        for area, stages, count, error in (
            ("legislation", _LEGISLATION_STAGES, record.failures, record.last_error),
            ("notes", _NOTES_STAGES, record.notes_failures, record.notes_error),
        ):
            if count:
                known = next((s for s in stages if register.match(record.id, s, error or "")), None)
                found.append((record, area, count, error or "", known))
    new = [f for f in found if f[4] is None]
    lines = [f"== failures: {len(found)} ({len(found) - len(new)} known, {len(new)} not known)"]
    for area, n in sorted(Counter(f[1] for f in found).items()):
        lines.append(f"  {area}: {n}")
    shown = found if everything else new[:20]
    for record, area, count, error, known in shown:
        label = f"{record.id.path}{' [notes]' if area == 'notes' else ''}"
        mark = f" (known: {known})" if known else ""
        lines.append(f"{label} x{count}{mark}  {_oneline(error, 200 if everything else 120)}")
    if not everything and len(new) > len(shown):
        lines.append(f"... {len(new) - len(shown)} more not known (--all-failures lists them)")
    return "\n".join(lines)


def _oneline(text: str, width: int) -> str:
    """Joins the lines of a text and cuts it to a width."""
    text = " ".join(text.split())
    return text if len(text) <= width else text[: width - 1] + "…"


def _cursors(state: State, everything: bool) -> str:
    """Lists the cursors, summarising the families of many (`listing/*`, `publication-log/*`)."""
    families: dict[str, list[tuple[str, str, dt.datetime]]] = {}
    for cursor in state.list_cursors():
        families.setdefault(cursor[0].partition("/")[0], []).append(cursor)
    lines = ["== cursors"]
    for family, cursors in families.items():
        if everything or len(cursors) <= _FAMILY_LIMIT:
            lines += [f"{n}  {_oneline(v, 60)}  set {_time(u)}" for n, v, u in cursors]
        else:
            times = [u for _, _, u in cursors]
            span = f"{_time(min(times))} to {_time(max(times))}"
            lines.append(f"{family}/*  {len(cursors)} cursors, set {span}")
    return "\n".join(lines)


def _runs(state: State, limit: int) -> str:
    """Lists the latest runs."""
    lines = [f"== runs (latest {limit})"]
    for run in state.list_runs(limit):
        scope = Scope.model_validate(run["scope"])
        finished = run["finished_at"]
        took = f"{_duration(finished - run['started_at'])}" if finished else "not finished"
        counts = " ".join(f"{k}={v}" for k, v in sorted((run["counts"] or {}).items()))
        lines.append(
            f"#{run['id']} {run['mode'] or '-'} {_time(run['started_at'])} {took}"
            f"  scope {_describe(scope)}  {counts}"
        )
    return "\n".join(lines)


def _describe(scope: Scope) -> str:
    """Describes a scope in a few words."""
    parts = []
    if scope.ids is not None:
        parts.append(f"{len(scope.ids)} ids")
    if scope.types is not None:
        parts.append(",".join(sorted(scope.types)))
    if scope.first_year is not None or scope.last_year is not None:
        parts.append(f"{scope.first_year or ''}-{scope.last_year or ''}")
    if scope.include_eu:
        parts.append("+eu")
    return " ".join(parts) or "all"


def _time(moment: dt.datetime) -> str:
    """Formats a time to the minute, in UTC."""
    return moment.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%MZ")


def _duration(span: dt.timedelta) -> str:
    """Formats a duration as hours, minutes and seconds."""
    hours, rest = divmod(int(span.total_seconds()), 3600)
    return f"{hours}h{rest // 60:02d}m{rest % 60:02d}s"


def _qdrant(settings: Settings) -> str:
    """Lists the Qdrant server's aliases and collections, with their status."""
    # A server reached through a port-forward is plain HTTP, which the client warns about.
    warnings.filterwarnings("ignore", message="Api key is used with an insecure connection")
    client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key, timeout=30)
    lines = [f"== qdrant ({settings.qdrant_url.split('@')[-1]})"]
    try:
        aliases = {a.alias_name: a.collection_name for a in client.get_aliases().aliases}
        for alias, collection in sorted(aliases.items()):
            lines.append(f"alias {alias} -> {collection}")
        for entry in sorted(client.get_collections().collections, key=lambda c: c.name):
            info = client.get_collection(entry.name)
            lines.append(
                f"{entry.name}  status {info.status.value}  optimizer {info.optimizer_status}"
                f"  points {info.points_count}  indexed_vectors {info.indexed_vectors_count}"
                f"  segments {info.segments_count}"
            )
    except Exception as error:  # an unreachable server should not hide the other sections
        lines.append(f"cannot read the server: {type(error).__name__}: {_oneline(str(error), 120)}")
    finally:
        client.close()
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
