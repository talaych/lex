"""Assembly of a `Legislation` from the metadata of an item and one of its PDFs.

There is one function for each way of reading the PDF, chosen with
`model.legislation.pdf.route`. Each takes the item's metadata from CLML and replaces the missing
body with one inferred from the PDF.
"""

from __future__ import annotations

from model.legislation import Legislation, LegislationMetadata, Source, SourceKind
from model.pdf.extract import Page, read_pages
from model.legislation.pdf.layout import Chunk, chunks_from_pages
from model.legislation.pdf.structure import build_provisions
from model.legislation.pdf.transcript import chunks_from_transcript


def legislation_from_text_pdf(
    pdf: bytes | list[Page], metadata: LegislationMetadata, *, source: Source
) -> Legislation:
    """Builds a `Legislation` from the text layer of a PDF.

    Args:
        pdf: The bytes of the PDF, or its pages if they have been read already.
        metadata: The metadata of the item, from its CLML.
        source: Where the PDF came from. Its kind is set to `SourceKind.PDF_TEXT`, and
            `ocr_layer` to whether the pages are scans.

    Returns:
        The legislation, with the metadata given and the body inferred from the layout.

    Raises:
        ValueError: If the bytes are not a PDF that can be read.
    """
    pages = read_pages(pdf) if isinstance(pdf, bytes) else pdf
    ocr_layer = any(page.scanned for page in pages)
    source = source.model_copy(update={"kind": SourceKind.PDF_TEXT, "ocr_layer": ocr_layer})
    return _assemble(chunks_from_pages(pages), metadata, source)


def legislation_from_transcript(
    pages: list[str], metadata: LegislationMetadata, *, source: Source
) -> Legislation:
    """Builds a `Legislation` from a vision model's transcript of a PDF.

    Args:
        pages: The transcript of each page, in the form `TRANSCRIPTION_PROMPT` describes.
        metadata: The metadata of the item, from its CLML.
        source: Where the PDF came from. Its kind is set to `SourceKind.PDF_VISION`. Set its
            `transcriber` to the model used.

    Returns:
        The legislation, with the metadata given and the body inferred from the transcript.
    """
    source = source.model_copy(update={"kind": SourceKind.PDF_VISION})
    return _assemble(chunks_from_transcript(pages), metadata, source, unnumbered=True)


def _assemble(
    chunks: list[Chunk], metadata: LegislationMetadata, source: Source, *, unnumbered: bool = False
) -> Legislation:
    """Attaches the provisions inferred from the chunks to the metadata."""
    structure = build_provisions(
        chunks,
        metadata.classification.category,
        metadata.number,
        unnumbered=unnumbered,
        work=metadata.id,
        title=metadata.title,
    )
    return Legislation(
        **{
            **dict(metadata),
            "source": source,
            "has_text": True,
            "body": structure.provisions,
            "footnotes": structure.footnotes,
        }
    )
