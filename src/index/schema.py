"""The schema of a collection: what its records are made of and how they are built.

An `Index` (`writer.py`) writes one kind of collection, and a `Schema` is what makes the kind: the
name of its alias, its payload fields, the version of its text builder, and the functions that
turn what is indexed into records. The provisions collection is `PROVISIONS` and the explanatory
notes collection is `AUXILIARY`. Each uses the same writer, so they get the same point ids, hashes,
comparison, embedding and alias handling.

What is indexed, the source, is opaque to the writer: the builder takes it and the writer only
sees the `Built` that comes back. The records of an item are all written, and the
points of the item that carry another token are all deleted, so an item is the unit of
replacement. The point ids come from the builder, so they must be made from the item path and a
key, as `records.point_id` does, for a record to replace the one it is written again as.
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
    RECORD_FIELDS,
    Built,
    Field,
)
from index.spec import AUX_TEXT_VERSION, TEXT_VERSION
from index.tokens import Tokeniser
from model.fingerprint import fingerprint


@dataclass(frozen=True)
class Schema:
    """The definition of a collection that an `Index` writes."""

    name: str  # the alias, which the collection is named for: `<name>__<spec id>`
    text_version: int  # of the text builder, which is part of the spec of the collection
    # The payload fields of every record of an item, as `Field`s that say how each is read. One of
    # them must be `item`, the path of the item, which is indexed: the writer finds the points of
    # an item by it.
    document_fields: tuple[Field, ...]
    record_fields: tuple[Field, ...]  # the fields that belong to a record, which the builder sets
    # Makes the records of one thing that is indexed: (source, tokeniser, max tokens, model hash).
    build: Callable[[Any, Tokeniser, int, str | None], Built]
    path: Callable[[Any], str]  # the path of the item that a source is of
    token: Callable[[Any], str]  # the digest that names the version of a source

    @property
    def fields(self) -> tuple[Field, ...]:
        """Every payload field: the document fields, the record fields and the bookkeeping."""
        return self.document_fields + self.record_fields + BOOKKEEPING_FIELDS


# The provisions collection: a `Legislation` is the source, and its token is its fingerprint's.
PROVISIONS = Schema(
    name="lex_provisions",
    text_version=TEXT_VERSION,
    document_fields=DOCUMENT_FIELDS,
    record_fields=RECORD_FIELDS,
    build=build_records,
    path=lambda legislation: legislation.id.path,
    token=lambda legislation: fingerprint(legislation).digest,
)

# The auxiliary collection: the explanatory notes of an item, joined to its parsed model. The
# source is an `ItemExplanatoryNotes`, and without a token from the caller its token is made from
# the stored notes and the item's fingerprint.
AUXILIARY = Schema(
    name="lex_auxiliary",
    text_version=AUX_TEXT_VERSION,
    document_fields=DOCUMENT_FIELDS,
    record_fields=EXPLANATORY_NOTE_RECORD_FIELDS,
    build=build_explanatory_note_records,
    path=lambda source: source.legislation.id.path,
    token=lambda source: source.token,
)
