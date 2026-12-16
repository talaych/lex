"""Scans the stored vision transcripts for pages that are not a transcription.

A vision model sometimes answers with its instructions, or a description of the task, in place of
the text of the page. The converter then reads that as part of the instrument. For each stored
transcript the tool looks at every page for:

    prompt        a run of words (8 by default) copied from `TRANSCRIPTION_PROMPT`, so it follows
                  the prompt as it is now
    assistant     the model talking about the request ("the user asked", "here is the
                  transcription", "I'll transcribe")
    garbled       characters of a script that a UK page never prints, which the model writes when
                  it loses track of a page
    fence         a Markdown code fence, which the prompt does not ask for

A page that was transcribed by hand and given in `supplied_pages.toml` is left out: the
transcript's `transcriber` names the pages that were supplied.

Usage:
    uv run python scripts/transcript_leaks.py
    uv run python scripts/transcript_leaks.py --types ukpga uksi --limit 2000 --out leaks.jsonl

Notes:
    * The items are those that the state says were last parsed from a vision transcript
      (`LEX_DATABASE_DSN`), at most `--limit` of them (all by default), restricted to `--types`;
      the transcripts are read from the raw store (`LEX_RAW_STORE`). Both are only read.
    * Each flagged page is printed as `path page [reasons] excerpt`; `--out` also writes them as
      JSON lines. The exit status is 0 whether or not pages are flagged.
    * The signatures are cheap and can be wrong either way: a page that quotes an instruction may
      be flagged, and a page that describes the task in other words is not. Look at the pages.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg

from model.legislation.pdf.transcript import TRANSCRIPTION_PROMPT
from scraper.config import Settings
from scraper.source import load_transcript
from utils.blobs import RawStore, open_raw_store

_WORD = re.compile(r"\w+")
_ASSISTANT = re.compile(
    r"(?i)\bthe user (?:asked|requests?|wants|is asking)\b|\bassistant response already\b"
    r"|\bneed no commentary\b|\b(?:the|this) image shows\b"
    r"|\bI(?:'ll| will) (?:transcribe|provide)\b|\bhere(?:'s| is) the (?:transcription|text)\b"
    r"|\bexact transcription\b|\bas requested\b"
)
# Characters of East Asian scripts, punctuation and full-width forms. The ditto mark is left out,
# as tables print it.
_GARBLED = re.compile(r"[　-。〄-〿぀-鿿가-힯＀-￯]")
_FENCE = re.compile(r"^\s*```", re.MULTILINE)
_SUPPLIED = re.compile(r"pages ([\d, ]+): supplied")
_CONTEXT = 80  # characters of the page to show either side of a match


def prompt_runs(size: int) -> set[tuple[str, ...]]:
    """Returns every run of `size` consecutive words of the transcription prompt."""
    words = _WORD.findall(TRANSCRIPTION_PROMPT.lower())
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def scan_page(page: str, runs: set[tuple[str, ...]], size: int) -> list[tuple[str, str]]:
    """Returns the signatures a page matches, as (reason, excerpt) pairs."""
    found: list[tuple[str, str]] = []

    def add(reason: str, start: int, end: int) -> None:
        excerpt = page[max(0, start - _CONTEXT) : end + _CONTEXT]
        found.append((reason, " ".join(excerpt.split())))

    words = list(_WORD.finditer(page.lower()))
    texts = [m.group() for m in words]
    for i in range(len(texts) - size + 1):
        if tuple(texts[i : i + size]) in runs:
            add("prompt", words[i].start(), words[i + size - 1].end())
            break
    for reason, pattern in (("assistant", _ASSISTANT), ("garbled", _GARBLED), ("fence", _FENCE)):
        if match := pattern.search(page):
            add(reason, match.start(), match.end())
    return found


def scan_item(
    store: RawStore, path: str, digest: str, runs: set[tuple[str, ...]], size: int
) -> list[dict]:
    """Scans the pages of one item's transcript that a model wrote."""
    try:
        transcript = load_transcript(store, digest)
    except KeyError:
        return [{"path": path, "page": None, "reasons": ["transcript missing"], "excerpt": digest}]
    supplied = {
        int(n)
        for listed in _SUPPLIED.findall(transcript.transcriber)
        for n in listed.split(",")
        if n.strip()
    }
    out = []
    for number, page in enumerate(transcript.pages, 1):
        if number in supplied:
            continue
        if hits := scan_page(page, runs, size):
            out.append(
                {
                    "path": path,
                    "page": number,
                    "reasons": [reason for reason, _ in hits],
                    "excerpt": hits[0][1],
                }
            )
    return out


def vision_items(settings: Settings, types: list[str] | None, limit: int | None) -> list:
    """Reads the path and transcript hash of the items whose last parse used a transcript."""
    query = (
        "SELECT path, transcript_hash FROM item WHERE parsed_source = 'pdf_vision'"
        " AND transcript_hash IS NOT NULL AND (%(types)s::text[] IS NULL OR type = ANY(%(types)s))"
        " ORDER BY path LIMIT %(limit)s"
    )
    with psycopg.connect(settings.database_dsn, autocommit=True) as conn:
        conn.read_only = True
        return conn.execute(query, {"types": types, "limit": limit}).fetchall()


def main() -> int:
    """Runs the command line."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--types", nargs="+", help="only items of these types")
    parser.add_argument("--limit", type=int, help="scan at most this many items")
    parser.add_argument("--run", type=int, default=8, help="words of the prompt that make a match")
    parser.add_argument("--workers", type=int, default=4, help="transcripts read at once")
    parser.add_argument("--out", type=Path, help="also write the flagged pages here, as JSON lines")
    args = parser.parse_args()

    logging.disable(logging.WARNING)
    settings = Settings.from_env()
    store = open_raw_store(settings.raw_store)
    items = vision_items(settings, args.types, args.limit)
    runs = prompt_runs(args.run)
    print(f"{len(items)} items", file=sys.stderr)
    flagged = pages = 0
    out = args.out.open("w") if args.out else None
    with ThreadPoolExecutor(args.workers) as pool:
        for _item, hits in zip(
            items,
            pool.map(lambda row: scan_item(store, *row, runs, args.run), items),
            strict=True,
        ):
            for hit in hits:
                pages += 1
                print(f"{hit['path']} p{hit['page']} [{','.join(hit['reasons'])}] {hit['excerpt']}")
                if out:
                    out.write(json.dumps(hit) + "\n")
            flagged += bool(hits)
    if out:
        out.close()
    print(f"{pages} pages flagged in {flagged} of {len(items)} items", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
