r"""Re-parses a sample of stored items with the working tree and reports what changes.

Use it to judge a parser change before running the parse stage over the corpus. Each sampled item
is parsed again by `scraper.legislation.parse.parse_item`, which is what the parse stage runs, so
the source it reads (CLML, PDF text layer, or the stored vision transcript) and the model it builds
are the pipeline's. The new model is compared with the model that the last parse stored, and the
run reports:

  - items that now fail to parse, with the exception;
  - what the pipeline would classify each item as (unchanged / changed), which is what would make
    the index stage rewrite it;
  - the warnings (drift) that the re-parse logs, by number of items;
  - the differences between the models, grouped by generalised JSON path such as
    `body[].children[].number`, with counts, the items affected and a few examples.

The state database, the raw store and the index are only read: the parse runs against a store that
accepts no writes, and no transcription is run (a transcript that is stored is re-used, and an item
without one is read from its PDF's text layer, as the parse stage does).

Usage (the LEX_* variables are those of the scraper):

    uv run --env-file .env python scripts/parse_diff.py --out /tmp/parse-diff
    uv run --env-file .env python scripts/parse_diff.py --out /tmp/parse-diff \
        --types ukpga uksi --years 1990-2010 --source clml --per-stratum 20 --seed 1
    uv run --env-file .env python scripts/parse_diff.py --out /tmp/parse-diff \
        --source pdf_text pdf_vision --limit 40 --workers 8
    uv run --env-file .env python scripts/parse_diff.py --out /tmp/parse-diff \
        --ids ukpga/2018/12 uksi/2020/1 --ids-file more-ids.txt

Comparing two versions of the code, with no reference to the stored models (the same sample is
re-parsed, so `--against` takes its items from the snapshot):

    git checkout main && uv run --env-file .env python scripts/parse_diff.py \
        --out /tmp/a --save /tmp/snap-main --per-stratum 10
    git checkout my-branch && uv run --env-file .env python scripts/parse_diff.py \
        --out /tmp/b --against /tmp/snap-main

Sampling. The population is the items with a stored model, filtered by `--types`, `--years` (the
listing year, as in the scraper's scope), `--source` and `--include-eu` (the EU-derived types
are left out unless it is set). A stratum is a type with a source; `--per-stratum N` draws N
items from each stratum, and `--limit N` keeps N in all, taking the strata in turn so that every
stratum is represented before any has a second item. With neither, the sample is 3 items per
stratum. `--ids` and `--ids-file` name items directly, and then `--types`, `--years` and
`--include-eu` do not apply. `--seed` makes the draw repeatable. The count and the strata are
printed before the run starts; `--dry-run` stops there.

Cost. A CLML item parses in a fraction of a second to a few seconds, the large Acts being the slow
ones. An item read from its PDF re-reads the whole file with pdfminer, which is the slowest path
and grows with the number of pages, so sample the PDF sources sparingly (`--source`) and give
`--workers`. The default sample is three items per stratum, which is about a hundred items over the
whole corpus. A progress line with an estimate of the time left is printed to stderr.

Caveat. The comparison is with the model that the last parse stored. If that parse used an older
`PARSE_VERSION` than the working tree, the report includes those differences as well; the number
of items per stored `parsed_with` is printed so that this is visible. A stored model records no
warnings, so the warnings of a run on the stored baseline are only listed; compare two runs with
`--save` and `--against` to see which warnings a change adds or removes.

Output in `--out`: `report.txt` (what is printed) and `items.jsonl` (one JSON object per item:
status, timing, the pipeline's classification, the warnings, and for a changed item every
difference group with its count and up to three examples, whose `at` paths index the new model
except for removals, which index the old). `--save DIR` writes each re-parsed model, gzipped, with
its warnings or error, to DIR/<path with "/" as "__">.json.gz.
"""

from __future__ import annotations

import argparse
import gzip
import json
import logging
import multiprocessing
import os
import random
import re
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from model.identity import LegislationId
from scraper.config import Scope, Settings
from scraper.legislation.parse import PARSE_VERSION, parse_item
from scraper.store.state import ItemRecord, State
from utils.blobs import RawStore, open_raw_store
from utils.hashing import content_hash

SOURCES = ("clml", "pdf_text", "pdf_vision")
DEFAULT_PER_STRATUM = 3
EXAMPLES_PER_GROUP = 3  # examples kept for a difference group, per item
VALUE_WIDTH = 100
CONTEXT = 20  # characters shown before the first difference of two strings
ALIGN_LIMIT = 40_000_000  # lists whose lengths multiply to more are compared by length only

_INDEX = re.compile(r"\[\d+\]")


# Comparison of two models.


def _short(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text if len(text) <= VALUE_WIDTH else text[: VALUE_WIDTH - 3] + "..."


def _excerpts(old: Any, new: Any) -> tuple[str, str]:
    """Shortens two values for display; two long strings are cut around their first difference."""
    if isinstance(old, str) and isinstance(new, str) and max(len(old), len(new)) > VALUE_WIDTH:
        same = next(
            (i for i, (a, b) in enumerate(zip(old, new, strict=False)) if a != b),
            min(len(old), len(new)),
        )
        start = max(0, same - CONTEXT)
        cut = [("..." if start else "") + x[start : start + VALUE_WIDTH] for x in (old, new)]
        return tuple(json.dumps(x, ensure_ascii=False) for x in cut)  # type: ignore[return-value]
    return _short(old), _short(new)


class _Groups:
    """The differences between two models, counted by generalised path and kind."""

    def __init__(self) -> None:
        self.counts: Counter[tuple[str, str]] = Counter()
        self.examples: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)

    def add(self, at: str, kind: str, old: Any, new: Any) -> None:
        key = (_INDEX.sub("[]", at), kind)
        self.counts[key] += 1
        if len(self.examples[key]) < EXAMPLES_PER_GROUP:
            shown_old, shown_new = _excerpts(old, new)
            self.examples[key].append({"at": at, "old": shown_old, "new": shown_new})

    def dump(self) -> list[dict[str, Any]]:
        return [
            {"path": p, "kind": k, "count": n, "examples": self.examples[(p, k)]}
            for (p, k), n in self.counts.most_common()
        ]


def _diff(old: Any, new: Any, at: str, groups: _Groups) -> None:
    """Records every difference between two JSON values.

    A kind is `changed` (a value, or a type), `added` or `removed` (a key, or a list element) or
    `resized` (a long list compared by length only). Lists of different length are aligned on the
    equal elements, so an element inserted into a list is one difference, not a shift of the rest.
    """
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(old.keys() | new.keys()):
            here = f"{at}.{key}" if at else key
            if key not in new:
                groups.add(here, "removed", old[key], None)
            elif key not in old:
                groups.add(here, "added", None, new[key])
            else:
                _diff(old[key], new[key], here, groups)
    elif isinstance(old, list) and isinstance(new, list):
        if len(old) == len(new):
            for i, (a, b) in enumerate(zip(old, new, strict=True)):
                _diff(a, b, f"{at}[{i}]", groups)
        elif len(old) * len(new) > ALIGN_LIMIT:
            groups.add(f"{at}[]", "resized", len(old), len(new))
        else:
            _diff_aligned(old, new, at, groups)
    elif type(old) is not type(new) or old != new:
        groups.add(at, "changed", old, new)


def _diff_aligned(old: list[Any], new: list[Any], at: str, groups: _Groups) -> None:
    keys_old = [json.dumps(x, sort_keys=True) for x in old]
    keys_new = [json.dumps(x, sort_keys=True) for x in new]
    matcher = SequenceMatcher(None, keys_old, keys_new, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        paired = min(i2 - i1, j2 - j1) if tag == "replace" else 0
        for k in range(paired):
            _diff(old[i1 + k], new[j1 + k], f"{at}[{j1 + k}]", groups)
        for i in range(i1 + paired, i2):
            groups.add(f"{at}[{i}]", "removed", old[i], None)
        for j in range(j1 + paired, j2):
            groups.add(f"{at}[{j}]", "added", None, new[j])


# The worker: re-parses one item.


class _CaptureStore:
    """A raw store for a parse to run against.

    It reads the real store and keeps what the parse writes (the model) in memory, so that
    nothing is written.
    """

    def __init__(self, store: RawStore) -> None:
        self._store = store
        self.model: bytes | None = None

    def get(self, digest: str) -> bytes:
        return self._store.get(digest)

    def put(self, data: bytes) -> str:
        self.model = data
        return content_hash(data)


class _WarningCollector(logging.Handler):
    """Collects the warnings that the model and scraper packages log, which include the drift."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: set[str] = set()

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.split(".")[0] in ("model", "scraper"):
            self.messages.add(record.getMessage())


_worker: dict[str, Any] = {}


def _init_worker(save: str | None, against: str | None) -> None:
    settings = Settings.from_env()
    collector = _WarningCollector()
    logging.getLogger().addHandler(collector)
    logging.getLogger().setLevel(logging.WARNING)
    _worker.update(
        store=open_raw_store(settings.raw_store),
        state=State(settings.database_dsn),
        collector=collector,
        save=Path(save) if save else None,
        against=Path(against) if against else None,
    )


def _file_name(path: str) -> str:
    return path.replace("/", "__") + ".json.gz"


def _baseline(record: ItemRecord) -> tuple[dict[str, Any] | None, set[str] | None, str | None]:
    """Returns the baseline model, its warnings (None if it has none) and its error, if any."""
    against: Path | None = _worker["against"]
    if against is not None:
        file = against / _file_name(record.id.path)
        if not file.exists():
            return None, None, "not in the snapshot"
        saved = json.loads(gzip.decompress(file.read_bytes()))
        return saved.get("model"), set(saved["warnings"]), saved.get("error")
    try:
        data = _worker["store"].get(record.model_hash)
        return json.loads(gzip.decompress(data)), None, None
    except Exception as e:  # noqa: BLE001
        return None, None, f"stored model unreadable: {type(e).__name__}"


def _parse_again(path: str) -> dict[str, Any]:
    """Re-parses one item and compares it with its baseline; returns its JSON-able result."""
    state: State = _worker["state"]
    collector: _WarningCollector = _worker["collector"]
    collector.messages = set()
    out: dict[str, Any] = {"path": path}
    started = time.perf_counter()
    record = state.get(LegislationId.parse(path))
    if record is None or record.xml_hash is None:
        return out | {"status": "unknown", "error": "not in the state database"}
    out |= {"source": record.parsed_source.value if record.parsed_source else None}
    out["parsed_with"] = record.parsed_with
    capture = _CaptureStore(_worker["store"])
    model: dict[str, Any] | None = None
    error: str | None = None
    try:
        result = parse_item(capture, record)  # type: ignore[arg-type]
        model = json.loads(gzip.decompress(capture.model))  # type: ignore[arg-type]
        out["change"] = result.change.kind.value
        out["source_now"] = result.record.parsed_source.value  # type: ignore[union-attr]
    except Exception as e:  # noqa: BLE001
        error = f"{type(e).__name__}: {str(e)[:200]}"
    out["seconds"] = round(time.perf_counter() - started, 3)
    warnings = sorted(collector.messages)
    out["warnings"] = warnings
    if _worker["save"] is not None:
        saved = {"path": path, "model": model, "warnings": warnings, "error": error}
        (_worker["save"] / _file_name(path)).write_bytes(
            gzip.compress(json.dumps(saved).encode(), 6, mtime=0)
        )
    old, old_warnings, old_error = _baseline(record)
    if old_error == "not in the snapshot":
        return out | {"status": "no_baseline", "error": old_error}
    if old is None and old_error is not None and _worker["against"] is None:
        return out | {"status": "no_baseline", "error": old_error}
    if error is not None:
        out["error"] = error
        out["status"] = "both_error" if old_error is not None else "new_error"
        return out
    if old is None:
        return out | {"status": "fixed", "baseline_error": old_error}
    groups = _Groups()
    _diff(old, model, "", groups)
    out["groups"] = groups.dump()
    if old_warnings is not None:
        out["warnings_added"] = sorted(set(warnings) - old_warnings)
        out["warnings_removed"] = sorted(old_warnings - set(warnings))
    drifted = bool(out.get("warnings_added") or out.get("warnings_removed"))
    out["status"] = "changed" if groups.counts else ("warnings" if drifted else "same")
    return out


# Sampling.


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Re-parse a sample of items with the working tree and diff against the "
        "stored models (or a snapshot).",
        epilog="See the module docstring for examples.",
    )
    p.add_argument("--out", required=True, type=Path, help="directory for report.txt, items.jsonl")
    p.add_argument("--types", nargs="+", metavar="TYPE", help="only these type codes, e.g. ukpga")
    p.add_argument("--include-eu", action="store_true", help="include the EU-derived types")
    p.add_argument("--source", nargs="+", choices=SOURCES, help="only items parsed from these")
    p.add_argument("--years", metavar="Y[-Y]", help="listing year, or an inclusive range")
    p.add_argument("--ids", nargs="+", metavar="ID", help="item ids (ukpga/2018/12) or URLs")
    p.add_argument("--ids-file", type=Path, help="file of ids, one per line")
    p.add_argument("--limit", type=int, help="the most items in all, spread over the strata")
    p.add_argument("--per-stratum", type=int, help="items from each (type, source) stratum")
    p.add_argument("--seed", type=int, default=0, help="seed of the draw (default 0)")
    p.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    p.add_argument("--save", type=Path, metavar="DIR", help="write the re-parsed models here")
    p.add_argument("--against", type=Path, metavar="DIR", help="compare with a --save snapshot")
    p.add_argument("--top", type=int, default=30, help="difference groups to print (default 30)")
    p.add_argument("--dry-run", action="store_true", help="print the sample and stop")
    return p


def _paths(args: argparse.Namespace) -> list[str] | None:
    """The item paths named by `--ids` and `--ids-file`, or None if neither is given."""
    if not args.ids and not args.ids_file:
        return None
    names = list(args.ids or [])
    if args.ids_file:
        names += [x.strip() for x in args.ids_file.read_text().splitlines() if x.strip()]
    try:
        return sorted({LegislationId.parse(n).path for n in names})
    except ValueError as e:
        raise SystemExit(f"error: {e}") from e


def _years(text: str | None) -> tuple[int | None, int | None]:
    if text is None:
        return None, None
    first, _, last = text.partition("-")
    return int(first), int(last or first)


def _population(args: argparse.Namespace, dsn: str) -> list[dict[str, Any]]:
    """Reads the items that have a stored model and pass the filters, from the state database.

    The connection is read-only. The rows are those of the `item` table.
    """
    names = _paths(args)
    if args.against and names is None:
        names = sorted(
            f.name.removesuffix(".json.gz").replace("__", "/")
            for f in args.against.glob("*.json.gz")
        )
    first, last = _years(args.years)
    scope = Scope(
        types=frozenset(args.types) if args.types else None,
        first_year=first,
        last_year=last,
        include_eu=args.include_eu,
    )
    sql = (
        "SELECT path, type, listing_year, parsed_source, parsed_with FROM item"
        " WHERE model_hash IS NOT NULL AND source_hash IS NOT NULL AND xml_hash IS NOT NULL"
    )
    params: list[Any] = []
    if names is not None:
        sql += " AND path = ANY(%s)"
        params.append(names)
    if args.source:
        sql += " AND parsed_source = ANY(%s)"
        params.append(args.source)
    with psycopg.connect(
        dsn, row_factory=dict_row, options="-c default_transaction_read_only=on"
    ) as conn:
        rows = conn.execute(sql + " ORDER BY path", params).fetchall()
    explicit = args.ids or args.ids_file or args.against
    rows = [
        r
        for r in rows
        if explicit or (scope.admits_type(r["type"]) and scope.admits_year(r["listing_year"]))
    ]
    if names is not None and len(rows) < len(names):
        print(f"{len(names) - len(rows)} named items have no stored model or are filtered out")
    return rows


def _sample(rows: list[dict[str, Any]], args: argparse.Namespace) -> list[dict[str, Any]]:
    """Draws the sample: per-stratum cap first, then a round-robin cut to `--limit`."""
    rng = random.Random(args.seed)
    strata: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        strata[(r["type"], r["parsed_source"])].append(r)
    per = args.per_stratum
    if per is None and args.limit is None and not (args.ids or args.ids_file or args.against):
        per = DEFAULT_PER_STRATUM
    drawn = []
    for key in sorted(strata):
        items = strata[key][:]
        rng.shuffle(items)
        drawn.append(items[:per] if per is not None else items)
    rng.shuffle(drawn)  # which strata a small `--limit` reaches is random too
    sample = []
    for round_ in range(max((len(d) for d in drawn), default=0)):
        sample += [d[round_] for d in drawn if round_ < len(d)]
        if args.limit is not None and len(sample) >= args.limit:
            break
    return sample[: args.limit]


def _describe(
    rows: list[dict[str, Any]], sample: list[dict[str, Any]], *, stored_baseline: bool
) -> str:
    """Describes the population and the sample, and the versions of the stored baseline."""

    def by_source(items: Iterable[dict[str, Any]]) -> str:
        counts = Counter(r["parsed_source"] for r in items)
        return ", ".join(f"{s} {counts[s]}" for s in SOURCES if counts[s]) or "none"

    strata = len({(r["type"], r["parsed_source"]) for r in sample})
    types = Counter(r["type"] for r in sample)
    text = (
        f"population (stored model, filters applied): {len(rows)} ({by_source(rows)})\n"
        f"sample: {len(sample)} items in {strata} strata ({by_source(sample)})\n"
        f"sample types: {', '.join(f'{t} {n}' for t, n in sorted(types.items()))}"
    )
    if stored_baseline:
        versions = dict(Counter(r["parsed_with"] for r in sample))
        text += f"\nstored parsed_with: {versions} (working tree: {PARSE_VERSION!r})"
    return text


# Running and reporting.


def _run(paths: list[str], args: argparse.Namespace) -> list[dict[str, Any]]:
    init_args = (str(args.save) if args.save else None, str(args.against) if args.against else None)
    results: list[dict[str, Any]] = []
    started = time.monotonic()

    def progress(i: int) -> None:
        if i % 25 == 0 or i == len(paths):
            elapsed = time.monotonic() - started
            eta = elapsed / i * (len(paths) - i)
            print(
                f"  {i}/{len(paths)} done, {elapsed:.0f}s elapsed, ~{eta:.0f}s left",
                file=sys.stderr,
            )

    if args.workers <= 1:
        _init_worker(*init_args)
        stream: Iterable[dict[str, Any]] = map(_parse_again, paths)
        for i, r in enumerate(stream, 1):
            results.append(r)
            progress(i)
        return results
    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(args.workers, _init_worker, init_args, maxtasksperchild=200) as pool:
        for i, r in enumerate(pool.imap_unordered(_parse_again, paths), 1):
            results.append(r)
            progress(i)
    return results


def _examples(items: list[str], n: int = 3) -> str:
    return ", ".join(items[:n]) + (f" (+{len(items) - n})" if len(items) > n else "")


def _report(results: list[dict[str, Any]], args: argparse.Namespace) -> str:
    lines: list[str] = []
    out = lines.append
    status = Counter(r["status"] for r in results)
    against = args.against is not None
    baseline = f"snapshot {args.against}" if against else "the stored models"
    out(f"== re-parsed {len(results)} items against {baseline}")
    out("   " + ", ".join(f"{k} {v}" for k, v in sorted(status.items())))
    seconds: dict[str, list[float]] = defaultdict(list)
    for r in results:
        seconds[r.get("source") or "?"].append(r.get("seconds", 0.0))
    out(
        "   time per item: "
        + ", ".join(
            f"{s} mean {sum(v) / len(v):.2f}s max {max(v):.1f}s" for s, v in sorted(seconds.items())
        )
    )

    out("\n== failures")
    for kind, label in (
        ("new_error", "now fails"),
        ("both_error", "fails in both"),
        ("fixed", "now parses"),
    ):
        hits = [r for r in results if r["status"] == kind]
        if not hits:
            continue
        by_error: dict[str, list[str]] = defaultdict(list)
        for r in hits:
            by_error[r.get("error") or r.get("baseline_error", "")].append(r["path"])
        out(f"{label}: {len(hits)}")
        for error, paths in sorted(by_error.items(), key=lambda kv: -len(kv[1])):
            out(f"  {len(paths):4d}  {error[:150]}\n        {_examples(paths)}")
    if not any(s in status for s in ("new_error", "both_error", "fixed")):
        out("none")

    if not against:
        out("\n== what the parse stage would record (fingerprint compared with the stored one)")
        changes = Counter(r["change"] for r in results if "change" in r)
        out("   " + ", ".join(f"{k} {v}" for k, v in sorted(changes.items())))
        moved = [
            r["path"]
            for r in results
            if r.get("source_now") != r.get("source") and "source_now" in r
        ]
        if moved:
            out(f"   parsed source differs from the stored one: {len(moved)}: {_examples(moved)}")

    out("\n== warnings (drift) logged by the re-parse, by items")
    counts: Counter[str] = Counter()
    where: dict[str, list[str]] = defaultdict(list)
    for r in results:
        for w in r.get("warnings", []):
            counts[w] += 1
            where[w].append(r["path"])
    for w, n in counts.most_common(15):
        out(f"  {n:4d}  {w[:140]}\n        {_examples(where[w])}")
    if not counts:
        out("none")
    if against:
        for key, label in (
            ("warnings_added", "added by the change"),
            ("warnings_removed", "removed by the change"),
        ):
            seen: dict[str, list[str]] = defaultdict(list)
            for r in results:
                for w in r.get(key, []):
                    seen[w].append(r["path"])
            out(f"warnings {label}: {len(seen)}")
            for w, paths in sorted(seen.items(), key=lambda kv: -len(kv[1]))[:15]:
                out(f"  {len(paths):4d}  {w[:140]}\n        {_examples(paths)}")

    out("\n== model differences by generalised path")
    changed = [r for r in results if r["status"] == "changed"]
    compared = sum(1 for r in results if "groups" in r)
    out(f"items with differences: {len(changed)} of {compared} compared")
    total: Counter[tuple[str, str]] = Counter()
    items: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in changed:
        for g in r["groups"]:
            key = (g["path"], g["kind"])
            total[key] += g["count"]
            items[key].append({"path": r["path"], "example": g["examples"][0]})
    ranked = sorted(total, key=lambda k: (-len(items[k]), -total[k]))
    for key in ranked[: args.top]:
        hit = items[key]
        out(f"  {key[0] or '(root)'}  [{key[1]}]  {total[key]} differences in {len(hit)} items")
        for h in hit[:3]:
            e = h["example"]
            shown = (
                f"{e['old']} -> {e['new']}"
                if key[1] == "changed"
                else e["old"]
                if key[1] == "removed"
                else e["new"]
            )
            out(f"      {h['path']}  {e['at']}: {shown}")
    if len(ranked) > args.top:
        out(f"  ... {len(ranked) - args.top} more groups (see items.jsonl, or --top)")
    return "\n".join(lines)


def main() -> int:
    """Samples, re-parses, and writes the report."""
    args = _parser().parse_args()
    settings = Settings.from_env()
    rows = _population(args, settings.database_dsn)
    sample = _sample(rows, args)
    print(_describe(rows, sample, stored_baseline=args.against is None))
    if not sample:
        print("nothing to do")
        return 1
    if args.dry_run:
        return 0
    args.out.mkdir(parents=True, exist_ok=True)
    if args.save:
        args.save.mkdir(parents=True, exist_ok=True)
    results = _run([r["path"] for r in sample], args)
    results.sort(key=lambda r: r["path"])
    with (args.out / "items.jsonl").open("w") as f:
        for r in results:
            f.write(json.dumps(r) + "\n")
    text = _report(results, args)
    (args.out / "report.txt").write_text(text + "\n")
    print("\n" + text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
