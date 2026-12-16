"""The register of known failures: items that a stage fails on because of their source.

A few items cannot be processed whatever the scraper does: the site returns an error for them, a
file is corrupt, or an item has neither text nor PDF. The register, `known_failures.toml`, lists
them so that a run does not report them as failures each time. A person keeps the file; no run
ever adds to it or removes from it.

An entry names an item, a stage, and a piece of the error text. Every run still processes a
registered item. If the stage fails on it with an error that holds the entry's text, the failure
is counted as known and does not fail the run. Any other error is a failure as usual. If the stage
succeeds on the item, the run says that the entry can be removed.
"""

from __future__ import annotations

import datetime as dt
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from model.identity import LegislationId

REGISTER = Path(__file__).with_name("known_failures.toml")

# The names that the stages give themselves in the log and to `Runner._loop`.
Stage = Literal[
    "fetch", "transcribe", "parse", "index", "fetch notes", "parse notes", "index notes"
]


class KnownFailure(BaseModel):
    """One entry: a stage that fails on an item, and why."""

    model_config = ConfigDict(frozen=True)

    item: str  # the path of the item, as `LegislationId.path`
    stage: Stage
    error: str = Field(min_length=1)  # text that the failure's error holds
    reason: str = Field(min_length=1)  # for the reader: what is wrong at the source
    reported: str | dt.date | None = None  # for the reader: where or when it was reported

    @field_validator("item")
    @classmethod
    def _is_an_item(cls, value: str) -> str:
        if LegislationId.parse(value).path != value:
            raise ValueError(f"{value!r} is not the path of an item")
        return value


class KnownFailures:
    """The entries of the register, looked up by item and stage."""

    def __init__(self, entries: list[KnownFailure] | None = None) -> None:
        self._entries: dict[tuple[str, str], list[KnownFailure]] = {}
        for entry in entries or []:
            self._entries.setdefault((entry.item, entry.stage), []).append(entry)

    def has(self, item: LegislationId, stage: str) -> bool:
        """Returns whether the register has an entry for the stage on the item."""
        return (item.path, stage) in self._entries

    def match(self, item: LegislationId, stage: str, error: str) -> KnownFailure | None:
        """Returns the entry that a failure matches, or None if it is not a known failure.

        Args:
            item: The item that failed.
            stage: The stage that failed.
            error: The error text that the failure recorded.
        """
        for entry in self._entries.get((item.path, stage), ()):
            if entry.error in error:
                return entry
        return None


def load(path: Path = REGISTER) -> KnownFailures:
    """Reads the register.

    Args:
        path: The TOML file, with one `[[failure]]` table for each entry.

    Returns:
        The entries.

    Raises:
        ValueError: If the file is not valid TOML or an entry is invalid. It stops a run before it
            starts work, since an entry that cannot be read would count a failure as new.
    """
    try:
        data = tomllib.loads(path.read_text())
        return KnownFailures([KnownFailure.model_validate(e) for e in data.get("failure", [])])
    except (tomllib.TOMLDecodeError, ValueError) as error:
        raise ValueError(f"{path.name}: {error}") from error
