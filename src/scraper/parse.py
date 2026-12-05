"""The parse stage: raw files to a model, a fingerprint and a change.

A parse reads an item's CLML from the raw store (the record's `xml_hash`), converts it to a
`Legislation` with `model.legislation.clml.Parser`, fingerprints it (`model.fingerprint`), and
compares the fingerprint with the one stored from the last parse. It also writes the parsed
model, as gzipped JSON, to the raw store. The index stage and the API read that, so nothing is
parsed again after this stage. The stage does not touch the network, so a parser change is applied to every item by
parsing again. `parse_item` never deletes: the model file of an earlier parse is named in
`ParseResult.superseded`, for the caller to delete once the state refers to the new one.

An item with no CLML text has a PDF as its source, and its body is built from that, on the item's
CLML metadata (`model.legislation.pdf`). The body is read from the transcript that the transcribe
stage stored if there is one, and otherwise from the PDF's text layer, so the parse still needs no
network. An item whose PDF the site lists but does not serve has the metadata with an empty body and
`has_text` false; its parsed source is `PDF_TEXT`.

The kind of change is decided from the earlier fingerprint and the earlier and new parsed
sources: `NEW` if there is no earlier fingerprint, `UPGRADED` if the earlier source was a PDF and
the new one is CLML, `CHANGED` if the delta is not empty, otherwise `UNCHANGED`.
"""

from __future__ import annotations

import gzip

from pydantic import BaseModel, ConfigDict

from model.fingerprint import Fingerprint, diff, fingerprint
from model.legislation import Legislation, Source, SourceKind
from model.legislation.clml import Parser
from model.legislation.pdf.build import legislation_from_text_pdf, legislation_from_transcript
from model.legislation.pdf.select import choose_pdf
from scraper.http import SITE
from scraper.report import ChangeKind, ItemChange
from scraper.source import clml_source, load_transcript, read_metadata
from scraper.store.state import ItemRecord
from utils.blobs import RawStore

# Identifies the conversion. An item parsed with another value is pending a parse. It is raised
# whenever a change to the model or the parser can alter the output. A change to the fingerprint
# scheme needs no change here: `Fingerprint.version` makes `diff` treat an older fingerprint as
# entirely changed.
PARSE_VERSION = "4"

# The same for the explanatory notes of an item (`scraper.parse_explanatory_notes`): an item whose
# notes were parsed with another value is pending an explanatory notes parse. It is raised whenever
# a change to the explanatory notes model or to one of its converters can alter the output.
EXPLANATORY_NOTES_PARSE_VERSION = "1"

_PDF_KINDS = (SourceKind.PDF_TEXT, SourceKind.PDF_VISION)


class ParseResult(BaseModel):
    """The result of parsing one item."""

    model_config = ConfigDict(frozen=True)

    # The record with the parse fields set, including `model_hash` and `fingerprint`.
    record: ItemRecord
    change: ItemChange
    # The hash of the model file that this parse replaces, if there was one and it differs. The
    # caller deletes it after the state has been updated.
    superseded: str | None = None


def parse_item(store: RawStore, record: ItemRecord) -> ParseResult:
    """Converts an item's raw files into a `Legislation`, and stores the model.

    Args:
        store: The raw store, which also receives the parsed model.
        record: The item's record, whose `xml_hash` names the CLML and whose `source_hash` is what
            the parse is of. Its parse fields describe the earlier parse.

    Returns:
        The result. The change compares the new fingerprint with `record.fingerprint`. Conversion
        problems that are only drift are not failures. Nothing is deleted from the store.

    Raises:
        ValueError: If the record has no fetched files, or the CLML cannot be converted.
        KeyError: If the CLML is not in the store.
    """
    if record.xml_hash is None or record.source_hash is None:
        raise ValueError("the item has no fetched files")
    if record.pdf_hash is None:
        legislation = Parser(clml_source(record)).parse(store.get(record.xml_hash))
    else:
        legislation = _from_pdf(store, record, record.pdf_hash)
    new = fingerprint(legislation)
    model_hash = store.put(gzip.compress(legislation.model_dump_json().encode(), 6, mtime=0))
    parsed_source = legislation.source.kind if legislation.has_text else SourceKind.PDF_TEXT
    updated = record.model_copy(
        update={
            "parsed_hash": record.source_hash,
            "parsed_with": PARSE_VERSION,
            "parsed_source": parsed_source,
            "model_hash": model_hash,
            "fingerprint": new,
        }
    )
    return ParseResult(
        record=updated,
        change=_classify(record, new, parsed_source),
        superseded=record.model_hash if record.model_hash != model_hash else None,
    )


def _from_pdf(store: RawStore, record: ItemRecord, pdf_hash: str) -> Legislation:
    """Builds a document from an item's metadata and its PDF, or the PDF's transcript."""
    metadata = read_metadata(store, record)
    document = choose_pdf(metadata)
    source = Source(
        kind=SourceKind.PDF_TEXT,
        url=document.uri if document else f"{SITE}/{record.id.path}/data.pdf",
        retrieved_at=record.fetched_at,
        content_hash=pdf_hash,
    )
    if record.transcript_hash is not None:
        transcript = load_transcript(store, record.transcript_hash)
        source = source.model_copy(update={"transcriber": transcript.transcriber})
        return legislation_from_transcript(transcript.pages, metadata, source=source)
    return legislation_from_text_pdf(store.get(pdf_hash), metadata, source=source)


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


def _classify(record: ItemRecord, new: Fingerprint, source_after: SourceKind) -> ItemChange:
    """Decides the kind of change from the earlier parse's fingerprint and source.

    A new or upgraded item has no earlier text to compare with, so its delta is against nothing.
    """
    source_before = record.parsed_source
    if record.fingerprint is None:
        kind = ChangeKind.NEW
    elif source_before in _PDF_KINDS and source_after is SourceKind.CLML:
        kind = ChangeKind.UPGRADED
    else:
        delta = diff(record.fingerprint, new)
        return ItemChange(
            id=record.id,
            kind=ChangeKind.UNCHANGED if delta.is_empty else ChangeKind.CHANGED,
            delta=None if delta.is_empty else delta,
            source_before=source_before,
            source_after=source_after,
        )
    return ItemChange(
        id=record.id,
        kind=kind,
        delta=diff(None, new),
        source_before=source_before,
        source_after=source_after,
    )
