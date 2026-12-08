"""The records of the state database.

They are the rows of `item`, `note`, `indexed` and `notes_indexed` as the scraper reads and writes
them, and what builds them from a row.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from pydantic import BaseModel, ConfigDict

from model.explanatory_notes.explanatory_note import ExplanatoryNoteForm, ExplanatoryNoteKind
from model.fingerprint import Fingerprint
from model.identity import LegislationId
from model.legislation import SourceKind


class ItemRecord(BaseModel):
    """The state of one item."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    listing_year: int | None  # the year of the listing feed the item was found under
    discovered_at: dt.datetime

    # What discovery last saw in the listing. `dc_modified`, `version_label` and `version_hint`
    # are kept so that a later full crawl can measure whether the listing shortcut
    # (`Mode.LISTING`) would have caught each change.
    listing_updated: dt.datetime | None = None
    version_hint: str | None = None

    # Fetch.
    stale: bool = True  # a fetch is pending: new, named by discovery, or its last fetch failed
    fetched_at: dt.datetime | None = None
    xml_hash: str | None = None  # the CLML, or the metadata-only document of a PDF-only item
    pdf_hash: str | None = None
    # What a parse reads: the `xml_hash`, followed by `+` and the `pdf_hash` for an item whose
    # source is a PDF, and by `+` and the `transcript_hash` if there is one.
    source_hash: str | None = None
    # The date and size that the metadata gave for the PDF, which say whether it changed.
    pdf_marker: str | None = None
    # A vision model's transcript of the PDF, as gzipped JSON in the raw store. It is kept for as
    # long as the PDF is, and is part of what a parse reads.
    transcript_hash: str | None = None
    dc_modified: dt.date | None = None  # the document's `dc:modified`
    version_label: str | None = None

    # Transcription: the `pdf_hash` that the stage has decided how to read, and the
    # `TranscriptionPolicy` that it decided under. A PDF is read from its text layer unless it has
    # a transcript.
    transcribed_hash: str | None = None
    transcribed_with: str | None = None
    transcribed_by: str | None = None  # the `VisionTranscriber.identity` that made the transcript

    # Parse.
    parsed_hash: str | None = None  # the `source_hash` that was parsed
    parsed_with: str | None = None  # `PARSE_VERSION` at the time
    # The kind of source the last parse used: CLML if the item has CLML text, otherwise
    # PDF_TEXT (the item's source is its PDF, read from the text layer) or PDF_VISION (read from
    # a vision-model transcription of its pages).
    parsed_source: SourceKind | None = None
    model_hash: str | None = None  # the parsed model, as gzipped JSON, in the raw store
    fingerprint: Fingerprint | None = None

    failures: int = 0
    last_error: str | None = None

    # Notes. `notes_marker` is a digest of the notes that the metadata lists, or empty if it lists
    # none, and None if not yet worked out (the fetch stage sets it from the metadata it has
    # just parsed, and the notes fetch sets it if it is None). The notes are pending a fetch if it
    # differs from `notes_fetched_marker`, the marker at the last notes fetch, or if `notes_stale`
    # is set: the publication log reported an event for them, or a sweep asked for a fresh look.
    notes_marker: str | None = None
    notes_fetched_marker: str | None = None
    notes_stale: bool = False
    notes_fetched_at: dt.datetime | None = None
    notes_hash: str | None = None  # of the content of every note document; None if there are none
    # What the last notes parse was of: `explanatory_notes_parse_key` of the notes, the parsed model
    # and the notes parse version. It is set for an item that has no fetched notes too, as the
    # notes that the item prints are read from its parsed model.
    notes_parsed_key: str | None = None
    notes_failures: int = 0  # kept apart from `failures`, which demotes the legislation stages
    notes_error: str | None = None


class ExplanatoryNoteRecord(BaseModel):
    """One note document of an item, as fetched and stored."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId  # the item
    uri: str  # the address that the metadata gives the document, which with `id` is its key
    # `EN_XML` or `EN_HTML` as fetched, and for a PDF `PDF_RAW` until a parse reads its text layer.
    form: ExplanatoryNoteForm
    kind: ExplanatoryNoteKind
    title: str | None = None  # of a PDF, as the metadata gives it
    date: dt.date | None = None  # of a PDF, as the metadata gives it
    fallback: bool = False  # a PDF of an Act's notes, used because it has no XML or HTML note
    marker: str | None = None  # the metadata's marker of the document: address, date and size
    hash: str  # of what was fetched; a different hash means the note changed
    urls: list[str]  # the address of each raw file, in order
    raw_hashes: list[str]  # the raw files in the store, in the same order
    has_text: bool = False  # false for a PDF that has no usable text layer
    model_hash: str | None = None  # the parsed `ExplanatoryNote`, as gzipped JSON, in the raw store
    fetched_at: dt.datetime


class IndexedRecord(BaseModel):
    """What one index target holds of one item."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    target: str  # the collection
    fingerprint: Fingerprint  # of the item as it was indexed
    model_hash: str | None = None  # of the parsed model that the document record points to
    spec: str  # the embedding spec id, or empty if embedding was off
    indexed_at: dt.datetime


class ExplanatoryNotesIndexedRecord(BaseModel):
    """What one notes index target holds of the notes of one item."""

    model_config = ConfigDict(frozen=True)

    id: LegislationId
    target: str  # the collection
    digest: str  # the item's `notes_parsed_key` that the target was written for
    spec: str  # the embedding spec id, or empty if embedding was off
    indexed_at: dt.datetime


# The fields of `ItemRecord` that are columns of `item` of the same name, which `_record` copies
# as they are. `id` is rebuilt from the type, year and number columns, and `fingerprint` is
# stored compressed.
_COPIED_FIELDS = tuple(
    name for name in ItemRecord.model_fields if name not in ("id", "fingerprint")
)


# The fields of `ExplanatoryNoteRecord` that are columns of `note` of the same name.
EXPLANATORY_NOTE_FIELDS = tuple(name for name in ExplanatoryNoteRecord.model_fields if name != "id")


def explanatory_notes_parse_key(notes_hash: str | None, model_hash: str, parse_version: str) -> str:
    """Returns what a notes parse is of: the notes, the item's parsed model and the version.

    `State.claim_explanatory_notes_parse` forms the same string in SQL, so the two must agree.

    Args:
        notes_hash: `ItemRecord.notes_hash`, or None if the item has no fetched notes, which is
            the empty string in the key.
        model_hash: `ItemRecord.model_hash`, the item's parsed model that the links are resolved
            against, and that the notes it prints are read from.
        parse_version: `scraper.explanatory_notes.parse.EXPLANATORY_NOTES_PARSE_VERSION`.

    Returns:
        The three joined by `+`.
    """
    return f"{notes_hash or ''}+{model_hash}+{parse_version}"


def _record(row: dict[str, Any]) -> ItemRecord:
    """Builds an `ItemRecord` from a row of `item`.

    Args:
        row: The row.

    Returns:
        The record. Its id is rebuilt from the stored type, year and number.
    """
    fingerprint = row["fingerprint"]
    return ItemRecord(
        id=LegislationId(type=row["type"], year=row["year"], number=row["number"]),
        fingerprint=Fingerprint.loads(fingerprint) if fingerprint is not None else None,
        **{name: row[name] for name in _COPIED_FIELDS},
    )
