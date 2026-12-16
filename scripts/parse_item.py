"""Parses stored items again with the current code, and shows the outcome without keeping it.

It runs the parse stage's own conversion (`scraper.legislation.parse.parse_item`, or with
`--explanatory-notes` `scraper.explanatory_notes.parse.parse_explanatory_notes_item`) on the
files that the state database and the raw store hold for each item. So the source is chosen as the
stage chooses it: the CLML, or for an item with a PDF the stored vision transcript if there is
one, otherwise the PDF's text layer. Nothing is written: the raw store is wrapped so that the
models the conversion stores are held in memory, and any other write raises. The state database is
only read.

For each item it prints a summary: the title, the source the model was built from, the number of
provisions, the unfamiliar CLML content (drift) that was logged, the length of the text, and the
kind of change against the item's stored parse (new, changed, unchanged, upgraded). A conversion
that fails prints its full traceback, and the exit status is then 1.

Usage:
    uv run --env-file .env python scripts/parse_item.py ukpga/2006/46
    uv run --env-file .env python scripts/parse_item.py uksi/2020/1 asp/2010/1 --text
    uv run --env-file .env python scripts/parse_item.py ukpga/2006/46 --json > model.json
    uv run --env-file .env python scripts/parse_item.py ukpga/2006/46 --diff
    uv run --env-file .env python scripts/parse_item.py ukpga/1998/42 --explanatory-notes

The environment names the stores, as for `python -m scraper`: `LEX_DATABASE_DSN` and
`LEX_RAW_STORE`.

Notes:
    * Items are given as paths or URIs, such as `ukpga/2006/46`; an alias is resolved.
    * `--json`, `--text` and `--markdown` print each item's output to standard output, after a
      line on standard error that names the item. The summary then goes to standard error too.
    * `--diff` compares with the model (or notes) of the item's stored parse, as an unified diff of
      the indented JSON, and says so if they are identical. The stored parse may be of an older
      version, so a difference shows what the current code changes.
    * Drift is the set of distinct warnings that the converter logs; the counts of repeated
      occurrences are not available here. Warnings are also printed as they happen.
    * Items are parsed one after another, as the stage does it, so a large run is slow.
"""

from __future__ import annotations

import argparse
import difflib
import gzip
import logging
import sys
import traceback

from model.explanatory_notes.explanatory_note import ExplanatoryNote
from model.identity import LegislationId
from model.legislation import Legislation
from model.render.markdown import to_markdown
from model.render.text import to_text
from scraper.config import Settings
from scraper.explanatory_notes.parse import load_explanatory_note, parse_explanatory_notes_item
from scraper.legislation.parse import parse_item
from scraper.source import load_model
from scraper.store.state import ItemRecord, State
from utils.blobs import RawStore, open_raw_store
from utils.hashing import content_hash


class ReadOnlyStore:
    """A raw store that reads from `inner`, and keeps what the conversion stores in memory.

    `put` is how a parse stores its model; the files are kept in `stored`, by hash, so that the
    model can be read back and nothing reaches `inner`. Every other write raises.
    """

    def __init__(self, inner: RawStore) -> None:
        self._inner = inner
        self.stored: dict[str, bytes] = {}

    def put(self, data: bytes) -> str:
        """Keeps a file in memory and returns its hash."""
        digest = content_hash(data)
        self.stored[digest] = data
        return digest

    def get(self, digest: str) -> bytes:
        """Reads a file from memory, or else from the wrapped store."""
        return self.stored[digest] if digest in self.stored else self._inner.get(digest)

    def exists(self, digest: str) -> bool:
        """Tells whether a file is in memory or in the wrapped store."""
        return digest in self.stored or self._inner.exists(digest)

    def put_named(self, name: str, data: bytes) -> None:
        """Raises: named files are not kept."""
        raise RuntimeError(f"read-only store: put_named({name!r})")

    def delete(self, digest: str) -> None:
        """Raises: nothing is deleted."""
        raise RuntimeError(f"read-only store: delete({digest!r})")


class DriftLog(logging.Handler):
    """Collects the warnings that the CLML converter logs for unfamiliar content."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Keeps the message of a warning from the model package."""
        if record.name.startswith("model."):
            self.messages.append(record.getMessage())


# Where the summary goes: standard error when standard output carries a rendered model.
_summary = sys.stdout


def report(*values: object, end: str = "\n") -> None:
    """Prints to the summary stream."""
    print(*values, end=end, file=_summary)


def _json(model: Legislation | ExplanatoryNote) -> str:
    return model.model_dump_json(indent=1)


def _unified(old: str, new: str, name: str) -> str:
    """Returns the unified diff of two texts, or a note that they are the same."""
    lines = list(
        difflib.unified_diff(
            old.splitlines(), new.splitlines(), f"stored/{name}", f"parsed/{name}", lineterm=""
        )
    )
    return "\n".join(lines) if lines else f"{name}: identical to the stored model"


def _emit(model: Legislation | ExplanatoryNote, name: str, args: argparse.Namespace) -> None:
    """Prints the output that the options ask for."""
    for wanted, render in (
        (args.json, _json),
        (args.text, to_text),
        (args.markdown, to_markdown),
    ):
        if wanted:
            print(f"--- {name}", file=sys.stderr)
            print(render(model))


def _legislation(
    store: ReadOnlyStore, record: ItemRecord, args: argparse.Namespace, drift: DriftLog
) -> None:
    result = parse_item(store, record)
    assert result.record.model_hash is not None
    model = Legislation.model_validate_json(gzip.decompress(store.stored[result.record.model_hash]))
    provisions = sum(1 for _ in model.walk())
    change = result.change
    report(f"title:       {model.title}")
    report(f"source:      {result.record.parsed_source} (stored parse: {record.parsed_source})")
    report(f"has text:    {model.has_text}; provisions: {provisions}")
    report(f"text length: {len(to_text(model))}")
    report(f"change:      {change.kind}", end="")
    if change.delta is not None:
        d = change.delta
        report(
            f" (metadata changed: {d.metadata_changed}, added {len(d.added)}, removed "
            f"{len(d.removed)}, text changed {len(d.text_changed)}, data changed "
            f"{len(d.data_changed)})",
            end="",
        )
    report()
    report(f"drift:       {len(drift.messages)} distinct")
    for message in drift.messages:
        report(f"  - {message}")
    if args.diff:
        if record.model_hash is None:
            report("diff:        the item has no stored model")
        elif record.model_hash == result.record.model_hash:
            report("diff:        identical to the stored model")
        else:
            try:
                stored = _json(load_model(store, record))
            except Exception as error:
                report(f"diff:        the stored model cannot be read: {error!r}")
            else:
                report(_unified(stored, _json(model), record.id.path))
    _emit(model, record.id.path, args)


def _notes(
    store: ReadOnlyStore,
    state: State,
    record: ItemRecord,
    args: argparse.Namespace,
    drift: DriftLog,
) -> None:
    stored = state.get_explanatory_notes(record.id)
    result = parse_explanatory_notes_item(store, record, stored)
    earlier = {d.uri: d.model_hash for d in stored}
    report(f"notes:       {len(result.explanatory_notes)} documents")
    for document in result.explanatory_notes:
        assert document.model_hash is not None
        note = ExplanatoryNote.model_validate_json(
            gzip.decompress(store.stored[document.model_hash])
        )
        provisions = sum(1 for p in note.body for _ in p.walk())
        report(
            f"  {document.uri}: form {document.form}, kind {document.kind}, "
            f"has text {document.has_text}, provisions {provisions}, "
            f"text length {len(to_text(note))}, title {document.title!r}"
        )
        if args.diff:
            before = earlier.get(document.uri)
            if before is None:
                report("  diff:      the document has no stored model")
            elif before == document.model_hash:
                report("  diff:      identical to the stored model")
            else:
                try:
                    old = _json(load_explanatory_note(store, before))
                except Exception as error:
                    report(f"  diff:      the stored model cannot be read: {error!r}")
                else:
                    report(_unified(old, _json(note), document.uri))
        _emit(note, document.uri, args)
    report(f"drift:       {len(drift.messages)} distinct")
    for message in drift.messages:
        report(f"  - {message}")


def main() -> int:
    """Parses each item named on the command line; returns 1 if any failed."""
    parser = argparse.ArgumentParser(
        description="Parse stored items again, as the parse stage does, without keeping anything.",
        epilog="See the module docstring for details.",
    )
    parser.add_argument("items", nargs="+", help="items as paths or URIs, e.g. ukpga/2006/46")
    parser.add_argument(
        "--explanatory-notes", action="store_true", help="parse the item's explanatory notes"
    )
    parser.add_argument("--json", action="store_true", help="print the model as JSON")
    parser.add_argument("--text", action="store_true", help="print the model as plain text")
    parser.add_argument("--markdown", action="store_true", help="print the model as Markdown")
    parser.add_argument("--diff", action="store_true", help="diff against the stored model")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    drift = DriftLog()
    logging.getLogger("model").addHandler(drift)
    settings = Settings.from_env()
    global _summary
    if args.json or args.text or args.markdown:
        _summary = sys.stderr
    failed = 0
    with State(settings.database_dsn) as state:
        store = ReadOnlyStore(open_raw_store(settings.raw_store))
        for value in args.items:
            drift.messages.clear()
            store.stored.clear()
            report(f"== {value}")
            try:
                record = state.get(LegislationId.parse(value))
                if record is None:
                    raise LookupError(f"{value}: not in the state database")
                if args.explanatory_notes:
                    _notes(store, state, record, args, drift)
                else:
                    _legislation(store, record, args, drift)
            except Exception:
                failed += 1
                print(f"FAILED {value}", file=sys.stderr)
                traceback.print_exc()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
