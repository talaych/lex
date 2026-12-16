"""Records from the explanatory notes of an item: note records and passage records.

The explanatory notes of an item (notes, memoranda, policy notes) are indexed together, beside
the item's parsed `Legislation`, which the links of their passages are resolved against. Every
record has the item's document fields and its path as `item`, so that the records of an item are
written and replaced together.

The notes of an item are the stored ones, and those that the item prints after its own text
(`model.explanatory_notes.instrument`), which are derived from the parsed `Legislation` and have
no stored note or file. An item that has no notes of either kind has no records.

* A note record (`kind` is `note`) has the title, kind and form of the note, and the hashes for
  fetching the stored note and its files. A PDF with no usable text layer has this record only.
* A passage record (`kind` is `passage`) is made for each passage of the note
  (`model.explanatory_notes.passages`), or for each chunk (`chunking`) of a long one. Its text is
  the breadcrumb (item title, kind of note, headings above), the passage's heading and its text.
  The records of a note that the item prints have no `model` and no `raw`, as there is neither a
  stored note nor a file of the note's own to fetch: the note is derived from the item.

The links from a passage to the item's provisions are payload keys, made from the note's
`ProvisionRef`s and the item's `Rooting`. They name the roots of provision records:
`refs_title` for the records that the heading names, `refs_inline` for those that the text cites
(and the containers it cites), and `refs_container` for the parts, chapters and schedules that the
heading names. `join` is the strongest link: `explicit`, `heading` or `item`, where `item` means
that no provision was found. `ref_unresolved` lists the cited URIs that the item does not have.

A range such as `Sections 70 to 74` is every record between its two ends. The keys come from the
parsed note and item, not from the text, so a change that moves a root changes the payload of its
passages and embeds nothing.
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
    ExplanatoryNoteForm,
    ExplanatoryNoteKind,
    JoinKind,
    ProvisionRef,
    RefRole,
)
from model.explanatory_notes.passages import Passage, passages, refs_of
from model.explanatory_notes.instrument import instrument_notes
from model.fingerprint import fingerprint
from model.legislation import Legislation
from model.render.text import heading as node_heading

# The kinds of record in the auxiliary collection: the `kind` payload field.
_NOTE = "note"
_PASSAGE = "passage"

# The record fields of the auxiliary collection, which `index.schema.AUXILIARY` uses.
EXPLANATORY_NOTE_RECORD_FIELDS: tuple[Field, ...] = (
    Field("kind", Indexed.KEYWORD),  # `note` or `passage`
    Field("note", Indexed.KEYWORD),  # the identity of the note: its address on the site
    Field("note_kind", Indexed.KEYWORD),  # `explanatory_note`, `explanatory_memorandum`, ...
    Field(
        "form", Indexed.KEYWORD
    ),  # `en_xml`, `en_html`, `pdf_text`, `pdf_raw`, `no_english`, `instrument`
    Field("has_text", Indexed.BOOL),  # note record: false for a file that has no usable text
    # Note record: the hash of the stored parsed note, and of the raw files it was made from. A
    # note of form `instrument` has neither.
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

# The name of each kind of note, used in the breadcrumb of its records.
_LABELS = {
    ExplanatoryNoteKind.EXPLANATORY_NOTE: "Explanatory Notes",
    ExplanatoryNoteKind.EXPLANATORY_MEMORANDUM: "Explanatory Memorandum",
    ExplanatoryNoteKind.POLICY_NOTE: "Policy Note",
    ExplanatoryNoteKind.EXECUTIVE_NOTE: "Executive Note",
    ExplanatoryNoteKind.EARLIER_ORDERS_NOTE: "Note as to Earlier Commencement Orders",
}


def _label(explanatory_note: ExplanatoryNote) -> str:
    """Returns the name of a note's kind for its breadcrumb: `Explanatory Note` if it is printed."""
    if (
        explanatory_note.source.form is ExplanatoryNoteForm.INSTRUMENT
        and explanatory_note.kind is ExplanatoryNoteKind.EXPLANATORY_NOTE
    ):
        return "Explanatory Note"
    return _LABELS[explanatory_note.kind]


# How firmly a link ties a passage to the item's provisions: a higher number is a stronger link.
_STRENGTH = {JoinKind.ITEM: 0, JoinKind.HEADING: 1, JoinKind.EXPLICIT: 2}


@dataclass(frozen=True)
class ExplanatoryNoteFiles:
    """A parsed explanatory note and where its stored files are."""

    explanatory_note: ExplanatoryNote
    model: str | None  # the hash of the stored parsed note; None for a note the item prints
    raw: tuple[str, ...]  # the hashes of the raw files it was made from; none for such a note


@dataclass(frozen=True)
class ItemExplanatoryNotes:
    """What is indexed for an item: its parsed model, and the explanatory notes linked to it."""

    legislation: Legislation
    explanatory_notes: tuple[ExplanatoryNoteFiles, ...]

    @property
    def token(self) -> str:
        """The digest that names this version: the notes' files and the item's fingerprint."""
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
        its note record and then its passage records in document order. The notes are the stored
        ones and those that the item prints (`instrument_notes`).
    """
    legislation = source.legislation
    rooting = Rooting.of(legislation)
    records: list[Record] = []
    printed = tuple(ExplanatoryNoteFiles(n, None, ()) for n in instrument_notes(legislation))
    for files in sorted((*source.explanatory_notes, *printed), key=lambda f: f.explanatory_note.id):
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
        self.label = _label(self.explanatory_note)

    def note_record(self) -> Record:
        """Makes the note record. Its text is the title of the item and the title of the note."""
        explanatory_note = self.explanatory_note
        name = explanatory_note.title or self.label
        text = "\n".join(dict.fromkeys([self.title, name]))
        payload: dict[str, Any] = {
            "kind": _NOTE,
            "note": explanatory_note.id,
            "note_kind": explanatory_note.kind.value,
            "form": explanatory_note.source.form.value,
            "has_text": explanatory_note.has_text,
            "heading": name,
            "urls": explanatory_note.source.urls,
        }
        if self.files.model is not None:
            payload["model"] = self.files.model
            payload["raw"] = list(self.files.raw)
        if explanatory_note.date:
            payload["note_date"] = explanatory_note.date.isoformat()
        if explanatory_note.source.ocr_layer is not None:
            payload["note_ocr_layer"] = explanatory_note.source.ocr_layer
        return Record(
            id=point_id(self.item, f"{_NOTE}:{explanatory_note.id}", 0),
            kind=_NOTE,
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
                        self.item, f"{_PASSAGE}:{self.explanatory_note.id}:{passage.key}", number
                    ),
                    kind=_PASSAGE,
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
            "kind": _PASSAGE,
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
    """Returns the link fields of a passage, from its links and the item's record roots."""
    title: dict[str, None] = {}  # dicts used as ordered sets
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
