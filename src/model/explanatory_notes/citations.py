"""The provisions of an Act that the text of its HTML explanatory notes cites in words.

The pages of an HTML note carry no markup for a citation, so a passage that says `section 12` or
`paragraph 4 of Schedule 2` is read for them. A citation is a link of role `RefRole.INLINE`, as
the `CitationSubRef` elements of an XML note are.

What is read is a unit name and its numbers: `section 5`, `sections 5 to 7`, `sections 5, 6 and
8`, `section 12(3)(a)` (a link to `section/12`), `Schedule 2`, `Part 3`, `paragraph 4 of Schedule
2`, `Part 3 of Schedule 2` and `Chapter 2 of Part 3`. Nothing is guessed:

* A citation links only to a provision that the item has. The text of a note is mostly about the
  sections that the Act inserts into other Acts, so a number that the item does not have says
  nothing, and is not recorded as an unresolved link.
* A citation that the text carries on to another enactment is not the item's: `section 5 of the
  Finance Act 2014`, `section 2(1) of PACE`, `Schedule 3 to the 2003 Act`, `section 5 into that
  Act`. Only `of this Act` and `of the Act` leave it as the item's. A unit that follows `new`
  (`new section 62A`), or an amending verb a few words before it in the sentence (`section 4
  amends section 12`), or that is itself amended (`section 12 is amended`), or is the name of a
  notice (`a section 8 notice`), is one of another enactment.
* A `paragraph` or `chapter` with no Schedule or Part named is not read, nor is a row of a table.
  A `Part` with no Schedule named is not read in the commentary on a Schedule.
"""

from __future__ import annotations

import re
from collections.abc import Set as AbstractSet

from model.explanatory_notes.explanatory_note import JoinKind, ProvisionRef, RefRole
from model.explanatory_notes.passages import Passage
from model.identity import LegislationId
from model.render.text import content_lines

# A number: digits and up to three capital letters (`5`, `292A`), with the subdivisions that a
# citation may carry (`12(3)(a)`).
_NUMBER = r"\d+[A-Z]{0,3}(?:\([A-Za-z0-9]{1,4}\))*"
# A number, or two with `to` or a dash between them.
_RANGE = rf"{_NUMBER}(?:\s*(?:(?i:to)|[-–—])\s*{_NUMBER})?"
# One or more ranges, separated by a comma, `and` or `or`.
_ITEMS = rf"{_RANGE}(?:\s*(?:,|(?i:and)|(?i:or)|,\s*(?i:and))\s*{_RANGE})*"
# A unit name, in any case.
_WORD = r"(?i:sections?|schedules?|paragraphs?|parts?|chapters?)"
# A unit name and its numbers, then the Schedule or Part that holds it, if one is named.
_GROUP = rf"{_WORD}\s+{_ITEMS}(?:\s+(?i:of)\s+(?i:schedule|part)\s+\d+[A-Z]{{0,3}})?"
# Groups joined by a comma, `and` or `or` (`section 10 and Schedule 2`).
_CITATION = re.compile(rf"\b{_GROUP}(?:(?:\s*,|\s+(?i:and|or))\s+{_GROUP})*")
# The parts of one group.
_PARTS = re.compile(
    rf"(?P<word>{_WORD})\s+(?P<items>{_ITEMS})"
    r"(?:\s+(?i:of)\s+(?P<outer_word>(?i:schedule|part))\s+(?P<outer>\d+[A-Z]{0,3}))?"
)
_BASE = re.compile(r"\d+[A-Z]{0,3}")
_RANGE_PARTS = re.compile(rf"(?P<start>{_NUMBER})(?:\s*(?:(?i:to)|[-–—])\s*(?P<end>{_NUMBER}))?")
# What follows a citation that is not the item's: it goes on to another enactment (`of the Finance
# Act 2014`, `to the 2003 Act`; `of this Act` and `of the Act` leave it the item's), the unit is
# amended in another enactment (`section 12 is amended`), or it names a notice of another
# enactment (`a section 8 notice`). A bracketed title or a subsection may come before the `of`
# (`section 14 (determination of rent by tribunal) of the Housing Act 1988`).
_ELSEWHERE = re.compile(
    r"(?:\s*\([^()]*\))?(?:,\s+(?i:subsections?|paragraphs?)\s+\(\w+\)(?:\(\w+\))*)?"
    r"\s+(?i:of|to|into)(?:,|\s+(?!(?i:this|the)\s+Act\b)\S)"
    r"|\s+(?i:is|are)\s+(?i:amended|repealed|inserted|substituted|omitted|replaced|revoked)\b"
    r"|\s+(?i:notices?)\b"
)
# What comes before a unit that the Act amends in another enactment: `new` (`new section 62A`), or
# an amending verb a few words back in the same sentence (`section 4 amends section 12`).
_AMENDED = re.compile(
    r"\bnew\s+$|\b(?:amend|insert|substitut|omit|repeal|replac|modif|disappl|revok)\w*\b[^.;:]{0,40}$",
    re.IGNORECASE,
)


def citation_refs(
    text: str, item: LegislationId, known: AbstractSet[str], *, in_schedule: bool = False
) -> list[ProvisionRef]:
    """Returns the links that the text of a passage makes to the provisions of an item.

    Args:
        text: The text of the passage, one paragraph a line.
        item: The Act that the notes belong to.
        known: The `/id/` URIs of the provisions of the Act, as held in `Provision.uri`.
        in_schedule: Whether the passage is commentary on a Schedule, where a `Part` with no
            Schedule named is most often one of that Schedule's, and is not read.

    Returns:
        A link of kind `JoinKind.EXPLICIT` and role `RefRole.INLINE` for each distinct citation of
        a provision that the item has, in order of appearance. A range is one link.
    """
    base = item.id_uri
    found: dict[tuple[str, str | None], ProvisionRef] = {}
    for line in text.splitlines():
        if " | " in line:
            continue
        for match in _CITATION.finditer(line):
            if _AMENDED.search(line[: match.start()]) or _ELSEWHERE.match(line, match.end()):
                continue
            for word, items, outer_word, outer in _groups(match.group(0)):
                for start, end in _ranges(items):
                    if in_schedule and word == "part" and outer_word is None:
                        continue
                    uri = _address(base, word, start, outer_word, outer)
                    last = _address(base, word, end, outer_word, outer) if end else None
                    if uri in known and (end is None or last in known):
                        found.setdefault(
                            (uri, last),
                            ProvisionRef(
                                uri=uri,
                                end=last,
                                via=JoinKind.EXPLICIT,
                                role=RefRole.INLINE,
                                resolved=uri,
                                resolved_end=last,
                                raw=match.group(0),
                            ),
                        )
    return list(found.values())


def passage_text(passage: Passage) -> str:
    """Returns the text of a passage that is read for citations: its content, without its heading."""
    return "\n".join(content_lines(passage.provision.content))


def _groups(citation: str) -> list[tuple[str, str, str | None, str | None]]:
    """Splits a citation into its groups: the unit name, the numbers, and the holder if named."""
    out = []
    for group in _PARTS.finditer(citation):
        word = group.group("word").lower().rstrip("s")
        outer_word = group.group("outer_word")
        out.append(
            (
                word,
                group.group("items"),
                outer_word.lower() if outer_word else None,
                group.group("outer"),
            )
        )
    return out


def _ranges(items: str) -> list[tuple[str, str | None]]:
    """Returns the first and last number of each range in a list, without subdivisions."""
    out = []
    for found in _RANGE_PARTS.finditer(items):
        start, end = found.group("start"), found.group("end")
        out.append((_number(start), _number(end) if end else None))
    return out


def _number(value: str) -> str:
    """Returns the number of a citation without its subdivisions: `12(3)(a)` is `12`."""
    return _BASE.match(value).group(0)  # type: ignore[union-attr]


def _address(
    base: str, word: str, number: str, outer_word: str | None, outer: str | None
) -> str | None:
    """Returns the `/id/` URI that a unit and its holder name, or None if it names no unit."""
    match (word, outer_word):
        case ("section" | "schedule", None):
            return f"{base}/{word}/{number}"
        case ("part", None):
            return f"{base}/part/{number}"
        case ("part" | "paragraph", "schedule"):
            return f"{base}/schedule/{outer}/{word}/{number}"
        case ("chapter", "part"):
            return f"{base}/part/{outer}/chapter/{number}"
    return None
