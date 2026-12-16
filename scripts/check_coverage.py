r"""Coverage of the state database against legislation.gov.uk, and optionally against public Lex.

Counts (always): for each type in scope, the number of items the site lists per year, read from
the year facets of the type's listing feed, against the items the state database holds, has
parsed (`model_hash` set) and has indexed (a row in `indexed`, for any target). A grouped feed
(`/uksi` also lists `wsi` and `nisi`) is corrected with one `/{type}/{year}/data.feed` request per
year, reading the facet whose href names the type. Years are listing years, as in discovery.

Paths (`--paths`): walks the listing of every (type, year) cell, with the scraper's own
`iter_listing`, and compares the paths with the item table. A site item matches a held item by
path, or else by (type, listing year, number) where that pair is unique on both sides. Reports the
site items not held, the held items the site does not list, and the held items by parsed source
(`clml`, `pdf_text`, `pdf_vision`, `unparsed`).

Public Lex (`--public-lex`, needs `--paths` and `--cache`): downloads the public export's
`legislation.parquet` (named by the public manifest) and matches its ids to the site list the same
way, then reports the site items public Lex lacks, its ids that match no site item, and how it
compares with what we hold. An id that is not a site path (another spelling of a regnal path, or
the free text of a scanned item) is picked apart and matched by its regnal key, or by type, year
and number where those name one site item (see `match_ids`). Some scanned pre-1963 items still
match nothing, so read their rows as a lower bound of what public Lex holds. Needs `duckdb`,
which is not a dependency of this project: run with `uv run --with duckdb`.

Other id lists (`--ids NAME=FILE`, needs `--paths`, repeatable): a CSV with the header
`id,type,year,number` (another copy of Lex, say) is matched and reported the same way as public Lex.

Items (`--items FILE`, needs `--paths`): writes one CSV row per site item: its path, type, the
type's category and its listing year, its kind (the parsed source of the held item: `clml`, `pdf_text`, `pdf_vision` or
`unparsed`; empty if not held), whether it is held, parsed and indexed, and a 0/1 column for public
Lex (`public_lex`) and each `--ids` list saying whether it has the item.

Usage:
    uv run --env-file .env python scripts/check_coverage.py --types ukpga asp
    uv run --env-file .env python scripts/check_coverage.py --types ukpga --paths \
        --cache /tmp/lex-cov --out /tmp/lex-cov/diff.tsv
    uv run --env-file .env --with duckdb python scripts/check_coverage.py --paths \
        --public-lex --cache /tmp/lex-cov
    uv run --env-file .env --with duckdb python scripts/check_coverage.py --paths --include-eu \
        --public-lex --cache /tmp/lex-cov --ids prod=/tmp/prod_ids.csv --items /tmp/items.csv

Settings come from the `LEX_*` environment variables (`LEX_DATABASE_DSN` is needed; the request
rate and the worker count are those of the scraper). The state database is only read.

Notes:
    * Network: legislation.gov.uk through the scraper's rate-limited fetcher. The counts take
      about a hundred requests. `--paths` fetches every listing page of the scope, which for the
      whole site is about 1,500 requests of up to 1,000 entries and takes about two hours, so
      give it `--cache`: each (type, year) cell is stored there as one file, and a rerun reads
      the cells it finds (`--refresh` fetches them all again). A cache is a snapshot of the site
      on the day it was made; delete it to start afresh.
    * EU types (`eur`, `eudn`, `eudr`) are left out unless `--include-eu` is given.
    * The site lists an item under two years where it spans them (`ukla` has one), so its year
      facets count it twice. With no `--first-year` or `--last-year`, a type's site count is its
      total from `/all`, which counts it once, and the type differs only if that total does; the
      years that differ are still listed. With years given, the year facets are summed, and such
      an item shows as one missing in its later year.
    * Exit status: 1 if the site and the state differ (the counts, and with
      `--paths` any unmatched path), else 0. The parsed and indexed counts, and public Lex, are
      reported only. An item counts as indexed if it has a row for any target, not necessarily the
      current one.
    * The state is read with plain SELECTs on a read-only connection.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

import httpx
import psycopg
from psycopg.rows import dict_row

from model.clml.xml import LEGISLATION
from model.registry import REGISTRY
from scraper.config import Scope, Settings
from scraper.feeds.atom import fetch_feed, parse_feed
from scraper.feeds.listing import iter_listing
from scraper.http import Fetcher, FetchError

OPENSEARCH = "{http://a9.com/-/spec/opensearch/1.1/}"
PAGE_SIZES = (1000, 500, 100)  # tried in turn when the site fails on a large page
SOURCES = ("clml", "pdf_text", "pdf_vision", "unparsed")
PUBLIC_MANIFEST = "https://lexdownloads.blob.core.windows.net/downloads/latest/manifest.json"
Year = int | None  # None: the item has no year (the EU treaties)


# ---------------------------------------------------------------- the site's counts


def plain_facets(feed: Any) -> dict[str, int]:
    """The type facets of a feed as {type code: count}, without the `Type|filter` variants."""
    return {
        urlsplit(f.get("href", "")).path.strip("/").split("/")[0]: int(f.get("value", 0))
        for f in feed.iter(LEGISLATION + "facetType")
        if "|" not in f.get("type", "")
    }


def type_counts(f: Fetcher, code: str, scope: Scope) -> dict[Year, int]:
    """The site's item count of a type by year, for the years in scope.

    A type with no year facets (the EU treaties) is counted under the year None.
    """
    feed = parse_feed(fetch_feed(f, f"/{code}/data.feed?results-count=1"))
    years = {
        int(y.get("year")): int(y.get("total", 0))
        for y in feed.iter(LEGISLATION + "facetYear")
        if y.get("year", "").isdigit()
    }
    if not years:
        total = int(feed.findtext(OPENSEARCH + "totalResults") or 0)
        return {None: total} if scope.admits_year(None) and total else {}
    years = {y: n for y, n in years.items() if scope.admits_year(y)}
    if len(plain_facets(feed)) > 1:  # a grouped feed: take the type's own facet of each year
        for year in years:
            year_feed = parse_feed(fetch_feed(f, f"/{code}/{year}/data.feed?results-count=1"))
            years[year] = plain_facets(year_feed).get(code, 0)
    return {y: n for y, n in years.items() if n}


def site_counts(
    f: Fetcher, scope: Scope, pool: ThreadPoolExecutor
) -> tuple[dict[str, dict[Year, int]], dict[str, int]]:
    """The site's counts by type and year for the types in scope, and each type's total.

    The totals are the type facets of `/all`, which count an item listed under two years once.
    """
    totals = plain_facets(parse_feed(fetch_feed(f, "/all/data.feed?results-count=1")))
    codes = sorted(c for c in totals if scope.admits_type(c))
    by_year = dict(zip(codes, pool.map(lambda c: type_counts(f, c, scope), codes), strict=True))
    return by_year, {c: totals[c] for c in codes}


# ---------------------------------------------------------------- the state


def connect(settings: Settings) -> psycopg.Connection:
    """A read-only connection to the state database."""
    conn = psycopg.connect(settings.database_dsn, row_factory=dict_row)
    conn.read_only = True
    return conn


def held_items(
    conn: psycopg.Connection, scope: Scope
) -> dict[str, tuple[str, Year, str, bool, bool]]:
    """The state's items in scope as {path: (type, listing year, parsed source, parsed, indexed)}.

    The parsed source is `unparsed` where there is none. An item is parsed if it has a
    `model_hash` and indexed if it has a row in `indexed` for any target.
    """
    rows = conn.execute(
        "SELECT i.path, i.type, i.listing_year AS year, i.parsed_source,"
        " i.model_hash IS NOT NULL AS parsed,"
        " EXISTS (SELECT 1 FROM indexed x WHERE x.path = i.path) AS indexed"
        " FROM item i"
    )
    return {
        r["path"]: (
            r["type"],
            r["year"],
            r["parsed_source"] or "unparsed",
            r["parsed"],
            r["indexed"],
        )
        for r in rows
        if scope.admits_type(r["type"]) and scope.admits_year(r["year"])
    }


def held_counts(
    held: dict[str, tuple[str, Year, str, bool, bool]],
) -> dict[str, dict[Year, list[int]]]:
    """The [held, parsed, indexed] item counts of `held_items` by type and listing year."""
    out: dict[str, dict[Year, list[int]]] = defaultdict(dict)
    for type_, year, _, parsed, indexed in held.values():
        n = out[type_].setdefault(year, [0, 0, 0])
        n[0] += 1
        n[1] += parsed
        n[2] += indexed
    return out


# ---------------------------------------------------------------- the site's items


def crawl_cell(f: Fetcher, code: str, year: Year, size: int) -> list[tuple[str, str]] | None:
    """The (path, title) entries of one listing cell, of the type's own items only.

    A grouped feed also lists other types, which are dropped. A cell that the site fails on is
    read again with smaller pages; None if every page size failed.
    """
    for results_count in [s for s in PAGE_SIZES if s <= size] or PAGE_SIZES[-1:]:
        try:
            return [
                (e.id.path, e.title)
                for page in iter_listing(f, code, year, results_count=results_count)
                for e in page.entries
                if e.id.type == code
            ]
        except (FetchError, ValueError) as error:
            logging.warning("%s/%s at %d per page: %s", code, year, results_count, error)
    return None


def cell_file(cache: Path, code: str, year: Year) -> Path:
    """The cache file of a listing cell."""
    return cache / "listing" / f"{code}_{'all' if year is None else year}.json"


def site_items(
    f: Fetcher,
    settings: Settings,
    counts: dict[str, dict[Year, int]],
    cache: Path | None,
    refresh: bool,
    pool: ThreadPoolExecutor,
) -> tuple[dict[str, tuple[str, Year, str]], list[str], list[str]]:
    """The site's items in the cells of `counts` as {path: (type, year, title)}.

    Returns:
        The items, the cells whose listing has a different count from the facet (as text), and
        the cells that could not be read.
    """
    cells = [(code, year) for code, years in counts.items() for year in years]
    done = 0

    def read(cell: tuple[str, Year]) -> list[tuple[str, str]] | None:
        nonlocal done
        code, year = cell
        file = cell_file(cache, code, year) if cache else None
        entries = None
        if file and file.exists() and not refresh:
            entries = [tuple(e) for e in json.loads(file.read_text())]
        else:
            entries = crawl_cell(f, code, year, settings.results_count)
            if file and entries is not None:
                file.parent.mkdir(parents=True, exist_ok=True)
                tmp = file.with_suffix(".part")
                tmp.write_text(json.dumps(entries))
                tmp.rename(file)
        done += 1
        if done % 25 == 0 or done == len(cells):
            print(f"  listed {done}/{len(cells)} cells", file=sys.stderr, flush=True)
        return entries

    items: dict[str, tuple[str, Year, str]] = {}
    differing, failed = [], []
    for (code, year), entries in zip(cells, pool.map(read, cells), strict=True):
        if entries is None:
            failed.append(f"{code}/{year}")
            continue
        distinct = dict.fromkeys(p for p, _ in entries)
        if len(distinct) != counts[code][year]:
            differing.append(f"{code}/{year}: listed {len(distinct)}, facet {counts[code][year]}")
        for path, title in entries:
            # Cells are in ascending year order, so a double listing keeps the lower year.
            items.setdefault(path, (code, year, title))
    return items, differing, failed


# ---------------------------------------------------------------- matching


def number_of(path: str) -> str:
    """The last segment of a path: the number or chapter."""
    return path.rsplit("/", 1)[-1]


def pair_unique(
    site: dict[str, tuple[Any, ...]], other: dict[str, tuple[Any, ...]]
) -> dict[str, str]:
    """Pairs of {site path: other path} that share (type, year, number) and are alone in it.

    Both arguments map a path to a tuple that starts with the type and year.
    """

    def by_key(items: dict[str, tuple[Any, ...]]) -> dict[tuple, list[str]]:
        keys: dict[tuple, list[str]] = defaultdict(list)
        for path, v in items.items():
            keys[(v[0], v[1], number_of(path))].append(path)
        return keys

    left_other = by_key(other)
    return {
        paths[0]: left_other[key][0]
        for key, paths in by_key(site).items()
        if len(paths) == 1 and len(left_other.get(key, ())) == 1
    }


def match_held(
    site: dict[str, tuple[str, Year, str]], held: dict[str, tuple[Any, ...]]
) -> tuple[set[str], dict[str, str]]:
    """Matches the site's items to the held ones.

    Returns:
        The site paths held under the same path, and {site path: held path} for those matched by
        (type, year, number) among the items left over.
    """
    exact = site.keys() & held.keys()
    fallback = pair_unique(
        {p: v for p, v in site.items() if p not in exact},
        {p: v for p, v in held.items() if p not in exact},
    )
    return exact, fallback


# ---------------------------------------------------------------- public Lex


def public_ids(cache: Path, manifest_url: str) -> list[SourceId]:
    """The distinct ids of the public export's legislation table, as `SourceId`s.

    Downloads `legislation.parquet` named by the manifest into the cache if it is not there with
    the manifest's size. The candidate years are the year of `enactment_date` and the `year`
    column (unless it is the placeholder 1900), in that order.
    """
    try:
        import duckdb
    except ImportError:
        sys.exit("--public-lex needs duckdb: run with `uv run --with duckdb ...`")
    with httpx.Client(follow_redirects=True, timeout=120) as client:
        manifest = client.get(manifest_url).raise_for_status().json()
        entry = manifest["collections"]["legislation"]["files"][0]
        if urlsplit(entry["url"]).scheme != "https":
            sys.exit(f"unexpected download URL in the public manifest: {entry['url']!r}")
        dest = cache / "public-lex" / manifest["export_date"] / "legislation.parquet"
        if not dest.exists() or dest.stat().st_size != entry["bytes"]:
            dest.parent.mkdir(parents=True, exist_ok=True)
            part = dest.with_suffix(".part")
            print(f"downloading {entry['bytes']:,} bytes -> {dest}", file=sys.stderr)
            with client.stream("GET", entry["url"]) as r, part.open("wb") as fh:
                r.raise_for_status()
                fh.writelines(r.iter_bytes(1 << 20))
            if part.stat().st_size != entry["bytes"]:
                sys.exit("public export download is the wrong size")
            part.rename(dest)
    print(f"public Lex export of {manifest['export_date']}", file=sys.stderr)
    con = duckdb.connect()
    rows = con.execute(
        "SELECT id, min(type), min(nullif(year, 1900)),"
        " min(try_cast(left(CAST(enactment_date AS VARCHAR), 4) AS INTEGER)), min(number)::varchar"
        " FROM read_parquet(?) GROUP BY id",
        [str(dest)],
    ).fetchall()
    return [
        SourceId(id_, type_, tuple(dict.fromkeys(y for y in (enacted, year) if y)), number or "")
        for id_, type_, year, enacted, number in rows
    ]


def read_ids(file: Path) -> list[SourceId]:
    """The distinct ids of an id list CSV (`id,type,year,number`), as `SourceId`s."""
    with file.open(newline="") as fh:
        rows = {
            r["id"]: SourceId(
                r["id"], r["type"], (int(r["year"]),) if r["year"].isdigit() else (), r["number"]
            )
            for r in csv.DictReader(fh)
        }
    return list(rows.values())


# ---------------------------------------------------------------- matching ids to the site

# Old items are listed by reign, session and chapter (`ukpga/Vict/63-64/12`), and other copies of
# Lex spell those ids in many ways (`63-64Vict/12`, `Victoria`, `Sess2`, `c.xii`), or hold the
# free text of a scanned item ("18 & 19 Vict. c. 133", "S.I. 1946 No. 593"). These patterns pick
# them apart.
ID_PREFIX = "legislation.gov.uk/id/"
REIGN = re.compile(r"(hen|edw|ric|ja|chas?|will|mar|anne?|geo|eliz|vict(?:oria)?)[-_.\s]?(\d*)")
REIGN_SPELLING = {"chas": "cha", "victoria": "vict", "anne": "ann"}
NUMBER_YEAR = re.compile(r"(?<!\d)(1[2-9]\d\d|20[0-3]\d)\s*(?:/|\s+no\.?\s*|/no\.?)\s*(\d+)(?!\d)")
YEAR_LAST = re.compile(r"^[a-z.]+/(\d+)/(1[2-9]\d\d|20[0-3]\d)$")
CHAPTER = re.compile(r"(?:^|\s)c(?:ap)?\.?\s*(\d+|[ivxlcdm]+)\.?\s*$")
BRACKETED = re.compile(r"[(\[]([^)\]]*)")
PATH_IN = re.compile(r"(?:^|[\s'\":])([a-z]+/[^\s'\"\])]+)")
SESSION_REIGN = re.compile(r"(\d+)(?:-\d+)*[-_]?([A-Za-z]+[-_]?\d*)")
BARE = re.compile(
    r"^(?:(?:c|cap|chap|ch|no)[.\-]?(?=\d))?(\d+)$|^(?:(?:c|cap|chap|ch|no)[.\-])?([ivxlcdm]+)$"
)
ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}


class SourceId(NamedTuple):
    """An id of another copy of Lex, with its type column, candidate years and number column."""

    id: str
    type: str
    years: tuple[int, ...]
    number: str


class ParsedId(NamedTuple):
    """What an id says of itself: a type segment the site knows, a regnal key, a year, a number."""

    seg: str | None = None
    regnal: tuple | None = None  # (reign key, first session year, chapter)
    year: int | None = None
    num: int | None = None


def numeral(text: str) -> int:
    """The value of an arabic or roman chapter number."""
    if text.isdigit():
        return int(text)
    values = [ROMAN[c] for c in text]
    return sum(-v if i + 1 < len(values) and v < values[i + 1] else v for i, v in enumerate(values))


def bare(text: str) -> int | None:
    """The chapter or number in `text` ('c.12', 'Ch.xxv', '7'), or None."""
    m = BARE.match(text.lower())
    return numeral(m.group(1) or m.group(2)) if m else None


def reign_key(reign: str) -> tuple:
    """A regnal key that does not depend on spelling: 'Edw7and1Geo5' and 'Edw7andGeo5' agree."""
    return tuple((REIGN_SPELLING.get(n, n), d) for n, d in REIGN.findall(reign.lower()))


def parse_id(raw: str, types: set[str]) -> ParsedId:
    """Picks apart an id, or a site path, of any of the spellings above."""
    s = raw.split(ID_PREFIX, 1)[-1].strip()
    for inner in BRACKETED.findall(s.lower()):  # an id quoted in brackets: "(ukpga/1861/131)"
        if (m := PATH_IN.search(inner)) and m.group(1).split("/")[0] in types:
            s = m.group(1)
            break
    s = re.sub(r"\s*\([^)]*\)", "", s).strip()
    parts = s.split("/")
    seg = parts[0] if parts[0] in types else None
    if seg and len(parts) >= 3 and re.match(r"[A-Za-z]", parts[1]):  # type/Reign/session/chapter
        session = re.match(r"\d+", parts[2])
        chapter = bare(parts[3]) if len(parts) > 3 else None
        if not (session and chapter):
            return ParsedId(seg)
        year = int(parts[4]) if len(parts) > 4 and re.fullmatch(r"\d{4}", parts[4]) else None
        return ParsedId(seg, (reign_key(parts[1]), int(session.group()), chapter), year, chapter)
    if seg and len(parts) >= 3 and (m := SESSION_REIGN.fullmatch(parts[1])):
        nums = [bare(p) for p in parts[2:] if p]  # type/sessionReign/chapter[/year]
        if not nums or None in nums:
            return ParsedId(seg)
        years = [n for n in nums if 1200 <= n <= 2030]
        chapters = [n for n in nums if not 1200 <= n <= 2030]
        if len(chapters) != 1:
            return ParsedId(seg)
        regnal = (reign_key(m.group(2)), int(m.group(1)), chapters[0])
        return ParsedId(seg, regnal, (years or [None])[0], chapters[0])
    low = s.lower()
    if len(parts) == 3 and re.fullmatch(r"\d{4}", parts[1]) and (n := bare(parts[2])):
        return ParsedId(seg, None, int(parts[1]), n)  # type/year/number, maybe with 'c.' or 'no.'
    if m := NUMBER_YEAR.search(low):
        return ParsedId(seg, None, int(m.group(1)), int(m.group(2)))
    if m := YEAR_LAST.match(low):
        return ParsedId(seg, None, int(m.group(2)), int(m.group(1)))
    if m := CHAPTER.search(low):
        return ParsedId(seg, None, None, numeral(m.group(1)))
    return ParsedId(seg)


def match_ids(
    site: dict[str, tuple[str, Year, str]], ids: list[SourceId]
) -> tuple[dict[str, str], Counter[str], list[tuple[str, str]]]:
    """Matches the ids of another copy of Lex (public Lex, say) to site paths.

    Three passes, the first that finds one site item wins:
      exact       the id, without its host and `/id/`, is a site path
      normalised  the id's type segment is its type column, and its regnal key (reign,
                  session, chapter) is that of one site path, or its segment, year and number
                  make a site path
      fallback    among the site items not matched in the first two passes, one has the type
                  (the type column, or the id's segment), year (from the id, or a candidate year
                  of the list) and number (from the id, or the number column), the candidates
                  tried in that order; if none finds one, an item already matched that alone
                  fits a candidate is taken, as a duplicate
    A further id for an item already matched is a duplicate (scanned items can have several).

    Returns:
        {site path: id}, the number of duplicate ids by type column, and the (id, type) pairs
        that match no site item.
    """
    types = {v[0] for v in site.values()}
    by_regnal: dict[tuple, list[str]] = defaultdict(list)
    by_key: dict[tuple, list[str]] = defaultdict(list)
    for path, (code, year, _) in site.items():
        if (parsed := parse_id(path, types)).regnal:
            by_regnal[(code, *parsed.regnal)].append(path)
        by_key[(code, year, number_of(path))].append(path)
    regnal = {k: v[0] for k, v in by_regnal.items() if len(v) == 1}

    matched: dict[str, str] = {}
    duplicates: Counter[str] = Counter()

    def take(path: str, source: SourceId) -> None:
        if path in matched:
            duplicates[source.type] += 1
        else:
            matched[path] = source.id

    left: list[tuple[SourceId, ParsedId]] = []
    for source in ids:
        raw = source.id.split(ID_PREFIX, 1)[-1].strip().strip("/")
        p = parse_id(source.id, types)
        agree = p.seg == source.type  # public Lex has private Acts with a `ukpga` segment
        if raw in site:
            take(raw, source)
        elif agree and p.regnal and (p.seg, *p.regnal) in regnal:
            take(regnal[(p.seg, *p.regnal)], source)
        elif agree and p.year and f"{p.seg}/{p.year}/{p.num}" in site:
            take(f"{p.seg}/{p.year}/{p.num}", source)
        else:
            left.append((source, p))

    free = site.keys() - matched.keys()  # fixed for the fallback pass
    extras = []
    for source, p in left:
        number = bare(source.number) if source.number else None
        keys = [
            (code, year, str(num))
            for code in dict.fromkeys((source.type, p.seg))
            for year in dict.fromkeys(y for y in (p.year, *source.years) if y)
            for num in dict.fromkeys(n for n in (p.num, number) if n is not None)
        ]
        candidates = [by_key.get(key, []) for key in keys]
        found = next((h for c in candidates if len(h := [x for x in c if x in free]) == 1), None)
        if found is None:  # an item already matched, if one alone fits and no free one does
            found = next(
                (c for c in candidates if len(c) == 1 and not any(x in free for x in c)), None
            )
        if found:
            take(found[0], source)
        else:
            extras.append((source.id, source.type))
    return matched, duplicates, sorted(extras)


# ---------------------------------------------------------------- reports


def table(head: list[str], rows: list[list[Any]]) -> str:
    """A fixed-width table: the first column left-aligned, the others right-aligned."""
    cells = [head] + [[f"{c:,}" if isinstance(c, int) else str(c) for c in r] for r in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(head))]
    return "\n".join(
        "  ".join(c.ljust(w) if i == 0 else c.rjust(w) for i, (c, w) in enumerate(zip(r, widths)))
        for r in cells
    )


def report_counts(
    site: dict[str, dict[Year, int]],
    totals: dict[str, int] | None,
    held: dict[str, dict[Year, list[int]]],
    all_years: bool,
) -> bool:
    """Prints the counts table and the differing years; returns whether there is any difference.

    With `totals` (the scope has no years), a type's site count is its total, so an item listed
    under two years is counted once, and a type differs only if its total does. Without, the site
    count is the sum of the years and a type differs if any year does.
    """
    rows, cells, differs = [], [], False
    for code in sorted(set(site) | set(held)):
        s, h = site.get(code, {}), held.get(code, {})
        years = sorted(set(s) | set(h), key=lambda y: (y is None, y))
        missing = extra = 0
        lines = []
        for y in years:
            sn, hn = s.get(y, 0), (h.get(y) or [0])[0]
            missing += max(sn - hn, 0)
            extra += max(hn - sn, 0)
            if sn != hn or all_years:
                lines.append(f"{y or '-'}: {sn:,} / {hn:,}")
        sums = [sum(v[i] for v in h.values()) for i in range(3)]
        site_n = sum(s.values())
        if totals is not None and code in totals:
            site_n = totals[code]
            missing, extra = max(site_n - sums[0], 0), max(sums[0] - site_n, 0)
        rows.append([code, site_n, *sums, missing, extra])
        differs |= bool(missing or extra)
        if lines:
            shown = lines if all_years or len(lines) <= 12 else [*lines[:12], f"... {len(lines)}"]
            cells.append(f"  {code}: " + ", ".join(shown))
    total = ["total", *(sum(r[i] for r in rows) for i in range(1, 7))]
    print(table(["type", "site", "held", "parsed", "indexed", "missing", "extra"], [*rows, total]))
    if cells:
        print("\nyears where the site and the state differ (site / held):")
        print("\n".join(cells))
    return differs


def sample(items: Iterable[str], k: int) -> str:
    """Up to k items spread evenly over the sorted items, joined."""
    items = sorted(items)
    picked = items if len(items) <= k else [items[i * len(items) // k] for i in range(k)]
    return ", ".join(picked)


def report_paths(
    site: dict[str, tuple[str, Year, str]],
    held: dict[str, tuple[Any, ...]],
    exact: set[str],
    fallback: dict[str, str],
    k: int,
) -> tuple[bool, list[list[str]]]:
    """Prints the path comparison; returns whether it differs and the rows of every difference."""
    matched_held = exact | set(fallback.values())
    not_held = {p: v for p, v in site.items() if p not in exact and p not in fallback}
    not_listed = {p: v for p, v in held.items() if p not in matched_held}
    out: list[list[str]] = []
    out += [
        ["not_held", p, "", v[0], str(v[1] or ""), "", v[2]] for p, v in sorted(not_held.items())
    ]
    out += [
        ["not_listed", p, "", v[0], str(v[1] or ""), v[2], ""]
        for p, v in sorted(not_listed.items())
    ]
    out += [
        ["fallback", p, q, site[p][0], str(site[p][1] or ""), held[q][2], site[p][2]]
        for p, q in sorted(fallback.items())
    ]
    rows = []
    for code in sorted({v[0] for v in site.values()} | {v[0] for v in held.values()}):
        n_site = sum(1 for v in site.values() if v[0] == code)
        by_source = Counter(
            held[q][2]
            for p, q in [(p, p) for p in exact] + list(fallback.items())
            if site[p][0] == code
        )
        n_held = sum(1 for v in held.values() if v[0] == code)
        rows.append(
            [
                code,
                n_site,
                n_held,
                *(by_source[s] for s in SOURCES),
                sum(1 for v in not_held.values() if v[0] == code),
                sum(1 for v in not_listed.values() if v[0] == code),
                sum(1 for p in fallback if site[p][0] == code),
            ]
        )
    total = ["total", *(sum(r[i] for r in rows) for i in range(1, 10))]
    head = ["type", "site", "held", *(f"=:{s}" for s in SOURCES), "not held", "not listed", "fuzzy"]
    print(table(head, [*rows, total]))
    print("\n  =:SOURCE  site items held (same path, or unique type/year/number), by parsed source")
    print("  not held  listed by the site, not held       not listed  held, not listed by the site")
    print("  fuzzy     of the matched, those held under a different path than the site's")
    for label, group in (("not held", not_held), ("not listed", not_listed)):
        by_type = defaultdict(list)
        for p in group:
            by_type[p.split("/")[0]].append(p)
        if by_type:
            print(f"\n{label} (sample):")
        for code, paths in sorted(by_type.items()):
            print(f"  {code} ({len(paths):,}): {sample(paths, k)}")
        if label == "not listed" and group:
            split = Counter(v[2] for v in group.values())
            print("  by parsed source: " + ", ".join(f"{s} {split[s]:,}" for s in SOURCES))
    if fallback:
        print("\nheld under a different path (sample site path -> held path):")
        pairs = sorted(fallback.items())
        shown = pairs if len(pairs) <= k else [pairs[i * len(pairs) // k] for i in range(k)]
        print("  " + "; ".join(f"{p} -> {q}" for p, q in shown))
    return bool(not_held or not_listed or fallback), out


def report_public(
    site: dict[str, tuple[str, Year, str]],
    held_paths: set[str],
    matched: dict[str, str],
    duplicates: Counter[str],
    extras: list[tuple[str, str]],
    k: int,
    name: str = "public",
) -> list[list[str]]:
    """Prints the comparison of an id list (public Lex by default) with the site and our items."""
    rows, out = [], []
    extras_by_type = Counter(t for _, t in extras)
    for code in sorted({v[0] for v in site.values()} | set(duplicates) | set(extras_by_type)):
        paths = [p for p, v in site.items() if v[0] == code]
        lacks = [p for p in paths if p not in matched]
        rows.append(
            [
                code,
                len(paths),
                len(paths) - len(lacks),
                len(lacks),
                duplicates[code],
                extras_by_type[code],
                sum(1 for p in lacks if p in held_paths),
                sum(1 for p in paths if p in matched and p not in held_paths),
            ]
        )
        out += [
            [f"{name}_missing", p, "", code, str(site[p][1] or ""), "", site[p][2]] for p in lacks
        ]
    out += [[f"{name}_extra", i, "", t, "", "", ""] for i, t in extras]
    total = ["total", *(sum(r[i] for r in rows) for i in range(1, 8))]
    head = [
        "type",
        "site",
        f"{name} has",
        "lacks",
        "dup ids",
        "extra ids",
        "we only",
        f"{name} only",
    ]
    print(table(head, [*rows, total]))
    print(
        "\n  lacks      site items with no public id       dup ids  further ids of a matched item"
    )
    print("  extra ids  ids that match no site item        (types are the export's type column)")
    print(f"  we only / {name} only  site items we hold and {name} lacks / {name} has and we lack")
    miss = [r[1] for r in out if r[0] == f"{name}_missing"]
    print(f"\n{name} lacks (sample): {sample(miss, k)}")
    print(f"{name} extra ids (sample): {sample([i for i, _ in extras], k)}")
    return out


# ---------------------------------------------------------------- main


def main() -> int:
    """Runs the comparisons asked for; returns the exit status."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--types", nargs="+", metavar="TYPE", help="type codes (default: all)")
    ap.add_argument("--first-year", type=int, help="first listing year")
    ap.add_argument("--last-year", type=int, help="last listing year")
    ap.add_argument("--include-eu", action="store_true", help="include eur, eudn and eudr")
    ap.add_argument("--years", action="store_true", help="list every year, not only differing ones")
    ap.add_argument("--paths", action="store_true", help="compare the listed paths with the items")
    ap.add_argument("--cache", type=Path, help="directory for the listing cells and downloads")
    ap.add_argument("--refresh", action="store_true", help="fetch listing cells even if cached")
    ap.add_argument("--public-lex", action="store_true", help="compare with public Lex (see above)")
    ap.add_argument("--public-manifest", default=PUBLIC_MANIFEST, help="public export manifest URL")
    ap.add_argument(
        "--ids",
        action="append",
        default=[],
        metavar="NAME=FILE",
        help="compare with an id list CSV (id,type,year,number); repeatable",
    )
    ap.add_argument("--out", type=Path, help="write every path difference to this TSV file")
    ap.add_argument("--items", type=Path, help="write one row per site item to this CSV file")
    ap.add_argument("--sample", type=int, default=8, help="paths shown per type (default: 8)")
    args = ap.parse_args()
    if args.public_lex and not (args.paths and args.cache):
        ap.error("--public-lex needs --paths and --cache")
    if (args.out or args.items or args.ids) and not args.paths:
        ap.error("--out, --items and --ids need --paths")
    id_lists = []
    for spec in args.ids:
        name, sep, file = spec.partition("=")
        if not (sep and name and file) or name == "public_lex":
            ap.error(f"--ids takes NAME=FILE, with a name other than public_lex: {spec!r}")
        id_lists.append((name, Path(file)))

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    settings = Settings.from_env()
    scope = Scope(
        types=frozenset(args.types) if args.types else None,
        first_year=args.first_year,
        last_year=args.last_year,
        include_eu=args.include_eu,
    )
    for code in args.types or ():
        if not scope.admits_type(code):
            print(
                f"note: {code} is not in scope (unknown, not legislation, or EU without "
                "--include-eu)",
                file=sys.stderr,
            )

    started = time.monotonic()
    differs = False
    with (
        Fetcher(settings) as f,
        ThreadPoolExecutor(settings.workers) as pool,
        connect(settings) as conn,
    ):
        counts, totals = site_counts(f, scope, pool)
        print(f"== counts: site facets against the state ({time.monotonic() - started:.0f}s)\n")
        held = held_items(conn, scope)
        whole = scope.first_year is None and scope.last_year is None
        differs |= report_counts(counts, totals if whole else None, held_counts(held), args.years)
        if args.paths:
            if args.cache:
                args.cache.mkdir(parents=True, exist_ok=True)
            site, mismatched, failed = site_items(
                f, settings, counts, args.cache, args.refresh, pool
            )
            print(f"\n== paths: {len(site):,} site items, {len(held):,} held\n")
            exact, fallback = match_held(site, held)
            path_differs, out = report_paths(site, held, exact, fallback, args.sample)
            differs |= path_differs
            for label, cells in (
                ("listing count differs from the facet", mismatched),
                ("listing could not be read", failed),
            ):
                if cells:
                    print(f"\ncells where the {label} ({len(cells)}): " + "; ".join(cells[:10]))
            if failed:
                differs = True
            held_paths = exact | set(fallback)
            sources: dict[str, set[str]] = {}
            lists = [("public_lex", None)] if args.public_lex else []
            for name, file in lists + id_lists:
                rows = (
                    public_ids(args.cache, args.public_manifest) if file is None else read_ids(file)
                )
                ids = [
                    i
                    for i in rows
                    if scope.admits_type(i.type)
                    and scope.admits_year(i.years[0] if i.years else None)
                ]
                matched, duplicates, extras = match_ids(site, ids)
                label = "public Lex" if file is None else name
                print(f"\n== {label}: {len(ids):,} distinct ids\n")
                out += report_public(
                    site,
                    held_paths,
                    matched,
                    duplicates,
                    extras,
                    args.sample,
                    "public" if file is None else name,
                )
                sources[name] = set(matched)
            if args.items:
                held_of = {p: p for p in exact} | fallback
                with args.items.open("w", newline="") as fh:
                    w = csv.writer(fh)
                    w.writerow(
                        [
                            "path",
                            "type",
                            "category",
                            "year",
                            "kind",
                            "held",
                            "parsed",
                            "indexed",
                            *sources,
                        ]
                    )
                    for p, (code, year, _) in sorted(site.items()):
                        h = held.get(held_of.get(p, ""))
                        w.writerow(
                            [
                                p,
                                code,
                                REGISTRY[code].category,
                                "" if year is None else year,
                                h[2] if h else "",
                                int(h is not None),
                                int(bool(h and h[3])),
                                int(bool(h and h[4])),
                                *(int(p in s) for s in sources.values()),
                            ]
                        )
                print(f"\nwrote {len(site):,} items to {args.items}")
            if args.out:
                with args.out.open("w") as fh:
                    fh.write("kind\tpath\tother_path\ttype\tyear\tparsed_source\ttitle\n")
                    fh.writelines("\t".join(r).replace("\n", " ") + "\n" for r in out)
                print(f"\nwrote {len(out):,} rows to {args.out}")
    print(f"\n{time.monotonic() - started:.0f}s; {'GAPS' if differs else 'no gaps'}")
    return 1 if differs else 0


if __name__ == "__main__":
    sys.exit(main())
