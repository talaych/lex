"""The transcribe stage: how the PDF of an item is read, and a transcript if a model reads it.

An item that has no CLML text has a PDF as its source. The PDF is read from its text layer or, if
the text layer cannot be trusted, by a vision model. This stage decides which for each item, with
`model.legislation.pdf.route.choose_route` under the configured `TranscriptionPolicy`, and for a
PDF that a model is to read it gets the transcript and stores it (`scraper.source`). The parse
stage then reads the transcript if there is one and the text layer otherwise, so it stays free of
the network: the only cost in the pipeline is here, and a transcript is paid for once however often
the parser changes.

A transcript is kept for as long as its PDF is. If the policy later chooses the text layer for a
PDF that has a transcript, the transcript stays, because `SourceKind.supersedes` does not let a
body from the text layer replace one from a model. A new PDF has no transcript: the fetch stage
drops it.

The decision is made again when the PDF or the policy changes (`State.claim_transcribe`), and not
when the model or the prompt does, because that would pay for the whole corpus again. Reading the
PDFs again with another model or prompt is the `redo` option: it transcribes every item that has a
transcript by another identity, whatever the policy now says, and the page cache, which is keyed
by identity, makes a repeat of the same identity free.
"""

from __future__ import annotations

import pypdfium2 as pdfium
from pydantic import BaseModel, ConfigDict

from model.legislation.pdf.route import Route, TranscriptionPolicy, choose_route
from model.pdf.extract import PROBE_PAGES, read_pages
from scraper.legislation.fetch import source_hash
from scraper.legislation.vision import PDFIUM_LOCK, TranscriptionError, VisionTranscriber
from scraper.source import Transcript, read_metadata, store_transcript
from scraper.store.state import ItemRecord
from utils.blobs import RawStore


class TranscribeResult(BaseModel):
    """The result of the transcribe stage on one item."""

    model_config = ConfigDict(frozen=True)

    # The record with `transcribed_hash`, `transcribed_with`, `transcript_hash` and `source_hash`
    # set.
    record: ItemRecord
    route: Route
    reason: str
    # The pages sent to the model, or that would be in a dry run. Zero if the PDF is read from its
    # text layer, or already has its transcript.
    pages: int = 0
    # The hash of the transcript that a redo replaces. The caller deletes the file once the state
    # refers to the new one.
    superseded: str | None = None


def transcribe_item(
    store: RawStore,
    record: ItemRecord,
    policy: TranscriptionPolicy,
    transcriber: VisionTranscriber | None,
    *,
    dry_run: bool = False,
    redo: bool = False,
) -> TranscribeResult:
    """Decides how an item's PDF is read, and has a vision model transcribe it if need be.

    Args:
        store: The raw store, which holds the PDF and receives the transcript.
        record: The item's record, whose `pdf_hash` names the PDF.
        policy: How readily a model is used.
        transcriber: The vision model. It can be None for a dry run, and for an item that is read
            from its text layer.
        dry_run: Whether to decide and count only: the model is not called and nothing is stored.
        redo: Whether to transcribe again, with the model given, though the item has a transcript.

    Returns:
        The result. In a dry run the record is as it was given.

    Raises:
        ValueError: If the record has no PDF, or its CLML cannot be converted.
        KeyError: If a file is not in the store.
        TranscriptionError: If the PDF needs a model and there is none, or the model could not
            transcribe it.
    """
    if record.pdf_hash is None:
        raise ValueError("the item has no PDF")
    pdf = store.get(record.pdf_hash)
    decision = choose_route(
        read_pages(pdf, max_pages=PROBE_PAGES), read_metadata(store, record), policy
    )
    transcript_hash = None if redo else record.transcript_hash
    transcribed_by = record.transcribed_by
    pages = 0
    if (decision.route is Route.VISION or redo) and transcript_hash is None:
        pages = _page_count(pdf)
        if not dry_run:
            if transcriber is None:
                raise TranscriptionError("the PDF needs a vision model, and none is set up")
            pages_text, fallback_pages = transcriber.transcribe(pdf)
            transcript = Transcript(
                transcriber=transcriber.describe(fallback_pages), pages=pages_text
            )
            transcript_hash = store_transcript(store, transcript)
            transcribed_by = transcriber.identity
    assert record.xml_hash is not None
    updated = record.model_copy(
        update={
            "transcript_hash": transcript_hash,
            "transcribed_hash": record.pdf_hash,
            "transcribed_with": policy.value,
            "transcribed_by": transcribed_by,
            "source_hash": source_hash(record.xml_hash, record.pdf_hash, transcript_hash),
        }
    )
    return TranscribeResult(
        record=record if dry_run else updated,
        route=decision.route,
        reason=decision.reason,
        pages=pages,
        superseded=record.transcript_hash
        if redo and not dry_run and record.transcript_hash != transcript_hash
        else None,
    )


def _page_count(pdf: bytes) -> int:
    """Returns the number of pages of a PDF."""
    with PDFIUM_LOCK:
        try:
            document = pdfium.PdfDocument(pdf)
        except pdfium.PdfiumError as error:
            raise TranscriptionError(f"cannot read the PDF: {error}") from error
        try:
            return len(document)
        finally:
            document.close()
