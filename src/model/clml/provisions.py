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
    COMMON_ATTRIBUTES,
    check_attributes,
    children,
    flag,
    local,
    parse_date,
    parse_extent,
    part_attrs,
)
from model.clml.xml import (
    attrs as attributes,
)
from model.content import Amendment, Block, Elision, Image, Inline, NoteRef, Text
from model.extent import Extent
from model.identity import normalise_uri, provision_uri
from model.provision import Provision, ProvisionKind, Status

if TYPE_CHECKING:
    from model.clml.reader import Reader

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
    "P": ProvisionKind.PARAGRAPH,
    "P1group": ProvisionKind.GROUP,
    "P2group": ProvisionKind.GROUP,
    "P3group": ProvisionKind.GROUP,
    **{f"P{n}": ProvisionKind.PROVISION for n in range(1, 8)},
    "Schedule": ProvisionKind.SCHEDULE,
    "Abstract": ProvisionKind.ABSTRACT,
    "Appendix": ProvisionKind.APPENDIX,
    "Attachment": ProvisionKind.ATTACHMENT,
    "AttachmentGroup": ProvisionKind.ATTACHMENT,
    "SignedSection": ProvisionKind.SIGNATURE,
    "ExplanatoryNotes": ProvisionKind.EXPLANATORY_NOTE,
    "EarlierOrders": ProvisionKind.EARLIER_ORDERS,
    "Include": ProvisionKind.INCLUDE,
}

# The elements that hold a provision's number. The first such child of an element is read into
# `Provision.number` and is not part of the content. Any further one is left in the content. The
# prelims are the exception: they read no number, and `Number` stays in their content.
_NUMBER_ELEMENTS = ("Pnumber", "Number")

# Wrappers around a provision's content and child provisions that are not provisions themselves.
# The content of a wrapper is converted as if it were written directly in the enclosing provision.
PARA_WRAPPERS = frozenset(
    {f"P{n}para" for n in range(1, 8)} | {"ScheduleBody", "AppendixBody", "AbstractBody"}
)

# The elements that hold the text of a document. `ProvisionParser.parse_class_container` converts
# their children.
CLASS_CONTAINERS = frozenset({"Primary", "Secondary", "EURetained"})

# Elements that group provisions of one kind without being a provision themselves. Each child is
# a provision of its own, at the top level of the document or of a quotation. The element is also
# kept as a provision of kind `HEADING`, placed before its children, when it has a heading or an
# attribute that the model keeps (see `_GROUP_KEPT`).
GROUPS = frozenset({"Schedules", "Attachments"})

# The fields of an element of `GROUPS` that make it a provision of its own when any is set. They
# are the heading, and the extent, dates, status, flags, note references and other attributes that
# it carries.
_GROUP_KEPT = (
    "number",
    "title",
    "extent_explicit",
    "territorial_application",
    "start",
    "end",
    "status",
    "alt_dates",
    "valid_dates",
    "confers_power",
    "blanket_amendment",
    "commentary_refs",
    "footnote_refs",
    "notes_uri",
    "attrs",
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
        "NumberFormat",
        "shortId",
    }
)

# The attributes a `Title` or `TitleBlock` may have. The `id` of a `Title` is a generic identifier
# that nothing refers to, so it is not kept. `Align` is read, and the attributes that every
# element may have are kept in `Provision.attrs` under the name of the part (see `_part_attrs`).
_TITLE_ATTRIBUTES = frozenset({"id", "Align"}) | COMMON_ATTRIBUTES
_TITLE_BLOCK_ATTRIBUTES = frozenset({"Align"}) | COMMON_ATTRIBUTES
# The attributes of a `Pnumber` or `Number`. Only a `Number` may have an `Align`.
_NUMBER_ATTRIBUTES = frozenset({"PuncBefore", "PuncAfter", "id"}) | COMMON_ATTRIBUTES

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
        "AltDates",
        "ValidDates",
        "NotesURI",
        "lang",
        "space",
        "base",
    }
)

# The elements that share a heading and restrictions between the provisions they hold. A provision
# inside one takes the group's `TerritorialApplication`, `RestrictStartDate`, `RestrictEndDate`,
# `Status`, `AltDates` and `ValidDates` when it has no value of its own. The extent is passed
# down separately, by `parse_provision`.
_HEADING_GROUPS = frozenset({"P1group", "P2group", "P3group"})

# Attributes that the schema defines for one kind of structural element only, by element name. They
# are accepted on that element, and read into fields of the `Provision`.
_ELEMENT_ATTRIBUTES: Mapping[str, frozenset[str]] = {
    "P1group": frozenset({"Layout"}),
    "Division": frozenset({"Type"}),
    "Include": frozenset({"FragmentRef"}),
}

# Values of the `Language` attribute of a `Version` that keep the version. An absent attribute
# means the language of the document, which is English. Any other language is not captured.
_ENGLISH_VERSIONS = frozenset({"English", "notApplicable"})

# The numbered provisions `P1` to `P7`; the group captures the level.
_LEVEL = re.compile(r"P([1-7])$")
# Runs of whitespace of any kind, including the non-breaking space.
_SPACES = re.compile(r"\s+")
# The elements that hold text quoted from another enactment. A provision inside one is not part
# of this document.
_QUOTATIONS = frozenset({"BlockAmendment", "BlockExtract"})


class ProvisionParser:
    """Converts structural elements and their descendants into the provision tree.

    Attributes:
        reader: The reader that owns this converter. It supplies the document state (the work
            id, the root extent, the `Versions` index) and the other layers.
        drift: The record to which unfamiliar content is reported.
    """

    def __init__(self, reader: Reader) -> None:
        self.reader = reader
        self.drift = reader.drift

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
        top = container.getparent()
        check_attributes(
            container,
            {"id"} | COMMON_ATTRIBUTES if top is not None and local(top) == "Legislation" else (),
            self.drift,
        )
        parent = extent if extent is not None else self.reader.root_extent
        out: list[Provision] = []
        for child in children(container):
            if local(child) in GROUPS:
                out.extend(self.parse_group(child, parent))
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
        provision (such as the words closing a list of paragraphs) keeps its place. Whatever else a
        `TitleBlock` holds beside its heading comes first.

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
        fields, extent, skip, lead = self._read_fields(element, parent_extent)
        return Provision(
            tag=name,
            kind=kind,
            content=[*lead, *self.reader.blocks.parse_content(element, extent, skip)],
            concurrent=self.parse_concurrent(element, parent_extent),
            **fields,
        )

    def parse_concurrent(
        self, element: _Element, parent_extent: Extent | None = None
    ) -> list[Provision]:
        """Parses the variants of a provision that apply to other extents.

        The `AltVersionRefs` attribute of the element lists the ids of `Version` elements, which
        the reader holds in `Reader.versions`. For each one:

        1. A version that is not in the index is reported to drift and skipped.
        2. A version in a language other than English is skipped, as is a version that is already
           being converted (one that refers back to itself).
        3. Otherwise each child of the version that is marked `Concurrent` is parsed like the
           main provision. Children that are not so marked are not variants and are ignored. The
           mark is read as a boolean attribute, so a value that is not one is reported to drift.

        Args:
            element: The provision element whose variants are wanted.
            parent_extent: The extent that the variants inherit unless they have their own.

        Returns:
            The variants, in the order of the references. Empty if there are none.
        """
        out: list[Provision] = []
        for ref in (element.get("AltVersionRefs") or "").split():
            version = self.reader.versions.get(ref)
            if version is None:
                self.drift.bad_value(local(element), "AltVersionRefs", ref)
                continue
            if version.get("Language", "English") not in _ENGLISH_VERSIONS:
                continue
            if ref in self.reader.resolving:
                continue
            self.reader.resolving.add(ref)
            try:
                out.extend(
                    self.parse_provision(child, parent_extent)
                    for child in children(version)
                    if flag(child.get("Concurrent"), local(child), "Concurrent", self.drift)
                )
            finally:
                self.reader.resolving.discard(ref)
        return out

    def parse_group(self, element: _Element, parent_extent: Extent | None) -> list[Provision]:
        """Parses a `Schedules` or `Attachments` element into a list of provisions.

        The list starts with the element's own `HEADING` provision, if it has one, and continues
        with its children as provisions. The element is found in the class container, and in a
        quotation of such a container.
        """
        fields, extent, skip, lead = self._read_fields(element, parent_extent)
        out: list[Provision] = []
        if any(fields[name] for name in _GROUP_KEPT):
            out.append(
                Provision(tag=local(element), kind=ProvisionKind.HEADING, content=[*lead], **fields)
            )
        out.extend(
            self.parse_provision(child, extent) for child in children(element) if child not in skip
        )
        return out

    def _read_fields(
        self, element: _Element, parent_extent: Extent | None
    ) -> tuple[dict[str, Any], Extent | None, list[_Element], list[Block]]:
        """Reads the fields of a `Provision` that come from the element itself.

        These are the element's attributes, its number and its heading. Footnote and commentary
        references on the number and heading are collected into the reference fields, together
        with the `CommentaryRef` children of the element, which refer to the element as a whole.
        Footnote references on the element are also recorded in the reader's note references, to
        be checked once the footnotes are read.

        The prelims have no number or heading to read: the fields that hold them, and the
        punctuation and reference fields that go with them, are left empty, and nothing is added to
        the children to skip. Their `Number` and `Title` are converted as content, where their
        note references are recorded as for any other block.

        Args:
            element: The structural element.
            parent_extent: The extent of the enclosing provision.

        Returns:
            A tuple of four items:

            1. The fields, by name, ready to pass to `Provision`.
            2. The extent that the element's children inherit: its own `RestrictExtent` if that
               names a region, else `parent_extent`.
            3. The child elements that were read as number, heading or commentary reference. The
               caller leaves them out of the content.
            4. The blocks that the heading element holds beside the heading, which come at the
               start of the content.
        """
        name = local(element)
        inline = self.reader.inline
        specific = _ELEMENT_ATTRIBUTES.get(name, frozenset())
        check_attributes(element, _PROVISION_ATTRIBUTES | specific, self.drift)
        group = element.getparent()
        if group is None or local(group) not in _HEADING_GROUPS:
            group = None

        def restriction(attribute: str) -> str | None:
            """Returns the element's attribute, else the one of the group that holds it."""
            value = element.get(attribute)
            return value if value is not None or group is None else group.get(attribute)

        extra = {n: v for n, v in attributes(element).items() if n in ("lang", "space", "base")}
        own = self._read_extent(element.get("RestrictExtent"), name, "RestrictExtent")
        extent = own if own is not None else parent_extent
        inherited = own if own is not None and own.regions else parent_extent
        footnotes: list[str] = (element.get("FootnoteRef") or "").split()
        self.reader.note_refs.extend(("footnote", ref) for ref in footnotes)
        skip: list[_Element] = []
        prelims = STRUCTURAL_KINDS.get(name) is ProvisionKind.PRELIMS

        commentary: list[str] = []
        if not prelims and (refs := [c for c in children(element) if local(c) == "CommentaryRef"]):
            skip += refs
            commentary += _note_ids(inline.parse_items(refs, name))[0]

        number = punc_before = punc_after = number_align = None
        number_runs: list[Inline] = []
        if not prelims and (number_el := _first(element, *_NUMBER_ELEMENTS)) is not None:
            skip.append(number_el)
            runs = inline.parse_inline(number_el)
            text, alternatives = _plain(runs)
            number = text or None
            if alternatives:
                self.drift.alternative_texts(local(number_el))
            if _needs_runs(runs, number):
                number_runs = runs
            number_commentary, number_footnotes = _note_ids(runs)
            commentary += number_commentary
            footnotes += number_footnotes
            aligned = local(number_el) == "Number"
            check_attributes(
                number_el, _NUMBER_ATTRIBUTES | ({"Align"} if aligned else set()), self.drift
            )
            punc_before, punc_after = number_el.get("PuncBefore"), number_el.get("PuncAfter")
            number_align = number_el.get("Align") if aligned else None
            extra |= part_attrs(number_el, {"id"} | COMMON_ATTRIBUTES)

        title: list[Inline] = []
        title_align = title_block_align = None
        lead: list[Block] = []
        heading = None if prelims else self._find_heading(element)
        if heading is not None:
            title_el: _Element | None = heading[0]
            skip.append(heading[1])
            title_align = title_el.get("Align")
            extra |= part_attrs(title_el, COMMON_ATTRIBUTES)
            if heading[1] is not title_el:
                lead = self.reader.blocks.parse_blocks(heading[1], skip=[title_el])
                title_block_align = heading[1].get("Align")
                extra |= part_attrs(heading[1], COMMON_ATTRIBUTES)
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
            "number_align": number_align,
            "title_align": title_align,
            "title_block_align": title_block_align,
            "layout": element.get("Layout") if "Layout" in specific else None,
            "division_type": element.get("Type") if "Type" in specific else None,
            "fragment_ref": element.get("FragmentRef") if "FragmentRef" in specific else None,
            "notes_uri": normalise_uri(uri) if (uri := element.get("NotesURI")) else None,
            "attrs": extra,
            "extent": extent,
            "extent_explicit": own is not None,
            "territorial_application": self._read_extent(
                restriction("TerritorialApplication"), name, "TerritorialApplication"
            ),
            "start": parse_date(
                restriction("RestrictStartDate"), name, "RestrictStartDate", self.drift
            ),
            "end": parse_date(restriction("RestrictEndDate"), name, "RestrictEndDate", self.drift),
            "alt_dates": _tokens(restriction("AltDates")),
            "valid_dates": _tokens(restriction("ValidDates")),
            "status": self._read_status(restriction("Status"), name),
            "confers_power": flag(element.get("ConfersPower"), name, "ConfersPower", self.drift),
            "blanket_amendment": flag(
                element.get("BlanketAmendment"), name, "BlanketAmendment", self.drift
            ),
            "commentary_refs": _unique(commentary),
            "footnote_refs": _unique(footnotes),
        }
        return fields, inherited, skip, lead

    def _find_heading(self, element: _Element) -> tuple[_Element, _Element] | None:
        """Finds the heading of an element.

        The heading is the first `Title` child. Failing that, it is the first `Title` inside the
        first `TitleBlock` child. Any other `Title`, `Subtitle` or further `TitleBlock` is not part
        of the heading and stays in the content. The attributes of the elements involved are
        checked here.

        Returns:
            A tuple of the `Title` to read and the child of `element` to leave out of the content
            (the same element, or the `TitleBlock`). None if there is no heading.
        """
        title = _first(element, "Title")
        if title is not None:
            check_attributes(title, _TITLE_ATTRIBUTES, self.drift)
            return title, title
        block = _first(element, "TitleBlock")
        if block is not None and (title := _first(block, "Title")) is not None:
            check_attributes(block, _TITLE_BLOCK_ATTRIBUTES, self.drift)
            check_attributes(title, _TITLE_ATTRIBUTES, self.drift)
            return title, block
        return None

    def _read_extent(self, raw: str | None, tag: str, attribute: str) -> Extent | None:
        """Parses an extent attribute.

        A missing or blank value gives None. A value that cannot be read, because a term of it is
        unknown, is kept as an extent with no regions, whose `raw` holds what the source said.
        """
        if raw is None or not raw.strip():
            return None
        extent = parse_extent(raw, tag, attribute, self.drift)
        return extent if extent is not None else Extent(regions=frozenset(), raw=raw)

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
        """Returns the element's `IdURI`, else the URI derived from its `id`, else None.

        No URI is derived for a provision inside a quotation, which belongs to another enactment,
        nor for an `id` that is not a structural one (see `provision_uri`).
        """
        if raw := element.get("IdURI"):
            return normalise_uri(raw)
        ident = element.get("id")
        if ident and not any(local(a) in _QUOTATIONS for a in element.iterancestors()):
            return provision_uri(self.reader.work, ident)
        return None


def _plain(runs: list[Inline]) -> tuple[str, bool]:
    """Returns the plain text of `runs`, with all markup dropped and spaces collapsed.

    Note references and images contribute nothing. The text inside marks and amendment markers is
    kept. Every kind of whitespace, the non-breaking space included, becomes a single space.

    A retained repeal that names its replacement (`SubstitutionRef`) is an alternative to the
    addition with that `ChangeId`, and the two apply to different extents. The text is the retained
    repeal's, the label that still applies outside the amended extent, so a replacing addition
    among `runs` contributes nothing.

    Returns:
        A tuple of the text and whether a replacing addition was left out of it.
    """
    replaced = {
        run.substitution_ref
        for run in runs
        if isinstance(run, Amendment)
        and run.change == "repeal"
        and run.retain_text
        and run.substitution_ref
    }
    parts: list[str] = []
    left_out = False
    for run in runs:
        if isinstance(run, Text | Elision):
            parts.append(run.text)
        elif isinstance(run, Amendment) and run.change == "addition" and run.change_id in replaced:
            left_out = True
        elif not isinstance(run, NoteRef | Image):
            text, nested = _plain(run.children)
            parts.append(text)
            left_out = left_out or nested
    return _SPACES.sub(" ", "".join(parts)).strip(), left_out


def _needs_runs(runs: list[Inline], number: str | None) -> bool:
    """Returns whether `runs` hold anything that `number` and the note references do not.

    That is so unless the runs, with the note references removed, are a single `Text` that is
    `number` apart from spaces at its ends (or are empty, when there is no number).
    """
    rest = [run for run in runs if not isinstance(run, NoteRef)]
    if not number:
        return bool(rest)
    return not (len(rest) == 1 and isinstance(rest[0], Text) and rest[0].text.strip(" ") == number)


def _tokens(raw: str | None) -> list[str] | None:
    """Returns the whitespace-separated tokens of an attribute, or None if it is absent."""
    return None if raw is None else raw.split()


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
        elif not isinstance(run, Text | Elision | Image):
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
