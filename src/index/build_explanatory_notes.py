"""Records from the explanatory notes of an item: a record for each, and its passage records.

The explanatory notes of an item (notes, memoranda, policy notes) are indexed together, beside the
item's parsed `Legislation`, which the links of their passages are resolved against. An
explanatory note gives:

* a **note record** (`kind` = `note`) with its title, kind and form and the hashes that a reader
  needs to fetch the stored note and the file it was made from. A note with no text (a PDF with
  no usable text layer) has this record only.
* a **passage record** (`kind` = `passage`) for each passage of the note
  (`model.explanatory_notes.passages`), or for each chunk of one that is over the limit of the
  embedding model's input, which is cut with `chunking`. Its text is the breadcrumb (the title of
  the item, the kind of note, the headings above the passage), the passage's own heading and its
  text.

Every record carries the item's document fields, as the provisions' do, and its path as `item`,
so that all the records of an item are written and replaced together.

The links of a passage to the item's provisions are keys in the payload, made here from the
note's `ProvisionRef`s and the item's `Rooting` so that they are in the terms of the provision
records:

* `refs_title`: the roots of the records that the heading of the passage names.
* `refs_inline`: the same for the links found in the text of the passage, and the containers that
  the text cites.
* `refs_container`: the parts, chapters and schedules that the heading names, which are the
  `ancestors` of the records below them.
* `join`: how the passage is joined, the strongest of `explicit`, `heading` and `item`. `item`
  means that no provision of the item was found for it.
* `ref_unresolved`: the cited URIs for which the item has no provision, which are kept so that
  a reader can say that a provision was cited and not found.

A range (`Sections 70 to 74`) is every record between its two ends. The keys are computed from
the parsed note and the parsed item and are not part of the text, so a change to the item that
moves a root changes the payload of its passages and embeds nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from index import chunking
from index.build import title_without_status
from index.records import Built, Field, Indexed, Record, digest, document_fields, point_id
from index.records import text_digest
from index.rooting import Rooting, Target
from index.tokens import Tokeniser
from model.explanatory_notes.explanatory_note import (
    ExplanatoryNote,
    ExplanatoryNoteKind,
    JoinKind,
    ProvisionRef,
    RefRole,
)
from model.explanatory_notes.passages import Passage, passages, refs_of
from model.fingerprint import fingerprint
from model.legislation import Legislation
from model.render.text import heading as node_heading

# The kinds of record in the auxiliary collection.
NOTE = "note"
PASSAGE = "passage"

EXPLANATORY_NOTE_RECORD_FIELDS: tuple[Field, ...] = (
    Field("kind", Indexed.KEYWORD),  # `note` or `passage`
    Field("note", Indexed.KEYWORD),  # the identity of the note: its address on the site
    Field("note_kind", Indexed.KEYWORD),  # `explanatory_note`, `explanatory_memorandum`, ...
    Field("form", Indexed.KEYWORD),  # `en_xml`, `en_html`, `pdf_text` or `pdf_raw`
    Field("has_text", Indexed.BOOL),  # note record: false for a file that has no usable text
    # Note record: the hash of the stored parsed note, and of the raw files it was made from.
    Field("model", None),
    Field("raw", None),
    Field("urls", None),  # note record: the addresses of those files
    Field("note_date", None),  # note record: when the note was published, as the source says
    Field("note_ocr_layer", None),  # note record: whether a PDF's text is a recognition layer
    Field("key", None),  # passage record: the key of the passage in the note
    Field("heading", None),  # the heading of the passage, or the title of the note
    Field("breadcrumb", None),  # the headings above the passage
    Field("paragraphs", None),  # the numbers of the numbered paragraphs that the passage holds
    Field("order", Indexed.INTEGER),  # the position of the passage in the note
    Field("chunk", Indexed.INTEGER),  # which chunk of a passage that is split
    Field("page", None),  # for a PDF: the page where the passage starts
    Field("join", Indexed.KEYWORD),  # `explicit`, `heading` or `item`
    Field("refs_title", Indexed.KEYWORD),  # roots of the records that the heading names
    Field("refs_inline", Indexed.KEYWORD),  # roots of the records that the text cites
    Field("refs_container", Indexed.KEYWORD),  # containers that the heading names
    Field("ref_unresolved", None),  # cited URIs that the item does not have
    Field("text", None),  # the text of the passage, for display
)

_LABELS = {
    ExplanatoryNoteKind.EXPLANATORY_NOTE: "Explanatory Notes",
    ExplanatoryNoteKind.EXPLANATORY_MEMORANDUM: "Explanatory Memorandum",
    ExplanatoryNoteKind.POLICY_NOTE: "Policy Note",
    ExplanatoryNoteKind.EXECUTIVE_NOTE: "Executive Note",
}

# How firmly a passage is joined, strongest last.
_STRENGTH = {JoinKind.ITEM: 0, JoinKind.HEADING: 1, JoinKind.EXPLICIT: 2}


@dataclass(frozen=True)
class ExplanatoryNoteFiles:
    """A parsed explanatory note and where its stored files are."""

    explanatory_note: ExplanatoryNote
    model: str  # the hash of the stored parsed note
    raw: tuple[str, ...]  # the hashes of the raw files it was made from


@dataclass(frozen=True)
class ItemExplanatoryNotes:
    """What is indexed for an item: its parsed model, and the explanatory notes joined to it."""

    legislation: Legislation
    explanatory_notes: tuple[ExplanatoryNoteFiles, ...]

    @property
    def token(self) -> str:
        """The digest that names this version: the files of the notes and the item's fingerprint."""
        return digest(
            [[n.model, *n.raw] for n in self.explanatory_notes]
            + [fingerprint(self.legislation).digest]
        )


def build_explanatory_note_records(
    source: ItemExplanatoryNotes, tokeniser: Tokeniser, max_tokens: int, model: str | None = None
) -> Built:
    """Makes the records of an item's explanatory notes.

    Args:
        source: The item and its explanatory notes.
        tokeniser: Counts the tokens of a text, as the embedding model does.
        max_tokens: The most tokens a record may have. A passage over it is split.
        model: Not used: each note record carries the hash of its own stored note.

    Returns:
        The document fields of the item, and the records: for each note in order of its address,
        its note record and then its passage records in document order.
    """
    legislation = source.legislation
    rooting = Rooting.of(legislation)
    records: list[Record] = []
    for files in sorted(source.explanatory_notes, key=lambda f: f.explanatory_note.id):
        builder = _Builder(legislation, files, rooting, tokeniser, max_tokens)
        records.append(builder.note_record())
        records.extend(builder.passage_records())
    return Built(document_fields(legislation), records)


class _Builder:
    """Makes the records of one explanatory note."""

    def __init__(
        self,
        legislation: Legislation,
        files: ExplanatoryNoteFiles,
        rooting: Rooting,
        tokeniser: Tokeniser,
        max_tokens: int,
    ) -> None:
        self.explanatory_note = files.explanatory_note
        self.files = files
        self.rooting = rooting
        self.tokeniser = tokeniser
        self.max_tokens = max_tokens
        self.item = legislation.id.path
        self.title = title_without_status(legislation.title)
        self.label = _LABELS[self.explanatory_note.kind]

    def note_record(self) -> Record:
        """Makes the note record: the title of the item and of the note."""
        explanatory_note = self.explanatory_note
        name = explanatory_note.title or self.label
        text = "\n".join(dict.fromkeys([self.title, name]))
        payload: dict[str, Any] = {
            "kind": NOTE,
            "note": explanatory_note.id,
            "note_kind": explanatory_note.kind.value,
            "form": explanatory_note.source.form.value,
            "has_text": explanatory_note.has_text,
            "heading": name,
            "model": self.files.model,
            "raw": list(self.files.raw),
            "urls": explanatory_note.source.urls,
        }
        if explanatory_note.date:
            payload["note_date"] = explanatory_note.date.isoformat()
        if explanatory_note.source.ocr_layer is not None:
            payload["note_ocr_layer"] = explanatory_note.source.ocr_layer
        return Record(
            id=point_id(self.item, f"{NOTE}:{explanatory_note.id}", 0),
            kind=NOTE,
            text=text,
            text_hash=text_digest(text),
            payload=payload,
        )

    def passage_records(self) -> list[Record]:
        """Makes the passage records of the note, in document order."""
        records: list[Record] = []
        for order, passage in enumerate(passages(self.explanatory_note)):
            records.extend(self._passage(passage, order))
        return records

    def _passage(self, passage: Passage, order: int) -> list[Record]:
        node = passage.provision
        head = node_heading(node)
        crumbs = passage.path[:-1] if head else passage.path
        breadcrumb = " > ".join([self.title, self.label, *crumbs])
        budget = chunking.budget(self.tokeniser, self.max_tokens, breadcrumb, head)
        shared = self._shared(passage, order, head, crumbs)
        records = []
        for number, lines in enumerate(chunking.chunks(node.content, budget, self.tokeniser)):
            body = "\n".join(lines)
            if not body.strip():
                continue
            full = "\n".join(part for part in (breadcrumb, head, body) if part)
            records.append(
                Record(
                    id=point_id(
                        self.item, f"{PASSAGE}:{self.explanatory_note.id}:{passage.key}", number
                    ),
                    kind=PASSAGE,
                    text=full,
                    text_hash=text_digest(full),
                    payload={**shared, "chunk": number, "text": body},
                )
            )
        return records

    def _shared(self, passage: Passage, order: int, head: str, crumbs: list[str]) -> dict[str, Any]:
        """Returns the payload fields that every chunk of a passage has."""
        explanatory_note, node = self.explanatory_note, passage.provision
        fields: dict[str, Any] = {
            "kind": PASSAGE,
            "note": explanatory_note.id,
            "note_kind": explanatory_note.kind.value,
            "form": explanatory_note.source.form.value,
            "key": passage.key,
            "order": order,
            "breadcrumb": crumbs,
        }
        if head:
            fields["heading"] = head
        if numbers := [p.number for p in passage.paragraphs if p.number]:
            fields["paragraphs"] = numbers
        if node.page is not None:
            fields["page"] = node.page
        fields.update(_joins(refs_of(explanatory_note, passage), self.rooting))
        return fields


def _joins(refs: list[ProvisionRef], rooting: Rooting) -> dict[str, Any]:
    """Returns the join fields of a passage from its links and the roots of the item's records."""
    title: dict[str, None] = {}  # used as ordered sets
    inline: dict[str, None] = {}
    container: dict[str, None] = {}
    unresolved: dict[str, None] = {}
    strongest = JoinKind.ITEM
    for ref in refs:
        if ref.via is JoinKind.ITEM:
            continue
        first = rooting.locate(ref.resolved or ref.uri)
        last = rooting.locate(ref.resolved_end or ref.end) if ref.end else []
        if not first:
            unresolved[ref.uri] = None
        if ref.end and not last:
            unresolved[ref.end] = None
        targets = _span(first, last, rooting)
        if not targets:
            continue
        if _STRENGTH[ref.via] > _STRENGTH[strongest]:
            strongest = ref.via
        for target in targets:
            if target.container and ref.role is RefRole.TITLE:
                container[target.uri] = None
            else:
                (title if ref.role is RefRole.TITLE else inline)[target.uri] = None
    fields: dict[str, Any] = {"join": strongest.value}
    for name, values in (
        ("refs_title", title),
        ("refs_inline", inline),
        ("refs_container", container),
        ("ref_unresolved", unresolved),
    ):
        if values:
            fields[name] = list(values)
    return fields


def _span(first: list[Target], last: list[Target], rooting: Rooting) -> list[Target]:
    """Returns the targets of a link: those of its start, and of its end if it has one.

    A range whose ends are both the roots of records covers every root between them.
    """
    start = next((t for t in first if not t.container), None)
    stop = next((t for t in last if not t.container), None)
    if start and stop:
        return [Target(uri) for uri in rooting.between(start.uri, stop.uri)] + [
            t for t in (*first, *last) if t.container
        ]
    return [*first, *last]
