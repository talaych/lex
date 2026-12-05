"""Records from a document: the document record, and the provision records.

The unit of a provision record is the first numbered provision (`P1` to `P7`) reached going down
the tree, with its descendants' text. Everything above it is a container (a part, chapter,
cross-heading, heading group, schedule, appendix) and has no record of its own: its heading goes
into the breadcrumb of the records below it, and its URI into their `ancestors`. These are units
too, each with its descendants:

* the preamble (enacting words, introductory text, recitals) and an explanatory note, an earlier
  orders section, an included fragment and any other structure the model does not name;
* a container that has no container or numbered provision below it, such as a schedule that
  holds only paragraphs and tables;
* the text that a container holds directly (its own blocks and unnumbered paragraphs), as one
  record rooted at the container, when it also has units below it.

A signature block and the title page have no record. The title page repeats the metadata, which
the document record holds.

Where a provision has concurrent variants for other extents, each variant is a record of its own,
and a variant nested below a unit is part of that unit's text. A record whose text is over the
budget is split at sub-provision boundaries into chunks, and a record with no text (for example,
a repealed provision that is only an elision) is not made.

A record's key is the fingerprint key of the provision it is rooted at, so a changed provision
maps to the record that holds it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from index.records import Record, digest, document_fields, point_id, text_digest
from index.tokens import Tokeniser
from model import content
from model.extent import Region
from model.fingerprint import keyed
from model.legislation import Legislation
from model.provision import Content, Provision, ProvisionKind
from model.render.text import content_lines, inline_text, to_lines
from model.render.text import header as provision_header
from model.render.text import heading as container_heading

_CONTAINERS = frozenset(
    {
        ProvisionKind.BODY,
        ProvisionKind.PART,
        ProvisionKind.CHAPTER,
        ProvisionKind.DIVISION,
        ProvisionKind.CROSSHEADING,
        ProvisionKind.SUBHEADING,
        ProvisionKind.GROUP,
        ProvisionKind.HEADING,
        ProvisionKind.SCHEDULE,
        ProvisionKind.APPENDIX,
        ProvisionKind.ATTACHMENT,
        ProvisionKind.ABSTRACT,
    }
)
_UNITS = frozenset(
    {
        ProvisionKind.PROVISION,
        ProvisionKind.PREAMBLE,
        ProvisionKind.EXPLANATORY_NOTE,
        ProvisionKind.EARLIER_ORDERS,
        ProvisionKind.INCLUDE,
        ProvisionKind.OTHER,
    }
)
_SKIPPED = frozenset({ProvisionKind.PRELIMS, ProvisionKind.SIGNATURE})

# Which part of the document a top-level provision starts: the value of the `part` payload field.
_PARTS = {
    ProvisionKind.BODY: "body",
    ProvisionKind.PREAMBLE: "preamble",
    ProvisionKind.SCHEDULE: "schedule",
    ProvisionKind.APPENDIX: "appendix",
    ProvisionKind.EXPLANATORY_NOTE: "explanatory_note",
    ProvisionKind.EARLIER_ORDERS: "earlier_orders",
}
_REGION_ORDER = (Region.ENGLAND, Region.WALES, Region.SCOTLAND, Region.NORTHERN_IRELAND)

# A container's heading is not in the breadcrumb of the units below a heading group: the group's
# title is the title of the provision that it holds.
_NO_CRUMB = frozenset({ProvisionKind.GROUP, ProvisionKind.BODY})
# These containers are not an ancestor worth naming: the body is all of the text, and a group has
# no address.
_NO_ANCESTOR = frozenset({ProvisionKind.GROUP, ProvisionKind.BODY})


@dataclass(frozen=True)
class Built:
    """The records of one document."""

    fields: dict[str, Any]  # the document fields, which every record carries
    document: Record
    provisions: list[Record]

    @property
    def doc_hash(self) -> str:
        """The hash of the document fields."""
        return digest(self.fields)

    @property
    def records(self) -> list[Record]:
        """The document record, then the provision records in document order."""
        return [self.document, *self.provisions]


@dataclass(frozen=True)
class _Place:
    """Where a provision is: the headings and URIs above it, and the part of the document."""

    crumbs: tuple[str, ...]
    ancestors: tuple[str, ...]
    part: str


# The site adds the status of a repealed or revoked item to its title, such as `(revoked)` or
# `(repealed 5.11.1993)`. The breadcrumb leaves it out, so that a change of status does not change
# the text of every record of the item.
_STATUS_SUFFIX = re.compile(r"\s*\((?:revoked|repealed|expired)\b[^()]*\)\s*$", re.IGNORECASE)

# Tokens kept free in a record beyond the count of its lines, for the line breaks between them.
_MARGIN = 16


def build_records(
    legislation: Legislation, tokeniser: Tokeniser, max_tokens: int, model: str | None = None
) -> Built:
    """Makes the records of a document.

    Args:
        legislation: The document.
        tokeniser: Counts the tokens of a text, as the embedding model does.
        max_tokens: The most tokens a record may have. A record over it is split.
        model: The hash of the stored parsed model, which the document record carries.

    Returns:
        The document fields, the document record and the provision records.
    """
    builder = _Builder(legislation, tokeniser, max_tokens, model)
    for provision in legislation.body:
        builder.visit(provision, _Place((), (), "other"))
    return Built(builder.fields, builder.document(), builder.records)


def title_without_status(title: str) -> str:
    """Returns a title without the status that the site appends to it."""
    return _STATUS_SUFFIX.sub("", title)


class _Builder:
    """Walks the tree and collects the provision records."""

    def __init__(
        self, legislation: Legislation, tokeniser: Tokeniser, max_tokens: int, model: str | None
    ) -> None:
        self.legislation = legislation
        self.model = model
        self.tokeniser = tokeniser
        self.max_tokens = max_tokens
        self.fields = document_fields(legislation)
        self.item = legislation.id.path
        self.title = title_without_status(legislation.title)
        self.records: list[Record] = []
        self._keys: dict[int, str] = {}
        self._order: dict[str, int] = {}
        for position, (key, provision) in enumerate(keyed(legislation.body)):
            self._keys[id(provision)] = key
            self._order[key] = position

    def document(self) -> Record:
        """Makes the document record: the title, the long title and the subjects."""
        meta = self.legislation
        parts = [self.title, meta.description or ""]
        if meta.subjects:
            parts.append("Subjects: " + ", ".join(meta.subjects))
        text = "\n".join(part for part in parts if part)
        payload = {"kind": "document", "heading": meta.title}
        if meta.description:
            payload["text"] = meta.description
        if self.model:
            payload["model"] = self.model
        return Record(
            id=point_id(self.item, "document", 0),
            kind="document",
            text=text,
            text_hash=text_digest(text),
            payload=payload,
        )

    def visit(self, provision: Provision, place: _Place) -> None:
        """Makes the records of a provision and of its variants, and of what is below them."""
        self._visit_one(provision, place)
        for variant in provision.concurrent:
            self._visit_one(variant, place)

    def _visit_one(self, provision: Provision, place: _Place) -> None:
        kind = provision.kind
        if kind in _SKIPPED:
            return
        place = _Place(place.crumbs, place.ancestors, _PARTS.get(kind, place.part))
        if kind in _UNITS:
            self._emit(provision, place, provision.content)
        elif kind in _CONTAINERS:
            self._container(provision, place)
        else:
            # An unnumbered paragraph with no container around it.
            self._emit(provision, place, provision.content)

    def _container(self, provision: Provision, place: _Place) -> None:
        children = provision.children
        structured = [c for c in children if c.kind in _CONTAINERS or c.kind in _UNITS]
        if not structured:
            self._emit(provision, place, provision.content)
            return
        # What the container holds directly: its blocks, and the unnumbered paragraphs between
        # its children.
        lead = [
            item
            for item in provision.content
            if not isinstance(item, Provision)
            or (
                item.kind not in _CONTAINERS
                and item.kind not in _UNITS
                and item.kind not in _SKIPPED
            )
        ]
        if lead:
            self._emit(provision, place, lead)
        crumb = container_heading(provision)
        crumbs = (
            place.crumbs + (crumb,) if crumb and provision.kind not in _NO_CRUMB else place.crumbs
        )
        named = provision.uri and provision.kind not in _NO_ANCESTOR
        ancestors = place.ancestors + (provision.uri,) if named else place.ancestors
        inner = _Place(crumbs, ancestors, place.part)
        for child in structured:
            self.visit(child, inner)

    def _emit(self, root: Provision, place: _Place, items: list[Content]) -> None:
        """Makes the records of a unit rooted at `root`, from the given items of its content."""
        key = self._keys.get(id(root))
        if key is None:
            return
        head = container_heading(root) if root.kind in _CONTAINERS else provision_header(root)
        breadcrumb = " > ".join([self.title, *place.crumbs])
        overhead = self._count(breadcrumb) + self._count(head) + 2
        budget = max(self.max_tokens - overhead - _MARGIN, 1)
        chunks = self._pack(self._pieces(items, budget), budget)
        shared = self._shared(root, place, items)
        number = 0
        for lines in chunks:
            body = "\n".join(lines)
            if not body.strip():
                continue
            full = "\n".join(part for part in (breadcrumb, head, body) if part)
            payload = {**shared, "chunk": number, "text": body}
            self.records.append(
                Record(
                    id=point_id(self.item, key, number),
                    kind="provision",
                    text=full,
                    text_hash=text_digest(full),
                    payload=payload,
                )
            )
            number += 1

    def _shared(self, root: Provision, place: _Place, items: list[Content]) -> dict[str, Any]:
        """Returns the payload fields that every chunk of a unit has."""
        key = self._keys[id(root)]
        fields: dict[str, Any] = {
            "kind": "provision",
            "key": key,
            "part": place.part,
            "unit": root.kind.value,
            "tag": root.tag,
            "order": self._order[key],
            "breadcrumb": list(place.crumbs),
            "ancestors": list(place.ancestors),
            "confers_power": False,
            "blanket_amendment": False,
        }
        if root.uri:
            fields["uri"] = root.uri
        if root.level is not None:
            fields["level"] = root.level
        if root.number:
            fields["number_label"] = root.number
        if root.page is not None:
            fields["page"] = root.page
        heading = inline_text(root.title)
        if heading:
            fields["heading"] = heading
        if root.extent and root.extent.regions:
            fields["extent"] = [r.value for r in _REGION_ORDER if r in root.extent.regions]
        if root.status:
            fields["status"] = sorted(s.value for s in root.status)
        if root.start:
            fields["start"] = root.start.isoformat()
        if root.end:
            fields["end"] = root.end.isoformat()
        types: set[str] = set()
        for node in _nodes(root, items):
            if isinstance(node, Provision):
                fields["confers_power"] |= node.confers_power
                fields["blanket_amendment"] |= node.blanket_amendment
                refs = node.commentary_refs
            else:
                refs = _commentary_refs(node)
            for ref in refs:
                commentary = self.legislation.commentaries.get(ref)
                if commentary is not None:
                    kind = commentary.type.value if commentary.type else commentary.raw_type
                    if kind:
                        types.add(kind)
        if types:
            fields["commentary_types"] = sorted(types)
        return fields

    def _count(self, text: str) -> int:
        return self.tokeniser.count(text)

    def _size(self, lines: list[str]) -> int:
        """Returns the tokens of lines, counting each line break as one."""
        return sum(self._count(line) + 1 for line in lines)

    def _pieces(self, items: list[Content], budget: int) -> list[list[str]]:
        """Cuts the content of a unit into pieces that can be packed into chunks.

        A piece is a run of own blocks or a whole child provision, and a child that is over the
        budget is cut again into its own pieces.
        """
        pieces: list[list[str]] = []
        run: list[Content] = []
        for item in items:
            if isinstance(item, Provision):
                if run:
                    pieces.append(content_lines(run))
                    run = []
                pieces.extend(self._child_pieces(item, budget))
            else:
                run.append(item)
        if run:
            pieces.append(content_lines(run))
        return [piece for piece in pieces if piece]

    def _child_pieces(self, provision: Provision, budget: int) -> list[list[str]]:
        lines = to_lines(provision)
        if self._size(lines) <= budget:
            return [lines]
        pieces: list[list[str]] = []
        head = provision_header(provision)
        if head:
            pieces.append([head])
        pieces.extend(self._pieces(provision.content, budget))
        for variant in provision.concurrent:
            pieces.extend(self._child_pieces(variant, budget))
        return pieces

    def _pack(self, pieces: list[list[str]], budget: int) -> list[list[str]]:
        """Packs pieces in order into chunks of at most `budget` tokens.

        A piece that is over the budget on its own is cut at line ends, and a line that is over
        it is cut at word ends.
        """
        chunks: list[list[str]] = []
        current: list[str] = []
        used = 0
        for piece in pieces:
            for part in self._fit(piece, budget):
                size = self._size(part)
                if current and used + size > budget:
                    chunks.append(current)
                    current, used = [], 0
                current.extend(part)
                used += size
        if current:
            chunks.append(current)
        return chunks

    def _fit(self, piece: list[str], budget: int) -> list[list[str]]:
        """Cuts a piece into parts that are each within the budget."""
        if self._size(piece) <= budget:
            return [piece]
        parts: list[list[str]] = []
        current: list[str] = []
        used = 0
        for line in piece:
            for fragment in self._words(line, budget):
                size = self._count(fragment) + 1
                if current and used + size > budget:
                    parts.append(current)
                    current, used = [], 0
                current.append(fragment)
                used += size
        if current:
            parts.append(current)
        return parts

    def _words(self, line: str, budget: int) -> list[str]:
        """Returns the line, or pieces of it within the budget, cut at spaces."""
        tokens = self._count(line)
        if tokens + 1 <= budget:
            return [line]
        # Cut by characters, from how many characters a token is on this line, with room to spare.
        limit = max(int(budget * len(line) / tokens * 0.9), 1)
        fragments: list[str] = []
        current: list[str] = []
        used = 0
        for word in line.split(" "):
            while len(word) > limit:
                if current:
                    fragments.append(" ".join(current))
                    current, used = [], 0
                fragments.append(word[:limit])
                word = word[limit:]
            if current and used + len(word) + 1 > limit:
                fragments.append(" ".join(current))
                current, used = [], 0
            current.append(word)
            used += len(word) + 1
        if current:
            fragments.append(" ".join(current))
        return fragments


def _iter_nodes(node: object) -> Iterator[BaseModel]:
    """Yields every model below a node, depth first, including provisions and their variants.

    The walk uses a stack, so the depth of a tree is no limit.
    """
    stack = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, list):
            stack.extend(reversed(current))
        elif isinstance(current, BaseModel):
            yield current
            for name in reversed(type(current).model_fields):
                value = getattr(current, name)
                if isinstance(value, list | BaseModel):
                    stack.append(value)


def _nodes(root: Provision, items: list[Content]) -> Iterator[BaseModel]:
    """Yields the models of a unit: the root and what is below it, or the root and the items."""
    if items is root.content:
        yield from _iter_nodes(root)
    else:
        yield root
        yield from _iter_nodes(items)


def _commentary_refs(node: BaseModel) -> list[str]:
    """Returns the commentary ids that a content node refers to."""
    if isinstance(node, content.NoteRef) and node.note == "commentary":
        return [node.ref]
    if isinstance(node, content.Amendment) and node.commentary_ref:
        return [node.commentary_ref]
    return []
