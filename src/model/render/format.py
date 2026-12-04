"""Formatting rules shared by the renderers."""

from __future__ import annotations

from model.content import Amendment, Elision, ListBlock, ListItem
from model.provision import Provision
from model.render.options import RenderOptions


def number_label(provision: Provision) -> str:
    """The provision's number as printed: the bare number with its punctuation, taken from
    `punc_before`/`punc_after` when given and otherwise implied by the level (a full stop after
    a top-level provision, brackets for lower levels)."""
    raise NotImplementedError


def list_label(block: ListBlock, index: int, item: ListItem) -> str:
    """The label of the `index`th item of a list: the item's own label when the source gave one,
    otherwise computed from the list's type, start and decoration."""
    raise NotImplementedError


def elision_text(elision: Elision) -> str:
    """Repealed text as dots, in the form used by legislation.gov.uk."""
    raise NotImplementedError


def amendment_marks(amendment: Amendment) -> tuple[str, str]:
    """The opening and closing marks shown around an amendment (square brackets). Only the
    first and last run of one change carry them."""
    raise NotImplementedError


def heading_level(provision: Provision, depth: int, options: RenderOptions) -> int:
    """The heading level (1-6) for a provision `depth` levels below the top of the output."""
    raise NotImplementedError


def visible(provision: Provision, options: RenderOptions) -> bool:
    """Whether the provision is shown under the region and variant options."""
    raise NotImplementedError
