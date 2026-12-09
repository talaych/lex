"""What an item's stored files are: its CLML, its PDF, and the transcript of its PDF.

It also gives the markers that say whether what the metadata lists of an item's explanatory notes
has changed.

The parsed model that an item's last parse stored (`load_model`) is read by the stages that depend
on it: the index stages and the explanatory notes parse.

The transcribe and parse stages both read an item's metadata from its stored CLML, and the parse
stage reads the transcript that the transcribe stage stored. A transcript is a vision model's
reading of every page of the item's PDF, as gzipped JSON in the raw store, with the identity of
the model, effort and prompt that made it (`Source.transcriber`).
"""

from __future__ import annotations

import gzip

from pydantic import BaseModel, ConfigDict

from model.explanatory_notes.select import choose_explanatory_notes
from model.legislation import (
    AssociatedDocument,
    Legislation,
    LegislationMetadata,
    Source,
    SourceKind,
)
from model.legislation.clml import Parser
from scraper.http import SITE
from scraper.store.state import ItemRecord
from utils.blobs import RawStore
from utils.hashing import content_hash


class Transcript(BaseModel):
    """A vision model's transcript of a PDF."""

    model_config = ConfigDict(frozen=True)

    transcriber: str  # the model, effort and prompt, and any other source of pages (`describe`)
    pages: list[str]  # the transcript of each page, in the form `TRANSCRIPTION_PROMPT` asks for


def clml_source(record: ItemRecord) -> Source:
    """Returns the source of an item's stored CLML."""
    return Source(
        kind=SourceKind.CLML,
        url=f"{SITE}/{record.id.path}/data.xml",
        retrieved_at=record.fetched_at,
        content_hash=record.xml_hash,
    )


def read_metadata(store: RawStore, record: ItemRecord) -> LegislationMetadata:
    """Reads an item's metadata from its stored CLML, which has it even when it has no text.

    Raises:
        ValueError: If the record has no CLML, or the CLML cannot be converted.
        KeyError: If the CLML is not in the store.
    """
    if record.xml_hash is None:
        raise ValueError("the item has no fetched files")
    return Parser(clml_source(record)).parse_metadata(store.get(record.xml_hash))


def load_model(store: RawStore, record: ItemRecord) -> Legislation:
    """Reads the parsed model that an item's last parse stored.

    Args:
        store: The raw store.
        record: The item's record, whose `model_hash` names the model.

    Returns:
        The model.

    Raises:
        ValueError: If the item has not been parsed.
        KeyError: If the model is not in the store.
    """
    if record.model_hash is None:
        raise ValueError("the item has no parsed model")
    return Legislation.model_validate_json(gzip.decompress(store.get(record.model_hash)))


def store_transcript(store: RawStore, transcript: Transcript) -> str:
    """Stores a transcript and returns its hash."""
    return store.put(gzip.compress(transcript.model_dump_json().encode(), 6, mtime=0))


def load_transcript(store: RawStore, transcript_hash: str) -> Transcript:
    """Reads a stored transcript.

    Raises:
        KeyError: If the transcript is not in the store.
    """
    return Transcript.model_validate_json(gzip.decompress(store.get(transcript_hash)))


def document_marker(document: AssociatedDocument) -> str:
    """Returns the marker of an associated document, made of its address, date and size.

    The three are as the metadata gives them. The form is `<address>|<date>|<size>`, with an
    empty field for a value the metadata omits.
    """
    date = "" if document.date is None else document.date.isoformat()
    size = "" if document.size is None else str(document.size)
    return f"{document.uri}|{date}|{size}"


def explanatory_notes_marker(metadata: LegislationMetadata) -> str:
    """Returns the marker of the explanatory notes that an item's metadata lists.

    It is a digest of the markers of the documents that
    `model.explanatory_notes.select.choose_explanatory_notes` chooses, in their order, so it
    changes when a note is added, withdrawn or replaced by a file with another date or size. It is
    empty if the item has no notes. It cannot show a change to a note in place, because an XML or
    HTML note has no date or size in the metadata. The publication log and the content hash find
    those changes.

    Args:
        metadata: The metadata of the item.

    Returns:
        The digest, or an empty string.
    """
    documents = choose_explanatory_notes(metadata)
    if not documents:
        return ""
    return content_hash("\n".join(document_marker(d) for d in documents).encode())
