"""Finding an item from how it is cited or named: "2006 c. 46", "S.I. 2015/1810", "Children Act 1989".

The index holds a document record for every item. `Catalogue` reads the identity and title of
every one of them into memory, so that a citation or a title is answered with dictionary lookups,
with no call to the index and no embedding. The catalogue is read when the API starts and read
again, in the background, when it is old.

A query is read as one of these, in order:

* a path or a legislation.gov.uk address, such as `ukpga/2006/46` (`path`);
* a citation (`citation`): a chapter (`2006 c. 46`, `22 & 23 Geo. 5 c. 4`, `c. 46 of 2006`,
  `2016 c. 5 (N.I.)`), a serial number (`S.I. 2015/1810`, `SSI 2002 No. 59`, `S.I. 2020/16 (W. 7)`,
  `S.R. 1997 No. 12`), or a type code (`2018 asp 8`, `2014 anaw 5`);
* a title (`title`), compared without case, punctuation, a leading `the` or the suffix that the
  site adds to a repealed or revoked item, and with or without its year.

Any of these can start with the provision it names (`section 3 of`, `reg. 4 of`) or end with it
(`Children Act 1989 s. 17`). If nothing matches exactly, the title search is run and its results
are returned as `search` matches, which are not a resolution.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sys
import time
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

from pydantic import BaseModel, Field
from qdrant_client import AsyncQdrantClient, models

from api import outline
from index.reader import Filters, Searcher
from model.identity import LegislationId
from model.registry import REGISTRY

if TYPE_CHECKING:
    from api.documents import Documents

logger = logging.getLogger(__name__)

# How old the catalogue may be before it is read again.
_MAX_AGE = 3600.0
_PAGE = 5000
_FIELDS = ["item", "title", "year", "category", "source_kind", "alt_numbers"]

# Serial-numbered types that share the S.I. number series: a UK, Welsh or Northern Ireland
# instrument is one S.I. number, and the site redirects between them.
_SI_SERIES = ("uksi", "wsi", "nisi")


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


# ----------------------------------------------------------------------------------------------
# Normalising titles and regnal citations


_NOT_WORD = re.compile(r"[^a-z0-9]+")


def _words(text: str) -> list[str]:
    """Returns the lower-case words of a text: no accents, apostrophes or punctuation."""
    text = text.casefold().replace("&", " and ")
    if not text.isascii():
        text = unicodedata.normalize("NFKD", text)
        text = "".join(c for c in text if not unicodedata.combining(c))
    return _NOT_WORD.sub(" ", text.replace("'", "").replace("\u2019", "").replace("`", "")).split()


_SUFFIX = re.compile(r"(?:\s*\((?:repealed|revoked|expired|spent)[^)]*\))+\s*$", re.IGNORECASE)
_TITLE_YEAR = re.compile(r"^[12]\d{3}$")


def _title_key(title: str) -> tuple[str, int | None]:
    """Returns a title's key, and the year that it ends with.

    The key is the title's words without a leading `the`, a trailing year and the suffix that the
    site adds to an item that is repealed or revoked.
    """
    words = _words(_SUFFIX.sub("", title))
    if words and words[0] == "the":
        words = words[1:]
    year = None
    if len(words) > 1 and _TITLE_YEAR.match(words[-1]):
        year = int(words.pop())
    return " ".join(words), year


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


def _regnal_words(words: Iterable[str]) -> tuple[str, ...]:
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


def _path_regnal(path: str) -> tuple[str, ...] | None:
    """Returns the regnal words of an item path, such as `Geo4and1Will4/11/39`, or None."""
    parts = path.split("/")
    if len(parts) != 4:
        return None
    return _regnal_words([*parts[2].split("-"), *re.findall(r"[A-Za-z]+|\d+", parts[1].lower())])


_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}


def _roman(text: str) -> int:
    total = 0
    for char, after in zip(text, [*text[1:], ""], strict=True):
        value = _ROMAN[char]
        total += -value if after and _ROMAN[after] > value else value
    return total


# ----------------------------------------------------------------------------------------------
# The catalogue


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
                self._titles[_title_key(entry.title)[0]].append(entry)
            regnal = _path_regnal(entry.item)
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
        key, year = _title_key(text)
        found = self._titles.get(key, [])
        if year is not None and not any_year:
            found = [e for e in found if _title_key(e.title or "")[1] == year]
            if not found:  # a title that has digits at its end but no year
                found = [e for e in self._titles.get(f"{key} {year}", [])]
        return sorted(found, key=lambda e: (-(e.year or 0), e.item))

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
        if identity.type in _SI_SERIES:
            others = [t for t in _SI_SERIES if t != identity.type]
            found.extend(self.cited(others, year, identity.number))
        return found


class Ambiguous(Exception):
    """Raised when a path names no item but stands for several."""

    def __init__(self, path: str, candidates: list[Entry]) -> None:
        listed = "; ".join(f"{e.item} ({e.title})" for e in candidates)
        super().__init__(f"{path} is not an item and could be any of: {listed}. Use one of those.")
        self.candidates = candidates


class Catalogue:
    """The items of the index in memory: read when first wanted, and again when it is old."""

    def __init__(self, client: AsyncQdrantClient, name: str, *, max_age: float = _MAX_AGE) -> None:
        self._client = client
        self._name = name
        self._max_age = max_age
        self._snapshot: Snapshot | None = None
        self._read_at = 0.0
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        """Starts reading the catalogue, unless that is going on."""
        if self._task is None or self._task.done():
            self._task = asyncio.ensure_future(self._read())
            self._task.add_done_callback(self._finished)

    async def stop(self) -> None:
        """Stops a read that is going on."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def snapshot(self) -> Snapshot:
        """Returns the catalogue. The first call waits for it to be read; later ones do not.

        A catalogue that is old is read again in the background, and the old one is served until
        the new one is ready.
        """
        if self._snapshot is None:
            self.start()
            assert self._task is not None
            await asyncio.shield(self._task)
        elif time.monotonic() - self._read_at > self._max_age:
            self.start()
        assert self._snapshot is not None
        return self._snapshot

    @staticmethod
    def _finished(task: asyncio.Future[None]) -> None:
        if not task.cancelled() and task.exception() is not None:
            logger.error("reading the catalogue failed: %s", task.exception())

    async def _read(self) -> None:
        started = time.monotonic()
        rows: list[dict[str, Any]] = []
        position = None
        documents = models.Filter(
            must=[models.FieldCondition(key="kind", match=models.MatchValue(value="document"))]
        )
        while True:
            points, position = await self._client.scroll(
                self._name,
                scroll_filter=documents,
                limit=_PAGE,
                offset=position,
                with_payload=_FIELDS,
                with_vectors=False,
            )
            rows.extend(p.payload for p in points if p.payload)
            if position is None:
                break
        self._snapshot = await asyncio.to_thread(Snapshot, rows)
        self._read_at = time.monotonic()
        logger.info(
            "read %d items into the catalogue in %.1f s", len(rows), time.monotonic() - started
        )

    async def canonical(self, path: str) -> str:
        """Returns the path of the item that a path stands for, or the path if it stands for none.

        Raises:
            Ambiguous: If it stands for several items.
        """
        found = (await self.snapshot()).aliases(path)
        if len(found) > 1:
            raise Ambiguous(path, found)
        return found[0].item if found else path


# ----------------------------------------------------------------------------------------------
# Reading a query

_UNIT = r"(?P<unit>sections?|ss?|regulations?|regs?|articles?|arts?|rules?|r|schedules?|sch)\.?"
_NUMBER = r"(?P<number>\d+[A-Za-z]{0,2})(?P<subs>(?:\s*\(\s*[A-Za-z0-9]+\s*\))*)"
_PROVISION_FIRST = re.compile(
    rf"^{_UNIT}\s*{_NUMBER}\s+(?:of|in|to)\s+(?P<rest>.+)$", re.IGNORECASE
)
_PROVISION_LAST = re.compile(rf"^(?P<rest>.+?)[,;]?\s+{_UNIT}\s*{_NUMBER}$", re.IGNORECASE)
_UNITS = {
    "s": "section",
    "ss": "section",
    "reg": "regulation",
    "regs": "regulation",
    "art": "article",
    "arts": "article",
    "r": "rule",
    "sch": "schedule",
}
# The kinds of first-level provision, tried in this order after the one that the query names.
_FIRST_LEVEL = ("section", "regulation", "article", "rule")
_STRUCTURE = frozenset(
    {"section", "regulation", "article", "rule", "schedule", "part", "chapter", "paragraph"}
)
_VERSION = re.compile(r"^(?:enacted|made|created|adopted|data\..+|welsh|\d{4}-\d{2}-\d{2})$")
_HOST = re.compile(r"^(?:https?://)?(?:www\.)?legislation\.gov\.uk", re.IGNORECASE)


class Provision(NamedTuple):
    """A provision that a query names."""

    text: str  # as the query wrote it
    unit: str | None  # `section`, `regulation`, ...; None when the tail is a path in an address
    tail: str  # `3/2/a` for section 3(2)(a), or the path after the item in an address

    @classmethod
    def of(cls, match: re.Match[str]) -> Provision:
        """Reads a provision from a match of its unit, number (`3A`) and sub-numbers (`(2)(a)`)."""
        unit = match["unit"].lower()
        unit = _UNITS.get(unit) or unit.removesuffix("s")
        number = re.sub(r"[a-z]+$", lambda m: m.group().upper(), match["number"])
        subs = re.findall(r"\(\s*([A-Za-z0-9]+)\s*\)", match["subs"])
        text = f"{unit} {number}" + "".join(f"({s})" for s in subs)
        return cls(text, unit, "/".join([number, *subs]))


# The types that a serial series is.
_SERIES = {
    "si": _SI_SERIES,
    "uksi": ("uksi",),
    "ssi": ("ssi",),
    "wsi": ("wsi",),
    "nisi": ("nisi",),
    "nisr": ("nisr",),
    "uksro": ("uksro",),
    "nisro": ("nisro",),
    "sr": ("nisr", "nisro"),
    "sr & o": ("uksro", "nisro"),
}
_SERIES_WORDS = (
    r"s ?i|uksi|ssi|wsi|nisi|nisr|uksro|nisro|sr(?: & o)?"
    r"|statutory instruments?|statutory rules?(?: & orders?)?"
)
_YEAR = r"[12]\d{3}"
_CODES = "|".join(sorted([*REGISTRY, "nawm"], key=len, reverse=True))
_SERIAL = re.compile(
    rf"^(?:(?P<series>{_SERIES_WORDS})\s*)?(?P<year>{_YEAR})"
    r"(?:\s*(?P<sep>/|no|number)\s*|\s+)(?P<number>\d+)$"
)
_SERIAL_OF = re.compile(
    rf"^(?:(?P<series>{_SERIES_WORDS})\s*)?no (?P<number>\d+) of (?P<year>{_YEAR})$"
)
_CODED = re.compile(
    rf"^(?:(?P<year>{_YEAR})\s*(?P<code>{_CODES})\s*(?P<number>\d+)"
    rf"|(?P<code2>{_CODES})\s*(?P<year2>{_YEAR})\s*/?\s*(?P<number2>\d+)"
    rf"|(?P<code3>{_CODES})\s*(?P<number3>\d+)\s*of\s*(?P<year3>{_YEAR}))$"
)
_CHAPTER = r"(?P<marker>c|ch|chapter|cap|no)(?:\s+|(?=\d))"
_NUMERAL = r"(?P<number>\d+|(?<=\s)[ivxlc]+)"
_CHAPTER_LAST = re.compile(rf"^(?P<before>.+?)\s*\b{_CHAPTER}{_NUMERAL}$")
_CHAPTER_FIRST = re.compile(rf"^{_CHAPTER}{_NUMERAL}\s+of\s+(?P<before>.+)$")
_TITLE_TAIL = re.compile(
    r"^(?P<before>.+?)(?:\s+|\s*\()(?:c|ch|chapter|cap|asp|anaw|asc|nawm|nia)\s*"
    r"(?P<number>\d+|[ivxlc]+)\s*\)?$"
)
_TAIL = re.compile(r"\(\s*[a-z]{1,2}\s*\d+\s*\)")
_BARE_SERIES = ("uksi", "wsi", "nisi", "ssi", "nisr", "uksro", "nisro")


class Reading(NamedTuple):
    """What an exact reading of a query found: the items, and how the query was read."""

    entries: list[Entry]
    how: Literal["path", "citation", "title"]
    interpreted: str
    note: str | None = None
    unresolved: str | None = None  # what the query names, when no item has it


def _label(types: tuple[str, ...], year: object, number: str) -> str:
    """Describes a reading of a citation: the types that it may be, and its year and number."""
    return f"type {' or '.join(types)}, year {year}, number {number}"


def _canon(text: str) -> str:
    """Returns a citation in lower case with its dots, commas and extra spaces removed."""
    text = text.casefold().replace("&", " & ").replace(".", "")
    return re.sub(r"\s+", " ", re.sub(r"[,;]", " ", text)).strip()


def _series(raw: str) -> str:
    """Returns the key of a serial series that a query names: `si`, `ssi`, `sr & o`..."""
    if raw.replace(" ", "") == "si":
        return "si"
    if raw.startswith("statutory instrument"):
        return "si"
    if raw.startswith("statutory rule"):
        return "sr & o" if "order" in raw else "sr"
    return raw


def _read_path(text: str, found: Snapshot) -> tuple[Reading, Provision | None] | None:
    """Reads a path or an address of legislation.gov.uk, and the provision it ends with."""
    bare = _HOST.sub("", text.strip()).split("?")[0].split("#")[0].strip("/")
    parts = bare.split("/")
    if parts[0] == "id":
        parts = parts[1:]
    if not (_HOST.match(text.strip()) or parts[0] in REGISTRY and len(parts) > 1):
        return None
    try:
        identity = LegislationId.parse("/".join(parts))
    except ValueError:
        return None
    rest = parts[2 + len(identity.year.split("/")) * bool(identity.year) :]
    provision = None
    if rest and rest[0] in _STRUCTURE:
        tail = "/".join(p for p in rest if not _VERSION.match(p))
        provision = Provision(tail, None, tail)
    entries = [found.items[identity.path]] if identity.path in found.items else []
    note = None
    if not entries:
        entries = found.aliases(identity.path)
        note = (
            f"{identity.path} is not an item; the site redirects it to these" if entries else None
        )
    return Reading(entries, "path", f"path {identity.path}", note, identity.path), provision


def _read_citation(text: str, found: Snapshot) -> Reading | None:
    """Reads a citation, or returns None if the text is not one. The reading may find no item."""
    t = _canon(text)
    welsh = re.search(r"\(\s*w\s*(\d+)\s*\)", t)
    irish = re.search(r"\(\s*ni\s*(\d+)\s*\)", t)
    northern = bool(irish or re.search(r"\(\s*ni\s*\)", t))
    t = re.sub(r"\(\s*ni\s*\)|\(\s*ni\s*\d+\s*\)", " ", _TAIL.sub(" ", t)).strip()
    t = t.removeprefix("the ")
    serial = _SERIAL.match(t) or _SERIAL_OF.match(t)
    if serial and (serial.re is _SERIAL_OF or serial["series"] or serial["sep"]):
        return _read_serial(found, serial, welsh, irish, northern)
    if match := _CODED.match(t):
        code = match["code"] or match["code2"] or match["code3"]
        year = match["year"] or match["year2"] or match["year3"]
        number = match["number"] or match["number2"] or match["number3"]
        code = "mwa" if code == "nawm" else code
        entries = found.cited([code], int(year), number)
        return Reading(
            entries, "citation", _label((code,), year, number), unresolved=f"{code}/{year}/{number}"
        )
    if chapter := _CHAPTER_LAST.match(t) or _CHAPTER_FIRST.match(t):
        return _read_chapter(found, chapter, northern)
    return None


def _read_serial(
    found: Snapshot,
    match: re.Match[str],
    welsh: re.Match[str] | None,
    irish: re.Match[str] | None,
    northern: bool,
) -> Reading:
    """Reads a serial citation: a series (or none), a year and a number."""
    year, number = int(match["year"]), match["number"]
    if match["series"] is None:
        types = _BARE_SERIES
        if match.groupdict().get("sep") == "no":
            types = (*types, "ukcm")
    else:
        series = _series(match["series"])
        types = _SERIES[series]
        if series == "si" and year < 1948:
            types = (*types, "uksro")
        if series == "sr & o" and northern:
            types = ("nisro",)
    if welsh:
        types = tuple(t for t in types if t == "wsi")
    if irish:
        types = tuple(t for t in types if t == "nisi")
    entries = found.cited(types, year, number)
    note = None
    for given, prefix, name in ((welsh, "W:", "W."), (irish, "NI:", "N.I.")):
        if given and entries:
            held = [a.removeprefix(prefix) for e in entries for a in e.alts if a.startswith(prefix)]
            if given[1] not in held:
                note = (
                    f"{entries[0].item} has the S.I. number {year}/{number}, but its {name}"
                    f" number is {', '.join(held) or 'not recorded'}, not {given[1]}"
                )
                entries = []
    return Reading(entries, "citation", _label(types, year, number), note, f"S.I. {year}/{number}")


def _read_chapter(found: Snapshot, match: re.Match[str], northern: bool) -> Reading | None:
    """Reads a chapter citation: a year or a regnal year, and a chapter number."""
    before, numeral = match["before"].strip(), match["number"]
    number = numeral if numeral.isdigit() else str(_roman(numeral))
    if match["marker"] == "no":  # `14 & 15 Geo. 5 No. 2`: a Church measure
        types: tuple[str, ...] = ("ukcm",)
    elif northern:
        types = ("nia", "apni")
    else:
        types = ("ukla", "gbla") if not numeral.isdigit() else ("ukpga", "apgb", "aep")
    if re.fullmatch(_YEAR, before):
        entries = found.cited(types, int(before), number)
        return Reading(
            entries,
            "citation",
            _label(types, before, number),
            unresolved=f"{before} {match['marker']}. {numeral}",
        )
    words = re.findall(r"[a-z]+|\d+", before)
    if words and words[0].isdigit() and not all(w.isdigit() for w in words):
        regnal = _regnal_words(words)
        entries = [e for e in found.regnal(regnal, number) if e.type in types]
        return Reading(
            entries,
            "citation",
            f"regnal citation {' '.join(regnal)}, chapter {number}",
            unresolved=f"{before} {match['marker']}. {numeral}",
        )
    return None


def _read_title(text: str, found: Snapshot) -> Reading | None:
    """Reads a title, or a title that its citation follows, and returns the items it names."""
    entries = found.titled(text)
    if not entries and (tail := _TITLE_TAIL.match(_canon(text))):
        number = tail["number"] if tail["number"].isdigit() else str(_roman(tail["number"]))
        entries = [e for e in found.titled(tail["before"]) if e.number == number]
        text = tail["before"]
    if entries:
        return Reading(entries, "title", f"title {_title_key(text)[0]!r}")
    return None


# ----------------------------------------------------------------------------------------------
# The response


class Candidate(BaseModel):
    """An item that a query may name, and how it was found."""

    item: str = Field(description="The path of the item, such as `ukpga/2006/46`.")
    type: str
    year: int | None = Field(None, description="A calendar year, also for a regnal-era Act.")
    number: str
    title: str | None = None
    category: str | None = None
    source: str | None = Field(None, description="What its text was made from: `clml`, `pdf_text`.")
    url: str = Field(description="The item on legislation.gov.uk.")
    how: Literal["path", "citation", "title", "search"] = Field(
        description=(
            "`path`: the query is the item's path or address. `citation`: its citation. `title`:"
            " its title. `search`: the title search ranked it; it is not a resolution."
        )
    )
    score: float | None = Field(None, description="For `search` only; not calibrated.")
    note: str | None = Field(None, description="What differs from the query, for a near match.")


class ProvisionRef(BaseModel):
    """The provision that a query names, in the item that it resolved to."""

    text: str = Field(description="The provision as the query wrote it.")
    uri: str | None = Field(
        None, description="Its URI, which `GET /legislation/provisions?uri=` takes, if it exists."
    )
    url: str | None = None
    found: bool


class Resolution(BaseModel):
    """The items that a citation, title or path names."""

    query: str
    interpreted: str | None = Field(
        None, description="How the query was read, such as `ukpga 2006 c. 46` or a title."
    )
    resolved: bool = Field(
        description=(
            "Whether an item has the citation, title or path that was asked for. False when the"
            " candidates are only `search` matches, or there are none."
        )
    )
    ambiguous: bool = Field(
        description="Whether the query names more than one item: choose one of the candidates."
    )
    total: int = Field(description="How many items match, which can be more than `candidates`.")
    candidates: list[Candidate]
    provision: ProvisionRef | None = Field(
        None, description="The provision the query names, resolved when there is one item."
    )
    detail: str | None = Field(None, description="Why there is no match, or what differs.")


def candidate(
    entry: Entry, how: str, score: float | None = None, note: str | None = None
) -> Candidate:
    """Returns an entry as a candidate."""
    return Candidate(
        item=entry.item,
        type=entry.type,
        year=entry.year,
        number=entry.number,
        title=entry.title,
        category=entry.category,
        source=entry.source,
        url=f"https://www.legislation.gov.uk/{entry.item}",
        how=how,
        score=score,
        note=note,
    )


# ----------------------------------------------------------------------------------------------
# Resolving

_STOP = frozenset(
    "the of and for in to a an on by with act acts order orders regulation regulations rules"
    " amendment no england wales scotland northern ireland".split()
)
_SEARCH_LIMIT = 5


def _related(query_words: list[str], title: str | None) -> bool:
    """Returns whether a title shares a significant word, or the start of one, with the query."""
    wanted = [w for w in query_words if w not in _STOP and not w.isdigit()]
    have = _words(title or "")
    return any(
        w == h or len(w) >= 5 and len(h) >= 5 and w[:5] == h[:5] for w in wanted for h in have
    )


async def _locate(documents: Documents, entry: Entry, provision: Provision) -> ProvisionRef:
    """Finds a provision of an item, by the URI that its unit and number make."""
    base = f"http://www.legislation.gov.uk/id/{entry.item}"
    if provision.unit is None:
        wanted = [f"{base}/{provision.tail}"]
    elif provision.unit == "schedule":
        wanted = [f"{base}/schedule/{provision.tail}"]
    else:
        units = [provision.unit, *(u for u in _FIRST_LEVEL if u != provision.unit)]
        wanted = [f"{base}/{u}/{provision.tail}" for u in units]
    document = await documents.get(entry.item)
    uris = {located.provision.uri for located in outline.locate(document)} if document else set()
    uri = next((u for u in wanted if u in uris), None)
    return ProvisionRef(
        text=provision.text, uri=uri, url=outline.site_url(uri), found=uri is not None
    )


def _exact(query: str, found: Snapshot) -> tuple[Reading | None, Provision | None, str]:
    """Reads a query as a path, a citation or a title, and the provision that it names.

    Returns the reading (None if the query is none of these), the provision, and the query
    without the provision.
    """
    text = query.strip()
    if by_path := _read_path(text, found):
        return by_path[0], by_path[1], text
    provision, main = None, text
    candidates = [text]
    if first := _PROVISION_FIRST.match(text):
        provision, main = Provision.of(first), first["rest"]
        if by_path := _read_path(main, found):
            return by_path[0], provision, main
        candidates = [main]
    elif last := _PROVISION_LAST.match(text):
        candidates.append(last["rest"])
    for index, candidate_text in enumerate(candidates):
        reading = _read_citation(candidate_text, found) or _read_title(candidate_text, found)
        if reading:
            if index and last:
                provision, main = Provision.of(last), last["rest"]
            return reading, provision, main
    return None, provision, main


async def resolve(
    query: str,
    catalogue: Catalogue,
    searcher: Searcher,
    documents: Documents,
    *,
    limit: int = 20,
) -> Resolution:
    """Finds the items that a citation, a title or a path names.

    An exact reading is answered from the catalogue. If the query is none of those, the title
    search runs and its results are `search` candidates, with `resolved` false.
    """
    found = await catalogue.snapshot()
    reading, provision, main = _exact(query, found)
    entries = reading.entries if reading else []
    if entries:
        ref = None
        if provision and len(entries) == 1:
            ref = await _locate(documents, entries[0], provision)
        elif provision:
            ref = ProvisionRef(text=provision.text, found=False)
        detail = reading.note if reading else None
        if provision and len(entries) > 1:
            detail = "several items match, so the provision is not looked for: choose one first"
        return Resolution(
            query=query,
            interpreted=reading.interpreted if reading else None,
            resolved=True,
            ambiguous=len(entries) > 1,
            total=len(entries),
            candidates=[candidate(e, reading.how) for e in entries[:limit]],
            provision=ref,
            detail=detail,
        )
    ref = ProvisionRef(text=provision.text, found=False) if provision else None
    if reading:  # a citation or path that no item has
        return Resolution(
            query=query,
            interpreted=reading.interpreted,
            resolved=False,
            ambiguous=False,
            total=0,
            candidates=[],
            provision=ref,
            detail=reading.note
            or f"no item in the index has the identity {reading.unresolved}; "
            "`GET /legislation/coverage` says which types and years are held",
        )
    # The same title in other years comes first, then the title search.
    other_years = [
        candidate(e, "search", note="the title without the year asked for")
        for e in found.titled(main, any_year=True)
        if _title_key(main)[1] is not None
    ][:_SEARCH_LIMIT]
    hits = await searcher.search(main, Filters(kinds=["document"]), limit=10)
    words = _words(main)
    similar = (
        other_years
        + [
            candidate(found.items.get(h.payload["item"]) or _entry(h.payload), "search", h.score)
            for h in hits
            if _related(words, h.payload.get("title"))
        ][:_SEARCH_LIMIT]
    )
    return Resolution(
        query=query,
        interpreted="title",
        resolved=False,
        ambiguous=False,
        total=0,
        candidates=similar,
        provision=ref,
        detail="no item in the index has this title"
        + (
            "; the candidates are the nearest by title search and are not a match"
            if similar
            else ""
        ),
    )


def _entry(payload: dict[str, Any]) -> Entry:
    """Returns the entry of a document record."""
    return Entry(
        payload["item"],
        payload.get("title"),
        payload.get("year"),
        payload.get("category"),
        payload.get("source_kind"),
        (),
    )
