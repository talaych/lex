"""Conversion of the static HTML explanatory notes of an Act into an `ExplanatoryNote`.

The notes of an Act can be served as one page for each division, `<notes>/division/<k>/index.htm`.
The left-hand table of contents of every page lists all the divisions. `division_urls` reads that
list from the first page, `article_hash` fingerprints a page for change detection, and
`parse_html` converts the pages into an `ExplanatoryNote`. The item is the Act that the notes
explain.

The text of a page is its single `article`. The rest of the page is furniture and is ignored. The
pages are untrusted: they are parsed with a parser that loads nothing, only the elements that this
module names are read, and a link is kept as the text of its `href` and never followed.

The article becomes a tree (`ExplanatoryNote.body`) as follows:

* The `h2` of class `title` is the division, a node of kind `DIVISION`.
* An `h2` or `h3` that names a Part, a Chapter or a Schedule is a container of that kind.
* An `h4`, or an `h2` or `h3` that names a section, is a unit of commentary, a `PROVISION` node.
* An `ol` is a run of numbered paragraphs, each a `PARAGRAPH` node of level 1.
* Other elements become lists, tables, paragraphs, footnote references and images.

`_Converter` gives the rules in detail. How a heading is linked to the provisions of the item is
described at `split_heading` and `heading_refs`. Departures from the schema of the pages are
logged as warnings and never raise. Only a set of pages with no `article` at all raises
`NoArticleError`.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace
from typing import NamedTuple
from urllib.parse import urljoin, urlsplit

from lxml import etree, html

from model.clml.drift import Drift
from model.content import (
    Cell,
    Image,
    Inline,
    Link,
    ListBlock,
    ListItem,
    Marked,
    NoteRef,
    Paragraph,
    Resource,
    ResourceVersion,
    Row,
    RowGroup,
    Table,
    Tagged,
    Text,
)
from model.explanatory_notes.explanatory_note import (
    ExplanatoryNote,
    ExplanatoryNoteForm,
    ExplanatoryNoteKind,
    ExplanatoryNoteSource,
    JoinKind,
    ProvisionRef,
)
from model.explanatory_notes.citations import citation_refs, passage_text
from model.explanatory_notes.passages import Passage, passages
from model.identity import LegislationId
from model.legislation import Footnote
from model.provision import Content, Provision, ProvisionKind
from utils.hashing import content_hash

# The most division pages that a note may have. A link to a higher number is not followed.
_MAX_DIVISIONS = 500
# Runs of whitespace, which are folded to one space.
_WS = re.compile(r"\s+")
# The path of a division page, `/ukpga/2022/12/notes/division/3/index.htm`: `base` is the path up
# to `division/` and `k` is the number of the division.
_DIVISION_PATH = re.compile(r"^(?P<base>.*/notes/division/)(?P<k>\d+)/index\.htm$")

# The pieces of a heading label (see `split_heading`). They are plain strings because the patterns
# below are built from them.
# A number: digits and up to three capital letters (`5`, `292A`).
_NUMBER = r"\d+[A-Z]{0,3}"
# A number, or two numbers with `to` or a dash between them (`70 to 74`, `70-74`).
_RANGE = rf"{_NUMBER}(?:\s*(?:(?i:to)|[-–—])\s*{_NUMBER})?"
# One or more ranges, separated by a comma or `and` (`5, 6 and 8`).
_ITEMS = rf"{_RANGE}(?:\s*(?:,|(?i:and)|,\s*(?i:and))\s*{_RANGE})*"
# The name of a kind of unit, in any case (`Section`, `Sections`, `Part`, ...).
_WORD = r"(?i:sections?|schedules?|parts?|chapters?|paragraphs?)"
# A unit name and its numbers (`Sections 5 to 7`).
_GROUP = rf"{_WORD}\s+{_ITEMS}"
# A label: one or more groups, separated by a comma or `and` (`Section 5 and Schedule 2`).
_LABEL = re.compile(rf"{_GROUP}(?:\s*(?:,|(?i:and)|,\s*(?i:and))\s*{_GROUP})*")
# The unit name (`word`) and numbers (`items`) of one group.
_GROUP_PARTS = re.compile(rf"(?P<word>{_WORD})\s+(?P<items>{_ITEMS})")
# The first (`start`) and last (`end`) number of one range.
_RANGE_PARTS = re.compile(rf"(?P<start>{_NUMBER})(?:\s*(?:(?i:to)|[-–—])\s*(?P<end>{_NUMBER}))?")
# What separates a label from its title: a colon, or a dash with a space each side.
_SEPARATOR = re.compile(r"\s*:\s*|\s+[-–—]\s+")
# The start of a heading about provisions that the Act inserts into another enactment, such as
# `New section 292A`.
_NEW = re.compile(r"new\b", re.IGNORECASE)

# A heading of a Schedule, `Schedule 3: Timing of assessments`.
_SCHEDULE_HEADING = re.compile(r"Schedule\s+\d")

# A heading that begins with a bare provision number, `1: Interpretation` or `271A Schemes`.
_BARE_NUMBER = re.compile(r"(?P<number>\d{1,3}(?:[A-Z]{1,4}\d{0,2})?)(?::|\s+(?=[A-Z]))")

# The `type` of an `ol` (`a`, `A`, `i`, `I`, `1`) and the list type that it gives.
_LIST_TYPES = {"a": "alpha", "A": "alphaUpper", "i": "roman", "I": "romanUpper", "1": "arabic"}
# Inline elements that are read as strong and as emphasised text.
_STRONG = frozenset({"strong", "b"})
_EMPHASIS = frozenset({"em", "i", "cite"})
# Elements that are never read: scripts, styles and other embedded content.
_SKIP = frozenset({"script", "style", "noscript", "iframe", "object", "embed", "template", "svg"})
# Heading elements, and block elements that hold other blocks, which are converted as blocks and
# not as inline runs.
_HEADINGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_CONTAINERS = frozenset(
    {"div", "section", "header", "blockquote", "center", "figure", "address", "pre", "article"}
)
# A paragraph number typed at the start of a paragraph: `7. Section 1 applies`.
_TYPED_NUMBER = re.compile(r"(\d{1,4})\.\s+(?=\S)")
# A date as printed on a page: `29th September 2016`.
_DATE = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(\d{4})")
# The kind of container that a heading naming a Part, Chapter or Schedule makes, and its tag.
_CONTAINER_KINDS = {
    "part": (ProvisionKind.PART, "Part"),
    "chapter": (ProvisionKind.CHAPTER, "Chapter"),
    "schedule": (ProvisionKind.SCHEDULE, "Schedule"),
}


class NoArticleError(ValueError):
    """No page given holds an `article`: the pages are not the text of a note."""


class _Drift(Drift):
    """The drift collector, with a method to report any description."""

    def report(self, description: str) -> None:
        """Counts an occurrence, and logs the first of each description as a warning."""
        self._note(description)


# ---- Pages ------------------------------------------------------------------------------------


def _parse(page: bytes) -> html.HtmlElement | None:
    """Parses a page without loading anything, or returns None if it holds no document."""
    if not page.strip():
        return None
    parser = html.HTMLParser(no_network=True, remove_comments=True, remove_pis=True)
    try:
        return html.document_fromstring(page, parser=parser)
    except (etree.ParserError, etree.XMLSyntaxError, ValueError):
        return None


def _article(root: html.HtmlElement | None) -> html.HtmlElement | None:
    """Returns the first `article` of a page, or None."""
    found = root.xpath("//article") if root is not None else []
    return found[0] if found else None


def _article_text(article: html.HtmlElement) -> str:
    """Returns the text of an article, with scripts and styles left out and whitespace folded."""
    parts = article.xpath(".//text()[not(ancestor::script) and not(ancestor::style)]")
    return _WS.sub(" ", "".join(parts)).strip()


def article_hash(page: bytes) -> str:
    """Returns a stable hash of the text of the `article` of a page.

    The text is the characters of the article with whitespace folded, so a change of markup that
    leaves the words alone, or of the page furniture, does not change the hash.

    Args:
        page: The bytes of a division page.

    Returns:
        The hash, as `utils.hashing.content_hash` gives it.

    Raises:
        NoArticleError: If the page has no `article`.
    """
    article = _article(_parse(page))
    if article is None:
        raise NoArticleError("the page has no article")
    return content_hash(_article_text(article).encode("utf-8"))


def division_urls(first: bytes, url: str) -> list[str]:
    """Returns the addresses of every division page of an explanatory note, from the first.

    The divisions are the targets of the links of the table of contents, `../<k>/index.htm`. Only
    a link to a page of the same note on the same site is kept, so a link to another site, another
    note or a non-http(s) address is never returned or followed.

    Args:
        first: The bytes of the page of division 1.
        url: The address of that page, such as
            `https://www.legislation.gov.uk/ukpga/2022/12/notes/division/1/index.htm`.

    Returns:
        The absolute addresses in order of division number, including the first page's own. If
        the address is not a division page of a note on an http(s) site, just `url`.
    """
    own = urlsplit(url)
    match = _DIVISION_PATH.match(own.path)
    if own.scheme not in ("http", "https") or not own.netloc or match is None:
        return [url]
    numbers = {int(match.group("k"))}
    root = _parse(first)
    for href in root.xpath("//a/@href") if root is not None else []:
        target = urlsplit(urljoin(url, href.strip()))
        found = _DIVISION_PATH.match(target.path)
        if (
            (target.scheme, target.netloc) == (own.scheme, own.netloc)
            and not target.query
            and found
            and found.group("base") == match.group("base")
            and 0 < int(found.group("k")) <= _MAX_DIVISIONS
        ):
            numbers.add(int(found.group("k")))
    base = f"{own.scheme}://{own.netloc}{match.group('base')}"
    return [f"{base}{k}/index.htm" for k in sorted(numbers)]


# ---- Headings and their links -----------------------------------------------------------------


class _Target(NamedTuple):
    """One provision (or range of provisions) that a label names."""

    kind: str  # section, schedule, part, chapter or paragraph
    start: str
    end: str | None


@dataclass(frozen=True)
class HeadingContext:
    """What the headings so far say about where a heading is: the Part and the Schedule."""

    part: str | None = None  # the number of the Part of the Act that the commentary is in
    schedule: str | None = None  # the number of the Schedule that the commentary is in
    section: str | None = None  # the highest section number that a heading has named so far

    def after(self, text: str, level: int = 2) -> HeadingContext:
        """Returns the context after a heading.

        * A section heading ends a Schedule, unless its number is not above the highest section
          named so far: the commentary on a Schedule that amends other Acts names the sections it
          is consequential on, which come back down the numbering. A Chapter heading ends a
          Schedule.
        * A Schedule heading of level 2 or 3 starts a Schedule. At level 4 or more it changes
          nothing.
        * A Part heading that names a Part of the open Schedule (`part_of_schedule`) changes
          nothing. Any other Part heading starts a Part of the Act and ends a Schedule.
        * Any other heading changes nothing.

        Args:
            text: The heading.
            level: The level of the heading, 2 for an `h2`.
        """
        targets = _targets(split_heading(text)[0])
        if not targets:
            return self
        first = targets[0]
        if first.kind == "section":
            if self.section and _order(first.start) <= _order(self.section):
                return self if self.schedule else replace(self, schedule=None)
            return replace(self, schedule=None, section=first.start)
        if first.kind == "schedule":
            return replace(self, schedule=first.start) if level <= 3 else self
        if first.kind == "chapter":
            return replace(self, schedule=None)
        if first.kind == "part" and not self.part_of_schedule(text, level):
            return HeadingContext(part=first.start, schedule=None, section=self.section)
        return self

    def part_of_schedule(self, text: str, level: int = 2) -> bool:
        """Returns whether a Part heading names a Part of the open Schedule, not of the Act.

        The notes print a Schedule's Parts at the level of the Schedule heading as well as below
        it, so an `h2` Part can be of the Schedule or of the Act. The rule, with a Schedule open:

        * A Part at level 3 or more is the Schedule's.
        * An `h2` Part is the Schedule's if no Part of the Act has been met, or its number is not
          above that of the Part of the Act that the commentary is in (the Parts of an Act are
          numbered on, and those of a Schedule start again at 1), or it has no title (the Parts
          of a Schedule are printed as `Part 1`).

        Args:
            text: The heading, as printed.
            level: The level of the heading, 2 for an `h2`.
        """
        label, title = split_heading(text)
        targets = _targets(label)
        if not self.schedule or not targets or targets[0].kind != "part":
            return False
        if level > 2 or self.part is None:
            return True
        return _order(targets[0].start) <= _order(self.part) or not title

    def scoped(self, text: str, level: int = 2) -> HeadingContext:
        """Returns the context that a heading's own label is read in.

        A Part heading that names a Part of the Act is read outside the open Schedule.
        """
        targets = _targets(split_heading(text)[0])
        is_part = bool(targets) and targets[0].kind == "part"
        if is_part and self.schedule and not self.part_of_schedule(text, level):
            return replace(self, schedule=None)
        return self


def _order(number: str) -> tuple[int, str]:
    """Returns the sort key of a provision number: `10A` is after `10` and before `11`."""
    match = re.match(r"(\d+)([A-Z]*)", number)
    return (int(match.group(1)), match.group(2)) if match else (0, number)


def split_heading(text: str) -> tuple[str | None, str]:
    """Splits a heading into its label and its title.

    The label is what comes before the first colon or spaced dash. It is returned only if the
    whole of it names units in one of these ways, where each number is digits with up to three
    capital letters (`292A`): `Section 5`, `Sections 5 to 7`, `Sections 5-7`, `Sections 5, 6 and
    8`, `Section 5 and Schedule 2`, `Schedule 3`, `Part 2`, `Chapter 1`, `Paragraph 4` or
    `Paragraphs 4 to 6`. A heading that is only a label has an empty title.

    Args:
        text: The heading, as printed.

    Returns:
        The label and the title, such as `("Sections 70 to 74", "Interpretation")`. The label
        is None and the title is the text of a heading that has no such label.
    """
    text = _WS.sub(" ", text).strip()
    cut = _SEPARATOR.search(text)
    if cut and _LABEL.fullmatch(text[: cut.start()]):
        return text[: cut.start()], text[cut.end() :]
    if _LABEL.fullmatch(text):
        return text, ""
    return None, text


def _targets(label: str | None) -> list[_Target]:
    """Returns what a label names, in order, or an empty list if it is not a label."""
    if not label or not _LABEL.fullmatch(label):
        return []
    found = []
    for group in _GROUP_PARTS.finditer(label):
        kind = group.group("word").lower().rstrip("s")
        for item in _RANGE_PARTS.finditer(group.group("items")):
            found.append(_Target(kind, item.group("start"), item.group("end")))
    return found


def _address(
    item: LegislationId, target: _Target, number: str, context: HeadingContext
) -> str | None:
    """Returns the `/id/` URI of one number of a target in a context, or None if it has none."""
    base = item.id_uri
    match target.kind:
        case "section" | "schedule":
            return f"{base}/{target.kind}/{number}"
        case "part":
            if context.schedule:
                return f"{base}/schedule/{context.schedule}/part/{number}"
            return f"{base}/part/{number}"
        case "chapter":
            if context.part:
                return f"{base}/part/{context.part}/chapter/{number}"
            return f"{base}/chapter/{number}"
        case "paragraph":
            return (
                f"{base}/schedule/{context.schedule}/paragraph/{number}"
                if context.schedule
                else None
            )
    return None


def item_ref(item: LegislationId, raw: str | None = None) -> ProvisionRef:
    """Returns the link of a passage to the item as a whole."""
    return ProvisionRef(uri=item.id_uri, via=JoinKind.ITEM, raw=raw)


def heading_refs(
    text: str,
    item: LegislationId,
    context: HeadingContext | None = None,
    known: AbstractSet[str] | None = None,
    level: int = 2,
) -> list[ProvisionRef]:
    """Returns the links that a heading makes to the provisions of an item.

    Nothing is guessed. A heading links only when its label is of a shape that `split_heading`
    describes, and a link resolves only when its URI is one of `known`. Each number in the label
    gives a link of kind `HEADING`, to the URI that the item and the context give it:
    `section/5`, `schedule/3`, `part/2` (`schedule/3/part/2` for a Part of the open Schedule, see
    `HeadingContext.part_of_schedule`), `chapter/1`
    (`part/2/chapter/1` inside a Part) and `schedule/3/paragraph/4`.

    Args:
        text: The heading, as printed (`Section 3: Protected rent debt`).
        item: The item that the note belongs to.
        context: The Part and Schedule that the headings before this one name.
        known: The `/id/` URIs of the provisions of the item, as held in `Provision.uri`. None
            if they are not known. Then no link is resolved, and a `Paragraph` heading that has
            a Schedule in its context gives a link that has not been checked against the item.
        level: The level of the heading, 2 for an `h2`.

    Returns:
        A link of kind `HEADING` for each number in the label. A `Paragraph` heading that has no
        Schedule in its context, or whose provision the item does not have, gives one link of
        kind `ITEM`. A heading with no label gives none, unless it begins with a bare number
        (`_bare_refs`).
    """
    context = (context or HeadingContext()).scoped(text, level)
    label, _ = split_heading(text)
    raw = _WS.sub(" ", text).strip()
    refs: list[ProvisionRef] = []
    fallback = False
    for target in _targets(label):
        uri = _address(item, target, target.start, context)
        end = _address(item, target, target.end, context) if target.end else None
        if uri is None or (target.kind == "paragraph" and known is not None and uri not in known):
            fallback = True
            continue
        refs.append(
            ProvisionRef(
                uri=uri,
                end=end,
                via=JoinKind.HEADING,
                resolved=uri if known is not None and uri in known else None,
                resolved_end=end if known is not None and end in known else None,
                raw=raw,
            )
        )
    if not refs and fallback:
        return [item_ref(item, raw)]
    if not refs and (bare := _BARE_NUMBER.match(raw)):
        return _bare_refs(raw, bare["number"], item, context, known)
    return refs


def _bare_refs(
    raw: str,
    number: str,
    item: LegislationId,
    context: HeadingContext,
    known: AbstractSet[str] | None,
) -> list[ProvisionRef]:
    """Returns the link of a heading that begins with a bare number (`11: Enforcement`).

    The number is that of a paragraph of the open Schedule or of a section, if the item has one.
    If it has neither the heading is of a provision that the Act inserts into another enactment,
    and the link is to the item as a whole, so that it takes no link from the headings above.
    """
    base = item.id_uri
    candidates = [f"{base}/section/{number}"]
    if context.schedule:
        candidates.insert(0, f"{base}/schedule/{context.schedule}/paragraph/{number}")
    for uri in candidates:
        if known is not None and uri in known:
            return [ProvisionRef(uri=uri, via=JoinKind.HEADING, resolved=uri, raw=raw)]
    return [item_ref(item, raw)]


# ---- The tree being built ---------------------------------------------------------------------


@dataclass
class _Node:
    """A provision that is being built: its content grows until the division is finished."""

    kind: ProvisionKind
    tag: str
    depth: int  # how deep the node nests: a heading's level, so a deeper node is nested in it
    number: str | None = None
    title: str = ""
    uri: str | None = None
    level: int | None = None
    refs: list[ProvisionRef] = field(default_factory=list)
    content: list[Content | _Node] = field(default_factory=list)
    unit: bool = False  # a unit of commentary: it holds text and no headings


def _text(element: html.HtmlElement) -> str:
    """Returns the text of an element with whitespace folded."""
    return _WS.sub(" ", element.text_content()).strip()


def _class(element: html.HtmlElement) -> set[str]:
    """Returns the class names of an element."""
    return set((element.get("class") or "").split())


def _integer(value: str | None, default: int | None = None) -> int | None:
    """Reads the leading digits of a value, such as `1642.`, or returns the default."""
    match = re.match(r"\s*(\d+)", value or "")
    return int(match.group(1)) if match else default


def _tidy(runs: list[Inline]) -> list[Inline]:
    """Joins adjacent text, folds its whitespace, and trims the line; empty if nothing is left."""
    out: list[Inline] = []
    for run in runs:
        if isinstance(run, Text) and out and isinstance(out[-1], Text):
            out[-1] = Text(text=_WS.sub(" ", out[-1].text + run.text))
        elif isinstance(run, Text):
            if run.text:
                out.append(Text(text=_WS.sub(" ", run.text)))
        else:
            out.append(run)
    if out and isinstance(out[0], Text):
        out[0] = Text(text=out[0].text.lstrip())
    if out and isinstance(out[-1], Text):
        out[-1] = Text(text=out[-1].text.rstrip())
    out = [r for r in out if not (isinstance(r, Text) and not r.text)]
    return out if any(not isinstance(r, Text) or r.text.strip() for r in out) else []


def _has_text(runs: Sequence[Inline]) -> bool:
    """Returns whether runs hold characters, however deep."""
    for run in runs:
        if isinstance(run, Text) and run.text.strip():
            return True
        if (children := getattr(run, "children", None)) and _has_text(children):
            return True
    return False


class _Converter:
    """Converts the pages of one explanatory note.

    It holds what the divisions share (footnotes, resources and the paragraph numbers) and, for the
    division being converted, the stack of nodes that are open. Each heading closes the nodes that
    it does not nest in, and then opens a node of its own.
    """

    def __init__(
        self, item: LegislationId, known: AbstractSet[str], drift: _Drift, urls: Sequence[str]
    ) -> None:
        self.item = item
        self.known = known
        self.drift = drift
        self.urls = urls
        self.explanatory_note_id = f"{item.id_uri}/notes"
        self.footnotes: dict[str, Footnote] = {}
        self.resources: dict[str, Resource] = {}
        self.last_number: int | None = None  # the number of the latest numbered paragraph
        self.numbers: set[int] = set()
        # Per division:
        self.page = 0
        self.url = ""
        self.stack: list[_Node] = []
        self.context = HeadingContext()
        self.page_footnotes: dict[str, str] = {}
        self.texts = 0
        self.images = 0

    # ---- division -----------------------------------------------------------------------------

    def division(self, article: html.HtmlElement, root: html.HtmlElement, index: int) -> _Node:
        """Converts the article of one page into a division node.

        The division is a node of kind `DIVISION` titled by the `h2` of class `title`, with the
        address `<note id>/division/<k>`. Text that comes before the first heading is its own. The
        heading context starts afresh for each division.
        """
        url = self.urls[index] if index < len(self.urls) else ""
        found = _DIVISION_PATH.match(urlsplit(url).path)
        self.page = int(found.group("k")) if found else index + 1
        self.url = url
        self.texts = self.images = 0
        self.page_footnotes = self._footnote_definitions(article)
        titles = article.xpath('./h2[contains(@class,"title")] | ./header/h2')
        title = _text(titles[0]) if titles else ""
        if not title:
            toc = root.xpath(f'//a[@href="../{self.page}/index.htm"]')
            title = _text(toc[0]) if toc else ""
            self.drift.report("division page with no title")
        self.context = HeadingContext()
        division = self._heading_node(
            title,
            2,
            ProvisionKind.DIVISION,
            "Division",
            uri=f"{self.explanatory_note_id}/division/{self.page}",
        )
        division.depth = 1
        division.refs = division.refs or [item_ref(self.item)]
        self.context = self.context.after(title, 2)
        self.stack = [division]
        for child in article:
            self._child(child, titles[0] if titles else None)
        if not self.texts and self.images:
            self.drift.report("division that is only an image, with no text")
        return division

    def _child(self, element: html.HtmlElement, title: html.HtmlElement | None) -> None:
        """Converts one child of the article."""
        tag = element.tag
        if not isinstance(tag, str) or element is title:
            return
        if tag == "header":
            if not element.xpath("./h2"):
                self.stack[-1].content.extend(self._block(element))
            return
        if tag in _HEADINGS:
            self._heading(element, int(tag[1]))
        elif tag == "ol":
            self._numbered(element)
        elif tag == "p" and (number := self._typed_number(element)) is not None:
            self._paragraph(number[0], number[1])
        else:
            if tag not in ("p", "ul", "table", "div") and tag not in _SKIP:
                self.drift.report(f"unexpected <{tag}> in the article")
            self.stack[-1].content.extend(self._block(element))

    # ---- headings -----------------------------------------------------------------------------

    def _heading_node(
        self,
        text: str,
        level: int,
        kind: ProvisionKind,
        tag: str,
        *,
        uri: str | None = None,
        unit: bool = False,
    ) -> _Node:
        """Makes the node of a heading, with the links that the heading and the context give."""
        label, title = split_heading(text)
        refs = heading_refs(text, self.item, self.context, self.known, level)
        return _Node(
            kind=kind,
            tag=tag,
            depth=level,
            number=label,
            title=title,
            uri=uri,
            refs=refs,
            unit=unit,
        )

    def _heading(self, element: html.HtmlElement, level: int) -> None:
        """Opens a container or a unit for a heading, or notes a heading about another Act.

        An `h2` or `h3` that names a Part, a Chapter or a Schedule opens a container of that kind.
        A Chapter is nested in the Part before it, and a Part of a Schedule in that Schedule. Any
        other `h2` or `h3` (`Neighbourhood planning`) opens a container of kind `CROSSHEADING`.
        An `h4`, or an `h2` or `h3` that names a section or a schedule paragraph, opens a unit of
        commentary, which holds the text up to the next heading. An `h5`, and a heading that
        begins `New` (`New section 292A`), name provisions that the Act inserts into another
        enactment. They are kept as a bold line of the commentary that they are in, and are never
        linked to a provision. A heading that gives no links takes those of the nearest open
        heading that has them.
        """
        text = _text(element)
        if not text:
            return
        if level >= 5 or _NEW.match(text):
            self.stack[-1].content.append(self._bold(text))
            return
        first = next(iter(_targets(split_heading(text)[0])), None)
        if level >= 4 or (first and first.kind in ("section", "paragraph")):
            node = self._heading_node(text, level, ProvisionKind.PROVISION, "Commentary", unit=True)
            while len(self.stack) > 1 and self.stack[-1].unit:
                self.stack.pop()
        else:
            kind, tag = _CONTAINER_KINDS.get(
                first.kind if first else "", (ProvisionKind.CROSSHEADING, "Heading")
            )
            node = self._heading_node(text, level, kind, tag)
            node.depth = self._depth(kind, level, self.context.scoped(text, level))
            while len(self.stack) > 1 and (
                self.stack[-1].unit or self.stack[-1].depth >= node.depth
            ):
                self.stack.pop()
        if not node.refs:
            node.refs = self._enclosing_refs()
        self.stack[-1].content.append(node)
        self.stack.append(node)
        self.context = self.context.after(text, level)

    def _enclosing_refs(self) -> list[ProvisionRef]:
        """Returns the links of the nearest open heading that has heading links.

        If no open heading has them, the result is the link to the item as a whole.
        """
        for node in reversed(self.stack):
            if node.refs and node.refs[0].via is JoinKind.HEADING:
                return node.refs
        return [item_ref(self.item)]

    def _depth(self, kind: ProvisionKind, level: int, context: HeadingContext) -> int:
        """Returns how deep a container nests: a Chapter is in its Part, a Part in its Schedule.

        `context` is the one that the heading's own label is read in (`HeadingContext.scoped`).
        """
        inside = {ProvisionKind.CHAPTER: ProvisionKind.PART}.get(kind)
        if kind is ProvisionKind.PART and context.schedule:
            inside = ProvisionKind.SCHEDULE
        for node in reversed(self.stack):
            if inside and node.kind is inside:
                return max(level, node.depth + 1)
        return level

    def _bold(self, text: str) -> Paragraph:
        """Returns a heading that does not open a unit, as a bold line of the text it is in."""
        self.texts += 1
        return Paragraph(runs=[Marked(mark="strong", children=[Text(text=text)])])

    # ---- numbered paragraphs ------------------------------------------------------------------

    def _numbered(self, element: html.HtmlElement) -> None:
        """Converts an `ol` of the article: each `li` is a numbered paragraph.

        The first number is the `start` of the `ol`, which may carry a full stop (`1642.`), or else
        the number after the last paragraph. The numbers run on from one `ol` to the next across
        the whole note.
        """
        start = _integer(element.get("start"))
        if start is None:
            start = (self.last_number or 0) + 1
            self.drift.report("numbered list with no usable start")
        for child in element:
            if not isinstance(child.tag, str):
                continue
            if child.tag == "li":
                self._paragraph(start, self._mixed(child))
                start += 1
            else:
                self.stack[-1].content.extend(self._block(child))

    def _typed_number(self, element: html.HtmlElement) -> tuple[int, list[Content]] | None:
        """Reads a `p` whose number is typed in it, as `7. Text` or in a `span.number`."""
        lead = next(iter(element), None)
        if lead is not None and lead.tag == "span" and "number" in _class(lead):
            number = _integer(_text(lead))
            if number is not None:
                blocks = self._mixed(element, skip=lead)
                self.drift.report("numbered paragraph outside a list")
                return number, blocks
        match = _TYPED_NUMBER.match((element.text or "").lstrip())
        if match and (self.last_number is None or int(match.group(1)) == self.last_number + 1):
            blocks = self._mixed(element)
            first = blocks[0] if blocks else None
            if isinstance(first, Paragraph) and first.runs and isinstance(first.runs[0], Text):
                lead = _TYPED_NUMBER.match(first.runs[0].text)
                if lead:
                    text = Text(text=first.runs[0].text[lead.end() :])
                    blocks[0] = first.model_copy(update={"runs": [text, *first.runs[1:]]})
                    self.drift.report("paragraph number typed in the text")
                    return int(lead.group(1)), blocks
        return None

    def _paragraph(self, number: int, blocks: list[Content]) -> None:
        """Adds a numbered paragraph to the node that is open."""
        fresh = number not in self.numbers
        if not fresh:
            self.drift.report("paragraph number repeated in the note")
        self.numbers.add(number)
        self.last_number = number
        self.stack[-1].content.append(
            _Node(
                kind=ProvisionKind.PARAGRAPH,
                tag="NumberedPara",
                depth=0,
                level=1,
                number=str(number),
                uri=f"{self.explanatory_note_id}/paragraph/{number}" if fresh else None,
                content=list(blocks),
            )
        )

    # ---- blocks -------------------------------------------------------------------------------

    def _mixed(
        self, element: html.HtmlElement, skip: html.HtmlElement | None = None
    ) -> list[Content]:
        """Converts an element that holds text and blocks into blocks.

        Runs of text and inline elements make a paragraph. A block element ends the paragraph and
        is converted on its own.
        """
        out: list[Content] = []
        runs: list[Inline] = []

        def flush() -> None:
            line = _tidy(runs)
            runs.clear()
            if line:
                self.texts += _has_text(line)
                out.append(Paragraph(runs=line))

        runs.append(Text(text=element.text or ""))
        for child in element:
            if isinstance(child.tag, str) and child is not skip:
                if child.tag in _SKIP:
                    pass
                elif (
                    child.tag in _HEADINGS
                    or child.tag in ("p", "ul", "ol", "table")
                    or (child.tag in _CONTAINERS)
                ):
                    flush()
                    out.extend(self._block(child))
                else:
                    runs.extend(self._inline(child))
            runs.append(Text(text=child.tail or ""))
        flush()
        return out

    def _block(self, element: html.HtmlElement) -> list[Content]:
        """Converts one block element into blocks."""
        tag = element.tag
        if tag in _SKIP or (tag == "div" and "footnotes" in _class(element)):
            return []
        if tag in ("ul", "ol"):
            return [self._list(element)]
        if tag == "table":
            return [self._table(element)]
        blocks = self._mixed(element)
        if tag in _HEADINGS:
            return [
                Paragraph(runs=[Marked(mark="strong", children=b.runs)])
                for b in blocks
                if isinstance(b, Paragraph)
            ]
        return blocks

    def _list(self, element: html.HtmlElement) -> ListBlock:
        """Converts a `ul` or `ol` that is inside the text into a list."""
        ordered = element.tag == "ol"
        list_type = _LIST_TYPES.get(element.get("type") or "") if ordered else None
        items = []
        for child in element:
            if not isinstance(child.tag, str) or child.tag in _SKIP:
                continue
            if child.tag == "li":
                items.append(ListItem(blocks=self._mixed(child)))
            else:
                items.append(ListItem(number_override="", blocks=self._block(child)))
        return ListBlock(
            ordered=ordered,
            list_type=list_type,
            decoration="parens"
            if list_type in ("alpha", "roman", "alphaUpper", "romanUpper")
            else None,
            start=_integer(element.get("start")) if ordered else None,
            items=items,
        )

    def _table(self, element: html.HtmlElement) -> Table:
        """Converts a table, keeping its cells, their spans and their headings."""
        groups: dict[str, RowGroup] = {}
        body: list[RowGroup] = []
        loose: list[Row] = []
        caption: Tagged | None = None
        for child in element:
            if child.tag in ("thead", "tfoot"):
                groups[child.tag] = RowGroup(rows=self._rows(child))
            elif child.tag == "tbody":
                body.append(RowGroup(rows=self._rows(child)))
            elif child.tag == "tr":
                loose.extend(self._rows(element, only=child))
            elif child.tag == "caption":
                caption = Tagged(tag="caption", runs=_tidy(self._inline_children(child)))
        if loose:
            body.append(RowGroup(rows=loose))
        return Table(
            summary=element.get("summary") or None,
            caption=caption,
            header=groups.get("thead"),
            body=body,
            footer=groups.get("tfoot"),
        )

    def _rows(self, parent: html.HtmlElement, only: html.HtmlElement | None = None) -> list[Row]:
        """Converts the `tr` children of an element into rows, or only the row `only` if given."""
        rows = []
        for tr in [only] if only is not None else parent:
            if tr.tag != "tr":
                continue
            cells = [
                Cell(
                    heading=cell.tag == "th",
                    colspan=max(1, _integer(cell.get("colspan"), 1) or 1),
                    rowspan=max(1, _integer(cell.get("rowspan"), 1) or 1),
                    blocks=self._mixed(cell),
                )
                for cell in tr
                if cell.tag in ("td", "th")
            ]
            rows.append(Row(cells=cells))
        return rows

    # ---- inline runs --------------------------------------------------------------------------

    def _inline_children(self, element: html.HtmlElement) -> list[Inline]:
        """Converts the text and elements inside an element into runs."""
        runs: list[Inline] = [Text(text=element.text or "")]
        for child in element:
            if isinstance(child.tag, str) and child.tag not in _SKIP:
                runs.extend(self._inline(child))
            runs.append(Text(text=child.tail or ""))
        return runs

    def _inline(self, element: html.HtmlElement) -> list[Inline]:
        """Converts an inline element into runs: marks, links, footnote references and images."""
        tag = element.tag
        classes = _class(element)
        if tag == "br":
            return [Text(text=" ")]
        if tag == "img":
            return self._image(element)
        if tag == "span" and "FootnoteReference" in classes:
            return self._footnote_reference(element)
        children = self._inline_children(element)
        if tag == "a" and element.get("href") is not None:
            return self._link(element, children)
        if tag in _STRONG:
            return [Marked(mark="strong", children=children)] if _has_text(children) else children
        if tag in _EMPHASIS or "CItalic" in classes:
            return [Marked(mark="emphasis", children=children)] if _has_text(children) else children
        if tag in ("sup", "sub"):
            mark = "superscript" if tag == "sup" else "subscript"
            return [Marked(mark=mark, children=children)]
        return children

    def _link(self, element: html.HtmlElement, children: list[Inline]) -> list[Inline]:
        """Converts a link, keeping its address as written and never following it."""
        href = (element.get("href") or "").strip()
        runs = _tidy(children)
        if not href or not _has_text(runs):
            return children
        title = element.get("title") or None
        if href.startswith("#"):
            return [Link(ref=href[1:], title=title, children=runs)]
        return [Link(uri=href, title=title, children=runs)]

    def _image(self, element: html.HtmlElement) -> list[Inline]:
        """Converts an image that is content. The icon of a link that opens a window is dropped."""
        source = (element.get("src") or "").strip()
        if "newWin" in _class(element) or not source:
            return []
        address = urljoin(self.url, source) if self.url else source
        parts, own = urlsplit(address), urlsplit(self.url)
        if parts.scheme not in ("http", "https") or parts.netloc != own.netloc:
            self.drift.report("image that is not a file of the site")
            return []
        self.images += 1
        rid = f"d{self.page}-image-{self.images}"
        name = urlsplit(source).path.rsplit(".", 1)
        self.resources[rid] = Resource(
            id=rid,
            versions=[
                ResourceVersion(
                    kind="external", uri=address, format=name[1].lower() if len(name) == 2 else None
                )
            ],
        )
        attrs = {k: v for k in ("width", "height") if (v := element.get(k))}
        return [Image(resource=rid, description=element.get("alt") or None, attrs=attrs)]

    # ---- footnotes ----------------------------------------------------------------------------

    def _footnote_definitions(self, article: html.HtmlElement) -> dict[str, str]:
        """Reads the footnotes of a page, and returns their ids by the number printed."""
        found = {}
        for mark in article.xpath(
            './/div[contains(@class,"footnotes")]//span[contains(@class,"footnoteRef")]'
        ):
            number = _text(mark)
            text = mark.xpath('following-sibling::span[contains(@class,"footnoteText")][1]')
            if not number or not text:
                continue
            fid = f"d{self.page}-footnote-{number}"
            runs = _tidy(self._inline_children(text[0]))
            self.footnotes[fid] = Footnote(
                id=fid, number=number, content=[Paragraph(runs=runs)] if runs else []
            )
            found[number] = fid
        return found

    def _footnote_reference(self, element: html.HtmlElement) -> list[Inline]:
        """Converts a footnote reference into a reference to the page's footnote."""
        fid = self.page_footnotes.get(_text(element))
        if fid is None:
            self.drift.report("footnote reference with no footnote on the page")
            return []
        return [NoteRef(note="footnote", ref=fid)]


# ---- The explanatory note ------------------------------------------------------------------------


def _freeze(node: _Node, owners: dict[int, list[ProvisionRef]]) -> Provision:
    """Makes the provision of a node, and records the links of every node by identity."""
    content: list[Content] = [
        _freeze(c, owners) if isinstance(c, _Node) else c for c in node.content
    ]
    provision = Provision(
        tag=node.tag,
        kind=node.kind,
        level=node.level,
        uri=node.uri,
        number=node.number,
        title=[Text(text=node.title)] if node.title else [],
        content=content,
    )
    owners[id(provision)] = node.refs
    own = [
        c
        for c in content
        if not (isinstance(c, Provision) and c.kind is not ProvisionKind.PARAGRAPH)
    ]
    if own:
        owners[id(own[0])] = node.refs
    return provision


def _with_citations(
    found: list[ProvisionRef], passage: Passage, item: LegislationId, known: AbstractSet[str]
) -> list[ProvisionRef]:
    """Returns the links of a passage: those of its heading, then the provisions its text cites.

    A citation of a provision that a heading link already names is not repeated. The text under
    a division that is an annex (the territorial extent table, the progress of the Bill, the
    Hansard references) is not read, and a `Part` with no Schedule named is not read under a
    Schedule heading. A passage with no link at all is linked to the item as a
    whole.
    """
    links = [r for r in found if r.via is not JoinKind.ITEM]
    seen = {(r.uri, r.end) for r in links}
    annex = passage.path and passage.path[0].lower().startswith("annex")
    in_schedule = any(_SCHEDULE_HEADING.match(heading) for heading in passage.path)
    text = "" if annex else passage_text(passage)
    for cited in citation_refs(text, item, known, in_schedule=in_schedule):
        if (cited.uri, cited.end) not in seen:
            links.append(cited)
    return links or found or [item_ref(item)]


def _publication_date(value: str, drift: _Drift) -> dt.date | None:
    """Reads the date of a page, as `29th September 2016`."""
    match = _DATE.search(value)
    if match:
        for form in ("%d %B %Y", "%d %b %Y"):
            try:
                return dt.datetime.strptime(" ".join(match.groups()), form).date()
            except ValueError:
                continue
    if value.strip():
        drift.report("unreadable publication date")
    return None


def parse_html(
    pages: Sequence[bytes],
    *,
    item: LegislationId,
    urls: Sequence[str],
    known: AbstractSet[str],
    retrieved_at: dt.datetime | None = None,
) -> ExplanatoryNote:
    """Converts the division pages of the HTML notes of an Act into an `ExplanatoryNote`.

    Args:
        pages: The bytes of the division pages, in order.
        item: The Act that the notes belong to.
        urls: The address of each page, in the same order.
        known: The `/id/` URIs of the provisions of the Act, as held in `Provision.uri`. A
            link from a heading resolves only if its URI is one of these.
        retrieved_at: When the pages were fetched.

    Returns:
        The note, whose id is `<id URI of the Act>/notes`. Its title is the title in the `meta`
        of the pages and its date is the publication date of the notes on the site. Its links are
        by passage key (`model.explanatory_notes.passages`).

    Raises:
        NoArticleError: If no page has an `article`.
    """
    drift = _Drift()
    converter = _Converter(item, known, drift, urls)
    body: list[Provision] = []
    owners: dict[int, list[ProvisionRef]] = {}
    hashes: list[str] = []
    title: str | None = None
    date: dt.date | None = None
    for index, page in enumerate(pages):
        root = _parse(page)
        article = _article(root)
        if root is None or article is None:
            drift.report("page with no article")
            hashes.append(content_hash(b""))
            continue
        hashes.append(content_hash(_article_text(article).encode("utf-8")))
        meta = {m.get("name"): m.get("content") or "" for m in root.xpath("//meta[@name]")}
        if title is None:
            heading = root.xpath("//title")
            title = meta.get("Title") or (_text(heading[0]) if heading else None)
        if date is None and meta.get("Date"):
            date = _publication_date(meta["Date"], drift)
        body.append(_freeze(converter.division(article, root, index), owners))
    if not body:
        raise NoArticleError("none of the pages has an article")
    explanatory_note = ExplanatoryNote(
        id=converter.explanatory_note_id,
        item=item,
        kind=ExplanatoryNoteKind.EXPLANATORY_NOTE,
        title=title or None,
        date=date,
        source=ExplanatoryNoteSource(
            form=ExplanatoryNoteForm.EN_HTML,
            urls=list(urls),
            retrieved_at=retrieved_at,
            content_hash=content_hash("\n".join(hashes).encode("ascii")),
        ),
        has_text=True,
        body=body,
        footnotes=converter.footnotes,
        resources=converter.resources,
    )
    refs = {}
    for passage in passages(explanatory_note):
        found = owners.get(id(passage.provision))
        if found is None and passage.provision.content:
            found = owners.get(id(passage.provision.content[0]))
        if found is None:
            drift.report("passage whose heading is not known")
        refs[passage.key] = _with_citations(found or [], passage, item, known)
    return explanatory_note.model_copy(update={"refs": refs})
