"""Choice of how to read a PDF: from its text layer, or from a vision model's transcription.

`choose_route` makes the choice from the first pages of the PDF and the item's metadata. How
readily a model is used is the `TranscriptionPolicy`:

* `ONLY_UNUSABLE_TEXT` uses the text layer whenever there is one that belongs to the item, and a
  model only for a PDF with no usable text.
* `ALL_SCANNED` uses the text layer only for a PDF typeset digitally, and a model for every scan,
  whatever recognition layer it carries.

A route gives the kind of source it produces. `SourceKind.supersedes` then settles whether that
result may replace one already held, so changing the policy upgrades results and a later return
to `ONLY_UNUSABLE_TEXT` does not undo them.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import NamedTuple

from model.legislation import LegislationMetadata, SourceKind
from model.pdf.chunks import SOFT_HYPHEN
from model.pdf.extract import Page

# The pages read to decide, from the start of the PDF.
PROBE_PAGES = 3
# The PDF has text if its probe pages hold at least this many characters in all.
MIN_CHARS = 100
# Its text belongs to the item if at least this share of the title's words are on the first two
# pages.
MIN_TITLE_RECALL = 0.5
_TITLE_PAGES = 2
_SMALL_WORDS = frozenset({"the", "of", "and", "a", "in"})


class TranscriptionPolicy(StrEnum):
    """How readily a vision model transcribes a PDF in place of reading its text layer."""

    ONLY_UNUSABLE_TEXT = "only_unusable_text"
    ALL_SCANNED = "all_scanned"


class Route(StrEnum):
    """How a PDF is read."""

    TEXT = "text"
    VISION = "vision"

    @property
    def source_kind(self) -> SourceKind:
        """Returns the kind of source that this route produces."""
        return SourceKind.PDF_TEXT if self is Route.TEXT else SourceKind.PDF_VISION


class Decision(NamedTuple):
    """A route and the reason for it, for the log."""

    route: Route
    reason: str


def choose_route(
    pages: list[Page], metadata: LegislationMetadata, policy: TranscriptionPolicy
) -> Decision:
    """Chooses how to read a PDF.

    Args:
        pages: The first pages of the PDF, from `model.pdf.extract.read_pages`. Only the first
            `PROBE_PAGES` are looked at.
        metadata: The metadata of the item, whose title the PDF's text is checked against.
        policy: How readily a model is used.

    Returns:
        The route, with the reason.
    """
    probe = pages[:PROBE_PAGES]
    chars = sum(len(line.text) for page in probe for line in page.lines)
    if chars < MIN_CHARS:
        return Decision(Route.VISION, "no text layer")
    recall = _title_recall(probe[:_TITLE_PAGES], metadata.title)
    if recall < MIN_TITLE_RECALL:
        return Decision(Route.VISION, f"the text does not match the title (recall {recall:.2f})")
    if policy is TranscriptionPolicy.ALL_SCANNED and any(page.scanned for page in probe):
        return Decision(Route.VISION, "scanned pages, and every scan is transcribed")
    return Decision(Route.TEXT, "text layer")


def _words(text: str) -> list[str]:
    """Returns the lower-case alphanumeric words of the text."""
    return re.findall(r"[a-z0-9]+", text.lower().replace(SOFT_HYPHEN, ""))


def _title_recall(pages: list[Page], title: str) -> float:
    """Returns the share of the title's words that are in the text of the pages."""
    present = set(_words(" ".join(line.text for page in pages for line in page.lines)))
    wanted = [w for w in _words(title) if w not in _SMALL_WORDS]
    return sum(w in present for w in wanted) / len(wanted) if wanted else 1.0
