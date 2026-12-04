"""Conversion of the structural elements of CLML into the provision tree.

`ProvisionParser` turns each structural element (a part, section, paragraph, schedule and so on)
into a `Provision`. It reads the attributes, number and heading of the element itself, and hands
the rest of the element to `BlockParser`, which converts the text and calls back here for any
child provisions. The tables at the top of the module say which element names are structural, which
are wrappers that hold a provision's content, and which hold the text of a whole document.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from lxml.etree import _Element

from model.clml.xml import (
    check_attributes,
    children,
    flag,
    local,
    parse_date,
    parse_extent,
)
from model.content import Amendment, Elision, Inline, Marked, NoteRef, Text
from model.extent import Extent
from model.identity import normalise_uri, provision_uri
from model.provision import Provision, ProvisionKind, Status

if TYPE_CHECKING:
    from model.clml.parser import Parser

# The kind of each structural CLML element, by element name. A top-level element that is not
# listed here becomes a provision of kind `ProvisionKind.OTHER` and is reported to drift. Anywhere
# else in the text, an unlisted element is kept as a fallback block (see `BlockParser`).
STRUCTURAL_KINDS: Mapping[str, ProvisionKind] = {
    "PrimaryPrelims": ProvisionKind.PRELIMS,
    "SecondaryPrelims": ProvisionKind.PRELIMS,
    "EUPrelims": ProvisionKind.PRELIMS,
    "PrimaryPreamble": ProvisionKind.PREAMBLE,
    "SecondaryPreamble": ProvisionKind.PREAMBLE,
    "EUPreamble": ProvisionKind.PREAMBLE,
    "Body": ProvisionKind.BODY,
    "EUBody": ProvisionKind.BODY,
    "Group": ProvisionKind.PART,
    "Part": ProvisionKind.PART,
    "EUPart": ProvisionKind.PART,
    "EUTitle": ProvisionKind.DIVISION,
    "Chapter": ProvisionKind.CHAPTER,
    "EUChapter": ProvisionKind.CHAPTER,
    "EUSection": ProvisionKind.DIVISION,
    "EUSubsection": ProvisionKind.DIVISION,
    "Division": ProvisionKind.DIVISION,
    "Pblock": ProvisionKind.CROSSHEADING,
    "PsubBlock": ProvisionKind.SUBHEADING,
    "P1group": ProvisionKind.GROUP,
    "P2group": ProvisionKind.GROUP,
    "P3group": ProvisionKind.GROUP,
    **{f"P{n}": ProvisionKind.PROVISION for n in range(1, 8)},
    "Schedule": ProvisionKind.SCHEDULE,
    "Appendix": ProvisionKind.APPENDIX,
    "Attachment": ProvisionKind.ATTACHMENT,
    "AttachmentGroup": ProvisionKind.ATTACHMENT,
    "SignedSection": ProvisionKind.SIGNATURE,
    "ExplanatoryNotes": ProvisionKind.EXPLANATORY_NOTE,
    "EarlierOrders": ProvisionKind.EARLIER_ORDERS,
}

# The elements that hold a provision's number. The first such child of an element is read into
# `Provision.number` and is not part of the content. Any further one is left in the content. The
# prelims are the exception: they read no number, and `Number` stays in their content.
NUMBER_ELEMENTS = ("Pnumber", "Number")

# Wrappers around a provision's content and child provisions that are not provisions themselves.
# The content of a wrapper is converted as if it were written directly in the enclosing provision.
PARA_WRAPPERS = frozenset(
    {f"P{n}para" for n in range(1, 8)} | {"ScheduleBody", "AppendixBody", "AbstractBody"}
)

# The elements that hold the text of a document. `ProvisionParser.parse_class_container` converts
# their children.
CLASS_CONTAINERS = frozenset({"Primary", "Secondary", "EURetained"})

# Elements that group provisions of one kind without being a provision themselves. Each child is
# a top-level provision. The element is also kept as a provision of kind `HEADING`, placed before
# its children, when it has a heading or an attribute that the model keeps (see `_GROUP_KEPT`).
_GROUPS = frozenset({"Schedules", "Attachments"})

# The fields of an element of `_GROUPS` that make it a provision of its own when any is set. They
# are the heading, and the extent, dates, status, flags and note references that it carries.
_GROUP_KEPT = (
    "number",
    "title",
    "extent_explicit",
    "territorial_application",
    "start",
    "end",
    "status",
    "confers_power",
    "blanket_amendment",
    "commentary_refs",
    "footnote_refs",
)

# Attributes of a structural element that are accepted without being kept. `Provision` explains
# why each one is left out.
_UNKEPT_ATTRIBUTES = frozenset(
    {
        "DocumentURI",
        "NumberOfProvisions",
        "Match",
        "Concurrent",
        "AltVersionRefs",
        "FragmentId",
        "Version",
        "AltDates",
        "ValidDates",
        "NumberFormat",
        "shortId",
    }
)

# The only attribute a `Title` may have. It is a generic identifier that nothing refers to, so it
# is not kept.
_TITLE_ATTRIBUTES = frozenset({"id"})

# Every attribute that a structural element may have without being reported to drift: those that
# are not kept, and those that are read into fields of the `Provision`.
_PROVISION_ATTRIBUTES = _UNKEPT_ATTRIBUTES | frozenset(
    {
        "id",
        "IdURI",
        "RestrictExtent",
        "TerritorialApplication",
        "RestrictStartDate",
        "RestrictEndDate",
        "Status",
        "ConfersPower",
        "BlanketAmendment",
        "FootnoteRef",
    }
)

# The numbered provisions `P1` to `P7`; the group captures the level.
_LEVEL = re.compile(r"P([1-7])$")
_SPACES = re.compile(r" +")


class ProvisionParser:
    """Converts structural elements and their descendants into the provision tree.

    Attributes:
        parser: The parser that owns this converter. It supplies the document state (the work
            id, the root extent, the `Versions` index) and the other layers.
        drift: The record to which unfamiliar content is reported.
    """

    def __init__(self, parser: Parser) -> None:
        self.parser = parser
        self.drift = parser.drift

    def parse_class_container(
        self, container: _Element, extent: Extent | None = None
    ) -> list[Provision]:
        """Parses the children of a `Primary`, `Secondary` or `EURetained` element.

        The children are the top-level provisions of the document: the prelims, body, schedules,
        appendices, explanatory notes, earlier orders and so on. They are returned in document
        order.

        A `Schedules` or `Attachments` element is not a provision. Each of its children becomes a
        top-level provision. If the element has a heading, or an attribute that the model keeps,
        it also becomes a provision of kind `HEADING` placed before those children.

        Args:
            container: The class container element.
            extent: The extent that the children inherit. By default this is the extent of the
                whole document.

        Returns:
            The top-level provisions.
        """
        check_attributes(container, (), self.drift)
        parent = extent if extent is not None else self.parser.root_extent
        out: list[Provision] = []
        for child in children(container):
            if local(child) in _GROUPS:
                out.extend(self._parse_group(child, parent))
            else:
                out.append(self.parse_provision(child, parent))
        return out

    def parse_provision(self, element: _Element, parent_extent: Extent | None) -> Provision:
        """Parses a structural element and its descendants into a provision.

        The element's own attributes, number and heading become fields of the provision (see
        `_read_fields`). The prelims (`PrimaryPrelims`, `SecondaryPrelims` and `EUPrelims`) are
        the exception: they read no number or heading, so that `number`, `title` and the fields
        that go with them are empty, and their `Number` and `Title` are converted with the rest of
        their children, in source order. A `P1` inside a `P1group` that has no `Title` of its own
        takes the `Title` of the group as its heading, and likewise for `P2` and `P3`.

        The remaining children are converted by `BlockParser.parse_content`. That puts the text and
        the child provisions in one list in document order, so text that follows a child
        provision (such as the words closing a list of paragraphs) keeps its place.

        An element whose name is not in `STRUCTURAL_KINDS` is parsed in the same way, with kind
        `OTHER`, and reported to drift.

        Args:
            element: The structural element.
            parent_extent: The extent of the enclosing provision, which the element inherits
                unless it has a `RestrictExtent` of its own. None when there is no enclosing
                provision with an extent.

        Returns:
            The provision, with its concurrent variants in `Provision.concurrent`.
        """
        name = local(element)
        kind = STRUCTURAL_KINDS.get(name)
        if kind is None:
            parent = element.getparent()
            self.drift.unknown_element(name, "" if parent is None else local(parent))
            kind = ProvisionKind.OTHER
        fields, extent, skip = self._read_fields(element, parent_extent)
        return Provision(
            tag=name,
            kind=kind,
            content=self.parser.blocks.parse_content(element, extent, skip),
            concurrent=self.parse_concurrent(element, parent_extent),
            **fields,
        )

    def parse_concurrent(
        self, element: _Element, parent_extent: Extent | None = None
    ) -> list[Provision]:
        """Parses the variants of a provision that apply to other extents.

        The `AltVersionRefs` attribute of the element lists the ids of `Version` elements, which
        the parser indexed in `Parser.versions`. For each one:

        1. A version that is not in the index is reported to drift and skipped.
        2. A Welsh-language version is skipped, as is a version that is already being converted
           (one that refers back to itself).
        3. Otherwise each child of the version that is marked `Concurrent` is parsed like the
           main provision. Children that are not so marked are not variants and are ignored.

        Args:
            element: The provision element whose variants are wanted.
            parent_extent: The extent that the variants inherit unless they have their own.

        Returns:
            The variants, in the order of the references. Empty if there are none.
        """
        out: list[Provision] = []
        for ref in (element.get("AltVersionRefs") or "").split():
            version = self.parser.versions.get(ref)
            if version is None:
                self.drift.bad_value(local(element), "AltVersionRefs", ref)
                continue
            if version.get("Language") == "Welsh" or ref in self.parser.resolving:
                continue
            self.parser.resolving.add(ref)
            try:
                out.extend(
                    self.parse_provision(child, parent_extent)
                    for child in children(version)
                    if child.get("Concurrent") == "true"
                )
            finally:
                self.parser.resolving.discard(ref)
        return out

    def _parse_group(self, element: _Element, parent_extent: Extent | None) -> list[Provision]:
        """Parses a `Schedules` or `Attachments` element into a list of provisions.

        The list starts with the element's own `HEADING` provision, if it has one, and continues
        with its children as provisions.
        """
        fields, extent, skip = self._read_fields(element, parent_extent)
        out: list[Provision] = []
        if any(fields[name] for name in _GROUP_KEPT):
            out.append(Provision(tag=local(element), kind=ProvisionKind.HEADING, **fields))
        out.extend(
            self.parse_provision(child, extent) for child in children(element) if child not in skip
        )
        return out

    def _read_fields(
        self, element: _Element, parent_extent: Extent | None
    ) -> tuple[dict[str, Any], Extent | None, list[_Element]]:
        """Reads the fields of a `Provision` that come from the element itself.

        These are the element's attributes, its number and its heading. Footnote and commentary
        references on the number and heading are collected into the reference fields. Footnote
        references on the element are also recorded in the parser's note references, to be checked
        once the footnotes are read.

        The prelims have no number or heading to read: the fields that hold them, and the
        punctuation and reference fields that go with them, are left empty, and nothing is added to
        the children to skip. Their `Number` and `Title` are converted as content, where their
        note references are recorded as for any other block.

        Args:
            element: The structural element.
            parent_extent: The extent of the enclosing provision.

        Returns:
            A tuple of three items:

            1. The fields, by name, ready to pass to `Provision`.
            2. The extent that the element's children inherit: its own `RestrictExtent`, else
               `parent_extent`.
            3. The child elements that were read as number or heading. The caller leaves them out
               of the content.
        """
        name = local(element)
        inline = self.parser.inline
        check_attributes(element, _PROVISION_ATTRIBUTES, self.drift)
        own = self._read_extent(element.get("RestrictExtent"), name, "RestrictExtent")
        extent = own or parent_extent
        commentary: list[str] = []
        footnotes: list[str] = (element.get("FootnoteRef") or "").split()
        self.parser.note_refs.extend(("footnote", ref) for ref in footnotes)
        skip: list[_Element] = []
        prelims = STRUCTURAL_KINDS.get(name) is ProvisionKind.PRELIMS

        number = punc_before = punc_after = None
        number_runs: list[Inline] = []
        if not prelims and (number_el := _first(element, *NUMBER_ELEMENTS)) is not None:
            skip.append(number_el)
            runs = inline.parse_inline(number_el)
            number = _plain(runs) or None
            if _has_markup(runs):
                number_runs = runs
            number_commentary, number_footnotes = _note_ids(runs)
            commentary += number_commentary
            footnotes += number_footnotes
            check_attributes(number_el, ("PuncBefore", "PuncAfter"), self.drift)
            punc_before, punc_after = number_el.get("PuncBefore"), number_el.get("PuncAfter")

        title: list[Inline] = []
        heading = None if prelims else self._find_heading(element)
        if heading is not None:
            title_el: _Element | None = heading[0]
            skip.append(heading[1])
        else:
            title_el = None if prelims else _group_title(element)
        if title_el is not None:
            title = inline.parse_inline(title_el)
            commentary += _note_ids(title)[0]

        fields = {
            "level": int(m.group(1)) if (m := _LEVEL.match(name)) else None,
            "id": element.get("id"),
            "uri": self._read_uri(element),
            "number": number,
            "number_runs": number_runs,
            "punc_before": punc_before,
            "punc_after": punc_after,
            "title": title,
            "extent": extent,
            "extent_explicit": own is not None,
            "territorial_application": self._read_extent(
                element.get("TerritorialApplication"), name, "TerritorialApplication"
            ),
            "start": parse_date(
                element.get("RestrictStartDate"), name, "RestrictStartDate", self.drift
            ),
            "end": parse_date(element.get("RestrictEndDate"), name, "RestrictEndDate", self.drift),
            "status": self._read_status(element.get("Status"), name),
            "confers_power": flag(element.get("ConfersPower"), name, "ConfersPower", self.drift),
            "blanket_amendment": flag(
                element.get("BlanketAmendment"), name, "BlanketAmendment", self.drift
            ),
            "commentary_refs": _unique(commentary),
            "footnote_refs": _unique(footnotes),
        }
        return fields, extent, skip

    def _find_heading(self, element: _Element) -> tuple[_Element, _Element] | None:
        """Finds the heading of an element.

        The heading is the first `Title` child. Failing that, it is the `Title` inside a
        `TitleBlock` child, provided that the block holds nothing else. The attributes of the
        elements involved are checked here.

        Returns:
            A tuple of the `Title` to read and the child of `element` to leave out of the content
            (the same element, or the `TitleBlock`). None if there is no heading.
        """
        title = _first(element, "Title")
        if title is not None:
            check_attributes(title, _TITLE_ATTRIBUTES, self.drift)
            return title, title
        block = _first(element, "TitleBlock")
        if block is not None:
            kids = list(children(block))
            if len(kids) == 1 and local(kids[0]) == "Title":
                check_attributes(block, (), self.drift)
                check_attributes(kids[0], _TITLE_ATTRIBUTES, self.drift)
                return kids[0], block
        return None

    def _read_extent(self, raw: str | None, tag: str, attribute: str) -> Extent | None:
        """Parses an extent attribute, treating a value with no recognised region as absent."""
        extent = parse_extent(raw, tag, attribute, self.drift)
        return extent if extent is not None and extent.regions else None

    def _read_status(self, raw: str | None, tag: str) -> frozenset[Status]:
        """Parses the whitespace-separated values of `Status`, reporting unknown ones to drift."""
        found = set()
        for token in (raw or "").split():
            try:
                found.add(Status(token))
            except ValueError:
                self.drift.bad_value(tag, "Status", token)
        return frozenset(found)

    def _read_uri(self, element: _Element) -> str | None:
        """Returns the element's `IdURI`, else the URI derived from its `id`, else None."""
        if raw := element.get("IdURI"):
            return normalise_uri(raw)
        if ident := element.get("id"):
            return provision_uri(self.parser.work, ident)
        return None


def _plain(runs: list[Inline]) -> str:
    """Returns the plain text of `runs`, with all markup dropped and spaces collapsed.

    Note references contribute nothing. The text inside marks and amendment markers is kept.
    """
    parts: list[str] = []
    for run in runs:
        if isinstance(run, Text | Elision):
            parts.append(run.text)
        elif not isinstance(run, NoteRef):
            parts.append(_plain(run.children))
    return _SPACES.sub(" ", "".join(parts)).strip()


def _has_markup(runs: list[Inline]) -> bool:
    """Returns whether `runs` hold an amendment marker or a mark, at any depth.

    Plain text and note references are not markup in this sense.
    """
    return any(
        isinstance(run, Amendment | Marked)
        or (not isinstance(run, Text | Elision | NoteRef) and _has_markup(run.children))
        for run in runs
    )


def _note_ids(runs: list[Inline]) -> tuple[list[str], list[str]]:
    """Returns the ids of the commentaries and footnotes that `runs` refer to.

    The references are found in note references and in the `CommentaryRef` of amendment markers,
    at any depth. The result is a tuple of the commentary ids and the footnote ids.
    """
    commentary: list[str] = []
    footnotes: list[str] = []
    for run in runs:
        if isinstance(run, NoteRef):
            if run.note == "commentary":
                commentary.append(run.ref)
            elif run.note == "footnote":
                footnotes.append(run.ref)
        elif not isinstance(run, Text | Elision):
            if isinstance(run, Amendment) and run.commentary_ref:
                commentary.append(run.commentary_ref)
            nested = _note_ids(run.children)
            commentary += nested[0]
            footnotes += nested[1]
    return commentary, footnotes


def _first(element: _Element, *names: str) -> _Element | None:
    """Returns the first child element whose name is any of `names`, or None."""
    return next((c for c in children(element) if local(c) in names), None)


def _group_title(element: _Element) -> _Element | None:
    """Returns the `Title` of the `Pngroup` that holds `element`, which is a `Pn`, else None."""
    parent = element.getparent()
    name = local(element)
    if parent is not None and _LEVEL.match(name) and local(parent) == f"{name}group":
        return _first(parent, "Title")
    return None


def _unique(ids: list[str]) -> list[str]:
    """Returns `ids` without repeats, keeping the first occurrence of each."""
    return list(dict.fromkeys(ids))
