"""Formatting rules shared by the renderers.

Each function turns one stored fact into the text that a reader sees, so that every renderer
shows numbers, list labels, elisions and amendments in the same way.
"""

from __future__ import annotations

from model.content import Amendment, Elision, ListBlock, ListItem
from model.provision import Provision
from model.render.options import RenderOptions


def number_label(provision: Provision) -> str:
    """Returns the provision's number as it is printed.

    The printed form is the bare number with its punctuation. The punctuation is taken from
    `punc_before` and `punc_after` when they are set, and an empty string suppresses it.
    Otherwise it is implied by the level: a full stop after a top-level provision and brackets
    for lower levels. A provision with no level, such as a part or a schedule, has none.

    Args:
        provision: The provision whose number is wanted.

    Returns:
        The printed number, or an empty string if the provision has none.
    """
    number = provision.number
    if not number:
        return ""
    level = provision.level
    if level is None:
        before, after = "", ""
    elif level == 1:
        before, after = "", "."
    else:
        before, after = "(", ")"
    if provision.punc_before is not None:
        before = provision.punc_before
    if provision.punc_after is not None:
        after = provision.punc_after
    return f"{before}{number}{after}"


def list_label(block: ListBlock, index: int, item: ListItem) -> str:
    """Returns the label of one item of a list.

    The label is the item's own `number_override` when the source gave one. Otherwise it is
    worked out from the list's type, start and decoration.

    Args:
        block: The list that holds the item.
        index: The position of the item in the list, counting from zero.
        item: The item to label.
    """
    raise NotImplementedError


def elision_text(elision: Elision) -> str:
    """Returns repealed text as dots, in the form used by legislation.gov.uk.

    Args:
        elision: The elision to show.
    """
    raise NotImplementedError


def amendment_marks(amendment: Amendment) -> tuple[str, str]:
    """Returns the opening and closing marks shown around an amendment.

    The marks are square brackets. When one change is split over several runs, only the first
    run carries the opening mark and only the last carries the closing mark.

    Args:
        amendment: The amendment run to mark.

    Returns:
        The opening and closing marks, as a pair.
    """
    raise NotImplementedError


def heading_level(provision: Provision, depth: int, options: RenderOptions) -> int:
    """Returns the heading level, from 1 to 6, for a provision.

    Args:
        provision: The provision to give a heading.
        depth: How many levels the provision is below the top of the output.
        options: The render options; `heading_base` gives the level at the top.
    """
    raise NotImplementedError


def visible(provision: Provision, options: RenderOptions) -> bool:
    """Returns whether the provision is shown under the region and variant options.

    Args:
        provision: The provision to test.
        options: The render options; `region` and `variants` decide what is shown.
    """
    raise NotImplementedError
