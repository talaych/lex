"""The dates that an instrument prints on its first page, for an item whose metadata has none.

An instrument prints when it was made, laid and came into force in a block under its title:

    Made - - - - 19th August 2015
    Laid before Parliament 21st August 2015
    Coming into force 1st September 2015

legislation.gov.uk records these dates in the metadata of an item that has CLML text, and not in
that of an item that has only a PDF. `printed_dates` reads them from the prelims of such an item.
A Northern Ireland order before 1974 gives the date it was made in its heading instead
(`ORDER, DATED 28TH JUNE 1963, MADE BY THE MINISTRY OF ...`). A date is read only where a label is
followed by a whole date (day, month and year); a date that
the PDF's text layer has broken up (`Made 4` with `th June 2007` on another line), or one that is
not a date (`with immediate effect`), is left out.
"""

from __future__ import annotations

import datetime as dt
import re

from model.legislation.legislation import Dates, Laid, LaidBefore, Moment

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
# Dot and dash leaders, and the cell separators that a text layer can make of them.
_LEADERS = re.compile(r"(?:\s*[|.\-–—]\s*){2,}|\s\|\s|\s+")
# A date, with the time of day that can come before it (`at 07.24 a.m. on`, `at 17.38 hours on`).
_DATE = re.compile(
    r"(?:at\s+(?P<hour>\d{1,2})[.:](?P<minute>\d{2})\s*(?:(?P<half>[ap])\.?m\.?|hours)\s+on\s+)?"
    r"(?P<day>\d{1,2})\s?(?:st|nd|rd|th)?\s+(?P<month>[A-Za-z]+),?\s+(?P<year>\d{4})\b",
    re.IGNORECASE,
)
# The heading of a Northern Ireland order before 1974, which gives the date it was made:
# `REGULATIONS, DATED 2ND JULY, 1948, MADE BY THE MINISTRY OF ...`.
_DATED_MADE = re.compile(r"\bdated\s+(?P<date>.{8,40}?),?\s+made\s+by\b", re.IGNORECASE)
_LABEL = re.compile(
    r"\b(?P<made>Made)\b"
    r"|\b(?P<laid>Laid\s+before\s+(?P<body>(?:the\s+)?[A-Z][A-Za-z ]*?))\s*(?=at\s|\d)"
    r"|\b(?P<cif>Coming\s+into\s+(?:force|operation))\b",
    re.IGNORECASE,
)
# The body that a document is laid before, from the words after `Laid before`.
_BODIES = (
    ("scottish parliament", LaidBefore.SCOTTISH_PARLIAMENT),
    ("northern ireland assembly", LaidBefore.NORTHERN_IRELAND_ASSEMBLY),
    ("national assembly for wales", LaidBefore.WELSH_ASSEMBLY),
    ("senedd", LaidBefore.WELSH_PARLIAMENT),
    ("welsh parliament", LaidBefore.WELSH_PARLIAMENT),
    ("parliament", LaidBefore.UK_PARLIAMENT),
    ("house of commons", LaidBefore.UK_PARLIAMENT),
)
# What can stand between the label and the date, or between dates: bars, dots and dashes.
_FILLER = " |.-–—,:;"
# The block is near the top of the first page.
_REACH = 3000


def printed_dates(text: str) -> Dates | None:
    """Reads the made, laid and coming-into-force dates from the start of an instrument's text.

    Args:
        text: The text of the prelims, in reading order.

    Returns:
        The dates, with `printed` set, or None if no date was found. Each label takes the one
        whole date that follows it: a later date in the same span is that of something else (an
        earlier order that the text goes on to cite).
    """
    flat = _LEADERS.sub(" ", text[:_REACH])
    labels = list(_LABEL.finditer(flat))
    found: list[tuple[re.Match[str], Moment]] = []
    waiting: list[re.Match[str]] = []  # labels whose dates follow the next label
    for i, label in enumerate(labels):
        end = labels[i + 1].start() if i + 1 < len(labels) else min(len(flat), label.end() + 200)
        span = flat[label.end() : end]
        moment = _first_date(span)
        if moment is None:
            waiting.append(label)
            if span.strip(_FILLER):  # the run of labels ends with no date after it
                # The text layer can put the dates ahead of their labels.
                before = _dates_before(flat[: waiting[0].start()])
                if len(waiting) >= 2 and len(before) == len(waiting):
                    found.extend(zip(waiting, before, strict=True))
                waiting.clear()
            continue
        # Labels set side by side (`Made - - - Coming into force -`) are followed by their dates
        # one after the other.
        row = _dates_in_row(span)
        if waiting and len(row) == len(waiting) + 1:
            found.extend(zip([*waiting, label], row, strict=True))
        else:
            found.append((label, moment))
        waiting.clear()
    made: Moment | None = None
    laid: list[Laid] = []
    coming_into_force: list[Moment] = []
    for label, moment in found:
        if label.group("made") and made is None:
            made = moment
        elif label.group("laid"):
            laid.append(Laid(moment=moment, laid_before=_body(label.group("body"))))
        elif label.group("cif") and moment not in coming_into_force:
            coming_into_force.append(moment)
    if made is None and (dated := _DATED_MADE.search(flat)):
        made = _first_date(dated.group("date"))
    if made is None and not laid and not coming_into_force:
        return None
    return Dates(made=made, laid=laid, coming_into_force=coming_into_force, printed=True)


def _dates_before(text: str) -> list[Moment]:
    """Returns the whole dates that end a text, one after the other with only filler between."""
    out: list[Moment] = []
    position = len(text)
    for match in reversed(list(_DATE.finditer(text))):
        if text[match.end() : position].strip(_FILLER):
            break
        moment = _moment(match)
        if moment is None:
            break
        out.append(moment)
        position = match.start()
    return out[::-1]


def _dates_in_row(span: str) -> list[Moment]:
    """Returns the whole dates that open a span, one after the other with only filler between."""
    out: list[Moment] = []
    position = 0
    for match in _DATE.finditer(span):
        if span[position : match.start()].strip(_FILLER):
            break
        moment = _moment(match)
        if moment is None:
            break
        out.append(moment)
        position = match.end()
    return out


def _first_date(span: str) -> Moment | None:
    """Returns the date that opens a label's span, or None if the span does not open with one."""
    match = _DATE.search(span)
    if match is None or span[: match.start()].strip(" ,:;"):
        return None
    return _moment(match)


def _moment(match: re.Match[str]) -> Moment | None:
    """Makes a moment of a date match, or None if it is not a real date."""
    month = _MONTHS.get(match.group("month").lower())
    if month is None:
        return None
    try:
        date = dt.date(int(match.group("year")), month, int(match.group("day")))
    except ValueError:
        return None
    time = None
    if match.group("hour"):
        hour = int(match.group("hour"))
        if match.group("half"):
            hour = hour % 12 + (12 if match.group("half").lower() == "p" else 0)
        minute = int(match.group("minute"))
        time = dt.time(hour, minute) if hour < 24 and minute < 60 else None
    return Moment(date=date, time=time)


def _body(words: str) -> LaidBefore | None:
    """Returns the body named after `Laid before`, or None if it is not one that is known."""
    lowered = words.lower()
    return next((body for name, body in _BODIES if name in lowered), None)
