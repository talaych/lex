"""Measures how far the state database is behind the legislation.gov.uk publication log.

The script walks the `legislation` and `associated-documents` logs from a date and compares each
English `published` event with what the state database holds for the item it names. It reports:

  republished   items whose latest event is later than their `fetched_at`
  missing       items the log names that the database has no row for
  unfetched     items the database holds but has never fetched (`fetched_at` is NULL)
  notes         items with an explanatory-notes event later than their `notes_fetched_at`
                (or whose notes have never been fetched)
  cursors       the stored publication-log cursors, with the scope each belongs to

Items already marked stale are waiting for the next fetch, so they are counted apart from those
the update path has not noticed. Scope rules are those of the scraper: EU types are left out
unless `--include-eu` is given, and types that are not legislation are always left out. Aliases
are resolved to the item they redirect to.

Usage:
    uv run --env-file .env python scripts/update_gap.py
    uv run --env-file .env python scripts/update_gap.py --since 2026-12-10 --include-eu
    uv run --env-file .env python scripts/update_gap.py --since 2026-12-14 --types ukpga,uksi --list

`--since` defaults to the stored publication-log cursor of the scope (the one for `--types` and
`--include-eu`) less `LEX_UPDATE_LOOKBACK_DAYS`, which is where the next update pass would start.
Without a cursor it is required. A date has no zone and is taken as UTC.

The database is only read (SELECTs through psycopg on `LEX_DATABASE_DSN`). The log is read through
the scraper's rate-limited fetcher: a day of the log is a few dozen pages, and a month or more is
slow. The log starts on 5 July 2023. `--list` prints every item, with its times, in place of the
counts and a few examples.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import logging
import sys

import psycopg

from scraper.config import Scope, Settings
from scraper.explanatory_notes.stages import EXPLANATORY_NOTES_CURSOR
from scraper.feeds.publication_log import (
    ContentType,
    Event,
    concerns_explanatory_notes,
    iter_publication_log,
)
from scraper.http import Fetcher

EXAMPLES = 8  # items shown for each finding without `--list`
CURSOR_PREFIXES = ("publication-log/", f"{EXPLANATORY_NOTES_CURSOR}/")


def parse_time(text: str) -> dt.datetime:
    """Parses a date or time, taking one with no zone as UTC."""
    when = dt.datetime.fromisoformat(text)
    return when if when.tzinfo else when.replace(tzinfo=dt.UTC)


def fmt(when: dt.datetime | None) -> str:
    """Formats a time to the second, in UTC."""
    return when.astimezone(dt.UTC).strftime("%Y-%m-%d %H:%M:%S") if when else "never"


def describe(scope: Scope) -> str:
    """Describes the fields of a scope that restrict it."""
    fields = {k: v for k, v in scope.model_dump().items() if v not in (None, False)}
    return ", ".join(
        f"{k}={sorted(v) if isinstance(v, frozenset) else v}" for k, v in fields.items()
    )


def report_cursors(conn: psycopg.Connection, scope: Scope) -> None:
    """Prints the stored log cursors, naming the scope of each where it is known."""
    known = {s.key: s for s in (Scope(), Scope(include_eu=True), scope)}
    for (stored,) in conn.execute("SELECT DISTINCT scope FROM run"):
        s = Scope.model_validate(stored)
        known.setdefault(s.key, s)
    rows = conn.execute(
        "SELECT name, value, updated_at FROM cursor WHERE name ~ '^(publication-log|notes-log)/'"
        " ORDER BY name"
    ).fetchall()
    print("== cursors (value = when the pass began; set = when it was stored)")
    for name, value, updated_at in rows:
        prefix, key = name.split("/", 1)
        found = known.get(key)
        label = (describe(found) or "default") if found else "unknown scope"
        print(f"{prefix:16} {key}  value {value[:19]}  set {fmt(updated_at)}  [{label}]")
    if not rows:
        print("(none)")


def main() -> int:
    """Runs the comparison and prints the report."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--since", type=parse_time, help="read the log from this date or time")
    parser.add_argument("--include-eu", action="store_true", help="include EU types")
    parser.add_argument("--types", help="comma-separated type codes, e.g. ukpga,uksi")
    parser.add_argument("--list", action="store_true", help="print every item")
    args = parser.parse_args()

    settings = Settings.from_env()
    types = frozenset(args.types.split(",")) if args.types else None
    scope = Scope(types=types, include_eu=args.include_eu)
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)

    with psycopg.connect(settings.database_dsn, connect_timeout=15) as conn:
        conn.read_only = True
        report_cursors(conn, scope)
        since = args.since
        if since is None:
            row = conn.execute(
                "SELECT value FROM cursor WHERE name = %s", (f"publication-log/{scope.key}",)
            ).fetchone()
            if row is None:
                parser.error(f"--since is required: no cursor for scope {scope.key}")
            since = parse_time(row[0]) - dt.timedelta(days=settings.update_lookback_days)
        held = {
            path: (fetched, notes_fetched, stale)
            for path, fetched, notes_fetched, stale in conn.execute(
                "SELECT path, fetched_at, notes_fetched_at, stale FROM item"
            )
        }
        aliases = dict(conn.execute("SELECT alias, canonical FROM alias"))

    published: dict[str, dt.datetime] = {}  # item -> latest legislation event
    noted: dict[str, dt.datetime] = {}  # item -> latest explanatory-notes event
    with Fetcher(settings) as fetcher:
        entries = list(
            iter_publication_log(
                fetcher,
                since,
                content_types=frozenset(
                    {ContentType.LEGISLATION, ContentType.ASSOCIATED_DOCUMENTS}
                ),
            )
        )
    for entry in entries:
        if (
            entry.event is not Event.PUBLISHED
            or entry.language not in (None, "en")
            or not scope.admits_type(entry.item.type)
        ):
            continue
        path = aliases.get(entry.item.path, entry.item.path)
        if entry.content_type is ContentType.LEGISLATION:
            target = published
        elif concerns_explanatory_notes(entry):
            target = noted
        else:
            continue
        target[path] = max(target.get(path, entry.timestamp), entry.timestamp)

    republished, missing, unfetched, notes = {}, {}, {}, {}
    for path, when in published.items():
        if path not in held:
            missing[path] = when
        elif held[path][0] is None:
            unfetched[path] = when
        elif when > held[path][0]:
            republished[path] = when
    notes_unheld = 0
    for path, when in noted.items():
        if path not in held:
            notes_unheld += 1
        elif held[path][1] is None or when > held[path][1]:
            notes[path] = when

    oldest = min((e.timestamp for e in entries), default=None)
    print(f"\n== log since {fmt(since)}: {len(entries)} entries, oldest read {fmt(oldest)}")
    print(f"scope: {describe(scope) or 'default'}  key {scope.key}")
    print(f"items with a published event: {len(published)}; with a notes event: {len(noted)}")

    findings = (
        ("republished after our fetch", republished, 0),
        ("in the log, not held at all", missing, None),
        ("held but never fetched (fetched_at NULL)", unfetched, 0),
        ("explanatory notes republished after our notes fetch", notes, 1),
    )
    for title, found, column in findings:
        suffix = ""
        if column is not None:
            suffix = f"; {sum(1 for p in found if held[p][2])} already marked stale"
        print(f"\n== {title}: {len(found)}{suffix}")
        if found:
            by_type = collections.Counter(p.split("/")[0] for p in found).most_common()
            print("by type:", ", ".join(f"{t} {n}" for t, n in by_type))
        shown = sorted(found, key=found.get)
        for path in shown if args.list else shown[:EXAMPLES]:
            line = f"  {path}  event {fmt(found[path])}"
            if path in held:
                line += f"  fetched {fmt(held[path][column])}  stale {held[path][2]}"
            print(line)
        if not args.list and len(found) > EXAMPLES:
            print(f"  ... {len(found) - EXAMPLES} more (--list)")
    if notes_unheld:
        print(f"\n({notes_unheld} items with a notes event are not held, and so are not counted)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
