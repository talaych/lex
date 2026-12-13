"""Records: what one Qdrant point holds, and how its identity and payload are made.

A `Record` is the text to embed for a point and the payload to store with it. The payload has
three kinds of field, each defined as a tuple of `Field`. The tuples below are those of the
provisions collection, and a `Schema` (`schema.py`) names the tuples of a collection:

* `DOCUMENT_FIELDS`, denormalised from the document onto every record of the item, so that a
  change to the document's metadata is one `set_payload` and never an embedding. Each says how
  it is read from the document.
* `RECORD_FIELDS`, which belong to the record: its position, its extent, its text. The builder
  (`build.py`) sets them.
* `BOOKKEEPING_FIELDS`, which the writer sets, for every collection.

`Built` is what a builder returns for one item: its records and the document fields that they
share.

A field's `index` says whether Qdrant indexes it for filtering. Each index costs memory, so a
field that is only read is not indexed.

The id of a point is a hash of the item, the key of the provision that the record is rooted at
(see `model.fingerprint`) and the chunk number, so that writing a record again replaces it.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from pydantic import Field as ModelField

from model.legislation import Legislation
from model.legislation.enabling import EnablingPower, Items, enabling_powers
from model.registry import Category, DocumentType, UnknownDocumentType, get_type

# The kinds of record: `document` and `provision` in the provisions collection, `note` and
# `passage` in the auxiliary one.
Kind = Literal["document", "provision", "note", "passage"]


class Indexed(StrEnum):
    """How Qdrant indexes a payload field."""

    KEYWORD = "keyword"  # exact match on a value, or on any value of a list
    TENANT = "tenant"  # a keyword that nearly every query filters on, stored together
    INTEGER = "integer"  # exact match and range
    DATETIME = "datetime"  # range
    BOOL = "bool"


@dataclass(frozen=True)
class Field:
    """A payload field: its name, how it is indexed, and for a document field, where it is from."""

    name: str
    index: Indexed | None = None  # None: stored and returned, not filtered on
    # Reads the value from the document, for a document field. A value of None, or of no
    # entries, leaves the field out of the payload.
    source: Callable[[Any], Any] | None = None


def _registered(document: Legislation) -> DocumentType | None:
    """Returns the registry entry for the document's type, or None if it is not registered."""
    try:
        return get_type(document.id.type)
    except UnknownDocumentType:
        return None


def _category(document: Legislation) -> str | None:
    """Returns the category the document states, or else its type's."""
    if document.classification.category:
        return document.classification.category.value
    registered = _registered(document)
    return registered.category.value if registered else None


def _legislature(document: Legislation) -> str | None:
    registered = _registered(document)
    return registered.legislature.value if registered else None


def _enacted(document: Legislation) -> str | None:
    """Returns when the item became law: its enactment date, or the date it was made."""
    dates = document.dates
    when = dates.enacted or (dates.made.date if dates.made else None)
    return when.isoformat() if when else None


def _date(value: dt.date | None) -> str | None:
    return value.isoformat() if value else None


DOCUMENT_FIELDS: tuple[Field, ...] = (
    # The item's path, such as `ukpga/2018/12`.
    Field("item", Indexed.TENANT, lambda d: d.id.path),
    # The type code: `ukpga`, `uksi`, ...
    Field("type", Indexed.KEYWORD, lambda d: d.id.type),
    # `primary`, `secondary` or `eu`, as stated, else the type's.
    Field("category", Indexed.KEYWORD, _category),
    # The body that made it, from the type.
    Field("legislature", Indexed.KEYWORD, _legislature),
    # Order, regulation, rule, ... for secondary legislation.
    Field("minor_type", Indexed.KEYWORD, lambda d: d.classification.minor_type),
    # Final, revised, draft or proposed.
    Field("doc_status", Indexed.KEYWORD, lambda d: d.classification.status),
    # A calendar year, also for a regnal Act, which takes the year of its metadata.
    Field("year", Indexed.INTEGER, lambda d: d.year if d.year is not None else d.id.calendar_year),
    # The chapter or registered number.
    Field("number", Indexed.KEYWORD, lambda d: d.number),
    # Numbers in other series, as `W:22` or `NI:3`.
    Field(
        "alt_numbers", Indexed.KEYWORD, lambda d: [f"{a.category}:{a.value}" for a in d.alt_numbers]
    ),
    Field("title", None, lambda d: d.title),  # stored for display; the document record holds it
    # The site's subject tags.
    Field("subjects", Indexed.KEYWORD, lambda d: d.subjects),
    # When it became law.
    Field("date", Indexed.DATETIME, _enacted),
    # When the site last changed the record.
    Field("modified", Indexed.DATETIME, lambda d: _date(d.modified)),
    # Whether UK legislation has amended an EU item.
    Field("uk_amended", Indexed.BOOL, lambda d: d.current_status and d.current_status.uk_amended),
    # Whether an EU item is in force, or which legislation repealed it.
    Field("eu_in_force", Indexed.KEYWORD, lambda d: d.current_status and d.current_status.in_force),
    # `clml`, `pdf_text` or `pdf_vision`: what the model was made from.
    Field("source_kind", Indexed.KEYWORD, lambda d: d.source.kind),
    # For `pdf_text`: whether the text layer is a recognition layer over page images.
    Field("ocr_layer", None, lambda d: d.source.ocr_layer),
)

# The document fields of the provisions collection that are not read from the document alone:
# `made_under_fields` makes them from the enacting text and the items that the index holds.
MADE_UNDER_FIELDS: tuple[Field, ...] = (
    # The paths of the Acts and instruments that an instrument says it is made under.
    Field("made_under", Indexed.KEYWORD),
    # The URIs of the top-level provisions that it names there, such as
    # `http://www.legislation.gov.uk/id/ukpga/2017/30/section/108`.
    Field("made_under_provisions", Indexed.KEYWORD),
)

RECORD_FIELDS: tuple[Field, ...] = (
    Field("kind", Indexed.KEYWORD),  # `document` or `provision`
    Field("key", None),  # the fingerprint key of the provision the record is rooted at
    Field("uri", Indexed.KEYWORD),  # the provision's `/id/` URI
    Field("ancestors", Indexed.KEYWORD),  # URIs of the parts, chapters and schedules above it
    Field("breadcrumb", None),  # the headings above it
    # Where the provision is: `body`, `preamble`, `schedule`, `appendix` or `other`.
    Field("part", Indexed.KEYWORD),
    Field("unit", Indexed.KEYWORD),  # the kind of the provision the record is rooted at
    Field("tag", None),  # its CLML element name
    Field("level", Indexed.INTEGER),  # 1 to 7 for a numbered provision
    Field("number_label", Indexed.KEYWORD),  # its number as written, such as `3A`
    Field("page", None),  # for a body read from a PDF: the page where the provision starts
    Field("heading", None),  # its title, or the title of the document for a document record
    Field("order", Indexed.INTEGER),  # its position in the document
    Field("chunk", Indexed.INTEGER),  # which chunk of a record that is split
    Field("extent", Indexed.KEYWORD),  # regions it extends to: `E`, `W`, `S`, `N.I.`
    Field("status", Indexed.KEYWORD),  # `Prospective`, `Repealed`, `Dead` or `Discarded`
    Field("start", Indexed.DATETIME),  # its own start date, as written and not inherited
    Field("end", Indexed.DATETIME),  # its own end date, as written and not inherited
    Field("confers_power", Indexed.BOOL),  # it or anything below it confers a power
    Field("blanket_amendment", Indexed.BOOL),  # it or anything below it makes a blanket amendment
    # Types of the notes it or anything below it has: `F`, `I`, `C`, `M`, `E`, `P` or `X`.
    Field("commentary_types", Indexed.KEYWORD),
    Field("text", None),  # the text, for display
    # On the document record only: the hash of the stored parsed model, for a reader to fetch it.
    Field("model", None),
)

BOOKKEEPING_FIELDS: tuple[Field, ...] = (
    Field("text_hash", None),  # hash of the embedded text: whether the vectors are current
    Field("payload_hash", None),  # hash of the record's own fields
    Field("doc_hash", None),  # hash of the document fields
    # The digest of the fingerprint of the version of the item that the record was written for.
    Field("item_token", Indexed.KEYWORD),
)


class Record(BaseModel):
    """One point to write: its text, and the record fields of its payload."""

    model_config = ConfigDict(frozen=True)

    id: str  # the point id, a UUID
    kind: str  # the kind of record in the collection, such as `document` or `provision`
    text: str  # what is embedded: the breadcrumb, the header and the text
    text_hash: str
    payload: dict[str, Any] = ModelField(default_factory=dict)

    @property
    def payload_hash(self) -> str:
        """The hash of the record fields."""
        return digest(self.payload)


@dataclass(frozen=True)
class Built:
    """The records of one item, and the document fields that every one of them carries."""

    fields: dict[str, Any]
    records: list[Record]

    @property
    def doc_hash(self) -> str:
        """The hash of the document fields."""
        return digest(self.fields)


def document_fields(document: Any, fields: tuple[Field, ...] = DOCUMENT_FIELDS) -> dict[str, Any]:
    """Returns the fields that every record of an item carries, read from its metadata.

    Args:
        document: What the fields' sources read: a `Legislation` for the provisions fields.
        fields: The document fields of the collection.
    """
    values = {field.name: field.source(document) for field in fields if field.source}
    return {name: _plain(value) for name, value in values.items() if value not in (None, [])}


def made_under(document: Legislation, items: Items) -> list[EnablingPower]:
    """Returns the Acts and instruments that an item says it is made under.

    Args:
        document: The item. Only secondary legislation is read: the others have none.
        items: The Acts and instruments that are known.
    """
    if _category(document) != Category.SECONDARY.value:
        return []
    return enabling_powers(document, items)


def made_under_fields(document: Legislation, items: Items) -> dict[str, list[str]]:
    """Returns the `made_under` fields of an item: the parents and provisions of its powers.

    Args:
        document: The item.
        items: The Acts and instruments that are known.

    Returns:
        The fields that have values; none for an item that names no power.
    """
    powers = made_under(document, items)
    fields = {
        "made_under": list(dict.fromkeys(p.parent for p in powers)),
        "made_under_provisions": list(dict.fromkeys(u for p in powers for u in p.provision_uris)),
    }
    return {name: values for name, values in fields.items() if values}


def _plain(value: Any) -> Any:
    """Returns the JSON form of a field value: an enum is its value."""
    return value.value if isinstance(value, StrEnum) else value


def digest(value: Any) -> str:
    """Returns a short hash of a JSON-compatible value, which does not depend on key order."""
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(data).hexdigest()[:32]


def text_digest(text: str) -> str:
    """Returns the hash of a text."""
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def point_id(item: str, key: str, chunk: int) -> str:
    """Returns the id of the point for a record, a UUID made from its identity.

    Args:
        item: The path of the item, such as `ukpga/2018/12`.
        key: The fingerprint key of the provision the record is rooted at, or `document`.
        chunk: The number of the chunk, from 0, of a provision that is split.
    """
    raw = hashlib.sha256(f"{item}\0{key}\0{chunk}".encode()).digest()[:16]
    return str(uuid.UUID(bytes=raw))
