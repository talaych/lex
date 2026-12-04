"""The parse stage: raw files to a model, a fingerprint and a change.

A parse reads an item's raw files from the store, converts them to a `Legislation`, fingerprints
it (`model.fingerprint`), and compares the fingerprint with the one stored from the last parse. It
also writes the parsed model, as gzipped JSON, to the raw store. The index stage and the API read
that, so nothing is parsed again after this stage. The stage does not touch the network, so a
parser change is applied to every item by parsing again. The model file of an earlier parse is
deleted once the state refers to the new one.

How the body is produced:

* An item with CLML text is converted by `model.clml.Parser`.
* An item with metadata only has its PDF converted by one of the fallbacks in `model.pdf`.
  `has_text_layer` chooses between the text-layer fallback and OCR. The pages that extraction
  produced are cached in the raw store under a key made from the PDF's hash and the extractor, so
  the PDF is not extracted again unless it or the extractor changes. OCR is slow, so items that
  need it are parsed separately from the rest.

The kind of change is decided from the two fingerprints and the two source kinds: `NEW` if there
is no earlier parse, `UPGRADED` if the source went from a PDF to CLML, `CHANGED` if the delta is
not empty, otherwise `UNCHANGED`.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from model.fingerprint import Fingerprint
from model.legislation import Legislation
from scraper.report import ItemChange
from scraper.store.raw import RawStore
from scraper.store.state import ItemRecord

# Identifies the conversion. An item parsed with another value is pending a parse. It is raised
# whenever a change to the model, the parser or the fingerprint scheme can alter the output.
PARSE_VERSION = "1"

# Identifiers of the extractors, which are part of the key of a cached extraction. Each is raised
# when the extractor's output can change.
EXTRACTOR_TEXT_LAYER = "text-layer/1"
EXTRACTOR_OCR = "ocr/1"


class ParseResult(BaseModel):
    """The result of parsing one item."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    record: ItemRecord  # with the parse fields set, including `model_hash`
    # The parsed model, which a chained run passes on to the index stage. None if the parse
    # failed.
    legislation: Legislation | None
    fingerprint: Fingerprint | None
    change: ItemChange


def parse_item(store: RawStore, record: ItemRecord) -> ParseResult:
    """Converts an item's raw files into a `Legislation`, and stores the model.

    Args:
        store: The raw store, which also receives the parsed model.
        record: The item's record, whose `xml_hash` (and `pdf_hash`) name the files.

    Returns:
        The result. The change compares the new fingerprint with `record.fingerprint`. A failure
        to convert is a result with kind `FAILED`, not an exception, and conversion problems that
        are only drift are not failures.
    """
    raise NotImplementedError


def extraction_key(pdf_hash: str, extractor: str) -> str:
    """Returns the key under which the extraction of a PDF is cached.

    Args:
        pdf_hash: The hash of the PDF.
        extractor: One of the extractor identifiers.

    Returns:
        The key. Two extractions have the same key only if the same extractor read the same PDF.
    """
    raise NotImplementedError
