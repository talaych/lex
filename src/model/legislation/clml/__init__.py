"""Assembly of a `Legislation` from a CLML (Crown Legislation Markup Language) document.

The content of a document (its provisions, blocks, inline runs and annotations) is converted by
the layers of `model.clml`. This package adds what is specific to a legislation document:

    Module          Class             Reads                          Produces
    --------------  ----------------  -----------------------------  ------------------------
    metadata.py     MetadataParser    the `ukm:Metadata` block and   `LegislationMetadata`
                                      the root attributes
    prelims.py      (functions)       the prelims (title page)       long title, printed dates
    parser.py       Parser            a whole document               `Legislation`

`Parser(source, drift)` is a `model.clml.Reader`: it creates the content layers and holds their
shared state, and adds `metadata`, the converter of the metadata block, as its own attribute. It is
the entry point, and is re-exported here. It has three operations:

* `Parser.parse` converts a whole document into a `Legislation`.
* `Parser.parse_metadata` converts only the metadata.
* The static `Parser.has_text` reports whether the document has a class container.

A document with no class container, such as an item that exists only as a PDF, yields metadata
only. `parse_metadata` serves that case, and the PDF fallbacks in `model.legislation.pdf` build on
it. A parser can convert any number of documents in turn. `Parser.parse` lists the steps it takes.

`drift.py` in `model.clml` holds `Drift`, which records what the document contains that the model
does not understand. It is available as `Parser.drift`, and nothing here raises on unfamiliar
content.

The modules depend on each other as follows:

* `parser` uses `metadata` and the layers of `model.clml`, and creates the converter of the
  metadata.
* `metadata` uses `prelims` for the facts that the title page holds and the metadata block lacks.
* `metadata` reaches the content layers (the commentaries that an effect refers to) and the
  document state through the `Parser` it is given, which it imports only for type checking.
"""

from model.legislation.clml.parser import Parser

__all__ = ["Parser"]
