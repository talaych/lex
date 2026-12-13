"""The enabling legislation of an instrument: the Acts and instruments that it is made under.

An instrument says in its enacting text which powers it exercises: "in exercise of the powers
conferred by sections 108(1) and (5) and 110(6) of the Digital Economy Act 2017". Nothing in the
metadata names them, so `enabling_powers` reads that text. The enacting text is the item's title
page and preamble, in a model made from CLML or from a PDF: the `prelims` provision, or for a PDF
that has none the first provisions of the body. It is cut a little after the words that make the
instrument, so that the instrument's own text, which names other Acts in its definitions, is not
read.

A sentence is read for its powers if it has words such as "exercise of", "conferred by" or "by
virtue of"; a sentence that ends in a dash takes the list that follows it. In those sentences:

* A parent is an Act or instrument that the text names with its year (`Water Industry Act 1991`,
  `Air Navigation Order 2016`, `Agricultural Produce (Grading and Marking) Acts, 1928 and 1931`).
  Where the name starts is found by trying the longest run of capitalised words before the year
  that `parent` knows, and then shorter ones. A link from an inline citation, a margin note or a
  footnote that follows the name gives the parent if its year agrees. For a PDF, a footnote letter
  after the name (`(a)`) names a footnote that gives the chapter (`1984 c.27`). "That Act", "the
  said Act" and "the 1997 Act" are the nearest earlier parent, of that year if one is given.
* The provisions are the sections, articles, regulations, rules, paragraphs and schedules named
  before the parent, joined to it by "of", "to" and "and" only (`108(1) and (5) and 110(6)`,
  `36A to 36F`, `paragraph 2 of Schedule 3 to`). A bare `(5)` goes with the number before it, and
  a range of numbers or letters is spelt out. A reference that is for another purpose ("in
  accordance with", "consulted", "laid before", "having regard to") is left out, and so is an
  Act that only such references name.
* An instrument is a parent only if a provision of it is named, which leaves out "as amended by".

An instrument that is revoked in whole has a blank preamble on the site, and some have no enacting
formula, so they have no powers here.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Literal, NamedTuple, Protocol

from pydantic import BaseModel, ConfigDict

from model import content
from model.identity import LegislationId
from model.legislation.legislation import CommentaryType, Legislation, SourceKind
from model.provision import Provision, ProvisionKind


class Items(Protocol):
    """The Acts and instruments that are known, which name the parents of an instrument."""

    def parent(self, title: str) -> str | None:
        """Returns the path of the Act or instrument that a title with its year names, or None."""

    def canonical(self, path: str) -> str:
        """Returns the path of the item that a path stands for, as a link to it may write it."""


_HOST = re.compile(r"^(?:https?://)?(?:www\.)?legislation\.gov\.uk", re.IGNORECASE)
# The first segment of a provision's path after its item's, which tells that a path is a provision's.
_STRUCTURE = frozenset(
    {"section", "article", "regulation", "rule", "schedule", "part", "chapter", "paragraph"}
    | {"crossheading", "annex", "appendix", "division"}
)

Via = Literal["link", "title", "chapter", "back_reference"]


class PowerRef(BaseModel):
    """A provision that a power is conferred by."""

    model_config = ConfigDict(frozen=True)

    unit: str  # `section`, `article`, `regulation`, `rule`, `paragraph` or `schedule`
    # The number with its sub-numbers as written, such as `108(1)`. For a paragraph of a schedule
    # it is the schedule and the paragraph, as `2/1(1)`.
    label: str

    @property
    def number(self) -> str:
        """The number of the top-level provision: `108` for `108(1)`, `2` for `2/1`."""
        match = re.match(r"[A-Z]?\d+[A-Z]{0,2}", self.label)
        return match.group() if match else self.label

    @property
    def text(self) -> str:
        """The reference as a reader writes it: `section 108(1)`, `paragraph 1 of Schedule 2`."""
        schedule, _, paragraph = self.label.partition("/")
        if self.unit == "schedule" and paragraph:
            return f"paragraph {paragraph} of Schedule {schedule}"
        return f"{self.unit} {self.label}"

    def uri(self, parent: str) -> str:
        """Returns the URI of the top-level provision of the parent, such as `.../section/108`."""
        return f"{LegislationId.parse(parent).id_uri}/{self.unit}/{self.number}"


class EnablingPower(BaseModel):
    """The powers of one Act or instrument that an instrument is made under."""

    model_config = ConfigDict(frozen=True)

    parent: str  # the path of the Act or instrument, such as `ukpga/2017/30`
    provisions: list[PowerRef]  # empty when the text names the parent and no provision of it
    text: str  # the sentence of the enacting text where the parent is first named
    via: Via  # how the parent was identified

    @property
    def provision_uris(self) -> list[str]:
        """The URIs of the top-level provisions, such as `.../id/ukpga/2017/30/section/108`."""
        return list(dict.fromkeys(ref.uri(self.parent) for ref in self.provisions))


# The kinds of provision that a power is attributed to, and that `made_under` filters on.
_TOP_LEVEL = frozenset({"section", "article", "regulation", "rule", "paragraph", "schedule"})


def made_under_value(value: str) -> str:
    """Reads a value of the `made_under` filter: an item, or a top-level provision of one.

    Args:
        value: An item path or address, such as `ukpga/2017/30`, or a provision of one, such as
            `ukpga/2017/30/section/108/1` or its address on legislation.gov.uk. A provision below
            the top level is read as the top-level one that holds it.

    Returns:
        The item path, or the URI of the top-level provision: `http://www.legislation.gov.uk/id/
        ukpga/2017/30/section/108`.

    Raises:
        ValueError: If the value is not an item, or names a structure that is not a provision
            that powers are attributed to, such as a part.
    """
    identity = LegislationId.parse(value)
    path = _HOST.sub("", value.strip()).split("?")[0].split("#")[0].strip("/")
    parts = path.split("/")
    parts = parts[1:] if parts[0] == "id" else parts
    rest = parts[2 + len(identity.year.split("/")) * bool(identity.year) :]
    if not rest or rest[0] not in _STRUCTURE:
        return identity.path
    if rest[0] not in _TOP_LEVEL or len(rest) < 2:
        raise ValueError(
            f"{value!r} is not an item or a section, article, regulation, rule, paragraph or"
            " schedule"
        )
    return f"{identity.id_uri}/{rest[0]}/{rest[1].upper()}"


def enabling_powers(legislation: Legislation, items: Items) -> list[EnablingPower]:
    """Returns the Acts and instruments that an instrument says it is made under.

    Args:
        legislation: The instrument.
        items: Finds the Act or instrument that a title with its year names, such as `Digital
            Economy Act 2017`, and the item that a path from a link stands for.

    Returns:
        The parents in the order that the text names them; none if the text has none.
    """
    enacting = _enacting_text(legislation)
    text = enacting.text
    if not text.strip():
        return []
    mentions = sorted(_mentions(text, items.parent), key=lambda m: m.start)
    _identify(mentions, enacting.anchors, _footnote_letters(legislation), items)
    events = sorted([*_provision_refs(text), *mentions], key=lambda e: (e.start, e.end))
    found = _attach(text, events, _power_sentences(text))
    return [
        EnablingPower(parent=path, provisions=entry.refs, text=entry.text, via=entry.via)
        for path, entry in found.items()
        if path != legislation.id.path and (entry.refs or _is_act(path))
    ]


@dataclass
class _Found:
    """What has been found of one parent."""

    text: str
    via: Via
    refs: list[PowerRef] = field(default_factory=list)


def _power_sentences(text: str) -> list[tuple[int, int]]:
    """Returns the sentences that give powers.

    They are the sentences with the words of a power, and the one before a sentence that speaks of
    "those sections".
    """
    sentences = list(_sentences(text))
    powers: list[tuple[int, int]] = []
    for number, (start, end) in enumerate(sentences):
        if _POWER.search(text[start:end]):
            if number and _THAT_PROVISION.search(text[start:end]):
                powers.append(sentences[number - 1])
            powers.append((start, end))
    return powers


def _attach(
    text: str, events: list[_Ref | _Mention], powers: list[tuple[int, int]]
) -> dict[str, _Found]:
    """Gives each parent that a power sentence names the provisions that go with it.

    A reference goes with the mention that follows it through connecting words only. One that is
    for consulting or the like goes with none.
    """
    found: dict[str, _Found] = {}
    pending: list[_Ref] = []
    previous, procedural = 0, False
    for event in events:
        between = text[previous : event.start]
        if isinstance(event, _Ref):
            if pending and not _GAP.match(between):
                pending = []
            procedural = bool(
                _PROCEDURAL.search(text[max(0, event.start - 90) : event.start])
                or _AMENDED.search(text[max(0, event.start - 40) : event.start])
            )
            if not procedural:
                pending.append(event)
        else:
            joined = bool(_GAP.match(between))
            sentence = next(((s, e) for s, e in powers if s <= event.start < e), None)
            if procedural and not pending and joined:
                sentence = None
            if _AMENDED.search(text[max(0, event.start - 40) : event.start]):
                sentence = None
            for path in event.parents if sentence else []:
                entry = found.setdefault(
                    path, _Found(text[sentence[0] : sentence[1]].strip(), event.via)
                )
                if pending and joined:
                    for ref in pending:
                        entry.refs.extend(r for r in ref.refs if r not in entry.refs)
            pending, procedural = [], False
        previous = event.end
    return found


# ----------------------------------------------------------------------------------------------
# The enacting text


class _Anchor(NamedTuple):
    """Where in the text a link or a note gives the path of an Act or instrument."""

    pos: int
    paths: list[str]
    end: int | None  # for an inline citation, where it ends; None for a note


class _Text:
    """The text that is read, and the anchors in it."""

    def __init__(self, legislation: Legislation) -> None:
        self._legislation = legislation
        self._parts: list[str] = []
        self.length = 0
        self.anchors: list[_Anchor] = []

    @property
    def text(self) -> str:
        return "".join(self._parts)

    def add(self, text: str) -> None:
        self._parts.append(text)
        self.length += len(text)

    def blocks(self, items: list) -> None:
        """Adds the text of blocks and of the provisions among them, a line to each block."""
        for block in items:
            if isinstance(block, Provision):
                self.blocks(block.content)
                continue
            runs = getattr(block, "runs", None)
            if runs is not None:
                self.inline(runs)
                self.add("\n")
            if isinstance(block, content.ListBlock):
                for item in block.items:
                    self.add(f"{item.number_override or ''}) ")
                    self.blocks(item.blocks)
                continue
            for name in ("blocks", "content"):
                nested = getattr(block, name, None)
                if isinstance(nested, list):
                    self.blocks(nested)

    def inline(self, runs: list) -> None:
        """Adds the text of inline runs, with an anchor for each citation and note that names a path."""
        for run in runs:
            if isinstance(run, content.Text):
                self.add(run.text)
            elif isinstance(run, content.NoteRef):
                paths = self._note_paths(run)
                if paths:
                    self.anchors.append(_Anchor(self.length, paths, None))
            elif isinstance(run, content.Citation):
                start = self.length
                self.inline(run.children)
                path = _path(run.uri)
                if path:
                    self.anchors.append(_Anchor(start, [path], self.length))
            elif not isinstance(run, content.Elision):
                self.inline(getattr(run, "children", None) or [])

    def _note_paths(self, ref: content.NoteRef) -> list[str]:
        """Returns the paths that the footnote or `M` commentary of a reference cites."""
        note: list | None = None
        if ref.note == "commentary":
            commentary = self._legislation.commentaries.get(ref.ref)
            if commentary and commentary.type == CommentaryType.M:
                note = commentary.content
        elif ref.note == "footnote":
            footnote = self._legislation.footnotes.get(ref.ref)
            note = footnote.content if footnote else None
        return [p for p in map(_path, _citations(note or [])) if p]


def _citations(node: object) -> list[str]:
    """Returns the URIs of the citations that a note holds, in order."""
    uris: list[str] = []
    stack = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, list):
            stack.extend(reversed(current))
        elif isinstance(current, BaseModel):
            if isinstance(current, content.Citation) and current.uri:
                uris.append(current.uri)
            stack.extend(getattr(current, name) for name in reversed(type(current).model_fields))
    return uris


def _path(uri: str | None) -> str | None:
    """Returns the item path of a legislation.gov.uk URI, or None if it is not one."""
    try:
        return LegislationId.parse(uri or "").path
    except ValueError:
        return None


# The words that make an instrument: what follows them is its own text.
_MAKES = re.compile(
    r"\b(?:makes?|orders?)\s+(?:the\s+following|these|this)\b|\bto\s+order\b"
    r"|\bhereby\s+(?:makes?|orders?)\b|\bhereby\s+ordered\b",
    re.IGNORECASE,
)
# The words of a sentence that gives the instrument's powers.
_POWER = re.compile(
    r"exercise\s+of|by\s+virtue\s+of|conferred|pursuance|pursuant|powers?\b.{0,40}\b(?:under|by|in)\b"
    r"|\b(?:under|by|acting\s+under)\s+(?:the\s+provisions\s+of\s+)?"
    r"(?:sections?|ss?\.|articles?|regulations?|rules?|paragraphs?|schedules?)\b",
    re.IGNORECASE,
)
_THAT_PROVISION = re.compile(
    r"\b(?:that|those|the said)\s+(?:sections?|articles?|provisions?|paragraph)\b", re.IGNORECASE
)
_BODY_CHARACTERS = 4000


@dataclass(frozen=True)
class _Enacting:
    text: str
    anchors: list[_Anchor]


def _enacting_text(legislation: Legislation) -> _Enacting:
    """Reads the text that holds the enacting formula, and the anchors in it.

    That is the `prelims` provision. If it has no power sentence and the document is made from a
    PDF, whose preamble can be in the first provisions of the body, those are read too.
    """
    body = legislation.body
    prelims = next((p for p in body if p.kind == ProvisionKind.PRELIMS), None)
    first = _Enacting("", [])
    skipped = (ProvisionKind.SCHEDULE, ProvisionKind.EXPLANATORY_NOTE)
    for in_prelims, provisions in (
        (True, [prelims] if prelims else []),
        (False, [p for p in body if p.kind not in skipped][:2]),
    ):
        reader = _Text(legislation)
        for provision in provisions:
            reader.blocks(provision.content)
            if not in_prelims and reader.length > _BODY_CHARACTERS:
                break
        text = reader.text
        match = _MAKES.search(text)
        end = min(len(text), match.end() + 1000 if match else 3000)
        found = _Enacting(text[:end], [a for a in reader.anchors if a.pos <= end])
        if in_prelims:
            first = found
        if _POWER.search(found.text) and (
            in_prelims or (legislation.source.kind != SourceKind.CLML and _MAKES.search(found.text))
        ):
            return found
    return first


def _footnote_letters(legislation: Legislation) -> dict[str, str]:
    """Returns the text of the footnotes by their letter, those of the first page first.

    A footnote of a PDF is lettered afresh on each page.
    """
    letters: dict[str, str] = {}
    for footnote in legislation.footnotes.values():
        if footnote.number and (
            footnote.id.startswith("footnote-1-") or footnote.number not in letters
        ):
            reader = _Text(legislation)
            reader.blocks(footnote.content)
            letters.setdefault(footnote.number, " ".join(reader.text.split()))
    return letters


# ----------------------------------------------------------------------------------------------
# Sentences

# A full stop that ends a sentence is not one after these abbreviations.
_ABBREVIATIONS = (
    r"(?<!\bNo)(?<!\bS\.I)(?<!\bc)(?<!\bGeo)(?<!\bss)(?<!\bs)(?<!\bart)(?<!\bpara)(?<!\bsch)"
    r"(?<!\bSch)(?<!\bN\.I)(?<!\bSI)(?<!\bpt)(?<!\betc)(?<!\bSt)(?<!\bEliz)(?<!\bVict)(?<!\bWill)"
    r"(?<!\bEdw)(?<!\bCh)(?<!\bGeo\. 5)"
)
_SENTENCE_END = re.compile(r"\n+|" + _ABBREVIATIONS + r"\.\s+(?=[A-Z“\"(])")
_LIST_ITEM = re.compile(r"\s*(?:\(?[a-z0-9]{1,3}\)|[•-])\s")
_OPENS_LIST = re.compile(r"[—–:-]\s*$")


def _lines(text: str) -> Iterator[tuple[int, int]]:
    """Yields the start and end of each stretch between line breaks and sentence ends."""
    position = 0
    for match in _SENTENCE_END.finditer(text):
        if match.start() > position:
            yield position, match.start()
        position = match.end()
    if position < len(text):
        yield position, len(text)


def _sentences(text: str) -> Iterator[tuple[int, int]]:
    """Yields the start and end of each sentence. One that ends in a dash takes its list."""
    held: tuple[int, int] | None = None
    for start, end in _lines(text):
        if held and _LIST_ITEM.match(text[start:end]):
            held = (held[0], end)
            continue
        if held:
            yield held
            held = None
        if _OPENS_LIST.search(text[start:end]) and _POWER.search(text[start:end]):
            held = (start, end)
        else:
            yield start, end
    if held:
        yield held


# ----------------------------------------------------------------------------------------------
# Names of Acts and instruments


@dataclass
class _Mention:
    """A place in the text that names an Act or instrument."""

    start: int
    end: int
    core_end: int  # where the name and year end, before a footnote letter
    kind: str  # `Act`, `Order`, ...
    year: str | None
    letter: str | None  # the footnote letter after the name, `a`
    back: bool  # "that Act": it names no title
    parents: list[str]  # the paths, from the title; one for each year of `Acts 1928 and 1931`
    via: Via = "title"


_CONNECTING = frozenset(
    "of and the for to in on with etc etc. & a an at from or by as upon under".split()
)
_NAME_END = re.compile(
    r"\b(Acts?|Orders?|Measures?|Ordinances?|Regulations?|Rules?|Schemes?)\b"
    r"((?:\s*\((?:Northern\s+Ireland|N\.?\s?I\.?)\))?)\s*,?\s*(?:of\s+)?((?:1[6-9]|20)\d\d)"
    r"(?:\s+and\s+((?:1[6-9]|20)\d\d))?(\s*\(Session\s+\d+\))?(?:\s*\(([a-z]{1,2})\))?",
    re.IGNORECASE,
)
_BACK_REFERENCE = re.compile(
    r"\b(?:that|the\s+said|the\s+same|such|the|said|the\s+above[-\s](?:recited|mentioned)"
    r"|the\s+hereinbefore[-\s]recited|the\s+aforesaid)\s+(?:(\d{4})\s+)?(Act|Measure|Order)\b"
    r"(?:\s+of\s+(\d{4}))?(?!\s*(?:\(|,?\s*(?:19|20)\d\d))",
    re.IGNORECASE,
)
_MOST_WORDS = 14


def _name_starts(text: str, end: int) -> list[int]:
    """Returns where a name that ends at `end` may start, the longest name first.

    A name is the capitalised words, numerals and joining words that come before `end`.
    """
    words = [(m.start(), m.group()) for m in re.finditer(r"\S+", text[:end])]
    starts: list[int] = []
    for start, word in reversed(words):
        bare = word.strip("“”\"'‘’(),;:").lower()
        if (
            word[0].isupper()
            or re.fullmatch(r"\d+\)", word)
            or word[:2] in ("(N", "(S", "(W", "(E")
            or bare in _CONNECTING
            or word == "&"
            or (word[0] in '“"(' and word[1:2].isupper())
        ):
            starts.append(start)
            if len(starts) >= _MOST_WORDS:
                break
        else:
            break
    starts.reverse()
    return starts


def _mentions(text: str, parent: Callable[[str], str | None]) -> Iterator[_Mention]:
    """Yields the mentions of an Act or instrument: by name and year, and by back-reference."""
    for match in _NAME_END.finditer(text):
        kind, parenthesis, year, second, session, letter = match.groups()
        years = [year, *([second] if second else [])]
        forms = (kind, kind.rstrip("s"), kind.rstrip("s") + "s")
        starts = _name_starts(text, match.start())
        # Where the name starts: the longest run of words that `parent` knows; if it knows none,
        # the word before the Act.
        start = starts[-1] if starts else match.start()
        parents: list[str] = []
        for candidate in starts:
            base = text[candidate : match.start()].strip()
            titles = [
                f"{base} {form}{parenthesis} {y}{suffix}"
                for suffix in ([session, ""] if session else [""])
                for y in years
                for form in forms
            ]
            if found := next(filter(None, map(parent, titles)), None):
                start, parents = candidate, [found]
                if second:
                    parents = [
                        p
                        for y in years
                        if (p := parent(f"{base} {kind.rstrip('s')}{parenthesis} {y}"))
                    ]
                break
        core_end = match.end() - (len(letter) + 2 if letter else 0)
        yield _Mention(start, match.end(), core_end, kind, year, letter, False, parents)
    for match in _BACK_REFERENCE.finditer(text):
        year = match.group(1) or match.group(3)
        yield _Mention(
            match.start(), match.end(), match.end(), match.group(2), year, None, True, []
        )


_CHAPTERS = (
    (
        re.compile(r"((?:1[6-9]|20)\d\d)\s*\(?\s*c\.?\s*(\d+)\s*\)?\s*\(N\.?\s?I\.?\)"),
        lambda y, n: ("apni" if int(y) <= 1972 else "nia") + f"/{y}/{n}",
    ),
    (
        re.compile(r"((?:1[6-9]|20)\d\d)\s*\(?\s*(asp|anaw|asc|nia|mwa|ukcm)\s*(\d+)\s*\)?"),
        lambda y, t, n: f"{t}/{y}/{n}",
    ),
    (
        re.compile(r"((?:1[6-9]|20)\d\d)\s*\(?\s*c\.?\s*(\d+)\s*\)?"),
        lambda y, n: f"ukpga/{y}/{n}",
    ),
    (
        re.compile(r"S\.?\s?I\.?\s*((?:1[6-9]|20)\d\d)\s*/\s*(\d+)\s*\(N\.?\s?I\.?\s*\d+\)"),
        lambda y, n: f"nisi/{y}/{n}",
    ),
)


def _chapter_path(citation: str) -> str | None:
    """Returns the path that a chapter citation names, such as `1984 c.27` for `ukpga/1984/27`."""
    for pattern, path in _CHAPTERS:
        if match := pattern.search(citation):
            return path(*match.groups())
    return None


_ACTS = frozenset(
    "ukpga nia asp anaw asc mwa ukcm ukppa nisi apni aep apgb aosp aip gbla ukla mnia ukci".split()
)
_INSTRUMENTS = frozenset("uksi ssi wsi nisr uksro nisro ukmo".split())


def _is_act(path: str, instruments: bool = False) -> bool:
    """Returns whether a path is of an Act or Measure, or if `instruments`, of an instrument."""
    code = path.split("/")[0]
    return code in _ACTS or (instruments and code in _INSTRUMENTS)


def _pick(paths: list[str], year: str | None, instruments: bool) -> str | None:
    """Returns the first path that may be the mention's: one of its year if there is one."""
    paths = [p for p in paths if _is_act(p, instruments)]
    return next((p for p in paths if year and p.split("/")[1] == year), paths[0] if paths else None)


def _linked(mention: _Mention, anchors: list[_Anchor]) -> str | None:
    """Returns the path that a link or a note at the mention gives, if it gives one."""
    instruments = mention.kind.lower() not in ("act", "acts", "measure")
    link = None
    for anchor in anchors:
        if anchor.end is not None:
            near = anchor.pos < mention.end and anchor.end > mention.start
        else:
            near = mention.core_end <= anchor.pos <= mention.end + 1
        if near:
            link = _pick(anchor.paths, mention.year, instruments) or link
    return link


def _identify(
    mentions: list[_Mention], anchors: list[_Anchor], letters: dict[str, str], items: Items
) -> None:
    """Sets the parents of the mentions that the title did not give, and how each was found.

    The mentions are in the order of the text, which a back-reference needs.
    """
    last: list[str] = []
    by_year: dict[str, list[str]] = {}
    for mention in mentions:
        if mention.back:
            if mention.year and mention.year in by_year:
                mention.parents, mention.via = by_year[mention.year], "back_reference"
            elif last and not mention.year:
                mention.parents, mention.via = last, "back_reference"
        else:
            link = _linked(mention, anchors)
            if link and mention.parents and link != mention.parents[0]:
                if link.split("/")[1] != mention.year:
                    link = None  # a note that cites another Act than the one named
            chapter = _chapter_path(letters[mention.letter]) if mention.letter in letters else None
            if link:
                mention.parents, mention.via = [items.canonical(link)], "link"
            elif mention.parents:
                mention.via = "title"
            elif chapter:
                mention.parents, mention.via = [items.canonical(chapter)], "chapter"
        if mention.parents:
            last = mention.parents
            if not mention.back and mention.year:
                by_year[mention.year] = mention.parents


# ----------------------------------------------------------------------------------------------
# Provisions

_KIND = r"(?:sections?|ss?\.|articles?|arts?\.|regulations?|regs?\.|rules?|paragraphs?|paras?\.|schedules?|sch\.)"
_SUB = r"\((?:[A-Za-z]{1,4}|\d{1,3}[A-Za-z]{0,2})\)"
_TENS = "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
_UNITS = "one|two|three|four|five|six|seven|eight|nine"
_TEENS = "ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen"
_WORD = rf"(?:(?:{_TENS})(?:[-\s](?:{_UNITS}))?|{_UNITS}|{_TEENS})(?![a-z])"
_VALUES = {
    **{w: i for i, w in enumerate((_UNITS + "|" + _TEENS).replace("|", " ").split(), 1)},
    **{w: 10 * i for i, w in enumerate(_TENS.replace("|", " ").split(), 2)},
}
_NUMBER = rf"(?:[A-Z]?\d+[A-Z]{{0,2}}|{_WORD})(?:\s?{_SUB})*"
_ITEM = rf"(?:{_NUMBER}|{_SUB}(?:{_SUB})*)"
_SEPARATOR = r"(?:\s*,\s*(?:and\s+|or\s+)?|\s+(?:and|or|to)\s+|\s*&\s*|\s*(?:-|–)\s*)"
_REFERENCE = re.compile(rf"\b({_KIND})\s+({_ITEM}(?:{_SEPARATOR}{_ITEM})*)", re.IGNORECASE)
_OF_SCHEDULE = re.compile(
    rf"^\s*,?\s*of\s+(?:the\s+)?(?:schedules?|sch\.)\s+({_NUMBER})", re.IGNORECASE
)
# What may come between a reference and the name that it goes with.
_GAP = re.compile(
    r"^[\s,;]*(?:(?:and|or|of|to|the|said|that|this|by|under|in|made|provisions|as|read|with"
    r"|respectively|including)\b[\s,;]*)*$",
    re.IGNORECASE,
)
# What comes before a reference that is not to a power: it is for consulting, laying and the like.
# What comes before the Act or provision that an instrument names only for what it did to another.
_AMENDED = re.compile(
    r"\bas\s+(?:amended|extended|applied|varied|modified)(?:\s+\w+)?(?:\s+by)?\s*$", re.IGNORECASE
)
_PROCEDURAL = re.compile(
    r"(?:in\s+accordance\s+with|as\s+required\s+by|required\s+by|having\s+regard\s+to|consult\w*"
    r"|consent|approved\s+by|laid\s+before|referred\s+to\s+in|proposals?\s+submitted"
    r"|in\s+compliance\s+with|satisfied\s+(?:as\s+to|that))[^,;]{0,70}$",
    re.IGNORECASE,
)


class _Ref(NamedTuple):
    """The provisions of one reference, such as `sections 108(1) and (5)`."""

    start: int
    end: int
    refs: list[PowerRef]


def _unit(word: str) -> str:
    """Returns the unit that a word of a reference names: `section` for `ss.`, `regulation`..."""
    word = word.lower()
    return next(name for prefix, name in _UNITS_BY_PREFIX if word.startswith(prefix))


_UNITS_BY_PREFIX = (
    ("art", "article"),
    ("reg", "regulation"),
    ("rul", "rule"),
    ("par", "paragraph"),
    ("sch", "schedule"),
    ("s", "section"),
)


def _number(word: str) -> str:
    """Returns a number that is written in words as digits: `seventy-two` as `72`."""
    return str(sum(_VALUES[part] for part in re.split(r"[-\s]", word.lower())))


def _provision_refs(text: str) -> Iterator[_Ref]:
    """Yields the references to provisions: a paragraph of a Schedule is one reference."""
    consumed = 0
    for match in _REFERENCE.finditer(text):
        if match.start() < consumed:
            continue
        unit = _unit(match.group(1))
        labels = _labels(match.group(2))
        end = match.end()
        if unit == "paragraph" and (schedule := _OF_SCHEDULE.match(text[end:])):
            number = _number_text(schedule.group(1))
            labels = [f"{number}/{label}" for label in labels]
            unit, end = "schedule", end + schedule.end()
        consumed = end
        if labels:
            yield _Ref(match.start(), end, [PowerRef(unit=unit, label=label) for label in labels])


def _number_text(text: str) -> str:
    """Returns a number as digits, with the spaces that a letter may be set off by removed."""
    text = re.sub(r"\s+", "", text) if re.match(r"[A-Za-z]?\d", text) else text
    return _number(text) if re.fullmatch(_WORD, text, re.IGNORECASE) else text


def _labels(listed: str) -> list[str]:
    """Returns the numbers of a list of references, ranges spelt out: `36A to 36F`, `108(1), (5)`."""
    tokens = re.findall(rf"{_NUMBER}|{_SUB}(?:{_SUB})*|\bto\b|-|\u2013", listed, re.IGNORECASE)
    labels: list[str] = []
    main: tuple[str, str] | None = None  # the last number and its sub-numbers
    ranged = False
    for token in map(_number_text, tokens):
        if token.lower() in ("to", "-", "\u2013"):
            ranged = True
            continue
        if token[0] == "(":  # sub-numbers of the number before
            if main is None:
                continue
            levels = re.findall(_SUB, main[1])
            subs = re.findall(_SUB, token)
            if (
                len(subs) == 1
                and len(levels) >= 2
                and subs[0][1:-1].isalpha()
                and len(subs[0]) == 3
            ):
                labels.append(main[0] + "".join(levels[:-1]) + subs[0])
            else:
                labels.append(main[0] + token)
            continue
        match = re.match(r"([A-Z]?\d+[A-Z]{0,2})((?:\(.*)?)", token)
        if match is None:
            continue
        base, subs = match.groups()
        if ranged and labels:
            labels.extend(_range(labels[-1], base, subs) or [token])
        else:
            labels.append(token)
        main, ranged = (base, subs), False
    return labels


def _range(previous: str, base: str, subs: str) -> list[str] | None:
    """Returns the numbers that follow `previous` up to `base`, if a range of them is plain.

    `36A` to `36F` and `5` to `9` are plain; a number with sub-numbers or a long span is not.
    """
    first = re.fullmatch(r"(\d+)([A-Z]?)", previous)
    last = re.fullmatch(r"(\d+)([A-Z]?)", base)
    if not (first and last) or subs:
        return None
    (n, a), (m, b) = first.groups(), last.groups()
    if n == m and a and b and a < b:
        return [n + chr(c) for c in range(ord(a) + 1, ord(b) + 1)]
    if not a and not b and 0 < int(m) - int(n) <= 40:
        return [str(i) for i in range(int(n) + 1, int(m) + 1)]
    return None
