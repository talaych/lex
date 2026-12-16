"""The explanatory notes parse stage: an item's raw files to `ExplanatoryNote` models.

A parse reads the raw files that the explanatory notes fetch stored for each document of an item.
It converts them with the converter of the document's form (`model.explanatory_notes.xml`, `html`
or `pdf`). It stores each `ExplanatoryNote` as gzipped JSON in the raw store, as
`scraper.legislation.parse` does for the item. It does not use the network.

The links of an explanatory note to provisions are resolved against the item's own parsed model,
which the stage loads. So an item's notes are parsed after the item, and again whenever the item's
model changes. A parse has a key (`explanatory_notes_parse_key`): the hash of the explanatory
notes, the hash of the item's model and `EXPLANATORY_NOTES_PARSE_VERSION`. A parse is pending when
any of the three changes, and only then.

Every item with a parsed model is parsed, including one that has no fetched notes: the notes that
an item prints after its own text (`model.explanatory_notes.instrument`) are not parsed here, since
the index stage and the API derive them from the item's model. Such an item has no document to
convert, so its parse only records its key, and its model is not loaded.

A PDF that has no usable text layer is an `ExplanatoryNote` with no text
(`ExplanatoryNoteForm.PDF_RAW`), which records that the file exists. So is an XML note that is in
Welsh (`ExplanatoryNoteForm.NO_ENGLISH`). The stored document is updated to say so. `parse_explanatory_notes_item` never deletes. The models of an earlier parse are listed
in `ExplanatoryNotesParseResult.superseded`, and the caller retires them once the state refers to
the new ones.
"""

from __future__ import annotations

import gzip
import logging

from pydantic import BaseModel, ConfigDict, Field

from model.explanatory_notes import html, xml
from model.explanatory_notes.explanatory_note import (
    ExplanatoryNote,
    ExplanatoryNoteForm,
    ExplanatoryNoteSource,
)
from model.explanatory_notes.pdf import parse_pdf
from scraper.source import load_model
from scraper.store.state import ExplanatoryNoteRecord, ItemRecord, explanatory_notes_parse_key
from utils.blobs import RawStore

log = logging.getLogger(__name__)

# Identifies the conversion of an item's explanatory notes. An item whose notes were parsed with
# another value is pending an explanatory notes parse. It is raised whenever a change to the
# explanatory notes model, to one of its converters or to `instrument_notes` can alter the output.
EXPLANATORY_NOTES_PARSE_VERSION = "5"


class ExplanatoryNotesParseResult(BaseModel):
    """The result of parsing one item's explanatory notes."""

    model_config = ConfigDict(frozen=True)

    record: ItemRecord  # with `notes_parsed_key` set
    explanatory_notes: list[
        ExplanatoryNoteRecord
    ]  # with `form`, `kind`, `has_text` and `model_hash` set
    # The hashes of the models that this parse replaces. The caller retires them after the state
    # has been updated.
    superseded: list[str] = Field(default_factory=list)


def parse_explanatory_notes_item(
    store: RawStore, record: ItemRecord, stored: list[ExplanatoryNoteRecord]
) -> ExplanatoryNotesParseResult:
    """Converts an item's raw explanatory note files into models, and stores the models.

    Args:
        store: The raw store, which holds the files and receives the models.
        record: The item's record, whose `model_hash` names the item's parsed model and whose
            `notes_hash` says what the notes are, if it has any.
        stored: The item's note documents, as the notes fetch left them; none if it has none.

    Returns:
        The result. A document that is a PDF with no usable text is not a failure.

    Raises:
        ValueError: If the item has no parsed model, or a document cannot be converted (the
            converters' errors are `ValueError`s).
        KeyError: If a file is not in the store.
    """
    if record.model_hash is None:
        raise ValueError("the item has no parsed model")
    known: set[str] = set()
    if stored:
        legislation = load_model(store, record)
        known = {p.uri for p in legislation.walk(variants=False) if p.uri}
    explanatory_notes: list[ExplanatoryNoteRecord] = []
    for document in stored:
        explanatory_note = _convert(store, record, document, known)
        model = gzip.compress(explanatory_note.model_dump_json().encode(), 6, mtime=0)
        explanatory_notes.append(
            document.model_copy(
                update={
                    "form": explanatory_note.source.form,
                    "kind": explanatory_note.kind,
                    "has_text": explanatory_note.has_text,
                    "model_hash": store.put(model),
                }
            )
        )
    new = {n.model_hash for n in explanatory_notes}
    superseded = sorted({d.model_hash for d in stored if d.model_hash and d.model_hash not in new})
    updated = record.model_copy(
        update={
            "notes_parsed_key": explanatory_notes_parse_key(
                record.notes_hash, record.model_hash, EXPLANATORY_NOTES_PARSE_VERSION
            )
        }
    )
    return ExplanatoryNotesParseResult(
        record=updated, explanatory_notes=explanatory_notes, superseded=superseded
    )


def load_explanatory_note(store: RawStore, model_hash: str) -> ExplanatoryNote:
    """Reads a parsed explanatory note that a parse stored.

    Args:
        store: The raw store.
        model_hash: `ExplanatoryNoteRecord.model_hash`.

    Returns:
        The explanatory note.

    Raises:
        KeyError: If the model is not in the store.
    """
    return ExplanatoryNote.model_validate_json(gzip.decompress(store.get(model_hash)))


def _convert(
    store: RawStore, record: ItemRecord, document: ExplanatoryNoteRecord, known: set[str]
) -> ExplanatoryNote:
    """Converts one explanatory note document with the converter of its form."""
    raw = [store.get(h) for h in document.raw_hashes]
    if not raw:
        raise ValueError(f"{document.uri}: no raw file")
    if document.form is ExplanatoryNoteForm.EN_XML:
        try:
            return xml.parse_xml(
                raw[0],
                item=record.id,
                url=document.urls[0],
                known=known,
                retrieved_at=document.fetched_at,
            )
        except xml.WelshExplanatoryNoteError:
            log.info("%s: kept as a record only: the note is in Welsh", document.uri)
            return _no_english(record, document)
    if document.form is ExplanatoryNoteForm.EN_HTML:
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
        explanatory_note_id=document.uri,
        kind=document.kind,
        title=document.title,
        date=document.date,
        known=known,
        join_headings=document.fallback,
        retrieved_at=document.fetched_at,
    )


def _no_english(record: ItemRecord, document: ExplanatoryNoteRecord) -> ExplanatoryNote:
    """Returns the note of a document that has no English text: a record with no text."""
    return ExplanatoryNote(
        id=document.uri,
        item=record.id,
        kind=document.kind,
        title=document.title,
        date=document.date,
        source=ExplanatoryNoteSource(
            form=ExplanatoryNoteForm.NO_ENGLISH,
            urls=document.urls,
            retrieved_at=document.fetched_at,
            content_hash=document.hash,
        ),
        has_text=False,
    )
