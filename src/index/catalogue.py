"""The catalogue: the items of the index, and how a title or a citation finds one.

A document record holds an item's path, title, year, category, source and alternative numbers.
`Snapshot` keeps them all in memory, so that a title, a chapter or a serial number is answered with
dictionary lookups, with no call to the index. The API reads the records when it starts, and the
index build reads them once, to resolve the enabling legislation that an instrument names
(`Snapshot.parent`).

A title is compared by its words, without case, accents, punctuation, a leading `the`, a trailing
year or the suffix that the site adds to an item that is repealed or revoked.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from typing import Any, NamedTuple

from qdrant_client import QdrantClient, models

from model.identity import LegislationId

# The payload fields that the catalogue reads from a document record, and how many records one
# page of a scroll holds.
FIELDS = ["item", "title", "year", "category", "source_kind", "alt_numbers"]
PAGE = 5000
DOCUMENTS = models.Filter(
    must=[models.FieldCondition(key="kind", match=models.MatchValue(value="document"))]
)

# Serial-numbered types that share the S.I. number series: a UK, Welsh or Northern Ireland
# instrument is one S.I. number, and the site redirects between them.
SI_SERIES = ("uksi", "wsi", "nisi")

# Which of several items with one title is the parent: Acts before instruments.
_PARENT_ORDER = (
    "ukpga nia asp anaw asc mwa ukcm ukppa nisi apni aep apgb aosp aip gbla ukla mnia uksi ssi wsi"
    " nisr uksro nisro".split()
)


class Entry(NamedTuple):
    """What the catalogue holds of an item."""

    item: str  # the path, such as `ukpga/2006/46`
    title: str | None
    year: int | None  # a calendar year, also for a regnal Act
    category: str | None
    source: str | None
    alts: tuple[str, ...]  # `W:2`, `NI:3`: numbers in other series

    @property
    def type(self) -> str:
        """The type code, such as `ukpga`."""
        return self.item.split("/", 1)[0]

    @property
    def number(self) -> str:
        """The chapter or registered number."""
        return self.item.rsplit("/", 1)[-1]


_NOT_WORD = re.compile(r"[^a-z0-9]+")


def words(text: str) -> list[str]:
    """Returns the lower-case words of a text: no accents, apostrophes or punctuation."""
    text = text.casefold().replace("&", " and ")
    if not text.isascii():
        text = unicodedata.normalize("NFKD", text)
        text = "".join(c for c in text if not unicodedata.combining(c))
    return _NOT_WORD.sub(" ", text.replace("'", "").replace("\u2019", "").replace("`", "")).split()


_SUFFIX = re.compile(r"(?:\s*\((?:repealed|revoked|expired|spent)[^)]*\))+\s*$", re.IGNORECASE)
_TITLE_YEAR = re.compile(r"^[12]\d{3}$")


def title_key(title: str) -> tuple[str, int | None]:
    """Returns a title's key, and the year that it ends with.

    The key is the title's words without a leading `the`, a trailing year and the suffix that the
    site adds to an item that is repealed or revoked.
    """
    parts = words(_SUFFIX.sub("", title))
    if parts and parts[0] == "the":
        parts = parts[1:]
    year = None
    if len(parts) > 1 and _TITLE_YEAR.match(parts[-1]):
        year = int(parts.pop())
    return " ".join(parts), year


# The first letters of each monarch's name as the paths and the citations write it.
_MONARCHS = (
    ("geo", "geo"),
    ("vic", "vict"),
    ("edw", "edw"),
    ("wil", "will"),
    ("eli", "eliz"),
    ("ann", "ann"),
    ("hen", "hen"),
    ("cha", "cha"),
    ("ja", "ja"),
    ("mar", "mar"),
    ("ric", "ric"),
    ("sess", "sess"),
)


def regnal_words(words: Iterable[str]) -> tuple[str, ...]:
    """Returns the words of a regnal citation in the form of an item path's.

    `22 and 23 Geo. 5` and the path `Geo5/22-23` both give `22 23 geo 5`: the joining `and`s are
    dropped and a monarch's name is cut to the letters that the path uses.
    """
    out = []
    for word in words:
        if word == "and":
            continue
        for start, name in _MONARCHS:
            if word.startswith(start) and word.isalpha():
                word = name
                break
        out.append(word)
    return tuple(out)


def path_regnal(path: str) -> tuple[str, ...] | None:
    """Returns the regnal words of an item path, such as `Geo4and1Will4/11/39`, or None."""
    parts = path.split("/")
    if len(parts) != 4:
        return None
    return regnal_words([*parts[2].split("-"), *re.findall(r"[A-Za-z]+|\d+", parts[1].lower())])


class Snapshot:
    """The items of the index, with the lookups that answer a citation or a title."""

    def __init__(self, rows: Iterable[dict[str, Any]]) -> None:
        self.items: dict[str, Entry] = {}
        self._titles: dict[str, list[Entry]] = defaultdict(list)
        # Regnal-era items by their type, calendar year and number, which is how a citation such
        # as `1931 c. 4` names them, and by their regnal citation and number.
        self._calendar: dict[tuple[str, int, str], list[Entry]] = defaultdict(list)
        self._regnal: dict[tuple[tuple[str, ...], str], list[Entry]] = defaultdict(list)
        for row in rows:
            alts = tuple(a for a in row.get("alt_numbers", ()) if a[:2] in ("W:", "NI"))
            entry = Entry(
                row["item"],
                row.get("title"),
                row.get("year"),
                sys.intern(row["category"]) if row.get("category") else None,
                sys.intern(row["source_kind"]) if row.get("source_kind") else None,
                alts,
            )
            self.items[entry.item] = entry
            if entry.title:
                self._titles[title_key(entry.title)[0]].append(entry)
            regnal = path_regnal(entry.item)
            if regnal is not None:
                self._regnal[(regnal, entry.number)].append(entry)
                if entry.year is not None:
                    self._calendar[(entry.type, entry.year, entry.number)].append(entry)

    def cited(self, types: Iterable[str], year: int, number: str) -> list[Entry]:
        """Returns the items of the types with this year and number, in the order of the types."""
        found = []
        for type_ in types:
            entry = self.items.get(f"{type_}/{year}/{number}")
            if entry:
                found.append(entry)
            found.extend(self._calendar.get((type_, year, number), ()))
        return found

    def regnal(self, words: tuple[str, ...], number: str) -> list[Entry]:
        """Returns the items cited by regnal year and chapter."""
        return list(self._regnal.get((words, number), ()))

    def titled(self, text: str, *, any_year: bool = False) -> list[Entry]:
        """Returns the items whose title is the text, latest first.

        A title may be given without its year, which gives every year. With `any_year` a year in
        the text is ignored.
        """
        key, year = title_key(text)
        found = self._titles.get(key, [])
        if year is not None and not any_year:
            found = [e for e in found if title_key(e.title or "")[1] == year]
            if not found:  # a title that has digits at its end but no year
                found = [e for e in self._titles.get(f"{key} {year}", [])]
        return sorted(found, key=lambda e: (-(e.year or 0), e.item))

    def parent(self, title: str) -> str | None:
        """Returns the path of the Act or instrument that a title and year name, or None.

        An item whose own title has no year is found by its year. Where several items have the
        title, an Act comes before an instrument.
        """
        found = [e for e in self.titled(title) if e.category != "eu"]
        year = title_key(title)[1]
        if not found and year is not None:
            found = [e for e in self.titled(title, any_year=True) if e.year == year]
            found = [e for e in found if e.category != "eu"]
        if not found:
            return None
        order = {t: n for n, t in enumerate(_PARENT_ORDER)}
        return min(found, key=lambda e: order.get(e.type, len(order))).item

    def canonical(self, path: str) -> str:
        """Returns the path of the item that a path stands for, or the path if there is none.

        A link to a regnal-era Act is written with its calendar year, which an alias names.
        """
        found = self.aliases(path)
        return found[0].item if len(found) == 1 else path

    def aliases(self, path: str) -> list[Entry]:
        """Returns the items that a path that names no item stands for.

        The site redirects the calendar year of a regnal-era Act (`ukpga/1931/4` for
        `ukpga/Geo5/22-23/4`) and the number of a UK, Welsh or Northern Ireland instrument
        under a type that does not hold it (`uksi/2020/16` for `wsi/2020/16`).
        """
        try:
            identity = LegislationId.parse(path)
        except ValueError:
            return []
        year = identity.calendar_year
        if identity.path in self.items or year is None:
            return []
        found = list(self._calendar.get((identity.type, year, identity.number), ()))
        if identity.type in SI_SERIES:
            others = [t for t in SI_SERIES if t != identity.type]
            found.extend(self.cited(others, year, identity.number))
        return found


def read(client: QdrantClient, collection: str) -> Snapshot:
    """Reads the catalogue from the document records of a collection or an alias."""
    rows: list[dict[str, Any]] = []
    position = None
    while True:
        points, position = client.scroll(
            collection,
            scroll_filter=DOCUMENTS,
            limit=PAGE,
            offset=position,
            with_payload=FIELDS,
            with_vectors=False,
        )
        rows.extend(p.payload for p in points if p.payload)
        if position is None:
            return Snapshot(rows)
