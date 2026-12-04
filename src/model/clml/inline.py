"""Conversion of CLML inline content into inline runs.

`InlineParser` converts the mixed content of an element (text interleaved with marks, citations,
links, amendment markers and note references) into the runs of `model.content`. It also
normalises whitespace and finds elisions. `BlockParser` uses it for every paragraph, and
`ProvisionParser` for the numbers and headings of provisions.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from functools import partial
from typing import TYPE_CHECKING, Literal

from lxml.etree import _Element

from model.clml.xml import attrs, build_node, check_attributes, flag, local, parse_extent
from model.content import (
    Amendment,
    Citation,
    Elision,
    FallbackInline,
    Inline,
    Link,
    Marked,
    NoteKind,
    NoteRef,
    Text,
)

if TYPE_CHECKING:
    from model.clml.parser import Parser

InlineHandler = Callable[[_Element], list[Inline]]

# Whitespace.
#
# Whitespace inside text is always meaningful. A space between two inline siblings, as in
# `<Emphasis>a</Emphasis> <Emphasis>b</Emphasis>`, separates two words. Documents differ only in
# how much whitespace surrounds and splits the text: indentation after a tag, line breaks inside
# a sentence, or double spaces left where a marker was removed.
#
# So the text of one paragraph or heading is treated as a single flow and normalised in three
# rules:
#
# 1. Every run of ASCII whitespace becomes one space.
# 2. A space is dropped when the flow already ends in a space. This holds across element
#    boundaries and around note references.
# 3. The flow is stripped at both ends.
#
# Non-ASCII spaces, such as the no-break and thin spaces, are deliberate and are kept. Whitespace
# between block-level elements is not text at all, and `BlockParser` ignores it.

_WS = re.compile(r"[ \t\r\n\f]+")

# Elisions.
#
# An elision is a run of three or more dots, with optional whitespace between them: `...`,
# `. . .`, or the 32-dot string that stands for a whole repealed provision. It stands for
# repealed text. A run of dots that is attached to a word, such as `etc...`, is ordinary text.
#
# A run of exactly four dots (`....` or `... .`) is an elision of three dots followed by the
# full stop that ends the sentence. Only the first three dots are the elision.
_ELISION = re.compile(r"(?<![\w.])\.(?:\s*\.){2,}(?![\w.])")
_THREE_DOTS = re.compile(r"\.\s*\.\s*\.")

# The amendment elements, and the kind of change that each one records.
_CHANGES: Mapping[str, Literal["addition", "substitution", "repeal"]] = {
    "Addition": "addition",
    "Substitution": "substitution",
    "Repeal": "repeal",
}

# The `Name` values of a `Character` element, and the text that each stands for. A padding
# character only affects layout, so it becomes an ordinary space.
_CHARACTERS = {
    "EmSpace": "\u2003",
    "EnSpace": "\u2002",
    "ThinSpace": "\u2009",
    "NonBreakingSpace": "\u00a0",
    "Minus": "\u2212",
    "DotPadding": " ",
    "LinePadding": " ",
    "BoxPadding": " ",
}

# The elements that mark up a span of text. Each becomes a `Marked` run whose `mark` is the
# lower-cased element name.
_MARKS = (
    "Emphasis",
    "Strong",
    "Expanded",
    "Uppercase",
    "SmallCaps",
    "Superior",
    "Inferior",
    "Underline",
    "Strike",
    "Term",
    "Acronym",
    "Abbreviation",
    "InlineAmendment",
    "InlineExtract",
)


class InlineParser:
    """Converts mixed content (text and inline elements) into inline runs.

    Each inline element is converted by the method that `handlers` gives for its name:

    * The names in `_MARKS` (`Emphasis`, `Strong`, `Term`, `InlineAmendment` and so on) become
      `Marked` runs.
    * `Citation` and `CitationSubRef` become `Citation` runs.
    * `InternalLink` and `ExternalLink` become `Link` runs.
    * `Addition`, `Substitution` and `Repeal` become `Amendment` runs.
    * `CommentaryRef`, `FootnoteRef` and `MarginNoteRef` become `NoteRef` runs.
    * `Character` becomes `Text` holding the character that its `Name` stands for.

    An element with no handler is kept as a `FallbackInline` and reported to drift. Text that
    contains elisions is split into `Text` and `Elision` runs.

    Attributes:
        parser: The parser that owns this converter.
        drift: The record to which unfamiliar content is reported.
        handlers: The handler for each inline element name, as listed above. Each takes the
            element and returns the runs that replace it. The table is built when the converter
            is created.
    """

    def __init__(self, parser: Parser) -> None:
        self.parser = parser
        self.drift = parser.drift
        self.handlers: dict[str, InlineHandler] = {
            **dict.fromkeys(_MARKS, self._parse_marked),
            "Citation": self._parse_citation,
            "CitationSubRef": self._parse_citation_sub_ref,
            "InternalLink": self._parse_internal_link,
            "ExternalLink": self._parse_external_link,
            **dict.fromkeys(_CHANGES, self._parse_amendment),
            "CommentaryRef": partial(self._parse_note_ref, "commentary"),
            "FootnoteRef": partial(self._parse_note_ref, "footnote"),
            "MarginNoteRef": partial(self._parse_note_ref, "margin"),
            "Character": self._parse_character,
        }

    def parse_items(self, items: Iterable[str | _Element], parent: str) -> list[Inline]:
        """Parses a sequence of text and inline elements into runs, as `parse_inline` does.

        This serves content that is not the whole of one element, such as the loose text and
        inline children that sit between the block children of an element.

        Args:
            items: The text strings and inline elements, in order. A string is text as written,
                such as `element.text` or a child's `tail`.
            parent: The name of the element that holds the items, used when reporting an
                unfamiliar element to drift.

        Returns:
            The runs, with whitespace normalised.
        """
        return _finish(self._parse_items(items, parent))

    def parse_inline(self, element: _Element) -> list[Inline]:
        """Parses the mixed content of an element into inline runs.

        The runs are text, marks, citations, links, amendments, note references and elisions.
        Whitespace is normalised as one flow (see `_finish`).

        Args:
            element: The element whose text and children are converted.

        Returns:
            The runs.
        """
        return self.parse_items(_items(element), local(element))

    def _parse_runs(self, element: _Element) -> list[Inline]:
        """Parses the content of `element` into runs, before whitespace is normalised.

        The handlers use it for their children. The normalisation is done once, over the whole
        paragraph or heading.
        """
        return self._parse_items(_items(element), local(element))

    def _parse_items(self, items: Iterable[str | _Element], parent: str) -> list[Inline]:
        """Converts text and elements into runs, before whitespace is normalised."""
        out: list[Inline] = []
        for item in items:
            if isinstance(item, str):
                out.extend(_text_runs(item))
                continue
            name = local(item)
            handler = self.handlers.get(name)
            if handler is not None:
                out.extend(handler(item))
            else:
                self.drift.unknown_element(name, parent)
                out.append(
                    FallbackInline(tag=name, attrs=attrs(item), children=self._parse_runs(item))
                )
        return out

    def _parse_marked(self, element: _Element) -> list[Inline]:
        """Converts a mark such as `Emphasis` into a `Marked` run. Other attributes are kept."""
        return [
            build_node(
                Marked,
                element,
                self.drift,
                {"id": "id"},
                keep_rest=True,
                mark=local(element).lower(),
                children=self._parse_runs(element),
            )
        ]

    def _parse_citation(self, element: _Element) -> list[Inline]:
        """Converts a `Citation` into a `Citation` run."""
        mapping = {
            "URI": "uri",
            "Class": "doc_class",
            "Year": "year",
            "Number": "number",
            "AlternativeNumber": "alternative_number",
            "Title": "title",
            "Date": "date",
            "id": "id",
            "SectionRef": "section_ref",
        }
        return [
            build_node(Citation, element, self.drift, mapping, children=self._parse_runs(element))
        ]

    def _parse_citation_sub_ref(self, element: _Element) -> list[Inline]:
        """Converts a `CitationSubRef` into a `Citation` run.

        A `CitationSubRef` refers to a provision of a cited item. Attributes that have no field
        are kept.
        """
        mapping = {
            "URI": "uri",
            "SectionRef": "section_ref",
            "CitationRef": "citation_ref",
            "id": "id",
        }
        return [
            build_node(
                Citation,
                element,
                self.drift,
                mapping,
                keep_rest=True,
                children=self._parse_runs(element),
            )
        ]

    def _parse_internal_link(self, element: _Element) -> list[Inline]:
        """Converts an `InternalLink` into a `Link` run."""
        # `DocumentURI` is the page form of `IdURI`, and is not kept.
        mapping = {"IdURI": "uri", "Ref": "ref"}
        return [
            build_node(
                Link,
                element,
                self.drift,
                mapping,
                read=("DocumentURI",),
                children=self._parse_runs(element),
            )
        ]

    def _parse_external_link(self, element: _Element) -> list[Inline]:
        """Converts an `ExternalLink` into a `Link` run."""
        return [
            build_node(
                Link, element, self.drift, {"URI": "uri"}, children=self._parse_runs(element)
            )
        ]

    def _parse_amendment(self, element: _Element) -> list[Inline]:
        """Converts an `Addition`, `Substitution` or `Repeal` into an `Amendment` run.

        The reference to the commentary that explains the change is recorded in the parser's
        note references, to be checked once the commentaries are read.
        """
        name = local(element)
        mapping = {
            "ChangeId": "change_id",
            "CommentaryRef": "commentary_ref",
            "SubstitutionRef": "substitution_ref",
        }
        node = build_node(
            Amendment,
            element,
            self.drift,
            mapping,
            read=("Extent", "Correction", "RetainText"),
            change=_CHANGES[name],
            extent=parse_extent(element.get("Extent"), name, "Extent", self.drift),
            correction=flag(element.get("Correction"), name, "Correction", self.drift),
            retain_text=flag(element.get("RetainText"), name, "RetainText", self.drift),
            children=self._parse_runs(element),
        )
        if node.commentary_ref:
            self.parser.note_refs.append(("commentary", node.commentary_ref))
        return [node]

    def _parse_note_ref(self, note: NoteKind, element: _Element) -> list[Inline]:
        """Converts an empty marker that points to a note held outside the text into a `NoteRef`.

        Any text that follows the marker belongs to the surrounding content, not to the marker.
        A marker with no `Ref` is reported to drift and gives no run. Otherwise the reference is
        recorded in the parser's note references, to be checked once the notes are read.

        Args:
            note: The kind of note that the element refers to.
            element: The marker element.
        """
        check_attributes(element, ("Ref",), self.drift)
        ref = element.get("Ref")
        if ref is None:
            self.drift.bad_value(local(element), "Ref", "")
            return []
        self.parser.note_refs.append((note, ref))
        return [NoteRef(note=note, ref=ref)]

    def _parse_character(self, element: _Element) -> list[Inline]:
        """Converts a `Character` into `Text` holding the character that its `Name` stands for.

        A name that is not in `_CHARACTERS` is reported to drift and kept as a `FallbackInline`.
        """
        check_attributes(element, ("Name",), self.drift)
        name = element.get("Name", "")
        if name not in _CHARACTERS:
            self.drift.bad_value("Character", "Name", name)
            return [FallbackInline(tag="Character", attrs=attrs(element), children=[])]
        return [Text(text=_CHARACTERS[name])]


def _items(element: _Element) -> Iterator[str | _Element]:
    """Yields the mixed content of an element in order: its text, each child and each tail.

    Comments and processing instructions are skipped, but their tails are kept.
    """
    if element.text:
        yield element.text
    for child in element:
        if isinstance(child.tag, str):
            yield child
        if child.tail:
            yield child.tail


def _text_runs(s: str) -> list[Inline]:
    """Splits a string into `Text` and `Elision` runs, leaving whitespace as written.

    A run of dots is an elision under the rules in the comment above `_ELISION`. For example,
    `"...."` gives `Elision("...")` followed by `Text(".")`.
    """
    out: list[Inline] = []
    pos = 0
    for match in _ELISION.finditer(s):
        if match.start() > pos:
            out.append(Text(text=s[pos : match.start()]))
        run = match.group()
        three = _THREE_DOTS.match(run)
        stop = three.end() if three and run.count(".") == 4 else len(run)
        out.append(Elision(text=run[:stop]))
        if stop < len(run):
            out.append(Text(text=run[stop:]))
        pos = match.end()
    if pos < len(s):
        out.append(Text(text=s[pos:]))
    return out


def _strip_end(runs: list[Inline]) -> bool:
    """Removes the trailing spaces from the flow in `runs`, in place.

    The search goes backwards and descends into the children of marks and links. Note references
    are passed over. A text run that is only spaces is removed, and the search continues.

    Returns:
        Whether the end of the flow was reached. This is true once text other than spaces, or
        an elision, is found, and the caller then stops searching.
    """
    for i in range(len(runs) - 1, -1, -1):
        run = runs[i]
        if isinstance(run, NoteRef):
            continue
        if isinstance(run, Elision):
            return True
        if isinstance(run, Text):
            text = run.text.rstrip(" ")
            if text:
                runs[i] = Text(text=text) if text != run.text else run
                return True
            del runs[i]
            continue
        children = list(run.children)
        found = _strip_end(children)
        runs[i] = run.model_copy(update={"children": children})
        if found:
            return True
    return False


def _finish(runs: list[Inline]) -> list[Inline]:
    """Returns the runs of one paragraph or heading with whitespace normalised.

    The runs are treated as one flow of text, and the rules at the top of this module are
    applied to it:

    1. Each `Text` run has its ASCII whitespace collapsed to single spaces. A leading space is
       dropped if the flow so far is empty or ends in a space, including inside an enclosing
       mark. Adjacent `Text` runs are joined.
    2. Note references leave the flow unchanged, and an `Elision` counts as non-space text.
    3. The trailing spaces of the whole flow are removed.

    For example, the text `"a "` followed by a mark that holds the text `" b"` becomes `"a "`
    followed by a mark that holds `"b"`.
    """
    ends_in_space = True  # whether the flow built so far ends in a space (or is empty)

    def normalise(runs: list[Inline]) -> list[Inline]:
        """Collapses whitespace across `runs` and their descendants, and joins adjacent text."""
        nonlocal ends_in_space
        out: list[Inline] = []
        for run in runs:
            if isinstance(run, Text):
                text = _WS.sub(" ", run.text)
                if ends_in_space and text.startswith(" "):
                    text = text[1:]
                if not text:
                    continue
                ends_in_space = text.endswith(" ")
                if out and isinstance(out[-1], Text):
                    out[-1] = Text(text=out[-1].text + text)
                else:
                    out.append(Text(text=text))
            elif isinstance(run, NoteRef):
                out.append(run)
            elif isinstance(run, Elision):
                ends_in_space = False
                out.append(run)
            else:
                out.append(run.model_copy(update={"children": normalise(run.children)}))
        return out

    out = normalise(runs)
    _strip_end(out)
    return out
