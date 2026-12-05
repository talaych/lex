"""The notes parse stage: an item's raw note files to `Note` models.

A parse reads the raw files that the notes fetch stored for each note document of an item, converts
them with the converter of the document's form (`model.notes.xml`, `html` or `pdf`), and stores
each `Note` as gzipped JSON in the raw store, as the parse stage does for the item. It does not
touch the network. The links of a note to provisions are resolved against the item's own parsed
model, which the stage loads, so the notes of an item are parsed after the item and again
whenever the item's model changes. What a parse is of is its key (`State.notes_parse_key`): the
hash of the notes, the hash of the item's model and `NOTES_PARSE_VERSION`. A change to any is a
pending parse, and nothing else is.

A PDF that has no usable text layer is a `Note` with no text (`NoteForm.PDF_RAW`), which records
that the file exists; the stored document is updated to say so. `parse_notes_item` never deletes:
the models of an earlier parse are named in `NotesParseResult.superseded`, for the caller to
delete once the state refers to the new ones.
"""

from __future__ import annotations

import gzip

from pydantic import BaseModel, ConfigDict, Field

from model.notes import html, xml
from model.notes.note import Note, NoteForm
from model.notes.pdf import parse_pdf
from scraper.parse import NOTES_PARSE_VERSION, load_model
from scraper.store.state import ItemRecord, NoteRecord, notes_parse_key
from utils.blobs import RawStore


class NotesParseResult(BaseModel):
    """The result of parsing one item's notes."""

    model_config = ConfigDict(frozen=True)

    record: ItemRecord  # with `notes_parsed_key` set
    notes: list[NoteRecord]  # with `form`, `kind`, `has_text` and `model_hash` set
    # The hashes of the models that this parse replaces. The caller deletes them after the state
    # has been updated.
    superseded: list[str] = Field(default_factory=list)


def parse_notes_item(
    store: RawStore, record: ItemRecord, stored: list[NoteRecord]
) -> NotesParseResult:
    """Converts an item's raw note files into `Note` models, and stores the models.

    Args:
        store: The raw store, which holds the files and receives the models.
        record: The item's record, whose `model_hash` names the item's parsed model and whose
            `notes_hash` says what the notes are.
        stored: The item's note documents, as the notes fetch left them.

    Returns:
        The result. A document that is a PDF with no usable text is not a failure.

    Raises:
        ValueError: If the item has no notes or no parsed model, or a document cannot be
            converted (the converters' errors are `ValueError`s).
        KeyError: If a file is not in the store.
    """
    if record.notes_hash is None or record.model_hash is None:
        raise ValueError("the item has no fetched notes or no parsed model")
    legislation = load_model(store, record)
    known = {p.uri for p in legislation.walk(variants=False) if p.uri}
    notes: list[NoteRecord] = []
    for document in stored:
        note = _convert(store, record, document, known)
        model = gzip.compress(note.model_dump_json().encode(), 6, mtime=0)
        notes.append(
            document.model_copy(
                update={
                    "form": note.source.form,
                    "kind": note.kind,
                    "has_text": note.has_text,
                    "model_hash": store.put(model),
                }
            )
        )
    new = {n.model_hash for n in notes}
    superseded = sorted({d.model_hash for d in stored if d.model_hash and d.model_hash not in new})
    updated = record.model_copy(
        update={
            "notes_parsed_key": notes_parse_key(
                record.notes_hash, record.model_hash, NOTES_PARSE_VERSION
            )
        }
    )
    return NotesParseResult(record=updated, notes=notes, superseded=superseded)


def load_note(store: RawStore, model_hash: str) -> Note:
    """Reads a parsed note that a parse stored.

    Args:
        store: The raw store.
        model_hash: `NoteRecord.model_hash`.

    Returns:
        The note.

    Raises:
        KeyError: If the model is not in the store.
    """
    return Note.model_validate_json(gzip.decompress(store.get(model_hash)))


def _convert(store: RawStore, record: ItemRecord, document: NoteRecord, known: set[str]) -> Note:
    """Converts one note document with the converter of its form."""
    raw = [store.get(h) for h in document.raw_hashes]
    if not raw:
        raise ValueError(f"{document.uri}: no raw file")
    if document.form is NoteForm.EN_XML:
        return xml.parse_xml(
            raw[0],
            item=record.id,
            url=document.urls[0],
            known=known,
            retrieved_at=document.fetched_at,
        )
    if document.form is NoteForm.EN_HTML:
        return html.parse_html(
            raw,
            item=record.id,
            urls=document.urls,
            known=known,
            retrieved_at=document.fetched_at,
        )
    return parse_pdf(
        raw[0],
        item=record.id,
        url=document.urls[0],
        note_id=document.uri,
        kind=document.kind,
        title=document.title,
        date=document.date,
        known=known,
        join_headings=document.fallback,
        retrieved_at=document.fetched_at,
    )
