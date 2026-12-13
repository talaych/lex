"""Records from a document: the document record, and the provision records.

The unit of a provision record is the first numbered provision (`P1` to `P7`) reached going down
the tree, with its descendants' text. Everything above it is a container (a part, chapter,
cross-heading, heading group, schedule, appendix) and has no record of its own: its heading goes
into the breadcrumb of the records below it, and its URI into their `ancestors`. These are units
too, each with its descendants:

* the preamble (enacting words, introductory text, recitals), an included fragment and any other
  structure the model does not name;
* a container that has no container or numbered provision below it, such as a schedule that
  holds only paragraphs and tables;
* the text that a container holds directly (its own blocks and unnumbered paragraphs), as one
  record rooted at the container, when it also has units below it.

A signature block and the title page have no record. The title page repeats the metadata, which
the document record holds. The explanatory note that an instrument prints after its text, and its
note as to earlier commencement orders, have none either: they are not law, and the explanatory
notes index holds them as notes of the item (`index.build_explanatory_notes`).

Where a provision has concurrent variants for other extents, each variant is a record of its own,
and a variant nested below a unit is part of that unit's text. A record whose text is over the
budget is split at sub-provision boundaries into chunks, and a record with no text (for example,
a repealed provision that is only an elision) is not made.

A record's key is the fingerprint key of the provision it is rooted at, so a changed provision
maps to the record that holds it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from index import chunking
from index.catalogue import Snapshot
from index.records import (
    Built,
    Record,
    document_fields,
    made_under_fields,
    point_id,
    text_digest,
)
from index.tokens import Tokeniser
from model import content
from model.extent import Region
from model.fingerprint import keyed
from model.legislation import Legislation
from model.provision import Content, Provision, ProvisionKind
from model.render.text import has_text, inline_text
from model.render.text import header as provision_header
from model.render.text import heading as container_heading

# The kinds of provision that are containers, the kinds that are units of a record, and the kinds
# that have no record. See the module docstring.
CONTAINERS = frozenset(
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
UNITS = frozenset(
    {
        ProvisionKind.PROVISION,
        ProvisionKind.PREAMBLE,
        ProvisionKind.INCLUDE,
        ProvisionKind.OTHER,
    }
)
SKIPPED = frozenset(
    {
        ProvisionKind.PRELIMS,
        ProvisionKind.SIGNATURE,
        ProvisionKind.EXPLANATORY_NOTE,
        ProvisionKind.EARLIER_ORDERS,
    }
)

# Which part of the document a top-level provision starts: the value of the `part` payload field.
_PARTS = {
    ProvisionKind.BODY: "body",
    ProvisionKind.PREAMBLE: "preamble",
    ProvisionKind.SCHEDULE: "schedule",
    ProvisionKind.APPENDIX: "appendix",
}

# The order of the regions in the `extent` payload field.
_REGION_ORDER = (Region.ENGLAND, Region.WALES, Region.SCOTLAND, Region.NORTHERN_IRELAND)

# The headings of these containers are not added to the breadcrumb of the units below them. A
# heading group's title is the title of the provision that it holds.
_NO_CRUMB = frozenset({ProvisionKind.GROUP, ProvisionKind.BODY})
# These containers are not listed in the `ancestors` of the records below them: the body holds all
# of the text, and a group has no address.
NO_ANCESTOR = frozenset({ProvisionKind.GROUP, ProvisionKind.BODY})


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


def build_records(
    legislation: Legislation,
    tokeniser: Tokeniser,
    max_tokens: int,
    model: str | None = None,
    catalogue: Callable[[], Snapshot] | None = None,
) -> Built:
    """Makes the records of a document.

    Args:
        legislation: The document.
        tokeniser: Counts the tokens of a text, as the embedding model does.
        max_tokens: The most tokens a record may have. A record over it is split.
        model: The hash of the stored parsed model, which the document record carries.
        catalogue: Gives the items of the index, which resolve the Acts that an instrument is made
            under. It is called only for secondary legislation. Without it no `made_under` fields
            are made.

    Returns:
        The document fields, and the records: the document record, then the provision records in
        document order.
    """
    builder = _Builder(legislation, tokeniser, max_tokens, model, catalogue)
    for provision in legislation.body:
        builder.visit(provision, _Place((), (), "other"))
    return Built(builder.fields, [builder.document(), *builder.records])


class _Items:
    """The catalogue, read when first used: an instrument that names no power never reads it."""

    def __init__(self, catalogue: Callable[[], Snapshot]) -> None:
        self._catalogue = catalogue

    def parent(self, title: str) -> str | None:
        return self._catalogue().parent(title)

    def canonical(self, path: str) -> str:
        return self._catalogue().canonical(path)


def title_without_status(title: str) -> str:
    """Returns a title without the status that the site appends to it."""
    return _STATUS_SUFFIX.sub("", title)


class _Builder:
    """Walks the tree and collects the provision records."""

    def __init__(
        self,
        legislation: Legislation,
        tokeniser: Tokeniser,
        max_tokens: int,
        model: str | None,
        catalogue: Callable[[], Snapshot] | None,
    ) -> None:
        self.legislation = legislation
        self.model = model
        self.tokeniser = tokeniser
        self.max_tokens = max_tokens
        self.fields = document_fields(legislation)
        if catalogue is not None:
            self.fields.update(made_under_fields(legislation, _Items(catalogue)))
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
        if kind in SKIPPED:
            return
        place = _Place(place.crumbs, place.ancestors, _PARTS.get(kind, place.part))
        if kind in UNITS:
            self._emit(provision, place, provision.content)
        elif kind in CONTAINERS:
            self._container(provision, place)
        else:
            # An unnumbered paragraph with no container around it.
            self._emit(provision, place, provision.content)

    def _container(self, provision: Provision, place: _Place) -> None:
        children = provision.children
        structured = [c for c in children if c.kind in CONTAINERS or c.kind in UNITS]
        if not structured:
            self._emit(provision, place, provision.content)
            return
        # What the container holds directly: its blocks, and the unnumbered paragraphs between
        # its children.
        lead = [
            item
            for item in provision.content
            if not isinstance(item, Provision)
            or (item.kind not in CONTAINERS and item.kind not in UNITS and item.kind not in SKIPPED)
        ]
        if lead:
            self._emit(provision, place, lead)
        crumb = container_heading(provision)
        crumbs = (
            place.crumbs + (crumb,) if crumb and provision.kind not in _NO_CRUMB else place.crumbs
        )
        named = provision.uri and provision.kind not in NO_ANCESTOR
        ancestors = place.ancestors + (provision.uri,) if named else place.ancestors
        inner = _Place(crumbs, ancestors, place.part)
        for child in structured:
            self.visit(child, inner)

    def _emit(self, root: Provision, place: _Place, items: list[Content]) -> None:
        """Makes the records of a unit rooted at `root`, from the given items of its content."""
        key = self._keys.get(id(root))
        if key is None or not has_text(items):
            return
        head = container_heading(root) if root.kind in CONTAINERS else provision_header(root)
        breadcrumb = " > ".join([self.title, *place.crumbs])
        budget = chunking.budget(self.tokeniser, self.max_tokens, breadcrumb, head)
        chunks = chunking.chunks(items, budget, self.tokeniser)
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
