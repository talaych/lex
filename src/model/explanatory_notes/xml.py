"""Conversion of the XML of an explanatory note (`en.xsd`, root `EN`) into an `ExplanatoryNote`.

The document is read with the machinery that converts CLML: the blocks and inline runs of an
explanatory note are those of `model.clml`, so a paragraph, list, table or citation is converted in
the same way as in legislation. What this module adds is the structure of the note and its links to
the item:

* **Tree.** A `Division` (and its `SubDivision`s), a `CommentaryGroup`, `CommentaryDivision`,
  `CommentarySubDivision`, `CommentaryPart`, `CommentaryChapter`, `CommentarySchedule` and an
  `Annex` are container nodes. A `CommentaryP1`, the notes on one provision, is a node of kind
  `PROVISION`. A `NumberedPara` is a `PARAGRAPH` node of level 1 with its number. A `Para` that
  has no number is not a node: its blocks are the content of the unit that holds it, as in a
  Northern Ireland Act. A node is titled as printed, with the citation kept in the title, and its
  `uri` is the `IdURI` that the note gives it. Paragraphs before the first unit of the `Body` are
  held in a node of kind `BODY` that has no title.
* **Links.** The links of a passage to the item are read from the `CitationSubRef` elements of its
  text. The title of a commentary unit names the provision it is about, so those links come first.
  A unit that covers several sections has a `Title` for each: the first is the title of the node
  and the others are `Tagged` blocks at the start of its content, so their links come next. The
  `CitationSubRef` elements in the text of its paragraphs follow, without repeats. A link from a
  title has `RefRole.TITLE`, and one found only in the text `RefRole.INLINE`. A reference
  `UpTo` another is a range and goes in `ProvisionRef.end`. A link is resolved only to a provision
  that the item has, and `known` is the set of its provision URIs. One mechanical repair is made
  from the structure of the note, for a reference that has lost its context: a `paragraph/N` with
  no schedule takes the schedule of the enclosing `CommentarySchedule`, and a `chapter/N` with no
  part takes the part of the enclosing `CommentaryPart`, each from the unit's own title link. The
  repaired URI is used only if the item has it. The words of a heading are never read for a link.
  A passage with no link at all is joined to the item as a whole.
* **Language.** An explanatory note in Welsh is refused. The Welsh variant has the `IdURI` of the
  English note, so the language is read from `xml:lang` and `dc:language`.

Whatever the converters do not understand is reported to the `Drift` of the conversion, and logged
as a warning once for each description. Nothing in the content of the note raises.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterator
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any

from lxml import etree
from lxml.etree import _Element
from pydantic import BaseModel

from model.clml import Parser
from model.clml.drift import Drift
from model.clml.xml import (
    COMMON_ATTRIBUTES,
    DC,
    LEGISLATION,
    UKM,
    attrs,
    check_attributes,
    child_text,
    children,
    local,
    parse_date,
)
from model.content import Citation, Paragraph, Tagged
from model.explanatory_notes.explanatory_note import (
    ExplanatoryNote,
    ExplanatoryNoteForm,
    ExplanatoryNoteKind,
    ExplanatoryNoteSource,
    JoinKind,
    ProvisionRef,
    RefRole,
)
from model.explanatory_notes.passages import passages
from model.identity import LegislationId, normalise_uri
from model.legislation import Source, SourceKind
from model.provision import Content, Provision, ProvisionKind
from model.render.text import inline_text
from utils.hashing import content_hash

_XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

# The kind of node that each structural element of a note becomes.
_KINDS: dict[str, ProvisionKind] = {
    "Division": ProvisionKind.DIVISION,
    "SubDivision": ProvisionKind.DIVISION,
    "SubSubDivision": ProvisionKind.DIVISION,
    "SubSubSubDivision": ProvisionKind.DIVISION,
    "CommentaryGroup": ProvisionKind.GROUP,
    "CommentaryDivision": ProvisionKind.DIVISION,
    "CommentarySubDivision": ProvisionKind.DIVISION,
    "CommentaryPart": ProvisionKind.PART,
    "CommentaryChapter": ProvisionKind.CHAPTER,
    "CommentarySchedule": ProvisionKind.SCHEDULE,
    "CommentaryP1": ProvisionKind.PROVISION,
    "Annex": ProvisionKind.APPENDIX,
}

# The attributes that a structural element or a paragraph may have. `DocumentURI` is the page form
# of `IdURI`, and `shortId` a shortened `id`.
_NODE_ATTRIBUTES = frozenset({"id", "IdURI", "DocumentURI", "shortId"}) | COMMON_ATTRIBUTES
_ROOT_ATTRIBUTES = frozenset({"IdURI", "DocumentURI", "SchemaVersion", "schemaLocation"}) | (
    COMMON_ATTRIBUTES
)
# The elements that a note holds beside its body, and what each is for. `ExplanatoryNotes`
# holds `ENprelims` (the title and number of the item, which are in the metadata), `Body` and
# `Annexes`. `Contents` is a table of contents that the site generates.
_ROOT_CHILDREN = frozenset(
    {"Metadata", "Contents", "ExplanatoryNotes", "Footnotes", "Versions", "Resources"}
)
_EXPLANATORY_NOTES_CHILDREN = frozenset({"ENprelims", "Body", "Annexes"})

# The path from the item to a schedule or a part, as a link to one is written.
_SCHEDULE = re.compile(r"schedule/[^/]+")
_PART = re.compile(r"part/[^/]+")
_HOST = re.compile(r"^(https?://[^/]+)/(?!id/)")


class ExplanatoryNotesXmlError(ValueError):
    """The bytes are not the XML of an explanatory note that can be converted."""


class NotAnENError(ExplanatoryNotesXmlError):
    """The bytes are not well-formed XML, or their root element is not `EN`."""


class NoBodyError(ExplanatoryNotesXmlError):
    """The document is an `EN` that has no `ExplanatoryNotes/Body`, such as a metadata stub."""


class WelshExplanatoryNoteError(ExplanatoryNotesXmlError):
    """The document is the Welsh text of an explanatory note, which is not modelled."""


def has_body(xml: bytes) -> bool:
    """Reports whether a document is an explanatory note that has text.

    A request for the notes of an item can return a stub: an `EN` that has its metadata and no
    text.

    Args:
        xml: The bytes of the document.

    Returns:
        True if `xml` is an `EN` with `ExplanatoryNotes/Body`. False for a stub, for any other
        document, and for bytes that are not well-formed XML.
    """
    try:
        return _find_body(_load(xml)) is not None
    except ExplanatoryNotesXmlError:
        return False


def parse_xml(
    xml: bytes,
    *,
    item: LegislationId,
    url: str,
    known: AbstractSet[str],
    retrieved_at: dt.datetime | None = None,
) -> ExplanatoryNote:
    """Converts the XML of an explanatory note or memorandum into an `ExplanatoryNote`.

    The links of each passage to the item are read as the module docstring describes.

    Args:
        xml: The bytes of the document, as fetched.
        item: The item that the note is of.
        url: The address that the document was fetched from.
        known: The `/id/` URIs of the provisions of the item, as held in `Provision.uri`. A link
            resolves only to a URI in this set.
        retrieved_at: When the document was fetched.

    Returns:
        The note, with `has_text` true.

    Raises:
        NotAnENError: If `xml` is not well-formed, or its root is not `EN`.
        WelshExplanatoryNoteError: If the note is in Welsh.
        NoBodyError: If the note has no body.
    """
    root = _load(xml)
    if _welsh(root):
        raise WelshExplanatoryNoteError("the note is in Welsh")
    explanatory_notes = _find_body(root)
    if explanatory_notes is None:
        raise NoBodyError("the note has no ExplanatoryNotes/Body")
    try:
        return _Reader(root, item, known).read(xml, url, retrieved_at)
    except RecursionError as e:
        raise ExplanatoryNotesXmlError("the note is nested too deeply") from e


@dataclass(frozen=True)
class _Context:
    """The schedule and the part that a unit of commentary is under, as URIs of the item."""

    schedule: str | None = None
    part: str | None = None


class _Reader:
    """Converts one `EN` document. It holds the state of that one conversion."""

    def __init__(self, root: _Element, item: LegislationId, known: AbstractSet[str]) -> None:
        self.root = root
        self.item = item
        self.known = known
        self.drift = Drift()
        self.parser = Parser(Source(kind=SourceKind.CLML, url=item.id_uri), self.drift)
        # The converters of the blocks and inline runs read these from the document that is open.
        self.parser.work = item
        self.parser.root_extent = None
        self.parser.versions = {}
        self.parser.resolving = set()
        self.parser.note_refs = []
        self.prefix = item.id_uri + "/"
        # The context of each unit that has an `id`, for the repair of the links in it.
        self.contexts: dict[str, _Context] = {}

    def read(self, xml: bytes, url: str, retrieved_at: dt.datetime | None) -> ExplanatoryNote:
        """Reads the whole document."""
        root, drift = self.root, self.drift
        check_attributes(root, _ROOT_ATTRIBUTES, drift)
        for child in children(root):
            if child.tag.startswith(LEGISLATION) and local(child) not in _ROOT_CHILDREN:
                drift.unknown_element(local(child), "EN")
        metadata = root.find(UKM + "Metadata")
        title = date = None
        kind = ExplanatoryNoteKind.EXPLANATORY_NOTE
        if metadata is not None:
            title = child_text(metadata, DC + "title")
            date = parse_date(child_text(metadata, DC + "modified"), "modified", "text", drift)
            kind = _kind(metadata, title)
        explanatory_notes = _find_body(root)
        assert explanatory_notes is not None
        body = self._read_explanatory_notes(explanatory_notes)
        footnotes = self.parser.annotations.parse_footnotes(root, {})
        resources = self.parser.annotations.parse_resources(root, {})
        self._check_references(footnotes, resources)
        explanatory_note = ExplanatoryNote(
            id=self._explanatory_note_id(),
            item=self.item,
            kind=kind,
            title=title,
            date=date,
            source=ExplanatoryNoteSource(
                form=ExplanatoryNoteForm.EN_XML,
                urls=[url],
                retrieved_at=retrieved_at,
                content_hash=content_hash(xml),
            ),
            has_text=True,
            body=body,
            footnotes=footnotes,
            resources=resources,
        )
        return explanatory_note.model_copy(update={"refs": self._refs(explanatory_note)})

    # ---- Metadata ---------------------------------------------------------------------------

    def _explanatory_note_id(self) -> str:
        """Returns the identity of the note: its `IdURI`, or one made from the item."""
        raw = self.root.get("IdURI")
        if not raw:
            return f"{self.item.id_uri}/notes"
        identity = normalise_uri(raw)
        try:
            same = LegislationId.parse(identity) == self.item
        except ValueError:
            same = False
        if not same:
            self.drift.bad_value("EN", "IdURI", raw)
        return identity

    def _check_references(self, footnotes: dict[str, Any], resources: dict[str, Any]) -> None:
        """Reports a reference to a footnote or resource that the document does not hold."""
        in_text = {e.get("id") for e in self.root.iter(LEGISLATION + "Footnote")}
        held = {"footnote": footnotes.keys() | in_text, "resource": resources.keys()}
        for note, ref in self.parser.note_refs:
            if ref not in held.get(note, ()):
                self.drift.dangling_reference(note)

    # ---- Tree -------------------------------------------------------------------------------

    def _read_explanatory_notes(self, explanatory_notes: _Element) -> list[Provision]:
        """Reads `ExplanatoryNotes` into the top-level nodes of the note."""
        for child in children(explanatory_notes):
            if local(child) not in _EXPLANATORY_NOTES_CHILDREN:
                self.drift.unknown_element(local(child), "ExplanatoryNotes")
        out: list[Provision] = []
        body = explanatory_notes.find(LEGISLATION + "Body")
        assert body is not None
        check_attributes(body, {"id", "NumberFormat"} | COMMON_ATTRIBUTES, self.drift)
        loose: list[Content] = []
        for item in self._content(body, _Context(), []):
            if isinstance(item, Provision) and item.kind is not ProvisionKind.PARAGRAPH:
                if loose:
                    out.append(Provision(tag="Body", kind=ProvisionKind.BODY, content=loose))
                    loose = []
                out.append(item)
            else:
                loose.append(item)
        if loose:
            out.append(Provision(tag="Body", kind=ProvisionKind.BODY, content=loose))
        annexes = explanatory_notes.find(LEGISLATION + "Annexes")
        if annexes is not None:
            check_attributes(annexes, {"id"} | COMMON_ATTRIBUTES, self.drift)
            out.extend(self._content(annexes, _Context(), []))
        return out

    def _content(self, element: _Element, context: _Context, skip: list[_Element]) -> list[Content]:
        """Reads the children of an element into blocks and nodes, in document order.

        Args:
            element: The element.
            context: The context of the element, which its units inherit.
            skip: The children that the caller has read (the number and the heading).

        Returns:
            Nodes for the numbered paragraphs and units, and the blocks of a `Para`. Any other child
            (a table or list that stands directly in a unit, a second `Title`) is converted by the
            block converter, which reports to drift what it does not know.
        """
        parent = local(element)
        out: list[Content] = []
        if (element.text or "").strip():
            self.drift.bad_value(parent, "text", element.text.strip()[:40])
        for child in children(element):
            if child.tail and child.tail.strip():
                self.drift.bad_value(parent, "text", child.tail.strip()[:40])
            if child in skip:
                continue
            name = local(child)
            if name == "NumberedPara":
                out.append(self._numbered(child))
            elif name == "Para":
                out.extend(self._para(child))
            elif name in _KINDS:
                out.append(self._node(child, context))
            else:
                others = [c for c in element if c is not child]
                out.extend(self.parser.blocks.parse_blocks(element, skip=others))
        return out

    def _node(self, element: _Element, context: _Context) -> Provision:
        """Reads a division, a unit of commentary or an annex, and what it holds."""
        name = local(element)
        check_attributes(element, _NODE_ATTRIBUTES, self.drift)
        number, title, skip, lead = self._heading(element)
        context = _context(context, name, self._subrefs(title), self.prefix)
        if ident := element.get("id"):
            if ident in self.contexts:
                self.drift.duplicate_id(name, ident)
            self.contexts[ident] = context
        return Provision(
            tag=name,
            kind=_KINDS[name],
            id=ident,
            uri=_uri(element),
            number=number,
            title=title,
            attrs=_common(element),
            content=[*lead, *self._content(element, context, skip)],
        )

    def _heading(
        self, element: _Element
    ) -> tuple[str | None, list[Any], list[_Element], list[Any]]:
        """Reads the number and the title of an element.

        The title is the first `Title` child, else the first `Title` of a `TitleBlock`, which is how
        an annex has it.

        Returns:
            The number, the title as inline runs, the children that were read, and the blocks that
            a `TitleBlock` holds beside its title.
        """
        skip: list[_Element] = []
        number = None
        if (number_el := element.find(LEGISLATION + "Number")) is not None:
            skip.append(number_el)
            check_attributes(number_el, {"id"} | COMMON_ATTRIBUTES, self.drift)
            number = " ".join("".join(number_el.itertext()).split()) or None
        lead: list[Any] = []
        title_el = element.find(LEGISLATION + "Title")
        if title_el is not None:
            skip.append(title_el)
        elif (block := element.find(LEGISLATION + "TitleBlock")) is not None:
            skip.append(block)
            title_el = block.find(LEGISLATION + "Title")
            lead = self.parser.blocks.parse_blocks(
                block, skip=[title_el] if title_el is not None else []
            )
        title: list[Any] = []
        if title_el is not None:
            check_attributes(title_el, {"id"} | COMMON_ATTRIBUTES, self.drift)
            title = self.parser.inline.parse_inline(title_el)
        return number, title, skip, lead

    def _numbered(self, element: _Element) -> Provision:
        """Reads a `NumberedPara` into a paragraph node of level 1."""
        check_attributes(element, _NODE_ATTRIBUTES, self.drift)
        skip: list[_Element] = []
        number = None
        if (number_el := element.find(LEGISLATION + "Pnumber")) is not None:
            skip.append(number_el)
            check_attributes(number_el, {"id"} | COMMON_ATTRIBUTES, self.drift)
            number = " ".join("".join(number_el.itertext()).split()) or None
        return Provision(
            tag="NumberedPara",
            kind=ProvisionKind.PARAGRAPH,
            level=1,
            id=element.get("id"),
            uri=_uri(element),
            number=number,
            attrs=_common(element),
            content=self.parser.blocks.parse_blocks(element, skip=skip),
        )

    def _para(self, element: _Element) -> list[Any]:
        """Reads a `Para` into blocks. The `id` of the `Para` goes to its first paragraph."""
        check_attributes(element, _NODE_ATTRIBUTES, self.drift)
        blocks = self.parser.blocks.parse_blocks(element)
        if (ident := element.get("id")) and blocks:
            first = blocks[0]
            if isinstance(first, Paragraph) and first.id is None:
                blocks[0] = first.model_copy(update={"id": ident})
        return blocks

    # ---- Links ------------------------------------------------------------------------------

    def _refs(self, explanatory_note: ExplanatoryNote) -> dict[str, list[ProvisionRef]]:
        """Returns the links of every passage of the note, by passage key."""
        out: dict[str, list[ProvisionRef]] = {}
        for passage in passages(explanatory_note):
            node = passage.provision
            context = self.contexts.get(node.id or "", _Context())
            # Titles are read first, so a link in both the title and the text is a title link.
            # The title is the heading of the node and the further `Title` blocks of a unit that
            # covers several provisions. Everything else in the content is text.
            titles = [b for b in node.blocks if isinstance(b, Tagged) and b.tag == "Title"]
            text = [b for b in node.content if not (isinstance(b, Tagged) and b.tag == "Title")]
            found: dict[tuple[str, str | None], ProvisionRef] = {}
            for role, value in (
                (RefRole.TITLE, [node.title, titles]),
                (RefRole.INLINE, text),
            ):
                for citation in self._subrefs(value):
                    ref = self._ref(citation, context, role)
                    if ref is None:
                        continue
                    found.setdefault((ref.uri, ref.end), ref)
            out[passage.key] = list(found.values()) or [
                ProvisionRef(uri=self.item.id_uri, via=JoinKind.ITEM)
            ]
        return out

    def _subrefs(self, value: Any) -> list[Citation]:
        """Returns the `CitationSubRef` citations in a value, at any depth, in document order."""
        return [c for c in _citations(value) if _is_subref(c)]

    def _ref(self, citation: Citation, context: _Context, role: RefRole) -> ProvisionRef | None:
        """Makes the link that a `CitationSubRef` states, or None if it names no URI."""
        if not citation.uri:
            self.drift.bad_value("CitationSubRef", "URI", "")
            return None
        uri = normalise_uri(citation.uri)
        end = normalise_uri(citation.attrs["UpTo"]) if citation.attrs.get("UpTo") else None
        return ProvisionRef(
            uri=uri,
            end=end,
            via=JoinKind.EXPLICIT,
            role=role,
            resolved=self._resolve(uri, context),
            resolved_end=self._resolve(end, context) if end else None,
            raw=inline_text(citation.children).strip() or None,
        )

    def _resolve(self, uri: str, context: _Context) -> str | None:
        """Returns the URI of the provision of the item that `uri` is, or None if there is none."""
        if uri in self.known:
            return uri
        repaired = _repaired(uri, context, self.prefix)
        return repaired if repaired in self.known else None


# ---- Helpers --------------------------------------------------------------------------------


def _load(xml: bytes) -> _Element:
    """Parses `xml` and returns its root element, which must be `EN`.

    The input is downloaded data, so entities are not resolved, DTDs are not loaded and the
    network is not used.
    """
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        root = etree.fromstring(xml, parser)
    except etree.LxmlError as e:
        raise NotAnENError(f"not parseable XML: {e}") from e
    if root.tag != LEGISLATION + "EN":
        raise NotAnENError(f"not an explanatory note: root element is {root.tag}")
    return root


def _find_body(root: _Element) -> _Element | None:
    """Returns the `ExplanatoryNotes` element if it holds a `Body`, else None."""
    explanatory_notes = root.find(LEGISLATION + "ExplanatoryNotes")
    if explanatory_notes is None or explanatory_notes.find(LEGISLATION + "Body") is None:
        return None
    return explanatory_notes


def _welsh(root: _Element) -> bool:
    """Returns whether the note says that it is in Welsh, by `xml:lang` or `dc:language`."""
    metadata = root.find(UKM + "Metadata")
    languages = [
        root.get(_XML_LANG),
        None if metadata is None else child_text(metadata, DC + "language"),
    ]
    return any(language.strip().lower().split("-")[0] == "cy" for language in languages if language)


def _kind(metadata: _Element, title: str | None) -> ExplanatoryNoteKind:
    """Returns the kind of note: a memorandum for secondary legislation, else a note.

    The category of the document says which it is. A document with no category is a memorandum if
    its title says so.
    """
    category = metadata.find(f"{UKM}ENmetadata/{UKM}DocumentClassification/{UKM}DocumentCategory")
    if category is not None:
        secondary = (category.get("Value") or "").lower() == "secondary"
    else:
        secondary = "memorandum" in (title or "").lower()
    return (
        ExplanatoryNoteKind.EXPLANATORY_MEMORANDUM
        if secondary
        else ExplanatoryNoteKind.EXPLANATORY_NOTE
    )


def _uri(element: _Element) -> str | None:
    """Returns the `/id/` URI of a node: its `IdURI`, else its `DocumentURI` in that form."""
    if raw := element.get("IdURI"):
        return normalise_uri(raw)
    if raw := element.get("DocumentURI"):
        return _HOST.sub(r"\1/id/", normalise_uri(raw))
    return None


def _common(element: _Element) -> dict[str, str]:
    """Returns the attributes that every element may have, as written."""
    return {k: v for k, v in attrs(element).items() if k in COMMON_ATTRIBUTES}


def _citations(value: Any) -> Iterator[Citation]:
    """Yields the `Citation` runs in a model value, at any depth, in document order."""
    if isinstance(value, Citation):
        yield value
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            if name != "attrs":
                yield from _citations(getattr(value, name))
    elif isinstance(value, list):
        for item in value:
            yield from _citations(item)


def _is_subref(citation: Citation) -> bool:
    """Returns whether a citation is a `CitationSubRef`, a link to a provision of a work.

    A `Citation` names a work, and has its class, year and number. A `CitationSubRef` names a
    provision of one, and refers to the `Citation` of that work or gives its path as `SectionRef`.
    """
    return bool(citation.citation_ref or citation.section_ref or "UpTo" in citation.attrs)


def _context(parent: _Context, tag: str, title: list[Citation], prefix: str) -> _Context:
    """Returns the context of a unit: that of its parent, with its own schedule or part.

    A `CommentarySchedule` takes the schedule that the first link in its title names, a
    `CommentaryPart` the part. The link must be to the schedule or part itself, with nothing
    after it.
    """
    pattern = {"CommentarySchedule": _SCHEDULE, "CommentaryPart": _PART}.get(tag)
    if pattern is None:
        return parent
    for citation in title:
        uri = normalise_uri(citation.uri or "")
        if uri.startswith(prefix) and pattern.fullmatch(uri.removeprefix(prefix)):
            if tag == "CommentarySchedule":
                return _Context(uri, parent.part)
            return _Context(parent.schedule, uri)
    return parent


def _repaired(uri: str, context: _Context, prefix: str) -> str | None:
    """Returns `uri` with the context that it lacks, or None if it lacks none that is known.

    A `paragraph/N` that is directly under the item takes the schedule of the context, and a
    `chapter/N` the part.
    """
    if not uri.startswith(prefix):
        return None
    path = uri.removeprefix(prefix)
    if path.startswith("paragraph/") and context.schedule:
        return f"{context.schedule}/{path}"
    if path.startswith("chapter/") and context.part:
        return f"{context.part}/{path}"
    return None
