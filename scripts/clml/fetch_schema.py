r"""Downloads the CLML schema, with every module it includes or imports, into a directory.

The files are saved under the path they have on the server, so the relative `schemaLocation`
references between them keep working on disk. A file on another host (for example the W3C's
`xml.xsd`) is saved under `ext/<host>/<path>`. The directory is what `schema_probe.py` reads.

Usage:
    uv run python scripts/clml/fetch_schema.py --out /tmp/clml-schema
    uv run python scripts/clml/fetch_schema.py --out /tmp/clml-schema \\
        --url https://www.legislation.gov.uk/schema/en.xsd

Notes:
    * The default URL is the legislation schema (`legislation.xsd`); `en.xsd` is the explanatory
      notes schema.
    * Requests go through the scraper's rate-limited client at 2 a second, which is about twenty
      files for the legislation schema.
    * A file that cannot be fetched is reported and skipped; the exit status is 1 if any was.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from scraper.config import Settings
from scraper.http import FetchError, Fetcher

DEFAULT_URL = "https://www.legislation.gov.uk/schema/legislation.xsd"
_SCHEMA_LOCATION = re.compile(rb'schemaLocation="([^"]+)"')


def main() -> int:
    """Runs the command line."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, required=True, help="the directory to write into")
    parser.add_argument("--url", default=DEFAULT_URL, help="the schema to start from")
    args = parser.parse_args()

    site = urlsplit(args.url)
    site_root = f"{site.scheme}://{site.netloc}/"
    settings = Settings(database_dsn="", raw_store="", requests_per_second=2.0, workers=1)
    seen: set[str] = set()
    todo = [args.url]
    failed = 0
    with Fetcher(settings) as fetcher:
        while todo:
            url = todo.pop()
            if url in seen:
                continue
            seen.add(url)
            try:
                response = fetcher.get(url)
            except FetchError as error:
                print(f"FAIL {url}: {error}", file=sys.stderr)
                failed += 1
                continue
            if response.status != 200:
                print(f"FAIL {url}: status {response.status}", file=sys.stderr)
                failed += 1
                continue
            if url.startswith(site_root):
                relative = url[len(site_root) :]
            else:
                parts = urlsplit(url)
                relative = f"ext/{parts.netloc}{parts.path}"
            destination = args.out / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(response.body)
            print(relative)
            for location in _SCHEMA_LOCATION.findall(response.body):
                todo.append(urljoin(url, location.decode()))
    print(f"{len(seen) - failed} files in {args.out}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
