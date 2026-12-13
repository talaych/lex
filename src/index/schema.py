"""The schema of a collection: what its records are made of and how they are built.

An `Index` (`writer.py`) writes one kind of collection, and a `Schema` defines that kind: the name
of its alias, its payload fields, the version of its text builder, and the functions that turn
the source into records. The provisions collection is `PROVISIONS` and the explanatory notes
collection is `AUXILIARY`. Both use the same writer, so they get the same point ids, hashes,
comparison, embedding and alias handling.

The writer does not look inside the source. It passes the source to the builder and uses the
`Built` that comes back. All the records of an item are written, and then the item's points that
have another token are deleted, so an item is replaced as a whole. The builder makes point ids
from the item path and a key, as `records.point_id` does, so that a record written again replaces
the point it had before.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from index.build import build_records
from index.build_explanatory_notes import (
    EXPLANATORY_NOTE_RECORD_FIELDS,
    build_explanatory_note_records,
)
from index.records import (
    BOOKKEEPING_FIELDS,
    DOCUMENT_FIELDS,
    MADE_UNDER_FIELDS,
    RECORD_FIELDS,
    Built,
    Field,
)
from index.spec import AUX_TEXT_VERSION, TEXT_VERSION, item_token
from model.fingerprint import fingerprint


@dataclass(frozen=True)
class Schema:
    """The definition of a collection that an `Index` writes."""

    name: str  # the alias; the collection is named `<name>__<spec id>`
    text_version: int  # of the text builder, which is part of the collection's spec
    # The payload fields that every record of an item has, as `Field`s that say how each is read.
    # One of them must be the indexed `item`, the path of the item: the writer finds the points of
    # an item by it.
    document_fields: tuple[Field, ...]
    record_fields: tuple[Field, ...]  # the fields of one record, which the builder sets
    # Makes the records of one source: (source, tokeniser, max tokens, model hash), and for a
    # schema that `needs_catalogue`, a function that gives the catalogue of the index.
    build: Callable[..., Built]
    path: Callable[[Any], str]  # the path of the item that a source is of
    token: Callable[[Any], str]  # the digest that names the version of a source
    needs_catalogue: bool = False  # whether the builder resolves titles against the index's items

    @property
    def fields(self) -> tuple[Field, ...]:
        """Every payload field: the document fields, the record fields and the bookkeeping."""
        return self.document_fields + self.record_fields + BOOKKEEPING_FIELDS


# The provisions collection: a `Legislation` is the source, and its token is its fingerprint's
# digest with the build version (`index.spec.item_token`).
PROVISIONS = Schema(
    name="lex_provisions",
    text_version=TEXT_VERSION,
    document_fields=DOCUMENT_FIELDS + MADE_UNDER_FIELDS,
    record_fields=RECORD_FIELDS,
    build=build_records,
    path=lambda legislation: legislation.id.path,
    token=lambda legislation: item_token(fingerprint(legislation).digest),
    needs_catalogue=True,
)

# The auxiliary collection: the explanatory notes of an item, linked to its parsed model. The
# source is an `ItemExplanatoryNotes`, and its token is made from the stored notes and the item's
# fingerprint.
AUXILIARY = Schema(
    name="lex_auxiliary",
    text_version=AUX_TEXT_VERSION,
    document_fields=DOCUMENT_FIELDS,
    record_fields=EXPLANATORY_NOTE_RECORD_FIELDS,
    build=build_explanatory_note_records,
    path=lambda source: source.legislation.id.path,
    token=lambda source: source.token,
)
