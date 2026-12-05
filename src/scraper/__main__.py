"""Runs the scraper command line with `python -m scraper`."""

import sys

from scraper.cli import main

if __name__ == "__main__":
    sys.exit(main())
