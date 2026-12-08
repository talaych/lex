"""The notes that an instrument prints after its own text, as explanatory notes of the item.

A statutory instrument usually ends with an "Explanatory Note (This note is not part of the
Order)", and a commencement order can end with a "Note as to Earlier Commencement Orders". Both are
part of the item's source, so the parser keeps them in the item's tree as top-level provisions of
kind `EXPLANATORY_NOTE` and `EARLIER_ORDERS`. They are not law, so they are indexed and served as
explanatory notes of the item, with the form `ExplanatoryNoteForm.INSTRUMENT`.

`instrument_notes` derives them from the parsed item. It reads nothing else, so the index and the
API derive the same notes, with the same passage keys, from the same model.

The body of a derived note is one node, the printed note, of kind `PROVISION` with no level: a unit
of commentary, so the whole note is one passage, which `index.chunking` splits when it is long. The
note's own content is kept as it is, apart from its numbered paragraphs. The parser reads them as
`P1` provisions, which would be passages of their own in a note, so each becomes a node of kind
`PARAGRAPH` with level 1, which stays in the passage and prints as `12.`. A note that prints a
heading has it as the title of the note, and the node has none, so that the heading is not
printed twice. A note has no other headings.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel

from model import content
from model.content import Resource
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
from model.identity import normalise_uri
from model.legislation import Footnote, Legislation
from model.provision import Content, Provision, ProvisionKind
from model.render.text import inline_text, to_text

# What each kind of printed note is: the kind of explanatory note it becomes, the last segment of
# its address when the source gives it none, and the title that it has when it prints none.
_PRINTED = {
    ProvisionKind.EXPLANATORY_NOTE: (
        ExplanatoryNoteKind.EXPLANATORY_NOTE,
        "note",
        "Explanatory Note",
    ),
    ProvisionKind.EARLIER_ORDERS: (
        ExplanatoryNoteKind.EARLIER_ORDERS_NOTE,
        "earlier-orders",
        "Note as to Earlier Commencement Orders",
    ),
}

_SITE = "https://www.legislation.gov.uk"


def instrument_notes(legislation: Legislation) -> list[ExplanatoryNote]:
    """Returns the notes printed in an item, in document order.

    One note for each top-level provision of `legislation.body` of kind `EXPLANATORY_NOTE`
    (kind `ExplanatoryNoteKind.EXPLANATORY_NOTE`) or `EARLIER_ORDERS` (kind
    `ExplanatoryNoteKind.EARLIER_ORDERS_NOTE`), with form `ExplanatoryNoteForm.INSTRUMENT`. Its
    `id` is the provision's `uri`, or `<item /id/ uri>/note` or `/earlier-orders` if it has none
    (`~2`, `~3` follow an id that would repeat). An item with neither, or whose only ones have no
    text, has none.

    The title is the printed heading, else the name of the kind of note, and the date is the date
    that the item was made. A printed note that holds no text besides its heading (a revoked
    instrument keeps its note with elisions only) is not a note, and gets no id, so the `~2` of a
    later note does not depend on it. The footnotes and resources are those that the note's text refers to. A citation in the text of
    the note whose URI is a provision of the item (a range's first URI) is a link of the note's
    passage, with `RefRole.INLINE`. A passage that has none is linked to the item as a whole.

    Args:
        legislation: The parsed item.

    Returns:
        The notes, none if the item prints none.
    """
    printed = [p for p in legislation.body if p.kind in _PRINTED]
    if not printed:
        return []
    inside = {id(p) for top in printed for p in top.walk(variants=False)}
    known = {
        p.uri
        for top in legislation.body
        for p in top.walk(variants=False)
        if p.uri and id(p) not in inside
    }
    item = legislation.id
    made = legislation.dates.made
    source = ExplanatoryNoteSource(
        form=ExplanatoryNoteForm.INSTRUMENT,
        urls=[f"{_SITE}/{item.path}"],
        retrieved_at=legislation.source.retrieved_at,
        content_hash=legislation.source.content_hash,
        ocr_layer=legislation.source.ocr_layer,
    )
    seen: set[str] = set()
    out: list[ExplanatoryNote] = []
    for node in printed:
        kind, segment, name = _PRINTED[node.kind]
        body = node.model_copy(
            update={
                "kind": ProvisionKind.PROVISION,
                "level": None,
                "title": [],
                "content": _numbered(node.content),
            }
        )
        if not to_text(body, include_titles=False).strip():
            continue
        note_id = _unique(node.uri or f"{item.id_uri}/{segment}", seen)
        body = body.model_copy(update={"uri": note_id})
        footnotes, resources = _referred(body, legislation)
        note = ExplanatoryNote(
            id=note_id,
            item=item,
            kind=kind,
            title=inline_text(node.title).strip() or name,
            date=made.date if made else None,
            source=source,
            has_text=True,
            body=[body],
            footnotes=footnotes,
            resources=resources,
        )
        out.append(note.model_copy(update={"refs": _refs(note, known)}))
    return out


def _unique(key: str, seen: set[str]) -> str:
    """Returns `key`, or `key~n` if it has been used, and records the result."""
    unique, count = key, 1
    while unique in seen:
        count += 1
        unique = f"{key}~{count}"
    seen.add(unique)
    return unique


def _numbered(items: list[Content]) -> list[Content]:
    """Returns content with each level 1 provision at any depth made a numbered paragraph."""
    out: list[Content] = []
    for item in items:
        if isinstance(item, Provision):
            update: dict[str, Any] = {"content": _numbered(item.content)}
            if item.kind is ProvisionKind.PROVISION and item.level == 1:
                update["kind"] = ProvisionKind.PARAGRAPH
            item = item.model_copy(update=update)
        out.append(item)
    return out


def _models(value: Any) -> Iterator[BaseModel]:
    """Yields every model in a value, at any depth, in document order."""
    if isinstance(value, BaseModel):
        yield value
        for name in type(value).model_fields:
            if name != "attrs":
                yield from _models(getattr(value, name))
    elif isinstance(value, list):
        for item in value:
            yield from _models(item)


def _referred(
    body: Provision, legislation: Legislation
) -> tuple[dict[str, Footnote], dict[str, Resource]]:
    """Returns the footnotes and resources of the item that a note's text refers to.

    A footnote's own content can refer to resources, and to other footnotes, so they are followed.
    """
    footnotes: dict[str, Footnote] = {}
    resources: dict[str, Resource] = {}
    pending: list[Any] = [body]
    while pending:
        value = pending.pop()
        for model in _models(value):
            wanted: list[str] = []
            if isinstance(model, Provision):
                wanted.extend(model.footnote_refs)
            elif isinstance(model, content.NoteRef) and model.note == "footnote":
                wanted.append(model.ref)
            elif isinstance(model, content.Image | content.IncludedDocument):
                if model.resource in legislation.resources:
                    resources[model.resource] = legislation.resources[model.resource]
            for ref in wanted:
                if ref in legislation.footnotes and ref not in footnotes:
                    footnotes[ref] = legislation.footnotes[ref]
                    pending.append(footnotes[ref].content)
    return footnotes, resources


def _refs(note: ExplanatoryNote, known: set[str]) -> dict[str, list[ProvisionRef]]:
    """Returns the links of each passage of a note, by passage key.

    The links are the citations in the passage whose URI is a provision of the item, in document
    order and without repeats. A passage with none is linked to the item as a whole.
    """
    out: dict[str, list[ProvisionRef]] = {}
    for passage in passages(note):
        found: dict[tuple[str, str | None], ProvisionRef] = {}
        for model in _models(passage.provision):
            if not isinstance(model, content.Citation) or not model.uri:
                continue
            uri = normalise_uri(model.uri)
            if uri not in known:
                continue
            end = normalise_uri(model.attrs["UpTo"]) if model.attrs.get("UpTo") else None
            found.setdefault(
                (uri, end),
                ProvisionRef(
                    uri=uri,
                    end=end,
                    via=JoinKind.EXPLICIT,
                    role=RefRole.INLINE,
                    resolved=uri,
                    resolved_end=end if end in known else None,
                    raw=inline_text(model.children).strip() or None,
                ),
            )
        out[passage.key] = list(found.values()) or [
            ProvisionRef(uri=note.item.id_uri, via=JoinKind.ITEM)
        ]
    return out
