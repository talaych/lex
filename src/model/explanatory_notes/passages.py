"""The passages of an explanatory note: the units that are searched and embedded as one record.

A passage is the text under one heading that a reader would look up on its own, with the numbered
paragraphs that it holds:

* In an XML note it is a unit of commentary: the notes on one section, or on a schedule or
  paragraph of one.
* In an HTML note it is a group under one heading of the commentary, and each other division
  (overview, policy background, commencement) is a passage, or several where it has headings.
* In a PDF note it is a section under one heading.

All three are nodes of kind `PROVISION` in `ExplanatoryNote.body`. A container (a division, part,
chapter or schedule) that holds text of its own and no such unit is a passage too. Where a
container holds text of its own and units as well, the text that comes before or between the units
is a passage of its own. Numbered paragraphs are not passages: they stay in the one that holds
them.

The key of a passage is the key that `ExplanatoryNote.refs` uses. It is the `uri` of the node when
the node has one, which a source gives to what it numbers, so the key of a numbered unit does not
change when the note is republished with other units around it. A node with no `uri` is keyed by
position, `<key of the node above>#<n>`, with n counted from 1 among the siblings of the node, and
a key that would repeat is given `~2`, `~3` and so on. A key by position changes when units before
it are added or removed.
"""

from __future__ import annotations

from collections.abc import Iterator

from pydantic import BaseModel, ConfigDict

from model.explanatory_notes.explanatory_note import ExplanatoryNote, ProvisionRef
from model.provision import Content, Provision, ProvisionKind
from model.render.text import heading


class Passage(BaseModel):
    """One passage of an explanatory note."""

    model_config = ConfigDict(frozen=True)

    key: str  # stable where the source numbers the node; see the module docstring
    # The headings from the top of the note down to the passage, outermost first, each as
    # `number: title`. The last is the passage's own heading when it has one. It is the breadcrumb
    # that goes in front of the text for search.
    path: list[str]
    # The node that the passage is read from. For a passage that is the text a container holds
    # before and between its units, it is a copy of the container with only that text.
    provision: Provision

    @property
    def paragraphs(self) -> list[Provision]:
        """The numbered paragraphs of the passage, in order."""
        return [
            p for p in self.provision.children if p.kind is ProvisionKind.PARAGRAPH and p.number
        ]


def passages(explanatory_note: ExplanatoryNote) -> list[Passage]:
    """Returns the passages of an explanatory note, in document order.

    Args:
        explanatory_note: The explanatory note.

    Returns:
        The passages. An explanatory note with no text has none.
    """
    out: list[Passage] = []
    seen: set[str] = set()
    for ordinal, node in enumerate(explanatory_note.body, 1):
        out.extend(_passages(node, [], explanatory_note.id, ordinal, seen))
    return out


def refs_of(explanatory_note: ExplanatoryNote, passage: Passage) -> list[ProvisionRef]:
    """Returns the links of a passage to the item, or none if the note holds none for it."""
    return explanatory_note.refs.get(passage.key, [])


def _passages(
    node: Provision, path: list[str], above: str, ordinal: int, seen: set[str]
) -> Iterator[Passage]:
    """Yields the passages in a node: the node itself if it is a unit, else those below it."""
    label = heading(node)
    path = [*path, label] if label else path
    key = _unique(node.uri or f"{above}#{ordinal}", seen)
    if node.kind is ProvisionKind.PROVISION:
        yield Passage(key=key, path=path, provision=node)
        return
    units = [c for c in node.children if c.kind is not ProvisionKind.PARAGRAPH]
    unit_ids = {id(c) for c in units}
    own = [c for c in node.content if id(c) not in unit_ids]
    if not units:
        if _has_text(own):
            yield Passage(key=key, path=path, provision=node)
        return
    if _has_text(own):
        yield Passage(key=key, path=path, provision=node.model_copy(update={"content": own}))
    for number, child in enumerate(units, 1):
        yield from _passages(child, path, key, number, seen)


def _unique(key: str, seen: set[str]) -> str:
    """Returns `key`, or `key~n` if it has been used, and records the result."""
    unique, count = key, 1
    while unique in seen:
        count += 1
        unique = f"{key}~{count}"
    seen.add(unique)
    return unique


def _has_text(items: list[Content]) -> bool:
    """Returns whether items of content hold anything: a block, or a paragraph that has content."""
    return any(not isinstance(i, Provision) or i.content for i in items)
