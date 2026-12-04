"""The command line of the scraper.

    python -m scraper migrate                 create or update the state database
    python -m scraper snapshot                refresh the snapshot of the site's types
    python -m scraper discover|fetch|parse|index|run [options]

The stage commands take the scope (`--types`, `--years FIRST-LAST`, `--ids`, `--include-eu`),
`--limit`, and for `discover` and `run` the mode (`--mode full|listing|update`). `fetch` also takes
`--refresh-pdf`. Settings come from the environment (`Settings.from_env`).
"""

from __future__ import annotations

from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    """Runs a command.

    Args:
        argv: The arguments, without the program name. Defaults to `sys.argv[1:]`.

    Returns:
        The exit status: 0 on success, 1 if any item failed, 2 for a usage error.
    """
    raise NotImplementedError
