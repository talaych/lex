"""Ids and URIs for the provisions that are read from a PDF.

A PDF gives no ids, so each numbered provision, part, chapter and schedule is given the id that
CLML would give it, made from its printed number: `section-12`, `section-12-2-a`, `part-3`,
`schedule-2-paragraph-4`. `model.identity.provision_uri` turns an id into the `/id/` URI. The ids
keep the keys of `model.fingerprint` stable, so a lost or added number changes only the
provisions it concerns, and give the API something to find a provision by.

What the first-level provisions of an item are called depends on its kind: sections of an Act,
articles of an EU act, and regulations, articles or rules of an instrument, which the title says.
A provision with no number has no id, and nor does anything inside it.
"""

from __future__ import annotations

import re

from model.provision import ProvisionKind
from model.registry import Category

_NUMBER = re.compile(r"(?:^|\s)(\d+[A-Z]{0,2}|[IVXLC]+)$")
_ARABIC_ONLY = re.compile(r"[^0-9A-Za-z]")
_INSTRUMENT_WORDS = (("regulations", "regulation"), ("rules", "rule"), ("order", "article"))


def provision_word(category: Category | None, title: str) -> str:
    """Returns what the first-level provisions of an item are called in its ids.

    Args:
        category: The category of the item.
        title: The title of the item.

    Returns:
        `section` for primary legislation, `article` for EU-derived, and for secondary legislation
        the word that the title gives (`Regulations`, `Rules`, `Order`), or `regulation`.
    """
    if category is Category.EU_RETAINED:
        return "article"
    if category is not Category.SECONDARY:
        return "section"
    lowered = title.lower()
    return next((word for key, word in _INSTRUMENT_WORDS if key in lowered), "regulation")


def part_number(number: str) -> str | None:
    """Reads the number from the printed number of a part, chapter or schedule.

    Args:
        number: What the heading printed: `I`, `3`, `SCHEDULE 2`, `THE SCHEDULE`.

    Returns:
        The number in arabic figures (a roman numeral is converted), `` for a schedule that has
        no number because it is the only one, or None if it cannot be told, as for `FIRST
        SCHEDULE`.
    """
    match = _NUMBER.search(number.strip())
    if match is None:
        return (
            "" if number.strip().upper() in ("SCHEDULE", "THE SCHEDULE", "THE SCHEDULES") else None
        )
    token = match.group(1)
    return str(_roman(token)) if token.isalpha() and set(token) <= set("IVXLC") else token


def provision_id(
    kind: ProvisionKind,
    tag: str,
    number: str | None,
    parent: str | None,
    *,
    word: str,
    in_schedule: bool,
) -> str | None:
    """Returns the id of a part, chapter, schedule or numbered provision, or None.

    Args:
        kind: The kind of the provision.
        tag: Its tag: `Part`, `Chapter`, `Schedule`, or `P1` to `P5`.
        number: The number as the document prints it, or None.
        parent: The id of what holds it: the schedule or part that a part, chapter or paragraph
            is in, or the first-level provision that a sub-provision is in. None if it has none.
        word: What first-level provisions are called (`provision_word`).
        in_schedule: Whether a schedule is open, which makes first-level provisions paragraphs.

    Returns:
        The id, or None if the provision has no number, or its parent has no id.
    """
    if number is None:
        return None
    if kind is ProvisionKind.SCHEDULE:
        n = part_number(number)
        return None if n is None else f"schedule-{n}" if n else "schedule"
    if kind in (ProvisionKind.PART, ProvisionKind.CHAPTER):
        n = part_number(number)
        if n is None:
            return None
        name = "part" if kind is ProvisionKind.PART else "chapter"
        return f"{parent}-{name}-{n}" if parent else f"{name}-{n}"
    if kind is not ProvisionKind.PROVISION:
        return None
    token = _ARABIC_ONLY.sub("", number.removeprefix("Article"))
    if tag == "P1":
        if number.startswith("Article"):
            return f"article-{token}"
        if in_schedule:
            return f"{parent}-paragraph-{token}" if parent else None
        return f"{word}-{token}"
    return f"{parent}-{token}" if parent else None


def _roman(token: str) -> int:
    """Returns the value of an upper-case roman numeral."""
    values = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
    total = 0
    for char, following in zip(token, token[1:] + " "):
        total += (
            -values[char]
            if following in values and values[following] > values[char]
            else values[char]
        )
    return total
