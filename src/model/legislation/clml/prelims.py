"""The facts that the prelims of a CLML document print, for the metadata that the block lacks.

The prelims are the title page: the `PrimaryPrelims` of an Act or the `SecondaryPrelims` of an
instrument. The metadata block usually holds what they print, but not always:

* The long title of an Act is in `dc:description` of older items only. The prelims' `LongTitle`
  holds it for every item, as the site shows it.
* An instrument prints its laying and coming into force as `LaidDate` and `ComingIntoForce`
  elements. The metadata has them as `ukm:Laid` and `ukm:ComingIntoForce` for most instruments, and
  has none for the rest.

`find_prelims` finds the element, `long_title` reads the long title, and `printed_dates` reads the
laying and coming into force. A date is read only where the text holds a whole one (day, month and
year, with the time of day that can come before it). What an instrument prints about its coming
into force that is not one date (`Coming into force in accordance with article 1(2)`, or dates
that apply to different provisions) is kept as text.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import TYPE_CHECKING, NamedTuple

from model.clml.xml import LEGISLATION, local
from model.legislation.legislation import Laid, LaidBefore, Moment

if TYPE_CHECKING:
    from collections.abc import Iterator

    from lxml.etree import _Element

_MONTHS = {
    name: number
    for number, name in enumerate(
        (
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ),
        1,
    )
}
# A whole date, with the time that can come before it: `at 2.30 p.m. on 26th March 2020`,
# `9.30 a.m. on 8th December 2009`, `at 17.38 hours on 4 July 2019`, `21 August 2020`.
_DATE = re.compile(
    r"(?:(?:at\s+)?(?P<hour>\d{1,2})[.:](?P<minute>\d{2})\s*"
    r"(?:(?P<half>[ap])\.?m\.?|hours)\s+on\s+)?"
    r"(?<!\d)(?P<day>\d{1,2})\s*(?:st|nd|rd|th)?\s+(?P<month>[A-Za-z]+),?\s+(?P<year>\d{4})\b",
    re.IGNORECASE,
)
# The label of a `LaidDate` that gives a laying, and the words that name the body laid before.
_LAID = re.compile(r"^\s*laid\s+before\s+(?P<body>.*)$", re.IGNORECASE | re.DOTALL)
_BODIES = (
    ("scottish parliament", LaidBefore.SCOTTISH_PARLIAMENT),
    ("northern ireland assembly", LaidBefore.NORTHERN_IRELAND_ASSEMBLY),
    ("national assembly for wales", LaidBefore.WELSH_ASSEMBLY),
    ("senedd", LaidBefore.WELSH_PARLIAMENT),
    ("welsh parliament", LaidBefore.WELSH_PARLIAMENT),
    ("parliament", LaidBefore.UK_PARLIAMENT),
    ("house of commons", LaidBefore.UK_PARLIAMENT),
    ("house of lords", LaidBefore.UK_PARLIAMENT),
)
# What the prelims of a repealed item print in place of its text.
_PLACEHOLDER = re.compile(r"[\s.]*")
# The label of a `ComingIntoForce` that has nothing more to say than the date after it.
_PLAIN_LABEL = re.compile(r"coming\s+into\s+(?:force|operation)", re.IGNORECASE)


class PrintedDates(NamedTuple):
    """The laying and the coming into force that the prelims of an instrument print."""

    laid: list[Laid]
    coming_into_force: list[Moment]
    # The printed statement of the coming into force, when it is not one date that was read:
    # words that give no date, or dates that apply to different provisions.
    coming_into_force_text: str | None


def find_prelims(container: _Element | None) -> _Element | None:
    """Returns the prelims element of a class container (`Primary`, `Secondary`...), or None."""
    if container is None:
        return None
    return next((c for c in container if local(c).endswith("Prelims")), None)


def long_title(prelims: _Element | None) -> str | None:
    """Returns the text of the prelims' `LongTitle`, or None if it has none.

    The text of the inline elements inside it is included. An item whose text has been repealed
    prints dots, or nothing, in place of the long title, and has none.
    """
    if prelims is None:
        return None
    node = prelims.find(LEGISLATION + "LongTitle")
    return None if node is None else real_text(_text(node))


def real_text(text: str | None) -> str | None:
    """Returns the text, or None if it is blank or only the dots that mark repealed text."""
    return None if text is None or _PLACEHOLDER.fullmatch(text) else text


def printed_dates(prelims: _Element | None) -> PrintedDates:
    """Reads the laying and the coming into force from the prelims of an instrument.

    A `LaidDate` gives a laying if it says `Laid before` a body and holds a date. The other
    `LaidDate` elements are for other steps, such as approval by a synod. Every date in a
    `ComingIntoForce` is read, in the order printed. The statement is kept as text unless it is
    one date.

    Args:
        prelims: The prelims element, or None.

    Returns:
        The dates and statement; empty if there are none.
    """
    laid: list[Laid] = []
    in_force: list[Moment] = []
    statements: list[str] = []
    for node in () if prelims is None else prelims:
        name = local(node)
        if name == "LaidDate":
            label = _LAID.match(_child(node, "Text"))
            moment = _first_moment(_child(node, "DateText"))
            if label and moment:
                laid.append(Laid(moment=moment, laid_before=_body(label.group("body"))))
        elif name == "ComingIntoForce":
            statement = _text(node, " ")
            in_force.extend(m for m in _moments(statement) if m not in in_force)
            if not _is_plain_date(node):
                statements.append(statement)
    return PrintedDates(laid, in_force, real_text("; ".join(statements)))


def _is_plain_date(node: _Element) -> bool:
    """Reports whether a `ComingIntoForce` says only `Coming into force` and one date."""
    if node.find(LEGISLATION + "ComingIntoForceClauses") is not None:
        return False
    when = _child(node, "DateText")
    leftover = re.sub(r"\b(?:at|on)\b|\W", "", _DATE.sub("", when), flags=re.IGNORECASE)
    return (
        bool(_PLAIN_LABEL.fullmatch(_child(node, "Text")))
        and len(list(_moments(when))) == 1
        and not leftover
    )


def _text(node: _Element, separator: str = "") -> str:
    """Returns all the text inside an element, with runs of white space made single spaces.

    The `separator` goes between the texts of the elements inside. A statement of dates needs a
    space there, so that a number that ends one text does not run into the day of the next.
    """
    return " ".join(separator.join(node.itertext()).split())


def _child(node: _Element, name: str) -> str:
    """Returns the text of the child `name`, or an empty string if there is none."""
    child = node.find(LEGISLATION + name)
    return "" if child is None else _text(child, " ")


def _body(words: str) -> LaidBefore | None:
    """Returns the body that the words after `Laid before` name, or None if none is known."""
    lowered = words.lower()
    return next((body for name, body in _BODIES if name in lowered), None)


def _first_moment(text: str) -> Moment | None:
    """Returns the first whole date in the text, or None."""
    return next(_moments(text), None)


def _moments(text: str) -> Iterator[Moment]:
    """Yields each whole date in the text, with its time of day if it states one."""
    for match in _DATE.finditer(text):
        month = _MONTHS.get(match.group("month").lower())
        if month is None:
            continue
        try:
            date = dt.date(int(match.group("year")), month, int(match.group("day")))
        except ValueError:
            continue
        time = None
        if match.group("hour"):
            hour, minute = int(match.group("hour")), int(match.group("minute"))
            if match.group("half"):
                hour = hour % 12 + (12 if match.group("half").lower() == "p" else 0)
            time = dt.time(hour, minute) if hour < 24 and minute < 60 else None
        yield Moment(date=date, time=time)
