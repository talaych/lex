"""What an item's stored files are: its CLML, its PDF, and the transcript of its PDF.

The transcribe and parse stages both read an item's metadata from its stored CLML, and the parse
stage reads the transcript that the transcribe stage stored. A transcript is a vision model's
reading of every page of the item's PDF, as gzipped JSON in the raw store, with the identity of
the model, effort and prompt that made it (`Source.transcriber`).
"""

from __future__ import annotations

import gzip

from pydantic import BaseModel, ConfigDict

from model.clml import Parser
from model.legislation import LegislationMetadata, Source, SourceKind
from scraper.http import SITE
from scraper.store.state import ItemRecord
from utils.blobs import RawStore


class Transcript(BaseModel):
    """A vision model's transcript of a PDF."""

    model_config = ConfigDict(frozen=True)

    transcriber: str  # the model, effort and prompt, as `VisionTranscriber.identity` gives them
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


def store_transcript(store: RawStore, transcript: Transcript) -> str:
    """Stores a transcript and returns its hash."""
    return store.put(gzip.compress(transcript.model_dump_json().encode(), 6, mtime=0))


def load_transcript(store: RawStore, transcript_hash: str) -> Transcript:
    """Reads a stored transcript.

    Raises:
        KeyError: If the transcript is not in the store.
    """
    return Transcript.model_validate_json(gzip.decompress(store.get(transcript_hash)))
